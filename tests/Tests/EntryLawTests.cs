using System.Text.RegularExpressions;
using Votchina.Core;
using Votchina.Core.Maps;
using Votchina.Core.Sim;
using Votchina.Tools.Stand;

namespace Votchina.Tests;

/// <summary>
/// Закон 15 «вход достижим по суше» (решения судьи 2026-11-30: «вход достижим по суше», «лёд и старт», «тын и ворота»):
/// подсадки — каждая ломает одно правило в обход закладки, и закон говорит «мимо» ровно одной находкой; где закон молчит
/// (quiet) — молчит; прогон «обстрел»: случайные закладки ядра на пяти картах и четырёх сезонах — каждая принятая
/// закладка и снятие — снимок, и закон на нём молчит. Правила кода — со словами закона в stand/laws.json.
/// </summary>
public static class EntryLawTests
{
    // таблицы без куч стройки (TestWorld.NoPiles): карман — впритык к воде, у избы в (4, 13) куча брёвен легла бы на клетку (3, 12)
    // кольца воды (14.9); закону кучи не важны — клеток не занимают и ходов не закрывают. Обстрел идёт на настоящих таблицах
    static Game Fresh(MapData map, Season season = Season.Summer) => Game.New(TestWorld.NoPiles, new Settings(1, map.Size, season), map);

    /// <summary>
    /// Карта TestWorld и карман луга x 4–7, y 12–16 в кольце x 3–8, y 11–17 (вода или болото); gap — клетки кольца, оставленные
    /// лугом: проход в карман.
    /// </summary>
    static MapData Pocket(Land ring = Land.Water, params (int X, int Y)[] gap)
    {
        var m = TestWorld.Map();
        for (int y = 11; y <= 17; y++)
            for (int x = 3; x <= 8; x++)
            {
                bool wall = (x == 3 || x == 8 || y == 11 || y == 17) && !gap.Contains((x, y));
                int i = m.Index(x, y);
                bool wet = wall && ring == Land.Water;
                m.LandLayer[i] = (byte)(wall ? ring : Land.Meadow);
                m.WaterLayer[i] = (byte)(wet ? 1 : 0);
                m.TreeLayer[i] = 0;
                m.Height[i] = (short)(wet ? -150 : 100);
            }
        return m;
    }

    static readonly (int X, int Y)[] Gap = [(8, 13), (8, 14)];

    /// <summary>Постройка командой, как у игрока; отказ — тест падает с причиной.</summary>
    static MapBuilding Build(Game g, string type, int x, int y, int angle = 0)
    {
        var o = g.Submit(TestWorld.Build(type, x, y, angle));
        Assert.True(o.Ok, $"{type} в ({x}, {y}) под {angle}°: {o.Text}");
        return g.FindBuilding(o.Id)!;
    }

    /// <summary>
    /// Постройка в обход закладки (подсадка «закладку пропустили»): клетки и вход — по правилам 14.5, как у ядра, а проверки
    /// места нет. Угол — первый из 0, 90, 180, 270°, при котором вход годится для entry: подсадка не зависит от сдвига двери.
    /// shut — закрытые ходы у её обвода (MapBuilding.Shut), коды подсадки; без них — пусто.
    /// </summary>
    static MapBuilding Bypass(Game g, string type, int x, int y, Func<(int X, int Y), bool> entry, int[]? shut = null)
    {
        var def = TestWorld.B.BuildingOrThrow(type);
        var c = TestWorld.B.Buildings.Construction;
        int cell = g.CellCm;
        foreach (int angle in new[] { 0, 90, 180, 270 })
        {
            var shape = new Footprint(x * cell + def.Size[0] * cell / 2, y * cell + def.Size[1] * cell / 2, angle, def.Size[0], def.Size[1]);
            int[] cells = shape.Cells(g.W.Map, cell);
            int door = def.DoorOffset is { } off ? (off * 100L).Whole32 : 0;
            var e = shape.Entry(cell, door, (c.DoorAhead.Value * 100L).Whole32, (c.DoorStep.Value * 100L).Whole32, cells, g.W.Map.Size);
            if (!entry(e)) continue;
            int[] support = shape.Touched(g.W.Map, cell);
            var b = new MapBuilding
            {
                Id = g.W.Buildings.Select(o => o.Id).DefaultIfEmpty(0).Max() + 100, Settlement = 1, Type = type, Shape = shape, Cells = cells,
                Support = support, BaseCm = TestWorld.MidCm(g.W.Map, support), Entry = e, Shut = shut ?? [],
            };
            g.W.Buildings.Add(b);
            return b;
        }
        throw new InvalidOperationException($"{type} в ({x}, {y}): ни под одним углом вход не годится для подсадки");
    }

    /// <summary>Вход — на свободном лугу, не под постройкой (клетки построек — те, что уже стоят).</summary>
    static Func<(int X, int Y), bool> OnFreeMeadow(Game g, Func<int, int, bool>? where = null) => e =>
        g.W.Map.In(e.X, e.Y) && g.W.Map.LandAt(e.X, e.Y) == Land.Meadow && (where?.Invoke(e.X, e.Y) ?? true)
        && !g.W.Buildings.Exists(b => b.Covers(g.W.Map.Index(e.X, e.Y)));

    static List<Finding> Misses(Game g) => [.. EntryLaw.Run(g).Where(f => f.Verdict == Verdict.Miss)];

