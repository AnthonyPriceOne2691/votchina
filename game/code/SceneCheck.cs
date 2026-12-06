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
/// - постройка не на опоре (правило физики 2): опора (камень цоколя, нижняя ступень крыльца, вымостка, столб навеса) не
///   касается земли — висит (закон, 1 см на разницу сетки и выборки); под контуром земля выше основания больше 5 см —
///   постройка тонет в склоне; земля под контуром отошла от природной больше level_max — подсыпано или срезано лишнее;
/// - «откуда дует» не по числам; дым после прогрева сносит не по ветру, или дыма нет;
/// - после прогрева шар хоть одного комка заходит глубже 1 см в треугольники любой постройки (кровля, сруб с выпусками
///   на углах, фронтон, крыльцо) или в землю (правило физики 1; прогоны — штиль, 3 и 8,5 м/с, постройки под углами).
/// Пороги — из stand/checks.json, раздел window (WindowLimits); нет ключа — «мимо» с причиной.
/// Подсадки angle, transpose, height, from, bspline, unclamped, seam, upwind, roof, footing, level, shore, sink, limits —
/// проверка обязана сказать «мимо».
/// </summary>
public static class SceneCheck
{
    static readonly int[] Angles = [37, 90, 180, 271];

    /// <summary>
    /// Стройки проверки — командой ядра у старта (как игрок): под углами 37°, 90°, 180°, 271° и одна изба у самой воды
    /// (охрана берега под обводом). Места — все углы и середины клеток до 60 клеток от старта, ближние первыми
    /// (детерминированно): ядро вправе отказать (тесно, склон, вода), и широкий перебор встаёт и там, где старт занял
    /// землю (амбар 3×4, core/sizes 02.12). Не встала — причина в Missing: какая стройка, сколько мест проверено и
    /// чем ядро отказывало. Ответ — сколько не встало.
    /// </summary>
    public static int AddAngled(Party game)
    {
        ArgumentNullException.ThrowIfNull(game);
        Missing.Clear();
        int reach = SiteFault == "nosite" ? 0 : Reach;
        var spots = Spots(game.W.Map, reach).ToList();
        foreach (int angle in Angles)
            Site(game, spots, reach, angle, $"под {angle}°", static (_, _, _) => true);
        Site(game, spots, reach, 0, "у воды", NearWater);
        return Missing.Count;
    }

    /// <summary>Подсадка nosite: мест для строек проверки будто нет — «мимо» обязано назвать стройку и причину.</summary>
    public static string SiteFault { get; set; } = "";

    /// <summary>Какие стройки проверки не встали и почему — для строки «мимо».</summary>
    public static List<string> Missing { get; } = [];

    const int Reach = 60;

    /// <summary>Углы и середины клеток до reach клеток от старта, ближние первыми; при равенстве — по y, потом по x.</summary>
    static IEnumerable<(int Cx, int Cy)> Spots(MapData map, int reach)
    {
        var list = new List<(int Cx, int Cy, long D)>();
        long sx = map.StartX * 300L + 150, sy = map.StartY * 300L + 150;
        for (int j = -reach; j <= reach; j++)
            for (int i = -reach; i <= reach; i++)
            {
                int x = map.StartX + i, y = map.StartY + j;
                if (!map.In(x, y) || (i == 0 && j == 0))
                    continue;
                foreach (var (cx, cy) in new[] { (x * 300, y * 300), (x * 300 + 150, y * 300 + 150) })
                    list.Add((cx, cy, (cx - sx) * (cx - sx) + (cy - sy) * (cy - sy)));
            }
        return list.OrderBy(p => p.D).ThenBy(p => p.Cy).ThenBy(p => p.Cx).Select(p => (p.Cx, p.Cy));
    }

    /// <summary>Первое место, где ядро строит избу под angle и где выполнено fits; нет — строка в Missing с причинами отказов.</summary>
    static void Site(Party game, List<(int Cx, int Cy)> spots, int reach, int angle, string what, Func<MapData, int, int, bool> fits)
    {
        var refused = new Dictionary<string, int>(StringComparer.Ordinal);
        int tried = 0;
        foreach (var (cx, cy) in spots)
        {
            if (!fits(game.W.Map, cx, cy))
                continue;
            tried++;
            var outcome = game.Submit(new Command.Build("house", cx, cy, angle));
            if (outcome.Ok)
                return;
            refused[outcome.Code] = refused.GetValueOrDefault(outcome.Code) + 1;
        }
        string why = refused.Count == 0 ? "ядро не спрашивали" : string.Join(", ", refused.OrderByDescending(kv => kv.Value).Select(kv => $"{kv.Key} {kv.Value}"));
        Missing.Add($"{what}: проверено {tried} мест до {reach} клеток от старта — {why}");
    }

