using System.Globalization;
using Godot;
using Votchina.Core.Maps;
using Votchina.Core.Sim;
using Party = Votchina.Core.Sim.Game;

namespace Votchina.Game;

/// <summary>
/// Самопроверка «окно = ядро» (проверки кода 30.11), без экрана — в --check и прогоном --sweep. Мимо, если:
/// - постройка стоит не в своей середине или перед (+Z модели) смотрит не по нормали ядра (−sin Angle, cos Angle).
///   Кроме построек старта (у старта все под 0°) ядро командой Build закладывает стройки под 37°, 90°, 180° и 271°;
///   они идут тем же путём StartBuildings.Place;
/// - высота в серединах клеток отходит от ядра: вдали от воды (нет воды ближе двух клеток) p95 больше 0,02 м
///   или наибольшее больше 0,35 м; у воды наибольшее больше 0,4 м (пороги — заявкой судье 30.11);
/// - узел сетки 1 м вдали от воды выходит за высоты четырёх ближних середин — закон, без порога;
/// - середина клетки воды не под водой или середина клетки суши не над ней;
/// - по шву края карты у куска карты и у каймы разные высота или нормаль;
/// - постройка не на опоре (правило физики 2): под контуром основания земля ниже низа брёвен и крыльца — угол висит
///   (закон, 1 см на разницу сетки и выборки), или выше основания больше 5 см — постройка тонет в склоне;
/// - «откуда дует» не по числам; дым после прогрева сносит не по ветру, или дыма нет;
/// - после прогрева шар хоть одного комка заходит глубже 1 см в треугольники любой постройки (кровля, сруб с выпусками
///   на углах, фронтон, крыльцо) или в землю (правило физики 1; прогоны — штиль, 3 и 8,5 м/с, постройки под углами).
/// Подсадки angle, transpose, height, from, bspline, unclamped, seam, upwind, roof, footing, sink — проверка обязана сказать «мимо».
/// </summary>
public static class SceneCheck
{
    const float P95Limit = 0.02f;
    const float MaxLimit = 0.35f;
    const float NearLimit = 0.4f;
    const float PadLimit = 0.05f;   // м: земля под контуром основания выше основания — не больше (заявка судье 30.11, window.pad_m)
    const float GapSlack = 0.01f;   // м: разница сетки (треугольники) и выборки высоты (билинейно) — не зазор (заявка, window.gap_slack_m)
    static readonly int[] Angles = [37, 90, 180, 271];

    /// <summary>Стройки под углами — командой ядра у старта (как игрок); ответ — сколько углов не нашли места.</summary>
    public static int AddAngled(Party game)
    {
        ArgumentNullException.ThrowIfNull(game);
        var map = game.W.Map;
        int missing = 0;
        foreach (int angle in Angles)
        {
            bool done = false;
            for (int r = 4; r <= 24 && !done; r += 2)
                for (int a = 0; a < 16 && !done; a++)
                {
                    double t = a * Math.PI / 8;
                    int cx = (int)((map.StartX + 0.5 + r * Math.Cos(t)) * 300), cy = (int)((map.StartY + 0.5 + r * Math.Sin(t)) * 300);
                    done = game.Submit(new Command.Build("house", cx, cy, angle)).Ok;
                }
            if (!done)
                missing++;
        }
        return missing;
    }

    public static List<string> Run(Party game, Ground ground, IReadOnlyList<Placed> placed, int missingAngles)
    {
        ArgumentNullException.ThrowIfNull(game);
        ArgumentNullException.ThrowIfNull(ground);
        ArgumentNullException.ThrowIfNull(placed);
        var bad = new List<string>();
        if (missingAngles > 0)
            bad.Add($"стройкам под углами не нашлось места: {missingAngles} из {Angles.Length}");
        Buildings(bad, game, placed);
        Footings(bad, ground, placed);
        var near = NearWaterCells(game.W.Map);
        Heights(bad, game.W.Map, ground, near);
        Bounds(bad, game.W.Map, ground, near);
        bad.AddRange(ground.SeamMismatches().Take(5));
        WindNumbers(bad);
        return bad;
    }