    /// <summary>Скала для ломки на клетках — во всю клетку, без дерева (как кладёт генератор, решение 02.12).</summary>
    static void Rock(MapData m, params (int X, int Y)[] cells)
    {
        foreach (var (x, y) in cells)
        {
            int i = m.Index(x, y);
            m.ItemLayer[i] = (byte)Item.StoneDeposit;
            m.TreeLayer[i] = 0;
        }
    }

    /// <summary>
    /// Проходы в карман на каждой стороне кольца: клетки прохода, шаг наружу и номера хода у ядра — наружу и обратно (0 — к +x,
    /// 1 — к −x, 2 — к +y, 3 — к −y). Заливка от амбара входит в карман через каждый в своём направлении — все четыре.
    /// </summary>
    static readonly ((int X, int Y)[] Cells, int Dx, int Dy, int Out, int In, string Name)[] Sides =
    [
        (Gap, 1, 0, 0, 1, "с востока"),
        ([(3, 13), (3, 14)], -1, 0, 1, 0, "с запада"),
        ([(5, 17), (6, 17)], 0, 1, 2, 3, "с юга"),
        ([(5, 11), (6, 11)], 0, -1, 3, 2, "с севера"),
    ];

    /// <summary>
    /// Коды закрытых ходов (клетка × 8 + номер соседа, как у MapBuilding.Shut) между клетками прохода и соседями снаружи: полной
    /// парой — с обеих сторон, как пишет ядро; половиной — только изнутри, а с outside — только снаружи.
    /// </summary>
    static int[] GapShut(MapData m, ((int X, int Y)[] Cells, int Dx, int Dy, int Out, int In, string Name) side, bool half, bool outside = false)
    {
        var codes = new List<int>();
        foreach (var (x, y) in side.Cells)
        {
            if (!half || !outside) codes.Add(m.Index(x, y) * 8 + side.Out);
            if (!half || outside) codes.Add(m.Index(x + side.Dx, y + side.Dy) * 8 + side.In);
        }
        return [.. codes];
    }

    /// <summary>Находки закона одной строкой — для сообщений тестов.</summary>
    static string Show(List<Finding> all) => string.Join(" | ", all.Select(f => $"{f.Verdict} {f.Key}: {f.Title}"));

    /// <summary>Весь вывод закона — ровно эта находка, «мимо», этап 1: ни других находок, ни «в норме» рядом (проверка 30.11).</summary>
    static void OnlyMiss(Game g, string key, string what)
    {
        var all = EntryLaw.Run(g);
        Assert.Equal(key, string.Join(", ", all.Select(f => f.Key)), what + ": " + Show(all));
        Assert.Equal(Verdict.Miss, all[0].Verdict, what + ": «мимо»");
        Assert.Equal(EntryLaw.Stage, all[0].Stage, "этап закона — 1: держит ворота этапов 0–2");
    }

    /// <summary>Весь вывод закона — ровно одна находка «в норме»: закон отработал и молчит (пустой вывод — не тишина, а сбой).</summary>
    static void Quiet(Game g, string what)
    {
        var all = EntryLaw.Run(g);
        Assert.True(all.Count == 1 && all[0].Key == EntryLaw.Check && all[0].Verdict == Verdict.Ok, what + ": " + Show(all));
    }

    static void BarnBurns(Game g) => g.W.Buildings.RemoveAll(b => TestWorld.B.BuildingOrThrow(b.Type).Effects.Contains(Effects.Storage));

    // ---------- подсадки (stand/laws.json, закон 15, probes) ----------

    [Probe("закон 15")]
    [Test("закон 15, подсадка «кольцо»: новая изба запирает старую — закладку пропустили")]
    public static void Law15_ring_locks_an_old_house()
    {
        var g = Fresh(Pocket(gap: Gap));
        var old = Build(g, "house", 4, 13);
        Quiet(g, "до закладки входы связаны: в карман ведёт проход");
        Bypass(g, "house", 8, 13, OnFreeMeadow(g, (x, _) => x > 8)); // на проходе, вход — наружу
        OnlyMiss(g, $"{EntryLaw.Check}:область:{old.Id}", "старая изба в кармане отрезана");
    }

    [Probe("закон 15")]
    [Test("закон 15, подсадка «вход в воду»: избу поставили входом к воде")]
    public static void Law15_entry_in_water()
    {
        var g = Fresh(TestWorld.Map());
        var b = Bypass(g, "house", 2, 6, e => g.W.Map.In(e.X, e.Y) && g.W.Map.LandAt(e.X, e.Y) == Land.Water);
        OnlyMiss(g, $"{EntryLaw.Check}:вход:{b.Id}", "вход в озеро");
        Assert.Contains("в воде", Misses(g)[0].Title, "сказано, чем не годен вход");
    }

    [Probe("закон 15")]
    [Test("закон 15, подсадка «вход на лёд»: на зимней карте избу поставили входом на лёд")]
    public static void Law15_entry_on_ice()
    {
        var g = Fresh(TestWorld.Map(), Season.Winter);
        var b = Bypass(g, "house", 2, 6, e => g.W.Map.In(e.X, e.Y) && g.W.Map.LandAt(e.X, e.Y) == Land.Water);
        OnlyMiss(g, $"{EntryLaw.Check}:вход:{b.Id}", "лёд — для пути, но не под клетку входа");
        Assert.Contains("на льду", Misses(g)[0].Title, "зимой вода — лёд");
    }

