using System.Text.Json.Nodes;
using Votchina.Core;
using Votchina.Core.Balance;
using Votchina.Core.Maps;
using Votchina.Core.Sim;

namespace Votchina.Tests;

/// <summary>
/// Тропы протаптываются сами (механика 13.10). Числа — из механики (прикидка): раздела tracks в таблицах ещё нет —
/// его завело ядро, числа внесёт геймдизайнер, поэтому таблицы здесь с патчем. Двери в них посередине: клетки входов
/// в тестах посчитаны без сдвига двери (14.5) — тесты держат тропы, а не числа двери.
/// </summary>
public static class TracksTests
{
    static readonly BalanceData T = Tables();

    /// <summary>Таблицы с тропами; houses больше нуля — столько изб на старте (start.json), для сети троп старта.</summary>
    static BalanceData Tables(int houses = 0)
    {
        static JsonObject P(string name, double v, string unit) => new() { ["name"] = name, ["v"] = v, ["unit"] = unit, ["st"] = "прикидка" };
        var r = BalanceLoader.Load(n =>
        {
            string text = Repo.ReadBalance(n);
            if (n == "time")
            {
                // тропа быстрее травы (×1,2) и сеть предпочитается (×4) — иначе тропа ничего не меняет в пути (13.4, 13.7)
                var time = JsonNode.Parse(text)!;
                time["walk"]!["path_mult"] = P("по тропе", 1.2, "×");
                time["walk"]!["offnet_cost"] = P("шаг вне сети троп при выборе пути", 4, "×");
                return time.ToJsonString();
            }
            if (n == "buildings")
            {
                var bs = JsonNode.Parse(text)!;
                foreach (var b in bs["buildings"]!.AsArray()) b!.AsObject().Remove("door_offset");
                return bs.ToJsonString();
            }
            if (n == "start" && houses > 0)
            {
                var start = JsonNode.Parse(text)!;
                start["buildings"]!.AsArray().First(b => (string?)b!["building"] == "house")!["n"] = houses;
                return start.ToJsonString();
            }
            if (n != "map") return text;
            var root = JsonNode.Parse(text)!;
            root["tracks"] = new JsonObject
            {
                ["stage"] = "1", ["ref"] = "механика 13.10",
                ["decay"] = P("натоптанность за час", 0.992, "×"), ["cap"] = P("больше не копится", 600, "проход"),
                ["path_from"] = P("тропа от", 30, "проход"), ["road_from"] = P("дорога от", 300, "проход"),
                ["keep"] = P("ступень уходит ниже доли порога", 0.667, "×"),
                ["width_path"] = P("тропа в одну ногу", 0.4, "м"), ["width_road"] = P("дорога", 2, "м"), ["width_max"] = P("во всю клетку", 3, "м"),
                ["new_path"] = P("тропа к новой постройке", 60, "проход"),
            };
            return root.ToJsonString();
        });
        return r.Data ?? throw new InvalidOperationException("таблицы с тропами не загрузились: " + string.Join("; ", r.Errors.Select(e => e.Text)));
    }

    static MapData Meadow()
    {
        var m = new MapData(32) { StartX = 24, StartY = 24 };
        Array.Fill(m.Height, (short)100);
        return m;
    }

    static Game New(MapData m) => Game.New(T, new Settings(1, 32, Season.Summer), m);

    static int Cell(Game g, int x, int y) => g.W.Map.Index(x, y);

    /// <summary>Поставить натоптанность клетке (в проходах) и ступень; прогнать час — сработают распад и ступени.</summary>
    static Surface AfterHour(Game g, int x, int y, double passes, Surface now)
    {
        int i = Cell(g, x, y);
        g.W.Map.Wear[i] = (int)Math.Round(passes * 1000);
        g.W.Map.SurfaceLayer[i] = (byte)now;
        g.Advance(g.Clock.HourTicks + 1); // событие часа — в первом тике следующего часа
        return (Surface)g.W.Map.SurfaceLayer[i];
    }