    static void Buildings(List<string> bad, Party game, IReadOnlyList<Placed> placed)
    {
        var all = game.W.Buildings;
        if (all.Count != placed.Count)
            bad.Add($"построек в ядре {all.Count}, в окне {placed.Count}");
        var angles = new HashSet<int>();
        for (int k = 0; k < Math.Min(all.Count, placed.Count); k++)
        {
            var b = all[k];
            angles.Add(b.Angle);
            if (placed[k].Node is { } node)
                Facing(bad, $"{b.Type} {b.Id} под {b.Angle}°", node.GlobalTransform, b.Cx, b.Cy, b.Angle);
            else
                bad.Add($"{b.Type} {b.Id}: модели нет — угол не проверить");
            // параметры экземпляра шейдера стройки доходят до сеток: колышки у каждой постройки с моделью, вырез лупы
            if (placed[k].Node is not null && placed[k].StakeMeshes == 0)
                bad.Add($"{b.Type} {b.Id}: колышки (stakes_until) не получила ни одна сетка — шейдер стройки их не объявил?");
            if (placed[k].Lupa is { CutMeshCount: 0 })
                bad.Add($"{b.Type} {b.Id}: вырез лупы не знает ни одна сетка — шейдер стройки без lupa_cut?");
            // высоту основания решает опора (Footings): середина сверяется в плане
            if (new Vector2(placed[k].At.X - b.Cx / 100f, placed[k].At.Z - b.Cy / 100f).Length() > 1e-3f)
                bad.Add($"{b.Type} {b.Id}: середина в окне ({placed[k].At.X}; {placed[k].At.Z}), у ядра ({b.Cx / 100f}; {b.Cy / 100f})");
        }
        foreach (int angle in Angles.Where(a => !angles.Contains(a)))
            bad.Add($"постройки под {angle}° в окне нет");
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

    /// <summary>Клетки, у которых вода ближе двух клеток (или сама вода).</summary>
    static bool[] NearWaterCells(MapData map)
    {
        int n = map.Size;
        var near = new bool[n * n];
        for (int j = 0; j < n; j++)
            for (int i = 0; i < n; i++)
            {
                if (map.LandAt(i, j) != Land.Water)
                    continue;
                for (int b = -2; b <= 2; b++)
                    for (int a = -2; a <= 2; a++)
                        if (map.In(i + a, j + b))
                            near[(j + b) * n + i + a] = true;
            }
        return near;
    }

    static void Heights(List<string> bad, MapData map, Ground ground, bool[] near)
    {
        int n = map.Size, wrongSide = 0;
        var far = new List<float>();
        float nearMax = 0f;
        for (int j = 0; j < n; j++)
            for (int i = 0; i < n; i++)
            {
                float seen = ground.NaturalAt((i + 0.5f) * Ground.Cell, (j + 0.5f) * Ground.Cell), core = map.Height[j * n + i] / 100f;
                bool water = map.LandAt(i, j) == Land.Water;
                if (water ? seen >= 0f : seen <= 0f)
                    wrongSide++;
                if (water)
                    continue;
                float diff = MathF.Abs(seen - core);
                if (near[j * n + i])
                    nearMax = MathF.Max(nearMax, diff);
                else
                    far.Add(diff);
            }
        far.Sort();
        float p95 = far.Count > 0 ? far[(int)(0.95 * (far.Count - 1))] : 0f, max = far.Count > 0 ? far[^1] : 0f;
        GD.Print(string.Create(CultureInfo.InvariantCulture,
            $"окно = ядро: высоты вдали от воды p95 {p95:0.###} м, наибольшее {max:0.###} м ({far.Count} клеток); у воды наибольшее {nearMax:0.###} м; не на своей стороне воды {wrongSide}"));
        if (p95 > P95Limit || max > MaxLimit || nearMax > NearLimit)
            bad.Add(string.Create(CultureInfo.InvariantCulture,
                $"высоты отходят от ядра: вдали от воды p95 {p95:0.###} м (порог {P95Limit}), наибольшее {max:0.###} м (порог {MaxLimit}); у воды {nearMax:0.###} м (порог {NearLimit})"));
        if (wrongSide > 0)
            bad.Add($"клеток, чья середина не на своей стороне воды: {wrongSide}");
    }

    /// <summary>
    /// Опора: под контуром основания каждой постройки с моделью (точки через 0,5 м) земля сцены не ниже низа основания
    /// (брёвна окладного венца и крыльцо утоплены — RoofBody.Bottom) и не выше основания на 5 см. Для сводки — насыпь
    /// (основание выше природной земли под контуром) и углы над водой: это ядру (core/physics).
    /// </summary>
    static void Footings(List<string> bad, Ground ground, IReadOnlyList<Placed> placed)
    {
        float fill = 0f;
        int count = 0, wet = 0;
        foreach (var p in placed)
        {
            if (p.Node is null || p.Plan is not { Count: > 0 } plan || p.Roof is null)
                continue;
            count++;
            var t = p.Node.Transform;
            float hang = 0f, sink = 0f, low = float.MaxValue;
            foreach (var s in Footing.Samples(plan))
            {
                var w = t * s;
                float dev = ground.HeightAt(w.X, w.Z) - t.Origin.Y;
                hang = MathF.Max(hang, -dev);
                sink = MathF.Max(sink, dev);
                low = MathF.Min(low, ground.NaturalAt(w.X, w.Z));
            }
            fill = MathF.Max(fill, t.Origin.Y - low);
            if (low < 0f)
                wet++;
            float gap = hang + p.Roof.Bottom;   // земля ниже низа основания — зазор
            if (gap > GapSlack || sink > PadLimit)
                bad.Add(string.Create(CultureInfo.InvariantCulture,
                    $"{p.Type} {p.Node.Name} не на опоре: под контуром зазор до {MathF.Max(gap, 0f):0.##} м под низом основания, земля выше основания до {sink:0.##} м (допуск {PadLimit})"));
        }
        GD.Print(string.Create(CultureInfo.InvariantCulture, $"опора: площадки под {count} постройками; насыпь до {fill:0.##} м; над водой по природной земле {wet}"));
    }

    /// <summary>Закон без порога: узел сетки 1 м вдали от воды — между наименьшей и наибольшей высотой четырёх ближних середин.</summary>
    static void Bounds(List<string> bad, MapData map, Ground ground, bool[] near)
    {
        int n = map.Size, side = (int)ground.Size, broken = 0;
        float worst = 0f;
        for (int gz = 1; gz < side; gz++)
            for (int gx = 1; gx < side; gx++)
            {
                int i = (int)MathF.Floor(gx / Ground.Cell - 0.5f), j = (int)MathF.Floor(gz / Ground.Cell - 0.5f);
                int i0 = Math.Clamp(i, 0, n - 1), i1 = Math.Clamp(i + 1, 0, n - 1), j0 = Math.Clamp(j, 0, n - 1), j1 = Math.Clamp(j + 1, 0, n - 1);
                if (near[j0 * n + i0] || near[j0 * n + i1] || near[j1 * n + i0] || near[j1 * n + i1])
                    continue;
                float a = map.Height[j0 * n + i0], b = map.Height[j0 * n + i1], c = map.Height[j1 * n + i0], d = map.Height[j1 * n + i1];
                float lo = MathF.Min(MathF.Min(a, b), MathF.Min(c, d)) / 100f, hi = MathF.Max(MathF.Max(a, b), MathF.Max(c, d)) / 100f;
                float h = ground.FineHeight(gx, gz), off = MathF.Max(lo - h, h - hi);
                if (off > 1e-3f)
                {
                    broken++;
                    worst = MathF.Max(worst, off);
                }
            }
        if (broken > 0)
            bad.Add(string.Create(CultureInfo.InvariantCulture, $"узлов сетки вне высот четырёх ближних середин: {broken}, до {worst:0.###} м"));
    }

    /// <summary>Ветер с запада (270°) — на восток (+X), с севера (0°) — на юг (+Z), с востока — на запад, с юга — на север.</summary>
    static void WindNumbers(List<string> bad)
    {
        (float From, Vector2 To)[] cases = [(270f, new(1f, 0f)), (0f, new(0f, 1f)), (90f, new(-1f, 0f)), (180f, new(0f, -1f))];
        foreach (var (from, to) in cases)
            if (Wind.DirOf(from).DistanceTo(to) > 1e-3f)
                bad.Add($"ветер откуда {from}°: дует на {Wind.DirOf(from)}, а должен на {to}");
    }

    /// <summary>
    /// Дым после прогрева: комки есть и видны, средний снос от устья — по ветру (угол меньше 45°); ни один комок не
    /// заходит в кровлю (тела кровли есть у построек с дымом).
    /// </summary>
    public static List<string> SmokeDrift(Smoke smoke, Wind wind)
    {
        ArgumentNullException.ThrowIfNull(smoke);
        ArgumentNullException.ThrowIfNull(wind);
        var bad = new List<string>();
        if (smoke.Sources == 0)
            return bad;
        var (drift, count, alpha) = smoke.Stats();
        GD.Print(string.Create(CultureInfo.InvariantCulture, $"дым: комков {count}, средний снос ({drift.X:0.##}; {drift.Y:0.##}) м, непрозрачность {alpha:0.##}"));
        if (count == 0 || alpha < 0.02f)
            bad.Add($"дыма нет: комков {count}, непрозрачность {alpha:0.###}");
        else if (drift.Length() < 0.5f || drift.Normalized().Dot(wind.Dir) < 0.7f)
            bad.Add($"дым сносит не по ветру: снос {drift}, ветер на {wind.Dir}");
        var (crossing, depth, touches, bodies, under, underAge, inGround) = smoke.RoofCheck();
        GD.Print(string.Create(CultureInfo.InvariantCulture,
            $"дым и постройки: тел {bodies}, касаний за прогрев {touches}, комков в постройках {crossing} из {count} (глубже всего {depth:0.###} м), в земле {inGround}, под кровлей {under}, дольше всех там {underAge:0.#} с"));
        if (bodies == 0)
            bad.Add("дым сквозь постройки не проверить: тел построек нет, а дым есть");
        else if (crossing > 0)
            bad.Add(string.Create(CultureInfo.InvariantCulture, $"дым сквозь постройки: {crossing} комков из {count}, глубже всего {depth:0.##} м"));
        if (inGround > 0)
            bad.Add($"дым в земле: {inGround} комков из {count}");
        return bad;
    }
}