    [Probe("закон 15")]
    [Test("закон 15, подсадка «без амбара»: последний амбар сгорел, новая изба отрезает старую")]
    public static void Law15_no_barn_ring()
    {
        var g = Fresh(Pocket(gap: Gap));
        BarnBurns(g);
        var old = Build(g, "house", 4, 13);
        Bypass(g, "house", 8, 13, OnFreeMeadow(g, (x, _) => x > 8));
        OnlyMiss(g, $"{EntryLaw.Check}:область:{old.Id}", "амбара нет — считают от самой старой постройки, и отрезанная изба видна");
        Assert.Contains("самой старой постройки", Misses(g)[0].Title, "сказано, от чего считали");
    }

    [Test("закон 15: угол не срезается — лестница воды запирает, хотя по диагонали щели есть; ядро не пускает, закон видит")]
    public static void Law15_corner_is_not_cut()
    {
        var m = TestWorld.Map();
        // у угла карты: треугольник x + y ≤ 8 за лестницей воды x + y = 9 (озеро TestWorld здесь — луг)
        for (int y = 0; y <= 9; y++)
            for (int x = 0; x <= 9; x++)
            {
                int i = m.Index(x, y);
                bool wet = x + y == 9;
                m.LandLayer[i] = (byte)(wet ? Land.Water : Land.Meadow);
                m.WaterLayer[i] = (byte)(wet ? 1 : 0);
                m.TreeLayer[i] = 0;
                m.Height[i] = (short)(wet ? -150 : 100);
            }
        var g = Fresh(m);
        Assert.Equal("unreachable", g.Submit(TestWorld.Build("house", 1, 1)).Code, "ядро: между клетками воды, что касаются углами, не пройти — до треугольника не дойти");
        var b = Bypass(g, "house", 1, 1, OnFreeMeadow(g, (x, y) => x + y < 9));
        OnlyMiss(g, $"{EntryLaw.Check}:область:{b.Id}", "закон: лестница воды запирает треугольник — угол не срезается");
    }

    /// <summary>Кольцо тына (x 9–12, y 5–9) вокруг избы в (10, 6); gate — какую клетку кольца отдать воротам, skip — какую оставить разрывом.</summary>
    static (Game G, MapBuilding House) Palisade((int X, int Y)? gate = null, (int X, int Y)? skip = null)
    {
        var g = Fresh(TestWorld.Map());
        var house = Build(g, "house", 10, 6);
        Assert.True(house.Entry.X is >= 10 and <= 11 && house.Entry.Y == 8, $"вход избы внутри кольца: {house.Entry}");
        bool Outside(int x, int y) => x is < 9 or > 12 || y is < 5 or > 9;
        for (int y = 5; y <= 9; y++)
            for (int x = 9; x <= 12; x++)
            {
                if (!(x == 9 || x == 12 || y == 5 || y == 9) || (x, y) == skip) continue;
                Bypass(g, (x, y) == gate ? EntryLaw.Gate : "palisade", x, y, OnFreeMeadow(g, Outside));
            }
        return (g, house);
    }

    [Probe("закон 15")]
    [Test("закон 15, подсадка «кольцо тына без ворот»: тын замкнули в обход проверки и отрезали избу")]
    public static void Law15_palisade_ring_without_a_gate()
    {
        var (g, house) = Palisade();
        OnlyMiss(g, $"{EntryLaw.Check}:область:{house.Id}", "тын запирает, ворот нет");
    }

    [Probe("закон 15")]
    [Test("закон 15, подсадка «вход на скале»: избу поставили входом на скалу для ломки — закладку пропустили")]
    public static void Law15_entry_on_rock()
    {
        var m = TestWorld.Map();
        Rock(m, (9, 8), (10, 8), (11, 8), (12, 8)); // ряд скалы перед избой в (10, 6): вход под 0° — на y = 8
        Assert.False(Fresh(m).Submit(TestWorld.Build("house", 10, 6)).Ok, "ядро: вход на скале — закладка отказывает");
        var g = Fresh(m);
        var b = Bypass(g, "house", 10, 6, e => g.W.Map.In(e.X, e.Y) && g.W.Map.ItemAt(e.X, e.Y) == Item.StoneDeposit);
        OnlyMiss(g, $"{EntryLaw.Check}:вход:{b.Id}", "вход на скале");
        Assert.Contains("на скале", Misses(g)[0].Title, "сказано, чем не годен вход");
    }

    [Probe("закон 15")]
    [Test("закон 15, подсадка «скала в проходе»: проход в карман — скала, избу за ней поставили в обход закладки")]
    public static void Law15_rock_in_the_gap()
    {
        var m = Pocket(gap: Gap);
        Rock(m, Gap);
        var g = Fresh(m);
        Assert.Equal("unreachable", g.Submit(TestWorld.Build("house", 4, 13)).Code, "ядро: скала — закрытая клетка, в карман не пройти");
        var b = Bypass(g, "house", 4, 13, OnFreeMeadow(g));
        OnlyMiss(g, $"{EntryLaw.Check}:область:{b.Id}", "закон: скала в проходе отрезает избу в кармане");
    }

