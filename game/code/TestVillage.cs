using Godot;

namespace Votchina.Game;

/// <summary>
/// ВРЕМЕННО, только для замеров (--village N): N изб техарта сеткой через 12 м вокруг избы старта —
/// самая тяжёлая сцена, пока нет города из ядра. Места у изб старта (free), на воде и на крутом склоне (по контуру
/// модели) пропускаются, берутся ближние к середине; сетка и повороты постоянные: замеры на одной карте сравнимы.
/// </summary>
public static class TestVillage
{
    const float Spacing = 12f;
    static readonly string[] Models =
    [
        "res://art/models/bld_izba_s1.glb", "res://art/models/bld_izba_s2.glb", "res://art/models/bld_izba_s3.glb",
    ];

    /// <summary>
    /// Деревня замеров: heightAt — природная земля, footAt — суша под обводом (Ground.FootAt). Изба встаёт, только если под
    /// всем её контуром суша выше воды на 0,2 м и
    /// опоры дотянутся до земли при подсыпке и срезке не больше level_max (Footing.Solve); площадка — в pads (Ground.Level).
    /// </summary>
    public static int Build(
        Node3D parent, Vector3 center, int count, Func<float, float, float> heightAt, Func<float, float, float> footAt, Func<float, float, bool> free,
        List<SmokeSource> smoke, List<RoofPlace> roofs, List<Pad> pads)
    {
        ArgumentNullException.ThrowIfNull(parent);
        ArgumentNullException.ThrowIfNull(heightAt);
        ArgumentNullException.ThrowIfNull(footAt);
        ArgumentNullException.ThrowIfNull(free);
        ArgumentNullException.ThrowIfNull(smoke);
        ArgumentNullException.ThrowIfNull(roofs);
        ArgumentNullException.ThrowIfNull(pads);
        var models = Models.Where(m => ResourceLoader.Exists(m)).ToList();
        var scenes = models.Select(m => Res.Load<PackedScene>(StartBuildings.Shown(m, built: true))).ToList();   // избы готовые
        if (scenes.Count == 0 || count <= 0)
            return 0;
        int side = (int)Math.Ceiling(Math.Sqrt(count + 1)) + 8;
        var spots = new List<(int K, float X, float Z)>();
        for (int k = 0; k < side * side; k++)
        {
            int i = k % side - side / 2, j = k / side - side / 2;
            float x = center.X + i * Spacing, z = center.Z + j * Spacing;
            if ((i != 0 || j != 0) && free(x, z))
                spots.Add((k, x, z));
        }
        int placed = 0;
        foreach (var (k, x, z) in spots.OrderBy(p => new Vector2(p.X - center.X, p.Z - center.Z).LengthSquared()).ThenBy(p => p.K))
        {
            if (placed >= count)
                break;
            int pick = (k * 7 + 3) % scenes.Count;
            var izba = scenes[pick].Instantiate<Node3D>();
            var place = new Transform3D(new Basis(Vector3.Up, Mathf.DegToRad((k * 5 % 4) * 90f)), new Vector3(x, 0f, z));
            var roof = StartBuildings.RoofOf(models[pick], izba);
            bool before = StartBuildings.Fault == "footing";   // подсадка: как до правила опоры — середина и без площадки
            float y = heightAt(x, z), cut = StartBuildings.Level;
            bool fits = y >= 0.2f;
            if (roof is { Plan.Count: > 0 } && !before)
            {
                (y, cut, bool steep) = Footing.Solve(place, roof.Plan, roof.Supports, footAt, StartBuildings.Level);
                fits = !steep && Footing.Range(place, roof.Plan, heightAt).Low >= 0.2f;
            }
            if (!fits)
            {
                izba.Free();
                continue;
            }
            place.Origin = place.Origin with { Y = y };
            izba.Name = $"test_izba_{placed++}";
            izba.Transform = place;
            parent.AddChild(izba);
            if (roof is null)
                continue;
            roofs.Add(new RoofPlace(roof, place));
            if (!before)
                pads.Add(new Pad(place, roof.Plan, y, StartBuildings.Level, cut));
            smoke.AddRange(StartBuildings.SmokeOfModel(models[pick], place, roof));   // дым и у изб замера — худший случай
        }
        return placed;
    }
}