    /// <summary>В двух клетках от места есть вода (изба у воды — охрана берега под обводом).</summary>
    static bool NearWater(MapData map, int cx, int cy)
    {
        int i = cx / 300, j = cy / 300;
        for (int b = -2; b <= 2; b++)
            for (int c = -2; c <= 2; c++)
                if (map.In(i + c, j + b) && map.LandAt(i + c, j + b) == Land.Water)
                    return true;
        return false;
    }

    /// <summary>
    /// Худшее на деле по числам «мимо», которых ещё нет в разделе window (заявка судье 02.12, «хвосты раздела window»): по этой
    /// строке судья видит запас до порога. Числа порогов здесь — те же, что в коде проверок.
    /// </summary>
    static readonly List<string> Worst = [];
    static float placeWorst;

    public static List<string> Run(Party game, Ground ground, IReadOnlyList<Placed> placed, int missingAngles)
    {
        ArgumentNullException.ThrowIfNull(game);
        ArgumentNullException.ThrowIfNull(ground);
        ArgumentNullException.ThrowIfNull(placed);
        Worst.Clear();
        placeWorst = 0f;
        if (!WindowLimits.Ready())
            return [WindowLimits.Error];   // пороги — из stand/checks.json; без них не судим, а говорим «мимо» с причиной
        var bad = new List<string>();
        if (missingAngles > 0)
            bad.Add($"стройкам проверки не нашлось места: {missingAngles} из {Angles.Length + 1} — {string.Join("; ", Missing)}");
        Buildings(bad, game, placed);
        Footings(bad, ground, placed);
        var near = NearWaterCells(game.W.Map);
        Heights(bad, game.W.Map, ground, near);
        Bounds(bad, game.W.Map, ground, near);
        bad.AddRange(ground.SeamMismatches().Take(5));
        Worst.Add(string.Create(CultureInfo.InvariantCulture,
            $"шов: высоты врозь до {ground.SeamWorst.Height:0.#####} м, нормали до {ground.SeamWorst.Angle:0.###}° (допуски 0.001 м, 0.1°)"));
        WindNumbers(bad);
        WindLevels(bad);
        DeclareCases(bad);
        Worst.Add(string.Create(CultureInfo.InvariantCulture, $"постройки от ядра — середины и перед до {placeWorst:0.#####} (допуск 0.001)"));
        GD.Print("запас окна: " + string.Join("; ", Worst));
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
            Drawn(bad, $"{b.Type} {b.Id}", b.Built, placed[k]);
            DoneDoor(bad, $"{b.Type} {b.Id}", placed[k]);
            Frames(bad, $"{b.Type} {b.Id}", placed[k]);
            // высоту основания решает опора (Footings): середина сверяется в плане
            float apart = new Vector2(placed[k].At.X - b.Cx / 100f, placed[k].At.Z - b.Cy / 100f).Length();
            placeWorst = MathF.Max(placeWorst, apart);
            if (apart > 1e-3f)
                bad.Add($"{b.Type} {b.Id}: середина в окне ({placed[k].At.X}; {placed[k].At.Z}), у ядра ({b.Cx / 100f}; {b.Cy / 100f})");
        }
        foreach (int angle in Angles.Where(a => !angles.Contains(a)))
            bad.Add($"постройки под {angle}° в окне нет");
    }

    /// <summary>
    /// Готовая постройка — готовой сеткой (bld_X_done.glb, техарт 250d885: без discard — уровни детализации, сетка тени,
    /// отсев невидимого), стройка — сеткой по кускам: у готовой кусков не открыть. Подсадки nodone и doneall.
    /// </summary>
    static void Drawn(List<string> bad, string what, bool built, Placed p)
    {
        if (p.Node is not { } node || p.Model.Length == 0)
            return;
        string done = StartBuildings.DonePath(p.Model);
        bool asDone = node.SceneFilePath == done;
        if (built && !asDone && ResourceLoader.Exists(done))
            bad.Add($"{what}: готовая, а нарисована сеткой стройки ({node.SceneFilePath.GetFile()}) — есть {done.GetFile()}");
        if (!built && asDone)
            bad.Add($"{what}: стройка, а нарисована готовой сеткой — кусков стройки не открыть");
    }

    /// <summary>
    /// Дверь готовой постройки — сеткой стройки (шейдер поворачивает её днём на петле), в корпусе wood_done её кусков нет:
    /// wood_done вершины не двигает, и дверь в корпусе днём стояла бы закрытой (техарт, дверь отдельным узлом). Смотрим
    /// только сетки модели (Owner — корень), не убранство и не свет двери. Подсадка donedoor.
    /// </summary>
    static void DoneDoor(List<string> bad, string what, Placed p)
    {
        if (p.Node is not { } node || p.Lupa is not { } lupa || lupa.DoorPieces.X < 0f || node.SceneFilePath != StartBuildings.DonePath(p.Model))
            return;
        int lo = (int)MathF.Round(lupa.DoorPieces.X), hi = (int)MathF.Round(lupa.DoorPieces.Y);
        bool moving = false;
        foreach (var mi in node.FindChildren("*", "MeshInstance3D", true, false).OfType<MeshInstance3D>().Where(m => m.Owner == node))
        {
            int door = PiecesOf(mi).Count(k => k >= lo && k <= hi);
            if (door > 0 && LupaCut.Uses(mi, LupaCut.WoodDonePath))
                bad.Add($"{what}: дверь готовой рисует wood_done ({mi.Name}) — вершин не двигает, днём не откроется");
            else if (door == hi - lo + 1 && LupaCut.Uses(mi, LupaCut.WoodPath))
                moving = true;
        }
        if (!moving)
            bad.Add($"{what}: у готовой нет двери сеткой стройки (куски {lo}–{hi})");
    }

    /// <summary>
    /// Рамка отсева у каждой сетки модели (CustomAabb или своя, с ExtraCullMargin) — не уже рамки всей постройки: части
    /// одной постройки Godot отсекает вместе, и на стыке каскадов тени солнца не теряет тень одной из них (дверь готовой
    /// избы — отдельный узел, подсадка doorframe). Дверь на всём ходу — внутри рамки своей сетки (подсадка doorbox).
    /// </summary>
    static void Frames(List<string> bad, string what, Placed p)
    {
        if (p.Node is not { } node)
            return;
        var parts = node.FindChildren("*", "MeshInstance3D", true, false).OfType<MeshInstance3D>().Where(m => m.Owner == node).ToList();
        if (parts.Count == 0)
            return;
        var inv = node.GlobalTransform.AffineInverse();
        var house = parts.Skip(1).Aggregate((inv * parts[0].GlobalTransform) * parts[0].GetAabb(), (b, m) => b.Merge((inv * m.GlobalTransform) * m.GetAabb()));
        foreach (var mi in parts)
        {
            float shorter = Outside((inv * mi.GlobalTransform) * Frame(mi), house);
            if (shorter > 0f)
                bad.Add(string.Create(CultureInfo.InvariantCulture,
                    $"{what}: {mi.Name} отсекается рамкой уже постройки на {shorter:0.###} м — на стыке каскадов Godot теряет её тень"));
        }
        if (p.Lupa is { } lupa && lupa.DoorPieces.X >= 0f)
            foreach (var mi in parts)
                DoorSwing(bad, what, mi, lupa);
    }

    /// <summary>
    /// Дверь сетки, повёрнутая на петле на 0…100° через 5° (Basis — как lupa_rot_y шейдера; петля — та, что ушла в
    /// lupa_door), не выходит за рамку отсева: иначе вдали Godot отсекает открытую створку по рамке закрытой. Дальше всего
    /// вперёд створка уходит на 90°, поэтому весь ход, а не два края.
    /// </summary>
    static void DoorSwing(List<string> bad, string what, MeshInstance3D mi, LupaCut lupa)
    {
        var door = LupaCut.DoorVertices(mi, lupa.DoorPieces);
        if (door.Count == 0)
            return;
        var frame = Frame(mi);
        var hinge = new Vector3(lupa.DoorHinge.X, 0f, lupa.DoorHinge.Y);
        float worst = 0f;
        int at = 0;
        for (int deg = 0; deg <= (int)LupaCut.DoorSwingDeg; deg += 5)
        {
            var turn = new Basis(Vector3.Up, -Mathf.DegToRad(deg));
            foreach (var v in door)
            {
                var q = hinge + turn * new Vector3(v.X - hinge.X, 0f, v.Z - hinge.Z);
                float outside = Outside(frame, q with { Y = v.Y });
                if (outside > worst)
                    (worst, at) = (outside, deg);
            }
        }
        if (worst > 0f)
            bad.Add(string.Create(CultureInfo.InvariantCulture,
                $"{what}: дверь ({mi.Name}) на {at}° выходит за рамку отсева на {worst:0.###} м — вдали Godot отсечёт открытую створку"));
    }

    /// <summary>Рамка отсева сетки в её осях: CustomAabb (нет — рамка сетки) с запасом ExtraCullMargin.</summary>
    static Aabb Frame(MeshInstance3D mi) => (mi.CustomAabb.HasVolume() ? mi.CustomAabb : mi.GetAabb()).Grow(mi.ExtraCullMargin);

    /// <summary>На сколько точка вне рамки, м (внутри — 0).</summary>
    static float Outside(Aabb b, Vector3 q) =>
        MathF.Max(0f, MathF.Max(MathF.Max(b.Position.X - q.X, q.X - b.End.X),
            MathF.Max(MathF.Max(b.Position.Y - q.Y, q.Y - b.End.Y), MathF.Max(b.Position.Z - q.Z, q.Z - b.End.Z))));

    /// <summary>На сколько рамка inner выходит за рамку outer, м (вся внутри — 0).</summary>
    static float Outside(Aabb outer, Aabb inner) => MathF.Max(Outside(outer, inner.Position), Outside(outer, inner.End));

    /// <summary>Номера кусков (UV2.x) в сетке.</summary>
    static HashSet<int> PiecesOf(MeshInstance3D mi)
    {
        var set = new HashSet<int>();
        if (Res.Keep(mi.Mesh) is not { } mesh)   // обёртку сетки — живой (Res): гонка финализатора
            return set;
        for (int s = 0; s < mesh.GetSurfaceCount(); s++)
        {
            var arrays = mesh.SurfaceGetArrays(s);
            if (arrays[(int)Mesh.ArrayType.TexUV2].VariantType != Variant.Type.Nil)
                set.UnionWith(arrays[(int)Mesh.ArrayType.TexUV2].AsVector2Array().Select(uv => (int)MathF.Round(uv.X)));
        }
        return set;
    }

    /// <summary>Середина — (Cx/100, …, Cy/100), перед модели (+Z) — нормаль ядра (−sin, cos) в осях x — восток, z — юг.</summary>
    static void Facing(List<string> bad, string what, Transform3D t, int cx, int cy, int angle)
    {
        var front = t.Basis * Vector3.Back;
        float rad = Mathf.DegToRad(angle);
        var want = new Vector3(-MathF.Sin(rad), 0f, MathF.Cos(rad));
        placeWorst = MathF.Max(placeWorst, MathF.Max(front.DistanceTo(want), new Vector2(t.Origin.X - cx / 100f, t.Origin.Z - cy / 100f).Length()));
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
        if (p95 > WindowLimits.P95 || max > WindowLimits.Max || nearMax > WindowLimits.NearWater)
            bad.Add(string.Create(CultureInfo.InvariantCulture,
                $"высоты отходят от ядра: вдали от воды p95 {p95:0.###} м (порог {WindowLimits.P95}), наибольшее {max:0.###} м (порог {WindowLimits.Max}); у воды {nearMax:0.###} м (порог {WindowLimits.NearWater})"));
        if (wrongSide > 0)
            bad.Add($"клеток, чья середина не на своей стороне воды: {wrongSide}");
    }

    /// <summary>
    /// Опора: у каждой постройки с моделью — каждая опора касается земли сцены (низ опоры не выше земли под ней, точки
    /// через 0,5 м), под контуром основания земля не выше основания на 5 см и не дальше от природной, чем позволено:
    /// level_max, а постройке на слишком крутом месте — сколько нужно срезать (Placed.Level). Такие постройки — в
    /// сводку ядру (core/physics): ядро ставит их по серединам клеток, а контур модели шире.
    /// </summary>
    static void Footings(List<string> bad, Ground ground, IReadOnlyList<Placed> placed)
    {
        float level = CoreGame.LevelMax(), fill = 0f, cut = 0f, open = 0f, over = 0f;
        int count = 0;
        var steep = new List<string>();
        var crowded = Crowded(bad, placed);
        foreach (var p in placed)
        {
            if (p.Node is null || p.Plan is not { Count: > 0 } plan || p.Roof is null || crowded.Contains(p))
                continue;
            count++;
            var t = p.Node.Transform;
            // позволенная срезка — своя, по суше без растушёвки (не по числам места постройки: их портит подсадка)
            var (_, cutDry, steepDry) = Footing.Solve(t, plan, p.Roof.Supports, ground.DryAt, level);
            float y = t.Origin.Y, sink = 0f, overFill = 0f, overCut = 0f, hang = 0f, allowed = steepDry ? cutDry : level;
            foreach (var w in Footing.Samples(plan).Select(s => t * s))
            {
                float g = ground.HeightAt(w.X, w.Z), n = ground.DryAt(w.X, w.Z);   // суша под обводом: растушёвка берега не в счёт
                sink = MathF.Max(sink, g - y);
                if (g >= n)
                    overFill = MathF.Max(overFill, g - n - level);   // подсыпка — до level
                else
                    overCut = MathF.Max(overCut, n - g - allowed);   // срезка — до позволенного
                fill = MathF.Max(fill, g - n);
                cut = MathF.Max(cut, n - g);
            }
            foreach (var (spot, bottom) in p.Roof.Supports)
                foreach (var w in Footing.Samples([spot]).Select(s => t * s))
                {
                    float gap = y + bottom - ground.HeightAt(w.X, w.Z);
                    hang = MathF.Max(hang, gap);
                    open = MathF.Max(open, y - ground.HeightAt(w.X, w.Z));
                }
            over = MathF.Max(over, MathF.Max(overFill, overCut));
            if (p.Steep)
                steep.Add(string.Create(CultureInfo.InvariantCulture, $"{p.Node.Name} (срезать до {p.Cut:0.##} м)"));
            // по причине — строкой: у каждой своя подсадка (footing — опора и земля, level — подсыпка, shore — срезка)
            string name = $"{p.Type} {p.Node.Name}";
            if (hang > WindowLimits.GapSlack)
                bad.Add(string.Create(CultureInfo.InvariantCulture, $"{name} не на опоре: опора над землёй на {hang:0.##} м (допуск {WindowLimits.GapSlack})"));
            if (sink > WindowLimits.Pad)
                bad.Add(string.Create(CultureInfo.InvariantCulture, $"{name} в земле: земля выше основания на {sink:0.##} м (допуск {WindowLimits.Pad})"));
            if (overFill > 1e-3f)
                bad.Add(string.Create(CultureInfo.InvariantCulture, $"{name}: подсыпано за предел на {overFill:0.##} м (подсыпать можно {level})"));
            if (overCut > 1e-3f)
                bad.Add(string.Create(CultureInfo.InvariantCulture, $"{name}: срезано за позволенное на {overCut:0.##} м (срезать можно {allowed:0.##})"));
        }
        string report = string.Create(CultureInfo.InvariantCulture,
            $"опора: площадки под {count} постройками; подсыпано до {fill:0.##} м, срезано до {cut:0.##} м (можно {level}); от земли до основания у опор до {open:0.##} м");
        GD.Print(steep.Count > 0 ? $"{report}; ядру — место круче предела: {string.Join(", ", steep)}" : report);
        Worst.Add(string.Create(CultureInfo.InvariantCulture, $"площадки за пределом подсыпки и срезки до {over:0.#####} м (допуск 0.001)"));

    }

    /// <summary>
    /// Соседи: обводы моделей (footprint техарта) не ближе ровной зоны площадки, 1,5 м — иначе площадки делят землю и
    /// опору не выровнять, а прохода с ношей между постройками нет (правила физики 2 и 3). Теснее — «мимо» (судья 01.12:
    /// иначе закон для них молчит; подсадка crowded — лишняя изба вне построек ядра, StartBuildings.Planted). Ответ —
    /// постройки, которые стоят теснее: их опору не судим.
    /// </summary>
    static HashSet<Placed> Crowded(List<string> bad, IReadOnlyList<Placed> placed)
    {
        var all = placed.Concat(StartBuildings.Planted).Where(q => q.Node is not null && q.Plan is { Count: > 0 }).ToList();
        var crowded = new HashSet<Placed>();
        var pairs = new List<string>();
        float nearest = float.PositiveInfinity;
        for (int i = 0; i < all.Count; i++)
            for (int j = i + 1; j < all.Count; j++)
            {
                var (a, b) = (all[i], all[j]);
                var tb = b.Node!.Transform.AffineInverse();
                float d = Footing.Samples(a.Plan!).Select(s => tb * (a.Node!.Transform * s)).Min(q => Footing.Distance(b.Plan!, q.X, q.Z));
                nearest = MathF.Min(nearest, d);
                if (d >= Ground.PadFlat)
                    continue;
                crowded.Add(a);
                crowded.Add(b);
                pairs.Add(string.Create(CultureInfo.InvariantCulture, $"{a.Node!.Name}–{b.Node!.Name} {d:0.##} м"));
            }
        // с амбаром 3×4 у ядра (core/sizes) тесных соседей на 24 картах нет — теснота больше не строка ядру, а «мимо»
        Worst.Add(string.Create(CultureInfo.InvariantCulture,
            $"соседи — от {(float.IsPositiveInfinity(nearest) ? "—" : nearest.ToString("0.##", CultureInfo.InvariantCulture))} м между обводами (ровная зона {Ground.PadFlat} м)"));
        if (pairs.Count > 0)
            bad.Add(string.Create(CultureInfo.InvariantCulture,
                $"обводы соседей ближе {Ground.PadFlat} м: {string.Join(", ", pairs)} — площадки делят землю, прохода с ношей нет"));
        return crowded;
    }

    /// <summary>Закон без порога: узел сетки 1 м вдали от воды — между наименьшей и наибольшей высотой четырёх ближних середин.</summary>
    static void Bounds(List<string> bad, MapData map, Ground ground, bool[] near)
    {
        int n = map.Size, side = (int)ground.Size, broken = 0;
        float worst = 0f, most = 0f;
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
                most = MathF.Max(most, off);
                if (off > 1e-3f)
                {
                    broken++;
                    worst = MathF.Max(worst, off);
                }
            }
        Worst.Add(string.Create(CultureInfo.InvariantCulture, $"узлы сетки выходят за высоты четырёх середин до {most:0.#####} м (допуск 0.001)"));
        if (broken > 0)
            bad.Add(string.Create(CultureInfo.InvariantCulture, $"узлов сетки вне высот четырёх ближних середин: {broken}, до {worst:0.###} м"));
    }

    /// <summary>
    /// Сверка объявлений параметров шейдера стройки (StartBuildings.DeclaredIn): чужое имя с тем же началом и
    /// закомментированное объявление — не в счёт, честное (и vec4) — в счёт.
    /// </summary>
    static void DeclareCases(List<string> bad)
    {
        (string Code, bool Want)[] cases =
        [
            ("instance uniform float stakes_until = 0.0;", true),
            ("instance uniform vec4 stakes_until;", true),
            ("instance uniform float stakes_until2 = 0.0;", false),
            ("// instance uniform float stakes_until = 0.0;", false),
            ("/* instance uniform float stakes_until; */", false),
        ];
        foreach (var (code, want) in cases)
            if (StartBuildings.DeclaredIn(code, "stakes_until") != want)
                bad.Add($"объявление шейдера сверено неверно: «{code}» — {(want ? "не засчитано" : "засчитано за stakes_until")}");
    }

    /// <summary>
    /// Уровни ветра — полевой ветер на 10 м: тихо 1, обычный день 3, сильный 8,5 м/с (решение 30.11, журнал решений;
    /// техарт 02.12: рябь и порыв бегут с той же скоростью — так задумано).
    /// </summary>
    static void WindLevels(List<string> bad)
    {
        (float Force, float Speed)[] levels = [(0f, 1f), (1f, 3f), (2f, 8.5f)];
        float most = levels.Max(l => MathF.Abs(Wind.SpeedOf(l.Force) - l.Speed));
        Worst.Add(string.Create(CultureInfo.InvariantCulture, $"уровни ветра врозь с решением до {most:0.#####} м/с (допуск 0.001)"));
        foreach (var (force, speed) in levels)
            if (MathF.Abs(Wind.SpeedOf(force) - speed) > 1e-3f)
                bad.Add(string.Create(CultureInfo.InvariantCulture, $"уровень ветра {force}: {Wind.SpeedOf(force)} м/с, а решено {speed}"));
    }

    /// <summary>Ветер с запада (270°) — на восток (+X), с севера (0°) — на юг (+Z), с востока — на запад, с юга — на север.</summary>
    static void WindNumbers(List<string> bad)
    {
        (float From, Vector2 To)[] cases = [(270f, new(1f, 0f)), (0f, new(0f, 1f)), (90f, new(-1f, 0f)), (180f, new(0f, -1f))];
        Worst.Add(string.Create(CultureInfo.InvariantCulture, $"стороны ветра врозь до {cases.Max(c => Wind.DirOf(c.From).DistanceTo(c.To)):0.#####} (допуск 0.001)"));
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
        if (!WindowLimits.Ready())
            return [WindowLimits.Error];
        var bad = new List<string>();
        if (smoke.Sources == 0)
            return bad;
        var (drift, count, alpha) = smoke.Stats();
        float along = drift.Length() > 0f ? drift.Normalized().Dot(wind.Dir) : 0f;   // косинус сноса к ветру
        GD.Print(string.Create(CultureInfo.InvariantCulture,
            $"дым: комков {count}, средний снос ({drift.X:0.##}; {drift.Y:0.##}) м — {drift.Length():0.##} м, косинус к ветру {along:0.###}, непрозрачность {alpha:0.####} (пороги 0.5 м, 0.7, 0.02)"));
        if (count == 0 || alpha < 0.02f)
            bad.Add($"дыма нет: комков {count}, непрозрачность {alpha:0.###}");
        else if (drift.Length() < 0.5f || along < 0.7f)
            bad.Add($"дым сносит не по ветру: снос {drift}, ветер на {wind.Dir}");
        var (crossing, depth, touches, bodies, under, underAge, inGround) = smoke.RoofCheck();
        GD.Print(string.Create(CultureInfo.InvariantCulture,
            $"дым и постройки: тел {bodies}, касаний за прогрев {touches}, комков в постройках {crossing} из {count} (глубже всего {depth:0.###} м), в земле {inGround}, под кровлей {under}, дольше всех там {underAge:0.#} с"));
        var audit = smoke.AuditReport();
        GD.Print(string.Create(CultureInfo.InvariantCulture,
            $"дым по ходу прогрева: рождений в срубе {audit.BornInWall}, шагов сквозь доску {audit.Crossed}, в постройках и земле {audit.WarmInside} за {audit.Samples} замеров (глубже всего {audit.WarmDepth:0.###} м), источников без тела {audit.Bodiless}"));
        if (audit.Bodiless > 0)
            bad.Add($"у дыма нет тела постройки: источников {audit.Bodiless} из {smoke.Sources}");
        if (audit.BornInWall > 0)
            bad.Add(string.Create(CultureInfo.InvariantCulture, $"дым рождается в стене: {audit.BornInWall} комков, глубже всего {audit.BornDepth:0.##} м"));
        if (audit.Crossed > 0)
            bad.Add($"дым сквозь доску за шаг: {audit.Crossed} шагов");
        if (audit.WarmInside > 0)
            bad.Add(string.Create(CultureInfo.InvariantCulture, $"дым в постройках по ходу прогрева: {audit.WarmInside} замеров, глубже всего {audit.WarmDepth:0.##} м"));
        if (bodies == 0)
            bad.Add("дым сквозь постройки не проверить: тел построек нет, а дым есть");
        else if (crossing > 0)
            bad.Add(string.Create(CultureInfo.InvariantCulture, $"дым сквозь постройки: {crossing} комков из {count}, глубже всего {depth:0.##} м"));
        if (inGround > 0)
            bad.Add($"дым в земле: {inGround} комков из {count}");
        return bad;
    }
}