    [Probe("закон 15")]
    [Test("закон 15, подсадка «ход у обвода»: закрытые ходы новой постройки (ближе 0,3 м к обводу) заперли проход в карман — закладку пропустили; код с одной стороны — ход закрыт в обе")]
    public static void Law15_shut_passages_lock_the_pocket()
    {
        foreach (var side in Sides)
            foreach (bool half in new[] { false, true })
            {
                string what = $"проход {side.Name}, " + (half ? "код только изнутри" : "коды с обеих сторон");
                var g = Fresh(Pocket(gap: side.Cells));
                var old = Build(g, "house", 5, 13); // посреди кармана: к входу (5, 15) ведёт каждый из четырёх проходов
                Quiet(g, what + ": до подсадки входы связаны");
                var walker = g.W.Residents[0];
                var before = g.Submit($"cheat walk {walker.Id} {old.Entry.X} {old.Entry.Y}");
                Assert.True(before.Ok, what + ": ядро — до подсадки ко входу избы в кармане дойти можно: " + before.Text);
                // чьи это коды, закону всё равно: обвод любой постройки телом закрывает ход; клетки прохода свободны
                Bypass(g, "house", 12, 4, OnFreeMeadow(g), GapShut(g.W.Map, side, half));
                OnlyMiss(g, $"{EntryLaw.Check}:область:{old.Id}", what + ": изба в кармане отрезана — ход закрыт в обе стороны");
                if (!half)
                    Assert.Equal("unreachable", g.Submit($"cheat walk {walker.Id} {old.Entry.X} {old.Entry.Y}").Code, what + ": ядро — в карман не дойти, закон и ядро согласны");
            }
    }

    [Probe("путь: закрытый ход")]
    [Test("§12: ход, закрытый у обвода, ядро закрывает в обе стороны, с какой бы стороны ни стоял код, — путь жителя туда и обратно и достижимость закладки, как закон 15")]
    public static void Core_shuts_a_passage_both_ways_whichever_side_holds_the_code()
    {
        // ядро пишет коды парами (Outline.Shut), но читать их должно не мягче закона: код с одной стороны — тоже закрытый ход.
        // Изнутри — бит у клетки прохода, снаружи — у соседа за кольцом; житель идёт в карман и из кармана, закладка в кармане
        // спрашивает достижимость от амбара (Reach) — снаружи внутрь
        foreach (var side in Sides)
            foreach (var (half, outside, how) in new[] { (false, false, "коды с обеих сторон"), (true, false, "код только изнутри"), (true, true, "код только снаружи") })
            {
                string what = $"проход {side.Name}, {how}";
                var g = Fresh(Pocket(gap: side.Cells));
                var old = Build(g, "house", 5, 13);
                var walker = g.W.Residents[0];
                var (ox, oy) = (side.Cells[0].X + side.Dx, side.Cells[0].Y + side.Dy); // за проходом, снаружи кольца
                var before = g.Submit($"cheat walk {walker.Id} {old.Entry.X} {old.Entry.Y}");
                Assert.True(before.Ok, what + ": до подсадки в карман дойти можно — " + before.Text);
                Bypass(g, "house", 12, 4, OnFreeMeadow(g), GapShut(g.W.Map, side, half, outside));
                Assert.Equal("unreachable", g.Submit($"cheat walk {walker.Id} {old.Entry.X} {old.Entry.Y}").Code, what + ": путь в карман");
                (walker.X, walker.Y) = (4, 16); // в кармане, мимо избы и её входа
                Assert.Equal("unreachable", g.Submit($"cheat walk {walker.Id} {ox} {oy}").Code, what + ": путь из кармана");
                var empty = Fresh(Pocket(gap: side.Cells));
                Bypass(empty, "house", 12, 4, OnFreeMeadow(empty), GapShut(empty.W.Map, side, half, outside));
                Assert.Equal("unreachable", empty.Submit(TestWorld.Build("house", 4, 13)).Code, what + ": закладка в кармане — вход недостижим");
            }
    }

    // ---------- где закон молчит (quiet) ----------

    [Test("закон 15 молчит: скала в одной клетке прохода в карман, вторая — луг: изба в кармане, ядро до неё доходит")]
    public static void Law15_quiet_past_rock_in_half_the_gap()
    {
        // порча судьи M2 «скала закрывает и соседние клетки» здесь красит всегда, а не на случайном снимке обстрела
        var m = Pocket(gap: Gap);
        Rock(m, (8, 13));
        var g = Fresh(m);
        var house = Build(g, "house", 4, 13); // ядро пустило: до входа дошло через (8, 14)
        Quiet(g, "скала — в одной клетке прохода, вторая открыта");
        var walk = g.Submit($"cheat walk {g.W.Residents[0].Id} {house.Entry.X} {house.Entry.Y}");
        Assert.True(walk.Ok, "ядро: житель дойдёт до входа избы — " + walk.Text);
    }

    [Test("закон 15 молчит: ход у обвода закрыт у одной клетки прохода в карман, у второй открыт")]
    public static void Law15_quiet_past_a_half_shut_gap()
    {
        var g = Fresh(Pocket(gap: Gap));
        var house = Build(g, "house", 4, 13);
        Bypass(g, "house", 12, 4, OnFreeMeadow(g), GapShut(g.W.Map, ([(8, 13)], 1, 0, 0, 1, "с востока, у одной клетки"), half: false));
        Quiet(g, "ход закрыт у (8, 13) с обеих сторон, у (8, 14) открыт");
        var walk = g.Submit($"cheat walk {g.W.Residents[0].Id} {house.Entry.X} {house.Entry.Y}");
        Assert.True(walk.Ok, "ядро: житель дойдёт до входа избы — " + walk.Text);
    }

    [Test("закон 15 молчит: ворота в кольце тына и разрыв — проход")]
    public static void Law15_gate_and_gap_let_people_through()
    {
        Quiet(Palisade(gate: (10, 9)).G, "ворота пропускают людей");
        Quiet(Palisade(skip: (10, 9)).G, "разрыв в тыне пропускает всех");
    }