    [Probe("тропы: ступени")]
    [Test("13.10")]
    public static void Stages_rise_at_the_threshold_and_fall_below_two_thirds()
    {
        var g = New(Meadow());
        // за час × 0,992: 30,3 → 30,06 — ещё тропа; 30,2 → 29,96 — трава ещё не тропа
        Assert.Equal(Surface.Path, AfterHour(g, 3, 3, 30.3, Surface.Grass), "30 проходов — тропа");
        Assert.Equal(Surface.Grass, AfterHour(g, 4, 3, 30.2, Surface.Grass), "29,96 — ещё трава");
        Assert.Equal(Surface.Path, AfterHour(g, 5, 3, 21, Surface.Path), "тропа держится до 2/3 порога: 20,8 — тропа");
        Assert.Equal(Surface.Grass, AfterHour(g, 6, 3, 20, Surface.Path), "ниже 20 — заросла");
        Assert.Equal(Surface.Road, AfterHour(g, 7, 3, 303, Surface.Path), "300 — земляная дорога");
        Assert.Equal(Surface.Road, AfterHour(g, 8, 3, 210, Surface.Road), "дорога держится до 200");
        Assert.Equal(Surface.Path, AfterHour(g, 9, 3, 199, Surface.Road), "ниже 200 — снова тропа");
        Assert.Equal(Surface.Grass, AfterHour(g, 10, 3, 0, Surface.Path), "тропа без натоптанности — трава: ступень — по натоптанности");
    }

    [Probe("тропы: ступени")]
    [Test("13.10")]
    public static void No_stage_on_water_paving_and_only_a_path_under_a_tree()
    {
        var m = Meadow();
        foreach (int x in new[] { 3, 6, 7 }) m.TreeLayer[m.Index(x, 5)] = (byte)TreeKind.Pine;
        m.LandLayer[m.Index(4, 5)] = (byte)Land.Water;
        var g = New(m);
        Assert.Equal(Surface.Path, AfterHour(g, 3, 5, 500, Surface.Grass), "у дерева — не выше тропы");
        // порча проверки core/tracks 30.11 «дерево не мешает тропе стать дорогой»: прежде шли только от травы
        Assert.Equal(Surface.Path, AfterHour(g, 6, 5, 500, Surface.Path), "тропа у дерева дорогой не становится");
        Assert.Equal(Surface.Path, AfterHour(g, 7, 5, 500, Surface.Road), "дорога, где выросло дерево, — снова тропа");
        Assert.Equal(Surface.Grass, AfterHour(g, 4, 5, 500, Surface.Grass), "на воде (и на льду) ступени нет");
        // порча «мостовая со ступенями»: прежде мостовая была без натоптанности, и час её не трогал вовсе
        Assert.Equal(Surface.Paved, AfterHour(g, 5, 5, 500, Surface.Paved), "мостовая — не дорога, сколько бы по ней ни ходили");
        Assert.Equal(Surface.Square, AfterHour(g, 8, 5, 500, Surface.Square), "и площадь");
    }

    [Probe("тропы: ширина")]
    [Test("13.10")]
    public static void Width_grows_and_shrinks_with_the_wear()
    {
        var m = Meadow();
        m.TreeLayer[m.Index(12, 10)] = (byte)TreeKind.Pine;
        var g = New(m);
        foreach (var (passes, cm) in new[] { (30, 40), (165, 120), (300, 200), (450, 250), (600, 300) })
        {
            int i = Cell(g, 10, 10);
            g.W.Map.Wear[i] = passes * 1000;
            g.W.Map.SurfaceLayer[i] = (byte)(passes >= 300 ? Surface.Road : Surface.Path);
            Assert.Equal(cm, g.TrackWidthCm(10, 10), $"{passes} проходов");
        }
        g.W.Map.Wear[Cell(g, 10, 10)] = 25 * 1000;
        g.W.Map.SurfaceLayer[Cell(g, 10, 10)] = (byte)Surface.Path;
        Assert.Equal(40, g.TrackWidthCm(10, 10), "тропа, пока держится, — не уже «в одну ногу»");
        g.W.Map.SurfaceLayer[Cell(g, 10, 10)] = (byte)Surface.Grass;
        Assert.Equal(0, g.TrackWidthCm(10, 10), "трава — без тропы");
        // ширина — в пределах ступени (проверка core/tracks 30.11): тропа — от 0,4 до 2 м, дорога — от 2 до 3 м
        int tree = Cell(g, 12, 10);
        g.W.Map.Wear[tree] = 496 * 1000;
        g.W.Map.SurfaceLayer[tree] = (byte)Surface.Path;
        Assert.Equal(200, g.TrackWidthCm(12, 10), "тропа под деревом при 496 проходах — не шире дороги (было 265 см)");
        g.W.Map.Wear[Cell(g, 10, 10)] = 210 * 1000;
        g.W.Map.SurfaceLayer[Cell(g, 10, 10)] = (byte)Surface.Road;
        Assert.Equal(200, g.TrackWidthCm(10, 10), "дорога, что сходит (210 проходов), — не уже дороги (было 147 см)");
    }

