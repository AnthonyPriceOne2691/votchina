using Godot;

namespace Votchina.Game;

/// <summary>
/// ВРЕМЕННО, только для замеров (--village N): N изб техарта сеткой через 12 м вокруг избы старта —
/// самая тяжёлая сцена, пока нет города из ядра. Места на воде и у изб старта пропускаются (free),
/// берутся ближние к середине; сетка и повороты постоянные: замеры на одной карте сравнимы.
/// </summary>
public static class TestVillage
{
    const float Spacing = 12f;
    static readonly string[] Models =
    [
        "res://art/models/bld_izba_s1.glb", "res://art/models/bld_izba_s2.glb", "res://art/models/bld_izba_s3.glb",
    ];

    public static int Build(
        Node3D parent, Vector3 center, int count, Func<float, float, float> heightAt, Func<float, float, bool> free, List<SmokeSource> smoke,
        List<RoofPlace> roofs)
    {
        ArgumentNullException.ThrowIfNull(parent);
        ArgumentNullException.ThrowIfNull(heightAt);
        ArgumentNullException.ThrowIfNull(free);
        ArgumentNullException.ThrowIfNull(smoke);
        ArgumentNullException.ThrowIfNull(roofs);
        var models = Models.Where(m => ResourceLoader.Exists(m)).ToList();
        var scenes = models.Select(m => GD.Load<PackedScene>(m)).ToList();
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
        var chosen = spots.OrderBy(p => new Vector2(p.X - center.X, p.Z - center.Z).LengthSquared()).ThenBy(p => p.K).Take(count).ToList();
        for (int placed = 0; placed < chosen.Count; placed++)
        {
            var (k, x, z) = chosen[placed];
            int pick = (k * 7 + 3) % scenes.Count;
            var izba = scenes[pick].Instantiate<Node3D>();
            izba.Name = $"test_izba_{placed}";
            izba.Position = new Vector3(x, heightAt(x, z), z);
            izba.RotationDegrees = new Vector3(0f, (k * 5 % 4) * 90f, 0f);
            parent.AddChild(izba);
            var roof = StartBuildings.RoofOf(models[pick], izba);
            if (roof is not null)
                roofs.Add(new RoofPlace(roof, izba.Transform));
            smoke.AddRange(StartBuildings.SmokeOfModel(models[pick], izba.Transform, roof));   // дым и у изб замера — худший случай
        }
        return chosen.Count;
    }
}
