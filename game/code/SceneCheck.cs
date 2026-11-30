using System.Globalization;
using Godot;
using Votchina.Core.Maps;
using Party = Votchina.Core.Sim.Game;

namespace Votchina.Game;

/// <summary>
/// Самопроверка «окно = ядро» (проверка кода 30.11), без экрана — в --check. Мимо, если:
/// - постройка стоит не в своей середине (Cx/100, высота земли, Cy/100) или перед (+Z модели) смотрит не по нормали ядра
///   (−sin Angle, cos Angle); то же — для выдуманных построек под 37°, 90°, 180° и 271°: у старта все под 0°;
/// - высота в серединах клеток вдали от воды (нет воды ближе двух клеток) отходит от высоты ядра: p95 больше 0,1 м
///   или наибольшее больше 1,1 м;
/// - середина клетки воды не под водой или середина клетки суши не над ней;
/// - «откуда дует» не по числам: ветер с запада дует на восток, с севера — на юг.
/// Подсадки angle, transpose, height, from — проверка обязана сказать «мимо».
/// </summary>
public static class SceneCheck
{
    const float P95Limit = 0.1f;
    const float MaxLimit = 1.1f;

    public static List<string> Run(Party game, Ground ground, IReadOnlyList<Placed> placed)
    {
        ArgumentNullException.ThrowIfNull(game);
        ArgumentNullException.ThrowIfNull(ground);
        ArgumentNullException.ThrowIfNull(placed);
        var bad = new List<string>();
        Buildings(bad, game, ground, placed);
        foreach (int angle in (int[])[37, 90, 180, 271])
            Facing(bad, $"выдуманная под {angle}°", StartBuildings.Placement(1000, 2000, angle, 0f), 1000, 2000, angle);
        Heights(bad, game.W.Map, ground);
        WindNumbers(bad);
        return bad;
    }

    static void Buildings(List<string> bad, Party game, Ground ground, IReadOnlyList<Placed> placed)
    {
        var all = game.W.Buildings;
        if (all.Count != placed.Count)
            bad.Add($"построек в ядре {all.Count}, в окне {placed.Count}");
        for (int k = 0; k < Math.Min(all.Count, placed.Count); k++)
        {
            var b = all[k];
            var want = new Vector3(b.Cx / 100f, ground.HeightAt(b.Cx / 100f, b.Cy / 100f), b.Cy / 100f);
            if (placed[k].Node is { } node)
                Facing(bad, $"{b.Type} {b.Id}", node.GlobalTransform, b.Cx, b.Cy, b.Angle);
            if (placed[k].At.DistanceTo(want) > 1e-3f)
                bad.Add($"{b.Type} {b.Id}: середина в окне {placed[k].At}, у ядра {want}");
        }
    }

    /// <summary>Середина — (Cx/100, …, Cy/100), перед модели (+Z) — нормаль ядра (−sin, cos) в осях x — восток, z — юг.</summary>
    static void Facing(List<string> bad, string what, Transform3D t, int cx, int cy, int angle)
    {
        var front = t.Basis * Vector3.Back;
        float rad = Mathf.DegToRad(angle);
        var want = new Vector3(-MathF.Sin(rad), 0f, MathF.Cos(rad));
        if (front.DistanceTo(want) > 1e-3f)
            bad.Add($"{what}: перед смотрит на {front}, у ядра {want}");
        if (new Vector2(t.Origin.X - cx / 100f, t.Origin.Z - cy / 100f).Length() > 1e-3f)
            bad.Add($"{what}: середина ({t.Origin.X}; {t.Origin.Z}), у ядра ({cx / 100f}; {cy / 100f})");
    }

    static void Heights(List<string> bad, MapData map, Ground ground)
    {
        int n = map.Size, wrongSide = 0;
        var far = new List<float>();
        float nearMax = 0f;
        for (int j = 0; j < n; j++)
            for (int i = 0; i < n; i++)
            {
                float x = (i + 0.5f) * Ground.Cell, z = (j + 0.5f) * Ground.Cell;
                float seen = ground.HeightAt(x, z), core = map.Height[j * n + i] / 100f;
                bool water = map.LandAt(i, j) == Land.Water;
                if (water ? seen >= 0f : seen <= 0f)
                    wrongSide++;
                if (water)
                    continue;
                float diff = MathF.Abs(seen - core);
                if (NearWater(map, i, j, 2))
                    nearMax = MathF.Max(nearMax, diff);
                else
                    far.Add(diff);
            }
        far.Sort();
        float p95 = far.Count > 0 ? far[(int)(0.95 * (far.Count - 1))] : 0f, max = far.Count > 0 ? far[^1] : 0f;
        GD.Print(string.Create(CultureInfo.InvariantCulture,
            $"окно = ядро: высоты вдали от воды p95 {p95:0.###} м, наибольшее {max:0.###} м ({far.Count} клеток); у воды наибольшее {nearMax:0.###} м; не на своей стороне воды {wrongSide}"));
        if (p95 > P95Limit || max > MaxLimit)
            bad.Add(string.Create(CultureInfo.InvariantCulture, $"высоты вдали от воды отходят от ядра: p95 {p95:0.###} м (порог {P95Limit}), наибольшее {max:0.###} м (порог {MaxLimit})"));
        if (wrongSide > 0)
            bad.Add($"клеток, чья середина не на своей стороне воды: {wrongSide}");
    }

    static bool NearWater(MapData map, int i, int j, int r)
    {
        for (int b = -r; b <= r; b++)
            for (int a = -r; a <= r; a++)
                if (map.In(i + a, j + b) && map.LandAt(i + a, j + b) == Land.Water)
                    return true;
        return false;
    }

    /// <summary>Ветер с запада (270°) — на восток (+X), с севера (0°) — на юг (+Z), с востока — на запад, с юга — на север.</summary>
    static void WindNumbers(List<string> bad)
    {
        (float From, Vector2 To)[] cases = [(270f, new(1f, 0f)), (0f, new(0f, 1f)), (90f, new(-1f, 0f)), (180f, new(0f, -1f))];
        foreach (var (from, to) in cases)
            if (Wind.DirOf(from).DistanceTo(to) > 1e-3f)
                bad.Add($"ветер откуда {from}°: дует на {Wind.DirOf(from)}, а должен на {to}");
    }
}