    [Test("закон 15 молчит: зимняя карта — изба за рекой, до неё ходят по льду")]
    public static void Law15_quiet_over_ice()
    {
        var winter = Fresh(Pocket(), Season.Winter);
        Build(winter, "house", 4, 13);
        Quiet(winter, "кольцо — лёд, по нему ходят: закладка пустила, и закон молчит");
        var summer = Fresh(Pocket());
        var b = Bypass(summer, "house", 4, 13, OnFreeMeadow(summer));
        OnlyMiss(summer, $"{EntryLaw.Check}:область:{b.Id}", "летом то же место — за водой: закон видит разницу");
        var bog = Fresh(Pocket(Land.Bog), Season.Winter);
        var c = Bypass(bog, "house", 4, 13, OnFreeMeadow(bog));
        OnlyMiss(bog, $"{EntryLaw.Check}:область:{c.Id}", "болото зимой не замерзает: за его кольцом — отрезано");
    }

    [Test("закон 15 молчит: последний амбар сгорел, остальные входы связаны — считает от самой старой постройки")]
    public static void Law15_quiet_without_a_barn()
    {
        var g = Fresh(TestWorld.Map());
        BarnBurns(g);
        Build(g, "house", 10, 4);
        var law = EntryLaw.Run(g);
        Assert.Equal(EntryLaw.Check, string.Join(", ", law.Select(f => f.Key)), "одна находка — «в норме»");
        int oldest = g.W.Buildings.Where(b => b.Built).Min(b => b.Id);
        Assert.Contains($"самой старой постройки «{TestWorld.B.BuildingOrThrow("house").Name}» №{oldest} (амбара нет)", law[0].Text, "от чего считали — названо");
        g.W.Buildings.Clear();
        Assert.Contains("построек нет — проверять нечего", EntryLaw.Run(g)[0].Text, "построек нет — нечего");
        var sites = Fresh(Pocket());
        sites.W.Buildings.Clear();
        Bypass(sites, "house", 4, 13, OnFreeMeadow(sites));
        Bypass(sites, "house", 12, 4, OnFreeMeadow(sites));
        Quiet(sites, "готовых построек нет, одни стройки — область не от чего считать, как у закладки (14.5)");
    }

    [Test("закон 15 молчит: стройка, к которой ещё нет тропы, — нужна суша, тропа не нужна")]
    public static void Law15_quiet_for_a_site_without_a_path()
    {
        var m = TestWorld.Map();
        for (int y = 9; y <= 12; y++)
            for (int x = 24; x <= 27; x++) m.TreeLayer[m.Index(x, y)] = 0; // вырубка в ельнике: до неё — лесом, без тропы
        var g = Fresh(m);
        var site = Build(g, "house", 25, 9);
        Assert.False(site.Built, "это стройка");
        Quiet(g, "до стройки — по лесу, тропы нет");
    }

    [Test("закон 15: скала на льду — всё равно скала: зимой кольцо воды под скалой отрезает карман, без скалы — лёд пускает")]
    public static void Law15_rock_on_ice_is_still_rock()
    {
        var m = Pocket();
        for (int y = 11; y <= 17; y++)
            for (int x = 3; x <= 8; x++)
                if (x == 3 || x == 8 || y == 11 || y == 17) Rock(m, (x, y));
        var g = Fresh(m, Season.Winter);
        var b = Bypass(g, "house", 4, 13, OnFreeMeadow(g));
        OnlyMiss(g, $"{EntryLaw.Check}:область:{b.Id}", "зима, кольцо — скала на льду: в карман не пройти");
        var ice = Fresh(Pocket(), Season.Winter);
        Bypass(ice, "house", 4, 13, OnFreeMeadow(ice));
        Quiet(ice, "та же зима, то же место без скалы — по льду проходят: «мимо» выше дала скала");
    }

    [Test("закон 15: вход избы обнесли скалой или болотом — «мимо» одной находкой (проба досмотра 06.12: скалой закон молчал)")]
    public static void Law15_entry_ringed_by_rock_or_bog()
    {
        foreach (bool rock in new[] { true, false })
        {
            var g = Fresh(TestWorld.Map());
            var house = Build(g, "house", 10, 4);
            var m = g.W.Map;
            var (ex, ey) = house.Entry;
            int ringed = 0;
            foreach (var (x, y) in new[] { (ex + 1, ey), (ex - 1, ey), (ex, ey + 1), (ex, ey - 1) })
            {
                if (house.Covers(m.Index(x, y))) continue; // сзади — сама изба
                if (rock) Rock(m, (x, y));
                else m.LandLayer[m.Index(x, y)] = (byte)Land.Bog;
                ringed++;
            }
            Assert.Equal(3, ringed, "обнесли три стороны входа, четвёртая — изба");
            OnlyMiss(g, $"{EntryLaw.Check}:область:{house.Id}", rock ? "вход за скалой" : "вход за болотом");
        }
    }

