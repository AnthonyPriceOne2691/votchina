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

    static BalanceData Tables()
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
    }

    [Test("13.10")]
    public static void No_stage_on_water_paving_and_only_a_path_under_a_tree()
    {
        var m = Meadow();
        m.TreeLayer[m.Index(3, 5)] = (byte)TreeKind.Pine;
        m.LandLayer[m.Index(4, 5)] = (byte)Land.Water;
        var g = New(m);
        Assert.Equal(Surface.Path, AfterHour(g, 3, 5, 500, Surface.Grass), "у дерева — не выше тропы");
        Assert.Equal(Surface.Grass, AfterHour(g, 4, 5, 500, Surface.Grass), "на воде (и на льду) ступени нет");
        Assert.Equal(Surface.Paved, AfterHour(g, 5, 5, 0, Surface.Paved), "мостовая не зарастает");
    }

    [Test("13.10")]
    public static void Width_grows_and_shrinks_with_the_wear()
    {
        var g = New(Meadow());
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