    [Probe("тропы: протаптывание")]
    [Test("13.10")]
    public static void Feet_tread_a_path_where_people_walk_and_it_overgrows_when_they_stop()
    {
        var g = New(Meadow());
        var r = g.W.Residents[0];
        (r.X, r.Y) = (2, 8);
        // житель ходит туда и обратно по ряду 8: к середине (7, 8) — проход каждую ходку
        for (int trip = 0; trip < 40; trip++)
        {
            int to = trip % 2 == 0 ? 12 : 2;
            Assert.True(g.Submit($"cheat walk {r.Id} {to} 8").Ok, "ходка");
            for (int t = 0; t < 400 && (r.X, r.Y) != (to, 8); t++) g.Tick();
        }
        int mid = Cell(g, 7, 8);
        Assert.Equal(Surface.Path, (Surface)g.W.Map.SurfaceLayer[mid], $"40 ходок — тропа (натоптанность {g.W.Map.Wear[mid] / 1000.0})");
        Assert.True(g.W.Map.Wear[mid] <= 600_000, "больше 600 не копится");
        g.Advance(14 * g.Clock.DayTicks);
        Assert.Equal(Surface.Grass, (Surface)g.W.Map.SurfaceLayer[mid], "две недели без ходок — заросла");
    }

    static long Allocated(Action act)
    {
        long before = GC.GetAllocatedBytesForCurrentThread();
        act();
        return GC.GetAllocatedBytesForCurrentThread() - before;
    }

    [Test("разведка 03: ноль выделений в тике")]
    public static void Treading_and_hourly_decay_allocate_nothing()
    {
        var g = New(Meadow());
        var r = g.W.Residents[0];
        (r.X, r.Y) = (1, 1);
        Assert.True(g.Submit($"cheat walk {r.Id} 30 1").Ok, "долгая ходка");
        g.Advance(50);
        long bytes = Allocated(() => g.Advance(g.Clock.HourTicks * 2));
        Assert.Equal(0L, bytes, "шаг с протаптыванием и часовой распад ничего не выделяют");
    }

    // ---------- по проверке core/tracks 30.11 ----------

    /// <summary>Прогнать до первого тика после боя часов: до следующего — почти час, короткая ходка его не пересечёт.</summary>
    static void JustAfterHour(Game g)
    {
        long h = g.Clock.HourTicks;
        g.RunTo(g.W.Tick - g.W.Tick % h + h + 1);
    }

    /// <summary>Послать жителя и вести, пока не дойдёт; путь — каким его дал поиск.</summary>
    static List<int> WalkTo(Game g, Resident r, int x, int y)
    {
        var o = g.Submit($"cheat walk {r.Id} {x} {y}");
        Assert.True(o.Ok, o.Text);
        g.Tick();
        var path = r.Path.ToList();
        for (int t = 0; t < 1000 && (r.X, r.Y) != (x, y); t++) g.Tick();
        Assert.Equal((x, y), (r.X, r.Y), $"дошёл до ({x}, {y})");
        return path;
    }

    [Probe("тропы: ступени")]
    [Test("13.10")]
    public static void Stage_rises_at_the_hour_not_on_the_step()
    {
        // ступени — раз в час: ступень с шага поднимала версию покрытия, и все поля к входам построек пересчитывались до 130
        // раз в сутки. 29,5 + проход = 30,5 — порог перейдён, а ступень ждёт часа; за час × 0,992 — 30,256: тропа
        var g = New(Meadow());
        var r = g.W.Residents[0];
        int cell = Cell(g, 5, 8);
        JustAfterHour(g);
        g.W.Map.Wear[cell] = 29_500;
        (r.X, r.Y) = (4, 8);
        int version = g.W.Map.SurfaceVersion;
        WalkTo(g, r, 6, 8);
        Assert.Equal(30_500, g.W.Map.Wear[cell], "проход — ровно +1");
        Assert.Equal(Surface.Grass, (Surface)g.W.Map.SurfaceLayer[cell], "на шаге ступень не встаёт");
        Assert.Equal(version, g.W.Map.SurfaceVersion, "версия покрытия на шаге та же: поля к входам не пересчитываются");
        JustAfterHour(g);
        Assert.Equal(30_256, g.W.Map.Wear[cell], "час: × 0,992");
        Assert.Equal(Surface.Path, (Surface)g.W.Map.SurfaceLayer[cell], "на границе часа — тропа");
    }