    [Test("закон 15: номер хода — как у ядра: коды обвода избы и амбара под углами через 15° и со сдвигом внутри клетки на открытом лугу — парами по таблице закона, мимо клеток постройки, все восемь номеров")]
    public static void Law15_passage_numbers_match_the_core()
    {
        var m = new MapData(64) { StartX = 32, StartY = 32 }; // луг без воды и леса
        for (int i = 0; i < m.Cells; i++) m.Height[i] = 100;
        var g = Fresh(m);
        var numbers = new HashSet<int>();
        var codes = new Dictionary<string, int>();
        foreach (string type in new[] { "house", "barn" })
            foreach (int shift in new[] { 0, 70, 150, 230 }) // середина — в см: сдвиг внутри клетки меняет, какие ходы рядом с обводом
                for (int angle = 0; angle < 360; angle += 15)
                {
                    string what = $"{type} под {angle}°, сдвиг {shift} см";
                    var o = g.Submit(new Command.Build(type, 12 * g.CellCm + shift, 12 * g.CellCm + shift, angle));
                    Assert.True(o.Ok, $"{what}: {o.Text}");
                    var b = g.FindBuilding(o.Id)!;
                    codes[type] = codes.GetValueOrDefault(type) + b.Shut.Length; // под иными углами обвод дальше 0,3 м от всех ходов
                    var pairs = new HashSet<(int From, int To)>();
                    foreach (int code in b.Shut)
                    {
                        var e = EntryLaw.Edge(g.W.Map, code);
                        Assert.True(e is not null, $"{what}: код {code} — ход внутри карты");
                        Assert.False(b.Covers(e!.Value.From) || b.Covers(e.Value.To), $"{what}: ход {code} — между открытыми клетками, мимо клеток постройки");
                        pairs.Add(e.Value);
                        numbers.Add(code & 7);
                    }
                    foreach (var (from, to) in pairs)
                        Assert.True(pairs.Contains((to, from)), $"{what}: ход {from} → {to} без пары — по таблице закона ядро пишет другой ход");
                    Assert.True(g.Submit(new Command.Cancel(o.Id)).Ok, "сняли стройку");
                }
        Assert.True(codes.Values.Sum() > 0, "у обводов есть закрытые ходы — договору есть что сверять: " + string.Join(", ", codes.Select(c => $"{c.Key} {c.Value}")));
        Assert.Equal("0 1 2 3 4 5 6 7", string.Join(" ", numbers.Order()), "все восемь номеров встретились; кодов: " + string.Join(", ", codes.Select(c => $"{c.Key} {c.Value}")));
        Assert.Equal(null, EntryLaw.Edge(g.W.Map, -1), "код меньше нуля — не ход");
        Assert.Equal(null, EntryLaw.Edge(g.W.Map, g.W.Map.Cells * 8), "клетка за картой — не ход");
        Assert.Equal(null, EntryLaw.Edge(g.W.Map, (g.W.Map.Size - 1) * 8 + 0), "сосед за краем — не ход");
    }

    // ---------- клетка входа: каждое «не годна» ----------

    [Test("закон 15: клетка входа — в карте, суша и не под постройкой; болото и вне карты — тоже «мимо»")]
    public static void Law15_entry_must_be_free_land()
    {
        var bog = Fresh(TestWorld.Map());
        var b1 = Bypass(bog, "house", 0, 24, e => bog.W.Map.In(e.X, e.Y) && bog.W.Map.LandAt(e.X, e.Y) == Land.Bog);
        OnlyMiss(bog, $"{EntryLaw.Check}:вход:{b1.Id}", "вход на болоте");
        Assert.Contains("на болоте", Misses(bog)[0].Title, "сказано");

        var under = Fresh(TestWorld.Map());
        var shed = Build(under, "house", 10, 4);
        var b2 = Bypass(under, "house", 10, 2, e => shed.Covers(under.W.Map.Index(e.X, e.Y)));
        var m = Misses(under);
        Assert.True(m.Any(f => f.Key == $"{EntryLaw.Check}:вход:{b2.Id}" && f.Title.Contains($"под постройкой «{TestWorld.B.BuildingOrThrow("house").Name}» №{shed.Id}", StringComparison.Ordinal)),
            "вход под чужой постройкой — «мимо» с её номером: " + string.Join(" | ", m.Select(f => f.Title)));

        var gate = Fresh(TestWorld.Map());
        var gt = Bypass(gate, EntryLaw.Gate, 10, 4, OnFreeMeadow(gate));
        var b4 = Bypass(gate, "house", 10, 2, e => gate.W.Map.In(e.X, e.Y) && gt.Covers(gate.W.Map.Index(e.X, e.Y)));
        Assert.True(Misses(gate).Any(f => f.Key == $"{EntryLaw.Check}:вход:{b4.Id}"), "вход на клетке ворот — «мимо»: ворота — проход для пути, но постройка под клеткой входа");

        // номера вне порядка (проверка 30.11): постройка с меньшим номером — в конце списка; закон называет её, а не падает
        var order = Fresh(TestWorld.Map());
        var first = Bypass(order, "house", 10, 2, OnFreeMeadow(order));
        var e = first.Entry;
        var laterShape = new Footprint(e.X * order.CellCm + order.CellCm / 2, e.Y * order.CellCm + order.CellCm / 2, 0, 1, 1);
        int[] laterSupport = laterShape.Touched(order.W.Map, order.CellCm);
        var later = new MapBuilding { Id = first.Id - 50, Settlement = 1, Type = "palisade", Shape = laterShape,
            Cells = [order.W.Map.Index(e.X, e.Y)], Support = laterSupport, BaseCm = TestWorld.MidCm(order.W.Map, laterSupport), Entry = (e.X, e.Y + 1) };
        order.W.Buildings.Add(later);
        Assert.True(Misses(order).Any(f => f.Key == $"{EntryLaw.Check}:вход:{first.Id}" && f.Title.Contains($"№{later.Id}", StringComparison.Ordinal)),
            "вход под постройкой с номером вне порядка — «мимо» с её номером: " + Show(EntryLaw.Run(order)));

        var edge = Fresh(TestWorld.Map());
        var b3 = Bypass(edge, "house", 14, 0, e => !edge.W.Map.In(e.X, e.Y));
        OnlyMiss(edge, $"{EntryLaw.Check}:вход:{b3.Id}", "вход вне карты");
        Assert.Contains("вне карты", Misses(edge)[0].Title, "сказано");
    }

    [Test("закон 15: старт партии — входы по закону на каждом сезоне, отсчёт — от амбара")]
    public static void Law15_holds_at_the_start()
    {
        foreach (var s in Seasons.All)
        {
            var g = Fresh(TestWorld.Map(), s);
            Quiet(g, $"старт, {s.Ru()}");
            var barn = g.W.Buildings.Single(b => TestWorld.B.BuildingOrThrow(b.Type).Effects.Contains(Effects.Storage));
            Assert.Contains($"со входом амбара №{barn.Id}", EntryLaw.Run(g)[0].Text, "отсчёт — от амбара, и он назван");
        }
    }

    [Test("закон 15: прицельный обстрел — избы на каждой клетке у прохода в карман под четырьмя углами; что ядро пустит, закон судит")]
    public static void Law15_holds_where_a_house_could_lock_a_pocket()
    {
        foreach (var season in new[] { Season.Summer, Season.Winter })
        {
            var g = Fresh(Pocket(gap: Gap), season);
            var old = Build(g, "house", 4, 13);
            int tried = 0;
            for (int y = 10; y <= 16; y++)
                for (int x = 6; x <= 11; x++)
                    foreach (int angle in new[] { 0, 90, 180, 270 })
                    {
                        tried++;
                        var o = g.Submit(TestWorld.Build("house", x, y, angle));
                        if (!o.Ok) continue;
                        var m = Misses(g);
                        Assert.True(m.Count == 0, $"{season.Ru()}: ядро пустило избу в ({x}, {y}) под {angle}°, а закон: " + string.Join(" | ", m.Select(f => f.Title)));
                        Assert.True(g.Submit(new Command.Cancel(o.Id)).Ok, "сняли стройку — проход снова открыт");
                    }
            Assert.Equal(6 * 7 * 4, tried, "мест перебрано");
            Assert.True(Misses(g).Count == 0 && g.FindBuilding(old.Id) is not null, "старая изба на месте, входы связаны");
            // второй проход: что ядро пустило, остаётся стоять — закон судит каждую следующую избу при стройках у прохода
            // и молчит. Порчу ядра «стройка не мешает заливке» этот проход не ловит (проверка 30.11): стройки, что ядро здесь
            // пускает, проход в карман не закрывают. Её ловит Law15_site_in_the_gap_blocks_the_core_too.
            int kept = 0;
            for (int y = 10; y <= 16; y++)
                for (int x = 6; x <= 11; x++)
                    foreach (int angle in new[] { 0, 90, 180, 270 })
                    {
                        var o = g.Submit(TestWorld.Build("house", x, y, angle));
                        if (!o.Ok) continue;
                        kept++;
                        Quiet(g, $"{season.Ru()}, второй проход: ядро пустило избу в ({x}, {y}) под {angle}° при {kept - 1} стройках у прохода");
                    }
            Assert.True(kept > 0, "второй проход что-то поставил");
        }
    }

    [Test("закон 15: стройка в проходе запирает и для закладки ядра — изба в кармане за ней не встаёт, а встанет — закон видит")]
    public static void Law15_site_in_the_gap_blocks_the_core_too()
    {
        var g = Fresh(Pocket(gap: Gap));
        Bypass(g, "house", 8, 13, OnFreeMeadow(g, (x, _) => x > 8)); // стройка закрывает проход, вход — наружу
        Quiet(g, "в кармане входов нет — закон молчит");
        var o = g.Submit(TestWorld.Build("house", 4, 13));
        // ядро с порчей пустит избу за стройкой — закон обязан это увидеть сам, не полагаясь на закладку (до суда о ядре:
        // проверка 30.11 — прежняя строка стояла после него и не выполнялась никогда)
        if (o.Ok) Assert.True(Misses(g).Count > 0, "ядро пустило избу за стройкой, а закон молчит: " + Show(EntryLaw.Run(g)));
        Assert.Equal("unreachable", o.Code, "ядро: стройка — клетки постройки, сквозь неё к карману не пройти (проверка 30.11: порча «стройка не мешает заливке» выживала) — " + o.Text);
    }

    [Test("закон 15: канарейка в большом посёлке — сорок построек, тын на клетке входа, закон говорит «мимо»")]
    public static void Law15_canary_in_a_big_town()
    {
        var m = new MapData(64) { StartX = 32, StartY = 32 }; // луг без воды и леса: места хватает
        for (int i = 0; i < m.Cells; i++) m.Height[i] = 100;
        var g = Fresh(m);
        for (int y = 4; y < 60 && g.W.Buildings.Count < 40; y += 4)
            for (int x = 4; x < 60 && g.W.Buildings.Count < 40; x += 4)
                g.Submit(TestWorld.Build("house", x, y));
        Assert.True(g.W.Buildings.Count >= 40, $"построек {g.W.Buildings.Count} — посёлок большой");
        Quiet(g, "сорок построек — закон молчит");
        var victim = g.W.Buildings[^1];
        Bypass(g, "palisade", victim.Entry.X, victim.Entry.Y, _ => true);
        Assert.True(Misses(g).Any(f => f.Key == $"{EntryLaw.Check}:вход:{victim.Id}"), "вход новейшей избы под тыном — закон обязан сказать «мимо» и в большом посёлке");
    }