    [Probe("тропы: протаптывание")]
    [Test("13.10")]
    public static void Every_step_treads_one_pass_straight_or_diagonal()
    {
        // порчи «проход +2» и «диагональ не топчет»: прежние тесты смотрели только на ступень и на потолок 600
        var g = New(Meadow());
        var r = g.W.Residents[0];
        foreach (var (x0, y0, x1, y1, what) in new[] { (2, 12, 6, 16, "по диагонали"), (2, 4, 7, 4, "прямо") })
        {
            JustAfterHour(g);
            (r.X, r.Y) = (x0, y0);
            var path = WalkTo(g, r, x1, y1);
            Assert.Equal(Math.Max(x1 - x0, y1 - y0), path.Count, what + ": путь по прямой");
            foreach (int c in path) Assert.Equal(1000, g.W.Map.Wear[c], $"{what}: ({c % 32}, {c / 32}) — один проход");
            Assert.Equal(0, g.W.Map.Wear[Cell(g, x0, y0)], what + ": клетку, откуда вышел, не топчут");
        }
    }

    [Probe("тропы: протаптывание")]
    [Test("14.7")]
    public static void Paving_square_ice_and_bog_are_not_trodden()
    {
        // 14.7: под мостовой натоптанность пропадает; 13.10: на льду тропа не встаёт — он сам дорога; болото не топчут
        var m = Meadow();
        m.LandLayer[m.Index(6, 12)] = (byte)Land.Water; // зимой — лёд
        m.LandLayer[m.Index(6, 20)] = (byte)Land.Bog;
        var g = Game.New(T, new Settings(1, 32, Season.Winter), m);
        g.W.Map.SetSurface(Cell(g, 4, 12), Surface.Paved);
        g.W.Map.SetSurface(Cell(g, 5, 12), Surface.Square);
        var r = g.W.Residents[0];
        JustAfterHour(g);
        (r.X, r.Y) = (2, 12);
        var path = WalkTo(g, r, 8, 12);
        var bare = new[] { Cell(g, 4, 12), Cell(g, 5, 12), Cell(g, 6, 12) };
        Assert.True(bare.All(path.Contains), "шёл по мостовой, площади и льду");
        Assert.Equal(1000, g.W.Map.Wear[Cell(g, 3, 12)], "по траве — проход");
        foreach (int c in bare) Assert.Equal(0, g.W.Map.Wear[c], $"({c % 32}, 12): мостовую, площадь и лёд не топчут");
        // натоптанность, что там осталась (мостовую положили на тропу, старое сохранение), час обнуляет
        foreach (int c in bare.Append(Cell(g, 6, 20))) g.W.Map.Wear[c] = 100_000;
        JustAfterHour(g);
        foreach (int c in bare.Append(Cell(g, 6, 20))) Assert.Equal(0, g.W.Map.Wear[c], $"({c % 32}, {c / 32}): час — в ноль");
        Assert.Equal(Surface.Paved, (Surface)g.W.Map.SurfaceLayer[Cell(g, 4, 12)], "мостовая — мостовая");
        Assert.Equal(Surface.Grass, (Surface)g.W.Map.SurfaceLayer[Cell(g, 6, 12)], "на льду ступени нет");
    }

    /// <summary>Клетки троп от входа постройки: обход по восьми соседям по клеткам с тропой и натоптанностью не ниже least.</summary>
    static bool[] TrailFrom(Game g, MapBuilding b, int least)
    {
        var map = g.W.Map;
        var seen = new bool[map.Cells];
        var queue = new Queue<int>();
        int start = map.Index(b.Entry.X, b.Entry.Y);
        seen[start] = true;
        queue.Enqueue(start);
        while (queue.TryDequeue(out int c))
            for (int dy = -1; dy <= 1; dy++)
                for (int dx = -1; dx <= 1; dx++)
                {
                    int x = c % map.Size + dx, y = c / map.Size + dy;
                    if (!map.In(x, y) || seen[map.Index(x, y)]) continue;
                    int j = map.Index(x, y);
                    if ((Surface)map.SurfaceLayer[j] != Surface.Path || map.Wear[j] < least) continue;
                    seen[j] = true;
                    queue.Enqueue(j);
                }
        return seen;
    }

    [Probe("тропы: тропа к постройке")]
    [Test("14.6")]
    public static void At_the_start_trails_lead_from_every_house_to_the_barn()
    {
        // 14.6: «на старте от изб к амбару тропы уже лежат» — натоптанность на клетках пути не ниже new_path (60), ступень — тропа
        // шесть изб — сеть всё равно одна: каждая постройка старта кладёт тропу к уже готовым, а не к ближней, что ещё без тропы
        var wide = new MapData(64) { StartX = 32, StartY = 32 };
        Array.Fill(wide.Height, (short)100);
        var games = new List<Game> { New(Meadow()), Game.New(Tables(houses: 6), new Settings(1, 64, Season.Summer), wide) };
        foreach (ulong seed in new ulong[] { 1, 2, 3 })
            try { games.Add(Game.New(T, new Settings(seed, 64, Season.Summer))); }
            catch (DishonestMapException) { }
        Assert.True(games.Count >= 3, "партий " + games.Count);
        foreach (var g in games)
        {
            var map = g.W.Map;
            string where = $"карта {map.Size}, зерно {g.W.Settings.Seed}";
            var barn = g.W.Buildings.First(b => b.Stock is not null);
            var reached = TrailFrom(g, barn, 60_000);
            var houses = g.W.Buildings.Where(b => b != barn).ToList();
            Assert.True(houses.Count >= 2, where + ": изб на старте " + houses.Count);
            foreach (var h in houses)
                Assert.True(reached[map.Index(h.Entry.X, h.Entry.Y)], $"{where}: от избы №{h.Id} до амбара — по тропе");
            int trail = 0;
            for (int i = 0; i < map.Cells; i++)
            {
                if (map.Wear[i] == 0) continue;
                trail++;
                Assert.True(map.Wear[i] >= 60_000 && (Surface)map.SurfaceLayer[i] == Surface.Path, $"{where}: ({i % map.Size}, {i / map.Size}) — тропа не ниже 60");
                Assert.False(g.W.Buildings.Any(b => b.Covers(i)) || map.LandLayer[i] is (byte)Land.Water or (byte)Land.Bog,
                    $"{where}: тропа ({i % map.Size}, {i / map.Size}) — сквозь постройку или по воде");
            }
            Assert.True(trail >= 2, $"{where}: клеток троп {trail}");
            Assert.True(g.W.Buildings.All(b => b.Built), where + ": постройки старта готовы");
        }
    }

    [Probe("тропы: тропа к постройке")]
    [Test("14.6")]
    public static void Trail_of_the_first_building_ends_at_the_paving_and_leaves_it_paved()
    {
        // амбару, первому на старте, идти не к кому — кроме мостовой ряда 16: тропа ложится к ней (14.6: «до ближайшей тропы,
        // дороги, мостовой») и кончается на ней, а мостовая остаётся мостовой, без натоптанности (14.7)
        var m = Meadow();
        for (int x = 0; x < 32; x++) m.SurfaceLayer[m.Index(x, 16)] = (byte)Surface.Paved;
        var g = New(m);
        var map = g.W.Map;
        for (int x = 0; x < 32; x++)
        {
            Assert.Equal(Surface.Paved, map.SurfaceAt(x, 16), $"({x}, 16) — мостовая");
            Assert.Equal(0, map.Wear[map.Index(x, 16)], $"({x}, 16) — без натоптанности");
        }
        bool reaches = Enumerable.Range(0, 32).Any(x => map.Wear[map.Index(x, 17)] >= 60_000);
        Assert.True(reaches, "тропа дошла до мостовой: в ряду 17 есть клетка тропы");
    }