    // ---------- обстрел: снимок после каждой принятой команды ----------

    [Test("закон 15: обстрел — случайные закладки и снятия ядра на пяти картах и четырёх сезонах, закон молчит на каждом снимке")]
    public static void Law15_holds_under_random_builds()
    {
        var b = TestWorld.B;
        int small = b.Map.Size.Small.Value.Whole32, snapshots = 0, cut = 0;
        var types = b.AllBuildings.Where(x => x.BuildHours is not null && x.UpgradeOf is null && !x.Line && x.NeedHouses is null).Select(x => x.Id).ToList();
        foreach (ulong seed in new ulong[] { 1, 2, 3, 4, 5 })
            foreach (var season in Seasons.All)
            {
                var g = Game.New(b, new Settings(seed, small, season));
                var rng = Rng.Create(seed, "закон 15 " + season.Key());
                var map = g.W.Map;
                void Snap(string what)
                {
                    snapshots++;
                    Quiet(g, $"зерно {seed}, {season.Ru()}, {what}");
                }
                Snap("старт");
                // 150 → 200 (02.12, со стендом): перепад по кольцу вокруг обвода (14.9) срезал закладки; 200 → 250 (06.12, со стендом):
                // кучи стройки на суше и скала под обводом (14.9) срезали закладки ещё — отказов по входу стало меньше
                for (int k = 0; k < 250; k++)
                {
                    if (k == 75 && seed % 2 == 0)
                    {
                        BarnBurns(g); // на половине карт амбар сгорает посреди обстрела
                        Snap("амбар сгорел");
                    }
                    if (rng.Next(8) == 0 && g.W.Buildings.Where(x => !x.Built).ToList() is { Count: > 0 } sites)
                    {
                        var c = sites[rng.Next(sites.Count)];
                        if (g.Submit(new Command.Cancel(c.Id)).Ok) Snap($"снята стройка №{c.Id}");
                        continue;
                    }
                    int x = Math.Clamp(map.StartX + rng.Range(-18, 18), 0, map.Size - 1), y = Math.Clamp(map.StartY + rng.Range(-18, 18), 0, map.Size - 1);
                    string type = types[rng.Next(types.Count)];
                    var o = g.Submit(new Command.Build(type, x * g.CellCm + rng.Next(g.CellCm), y * g.CellCm + rng.Next(g.CellCm), rng.Next(360)));
                    if (o.Ok) Snap($"{type} №{o.Id}");
                    else if (o.Code is "unreachable" or "locks_entry" or "blocks_entry" or "entry_blocked") cut++;
                }
                // канарейка: кусок тына в обход закладки — на клетку входа старейшей постройки; закон обязан сказать «мимо»
                // (проверка 30.11: пропуск снимков или закон, что ничего не судит, обстрел иначе не заметил бы)
                var victim = g.W.Buildings.First(x => map.In(x.Entry.X, x.Entry.Y));
                Bypass(g, "palisade", victim.Entry.X, victim.Entry.Y, _ => true);
                Assert.True(Misses(g).Any(f => f.Key == $"{EntryLaw.Check}:вход:{victim.Id}"), $"зерно {seed}, {season.Ru()}: канарейка — вход №{victim.Id} под тыном, закон молчит");
            }
        Assert.True(snapshots > 400, $"снимков {snapshots} — обстрел что-то закладывал");
        Assert.True(cut > 50, $"отказов закладки по входу {cut} — обстрел бил и туда, где закон мог бы сработать");
    }

    // ---------- код и слова закона ----------

    [Test("закон 15: правила кода — со словами закона в stand/laws.json")]
    public static void Law15_rules_match_the_judges_words()
    {
        var law = StandDataLoader.Load(n => File.ReadAllText(Path.Combine(Repo.Root, "stand", n + ".json"))).Data!.Laws.Laws.Single(l => l.N == EntryLaw.N);
        Assert.Equal(EntryLaw.Stage, law.Stage, "этап закона");
        string land = law.Words!["по суше"];
        Assert.Contains("лёд зимней карты — можно для пути, но не под постройку и не под клетку входа", land, "лёд — как в коде");
        var ice = Seasons.All.Where(s => TestWorld.B.Seasons.Roads.RiverIce[s].Raw > 0).ToList();
        Assert.Equal("winter", string.Join(" ", ice.Select(s => s.Key())), "по льду ходят только зимой: «лёд зимней карты» — то же, что river_ice больше нуля");
        Assert.True(Regex.IsMatch(land, "проход — по воротам или разрыву"), "ворота — проход: " + land);
        // скала и закрытые ходы у обвода (решение судьи 06.12): слова — те же, что в коде (EntryLaw.Walk, Closed, Unfit)
        foreach (string phrase in new[] { "скала для ломки", "и на льду тоже", "закрыт в обе стороны" })
            Assert.Contains(phrase, land, "по суше — скала и ходы у обвода, как в коде");
        Assert.Contains("на скале — мимо", law.Words!["клетка входа"], "клетка входа на скале — «мимо», как в EntryLaw.Unfit");
        Assert.Equal("ворота", TestWorld.B.BuildingOrThrow(EntryLaw.Gate).Name, "ворота закона — постройка gate");
        Assert.True(law.Probes.Length <= RepoView.ProbesIn(typeof(EntryLawTests).Assembly)!.GetValueOrDefault(EntryLaw.Check), "тест на каждую подсадку закона");
    }
}