    [Test("14.6")]
    public static void Without_tracks_the_start_lays_no_trails()
    {
        // без раздела tracks старт прежний: ни натоптанности, ни троп (хэши старта до и после правки сверены). С разделом из
        // таблиц (числа геймдизайнера 02.12) от изб к амбару ложатся тропы — переключатель работает в обе стороны
        var none = TestWorld.Patched("map", root => root.AsObject().Remove("tracks"));
        Assert.True(TestWorld.B.Map.Tracks is not null && none.Map.Tracks is null, "в таблицах раздел tracks есть, в копии без него — нет");
        int seen = 0;
        foreach (ulong seed in new ulong[] { 1, 2 })
        {
            Game g, t;
            try { (g, t) = (Game.New(none, new Settings(seed, 64, Season.Summer)), Game.New(TestWorld.B, new Settings(seed, 64, Season.Summer))); }
            catch (DishonestMapException) { continue; }
            seen++;
            Assert.True(g.W.Map.Wear.All(w => w == 0), $"зерно {seed}: натоптанности нет");
            Assert.True(g.W.Map.SurfaceLayer.All(s => s == (byte)Surface.Grass), $"зерно {seed}: троп нет");
            Assert.Equal(0, g.W.Map.SurfaceVersion, $"зерно {seed}: покрытие не менялось");
            Assert.True(t.W.Map.Wear.Any(w => w > 0) && t.W.Map.SurfaceLayer.Any(s => s == (byte)Surface.Path), $"зерно {seed}: с тропами из таблиц старт кладёт тропы");
        }
        Assert.True(seen > 0, "хоть одна карта честная");
    }

    [Test("13.10")]
    public static void Wear_stops_at_600_passes()
    {
        var g = New(Meadow());
        var r = g.W.Residents[0];
        int cell = Cell(g, 5, 8);
        g.W.Map.Wear[cell] = 599_500;
        (r.X, r.Y) = (4, 8);
        Assert.True(g.Submit($"cheat walk {r.Id} 6 8").Ok, "через натоптанную клетку");
        for (int t = 0; t < 100 && (r.X, r.Y) != (6, 8); t++) g.Tick();
        Assert.Equal(600_000, g.W.Map.Wear[cell], "599,5 + проход — 600, больше не копится");
    }

    [Probe("тропы: протаптывание")]
    [Test("13.10")]
    public static void Field_to_a_building_follows_a_new_trail()
    {
        // изба (15–16, 5–6), вход (16, 7); житель в (6, 7) — в 10 клетках западнее. Без троп путь по полю — прямо по траве.
        // Потом встаёт тропа-подкова под рядом входа: (6, 8–9), (6–16, 9), (16, 8) — 14 клеток, по ним в 3,4 раза дешевле.
        // Поле пересчитано по версии покрытия — значит, путь по полю идёт подковой
        var g = New(Meadow());
        var o = g.Submit(TestWorld.Build("house", 15, 5));
        Assert.True(o.Ok, o.Text);
        var house = g.FindBuilding(o.Id)!;
        Assert.Equal((16, 7), house.Entry, "вход избы");
        var r = g.W.Residents[0];
        (r.X, r.Y) = (6, 7);
        Assert.True(g.Submit($"cheat go {r.Id} {house.Id}").Ok, "к избе по полю — без троп");
        g.Tick();
        Assert.True(r.Path.All(c => c / 32 == 7), "без троп — прямо по ряду 7");
        foreach (var (x, y) in new[] { (6, 8), (6, 9) }.Concat(Enumerable.Range(7, 10).Select(x => (x, 9))).Concat([(16, 8)]))
            g.W.Map.Wear[Cell(g, x, y)] = 100_000;
        g.Advance(g.Clock.HourTicks + 1); // час: ступени по натоптанности — встала тропа
        Assert.Equal(Surface.Path, (Surface)g.W.Map.SurfaceLayer[Cell(g, 10, 9)], "тропа встала");
        (r.X, r.Y) = (6, 7);
        Assert.True(g.Submit($"cheat go {r.Id} {house.Id}").Ok, "снова к избе по полю");
        g.Tick();
        int onTrail = r.Path.Count(c => (Surface)g.W.Map.SurfaceLayer[c] == Surface.Path);
        Assert.True(onTrail >= r.Path.Count - 1, $"путь по полю — подковой по новой тропе: на тропе {onTrail} клеток из {r.Path.Count}");
        long field = g.PathChoiceCost(6, 7, r.Path, free: false);
        (r.X, r.Y) = (6, 7);
        Assert.True(g.Submit($"cheat walk {r.Id} 16 7").Ok, "и поиском");
        g.Tick();
        Assert.Equal(g.PathChoiceCost(6, 7, r.Path, free: false), field, "поле знает о новой тропе — цена та же, что у поиска");
    }
}
