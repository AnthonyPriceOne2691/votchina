using System.Text.Json.Nodes;
using Votchina.Core;
using Votchina.Core.Balance;
using Votchina.Core.Maps;
using Votchina.Core.Sim;

namespace Votchina.Tests;

/// <summary>
/// Встречные на тропе (механика 13.5, заявка «ширина и встречные»). Разделов tracks и meet в таблицах ещё нет — числа
/// внесёт геймдизайнер, — поэтому таблицы здесь с патчем: тропы как в <see cref="TracksTests"/>, abreast_from 1,2 м,
/// yield_ticks 15, yield_wear 1 проход; двери посередине. Карта — луг 32×32, тропа по ряду 10. Циклы тиков — с пределом:
/// зависший житель должен ронять тест, а не вешать гейт. Правки по проверке core/physics 30.11 — в MeetPhysicsTests.cs.
/// </summary>
public static partial class MeetTests
{
    const int Row = 10, Yield = 15;

    static readonly BalanceData T = Tables();

    static JsonObject P(string name, double v, string unit) => new() { ["name"] = name, ["v"] = v, ["unit"] = unit, ["st"] = "прикидка" };

    static BalanceData Tables()
    {
        var r = BalanceLoader.Load(n =>
        {
            string text = Repo.ReadBalance(n);
            if (n == "buildings")
            {
                var bs = JsonNode.Parse(text)!;
                TestWorld.Plain(bs); // двери посередине, обводов нет — тесты держат тропы и встречи, а не числа физики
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
            root["meet"] = new JsonObject
            {
                ["stage"] = "1", ["ref"] = "механика 13.5",
                ["abreast_from"] = P("двое проходят плечом от ширины", 1.2, "м"),
                ["yield_ticks"] = P("уступка", Yield, "тик"),
                ["yield_loaded_ticks"] = P("уступка с ношей перед ношей", 22, "тик"),
                ["yield_wear"] = P("шаг в обочину — лишняя натоптанность", 1, "проход"),
            };
            return root.ToJsonString();
        });
        return r.Data ?? throw new InvalidOperationException("таблицы со встречами не загрузились: " + string.Join("; ", r.Errors.Select(e => $"{e.Path}: {e.Text}")));
    }

    /// <summary>
    /// Луг с тропой по ряду 10 (x 1–toX) в passes проходов; water — ряд воды под или над тропой (0 — нет); edit — правка
    /// карты до начала партии (покрытие, деревья, вода), season — время года.
    /// </summary>
    static Game Trail(int passes, int water = 0, Action<MapData>? edit = null, Season season = Season.Summer, int toX = 22)
    {
        var m = new MapData(32) { StartX = 24, StartY = 24 };
        Array.Fill(m.Height, (short)100);
        if (water != 0)
            for (int x = 0; x < 32; x++) m.LandLayer[m.Index(x, Row + water)] = (byte)Land.Water;
        edit?.Invoke(m);
        var g = Game.New(T, new Settings(1, 32, season), m);
        for (int x = 1; x <= toX; x++) g.W.Map.Wear[g.W.Map.Index(x, Row)] = passes * 1000;
        g.Advance(g.Clock.HourTicks + 1); // ступени по натоптанности
        g.DrainEvents();
        return g;
    }

    /// <summary>Двое: первый (меньший номер) — с запада, второй — с востока; кто не идёт — стоит в стороне от тропы.</summary>
    static (Resident A, Resident B) Pair(Game g, int ax, int bx)
    {
        var (a, b) = (g.W.Residents[0], g.W.Residents[1]);
        Assert.True(a.Id < b.Id, "первый в списке — меньший номер");
        (a.X, a.Y) = (ax, Row);
        (b.X, b.Y) = (bx, Row);
        return (a, b);
    }

    sealed record Run(int ArriveA, int ArriveB, List<(long Tick, GameEvent E)> Events);

    /// <summary>Пустить a к (toA, ряд) и b к (toB, ряд) — b через delayB тиков; −1 — не пускать. Тики до прихода и события с тиком.</summary>
    static Run Go(Game g, Resident a, int toA, Resident b, int toB, int delayB = 0)
    {
        if (toA >= 0) Assert.True(g.Submit($"cheat walk {a.Id} {toA} {Row}").Ok, "первый идёт");
        var events = new List<(long, GameEvent)>();
        int ta = toA < 0 ? 0 : -1, tb = toB < 0 ? 0 : -1;
        for (int t = 1; t <= 3000 && (ta < 0 || tb < 0); t++)
        {
            if (toB >= 0 && t == delayB + 1) Assert.True(g.Submit($"cheat walk {b.Id} {toB} {Row}").Ok, "второй идёт");
            long tick = g.W.Tick;
            g.Tick();
            foreach (var e in g.DrainEvents()) events.Add((tick, e));
            if (ta < 0 && (a.X, a.Y) == (toA, Row)) ta = t;
            if (tb < 0 && t > delayB && (b.X, b.Y) == (toB, Row)) tb = t;
        }
        return new Run(ta, tb, events);
    }

    static List<(long Tick, GameEvent E)> Of(Run r, string kind) => r.Events.Where(x => x.E.Kind == kind).ToList();

    [Probe("встречные: уступка")]
    [Test("13.5")]
    public static void Narrow_trail_one_stands_exactly_yield_ticks_and_the_other_does_not_stop()
    {
        // 17 клеток между ними: сходятся соседями, лицом к лицу, и встречаются на шаге
        var alone = Trail(60);
        var (a0, b0) = Pair(alone, 2, 19);
        int soloA = Go(alone, a0, 19, b0, -1).ArriveA;
        var alone2 = Trail(60);
        var (a1, b1) = Pair(alone2, 2, 19);
        int soloB = Go(alone2, a1, -1, b1, 2).ArriveB;
        var g = Trail(60);
        var (a, b) = Pair(g, 2, 19);
        var run = Go(g, a, 19, b, 2);
        Assert.Equal(soloA, run.ArriveA, "второй (меньший номер) идёт не сбавляя шага");
        Assert.Equal(soloB + Yield, run.ArriveB, "уступающий стоит ровно yield_ticks тиков");
        var y = Of(run, "уступил");
        Assert.Equal(1, y.Count, "одна уступка: " + string.Join("; ", run.Events.Select(x => $"{x.Tick} {x.E}")));
        Assert.Equal((b.Id, a.Id), (y[0].E.Id, y[0].E.Other), "уступает больший номер, второй — меньший");
        Assert.Equal(y[0].Tick, y[0].E.At, "тик уступки — в событии");
        Assert.Equal("вправо", y[0].E.Text, "справа от хода — луг");
        Assert.Equal(0, Of(run, "встреча плечом").Count, "на узкой тропе плечом не проходят");
        var soon = Of(run, "встреча скоро");
        Assert.Equal(1, soon.Count, "«встреча скоро» — один раз");
        Assert.Equal((b.Id, a.Id, "узко"), (soon[0].E.Id, soon[0].E.Other, soon[0].E.Text), "кто уступит, кто пройдёт, узко");
        Assert.Equal(y[0].Tick, soon[0].E.At, "предсказан тот самый тик уступки");
        Assert.Equal(y[0].Tick - Meet10, soon[0].Tick, "ровно за 10 тиков");
        Assert.Equal((y[0].E.X, y[0].E.Y), (soon[0].E.X, soon[0].E.Y), "и та клетка, где уступающий встанет");
    }

    const int Meet10 = 10;

    [Test("13.5")]
    public static void Yielding_adds_yield_wear_to_the_yielders_cell()
    {
        var g = Trail(60);
        var (a, b) = Pair(g, 2, 19);
        Assert.True(g.Submit($"cheat walk {a.Id} 19 {Row}").Ok, "первый");
        Assert.True(g.Submit($"cheat walk {b.Id} 2 {Row}").Ok, "второй");
        for (int t = 0; t < 2000; t++)
        {
            int cell = g.W.Map.Index(b.X, b.Y);
            int before = g.W.Map.Wear[cell];
            var (ax, ay) = (a.X, a.Y);
            g.Tick();
            if (g.DrainEvents().Any(e => e.Kind == "уступил"))
            {
                int passer = (a.X, a.Y) != (ax, ay) && g.W.Map.Index(a.X, a.Y) == cell ? 1000 : 0;
                Assert.Equal(before + 1000 + passer, g.W.Map.Wear[cell], "клетке уступающего +1 проход (шаг в обочину)");
                return;
            }
        }
        Assert.True(false, "уступки не было");
    }

    /// <summary>Тропа шире 1,2 м, но ещё не дорога: 200 проходов — около 1,4 м (ступень «тропа» — до 300).</summary>
    const int WideTrail = 200;

    [Probe("встречные: плечом")]
    [Test("13.5")]
    public static void Wide_trail_nobody_waits()
    {
        var alone = Trail(WideTrail);
        var (a0, b0) = Pair(alone, 2, 19);
        int soloA = Go(alone, a0, 19, b0, -1).ArriveA;
        var alone2 = Trail(WideTrail);
        var (a1, b1) = Pair(alone2, 2, 19);
        int soloB = Go(alone2, a1, -1, b1, 2).ArriveB;
        var g = Trail(WideTrail);
        Assert.True(g.TrackWidthCm(10, Row) >= 120, $"тропа шире 1,2 м: {g.TrackWidthCm(10, Row)} см");
        Assert.Equal(Surface.Path, (Surface)g.W.Map.SurfaceLayer[g.W.Map.Index(10, Row)], "и это тропа, не дорога");
        var (a, b) = Pair(g, 2, 19);
        var run = Go(g, a, 19, b, 2);
        Assert.Equal((soloA, soloB), (run.ArriveA, run.ArriveB), "никто не ждёт");
        Assert.Equal(0, Of(run, "уступил").Count, "никто не уступает");
        var abreast = Of(run, "встреча плечом");
        Assert.Equal(1, abreast.Count, "одна встреча плечом");
        Assert.Equal((b.Id, a.Id), (abreast[0].E.Id, abreast[0].E.Other), "оба названы");
        Assert.Equal("плечом", Of(run, "встреча скоро").Single().E.Text, "предсказание — «плечом»");
    }

    [Test("13.5")]
    public static void Abreast_is_told_whoever_steps_first()
    {
        // прежде «встреча плечом» терялась, если к шагу первым подходил больший номер
        foreach (var (delayA, delayB) in new[] { (0, 6), (6, 0) })
        {
            var g = Trail(WideTrail);
            var (a, b) = Pair(g, 2, 19);
            var events = new List<GameEvent>();
            for (int t = 1; t <= 1000; t++)
            {
                if (t == delayA + 1) g.Submit($"cheat walk {a.Id} 19 {Row}");
                if (t == delayB + 1) g.Submit($"cheat walk {b.Id} 2 {Row}");
                g.Tick();
                events.AddRange(g.DrainEvents());
            }
            Assert.Equal(1, events.Count(e => e.Kind == "встреча плечом"), $"задержки {delayA} и {delayB}: встреча плечом — одна");
        }
    }

    [Test("13.5")]
    public static void Abreast_from_counts_inclusive()
    {
        // ширина под обоими — ровно 120 см (165 проходов: 40 + 160 × 135 / 270): плечом; на проход меньше — 119 см, узко
        foreach (var (passes, kind) in new[] { (165, "встреча плечом"), (164, "уступил") })
        {
            var g = Trail(60);
            var (a, b) = Pair(g, 2, 19);
            Assert.True(g.Submit($"cheat walk {a.Id} 19 {Row}").Ok, "первый");
            Assert.True(g.Submit($"cheat walk {b.Id} 2 {Row}").Ok, "второй");
            var events = new List<GameEvent>();
            for (int t = 0; t < 2000 && !events.Any(e => e.Kind == "встреча скоро"); t++)
            {
                g.Tick();
                events.AddRange(g.DrainEvents());
            }
            Assert.True(g.W.Tick % g.Clock.HourTicks < g.Clock.HourTicks - 12, "до встречи часового распада не будет");
            for (int x = 1; x <= 22; x++) g.W.Map.Wear[g.W.Map.Index(x, Row)] = passes * 1000; // ступень — та же «тропа»
            for (int t = 0; t < 12; t++)
            {
                g.Tick();
                events.AddRange(g.DrainEvents());
            }
            var met = events.Where(e => e.Kind is "встреча плечом" or "уступил").ToList();
            Assert.Equal(kind, met.Single().Kind, $"{passes} проходов, {g.TrackWidthCm(met[0].X, met[0].Y)} см");
        }
    }

    [Test("13.5")]
    public static void Forecast_counts_the_wait_of_the_one_already_yielding()
    {
        // второй уступает первому; третий идёт за первым в 4 клетках — второй встретит его, ещё стоя в обочине или только
        // тронувшись: предсказание за 10 тиков должно знать, сколько ему ещё стоять
        var g = Trail(60);
        var (a, b) = Pair(g, 2, 19);
        var c = g.W.Residents[2];
        (c.X, c.Y) = (1, Row);
        Assert.True(g.Submit($"cheat walk {a.Id} 21 {Row}").Ok, "первый");
        Assert.True(g.Submit($"cheat walk {b.Id} 1 {Row}").Ok, "второй");
        var events = new List<(long Tick, GameEvent E)>();
        for (int t = 1; t <= 3000 && events.Count(x => x.E.Kind is "уступил" or "встреча плечом") < 2; t++)
        {
            if (t == 4 * 24) Assert.True(g.Submit($"cheat walk {c.Id} 21 {Row}").Ok, "третий — следом");
            long tick = g.W.Tick;
            g.Tick();
            foreach (var e in g.DrainEvents()) events.Add((tick, e));
        }
        var yields = events.Where(x => x.E.Kind == "уступил").ToList();
        Assert.Equal(2, yields.Count, "две уступки: " + string.Join("; ", events.Select(x => $"{x.Tick} {x.E}")));
        ForecastsCameTrue(events);
        var second = yields[1];
        var soon = events.Where(x => x.E.Kind == "встреча скоро" && x.E.At == second.Tick).ToList();
        Assert.Equal(1, soon.Count, "вторую встречу видно заранее, тик в тик: " + string.Join("; ", events.Select(x => $"{x.Tick} {x.E}")));
        Assert.Equal(second.Tick - Meet10, soon[0].Tick, "ровно за 10 тиков");
    }

    [Test("13.5")]
    public static void Single_file_passes_a_waiting_yielder_and_no_forecast_is_false()
    {
        // первый и третий идут на восток гуськом, третий — клеткой позже; второй уступает первому и ждёт, пока пройдут оба:
        // встреча одна, и ни одно «встреча скоро» не обещает встречи, которой не будет
        var g = Trail(60);
        var (a, b) = Pair(g, 2, 19);
        var c = g.W.Residents[2];
        (c.X, c.Y) = (1, Row);
        Assert.True(g.Submit($"cheat walk {a.Id} 21 {Row}").Ok, "первый");
        Assert.True(g.Submit($"cheat walk {b.Id} 1 {Row}").Ok, "второй");
        var events = new List<(long Tick, GameEvent E)>();
        bool cSent = false;
        for (int t = 1; t <= 3000 && ((a.X, a.Y) != (21, Row) || (b.X, b.Y) != (1, Row) || (c.X, c.Y) != (21, Row)); t++)
        {
            if (!cSent && (a.X, a.Y) == (2, Row))
            {
                Assert.True(g.Submit($"cheat walk {c.Id} 21 {Row}").Ok, "третий — следом, клеткой позже");
                cSent = true;
            }
            long tick = g.W.Tick;
            g.Tick();
            foreach (var e in g.DrainEvents()) events.Add((tick, e));
        }
        string all = string.Join("; ", events.Select(x => $"{x.Tick} {x.E}"));
        Assert.Equal(1, events.Count(x => x.E.Kind == "уступил"), "уступка одна — второй ждёт, пока пройдут оба: " + all);
        ForecastsCameTrue(events);
    }

    /// <summary>Каждое «встреча скоро» сбылось: в обещанный тик — встреча тех же двоих. Ложный прогноз запустил бы клип впустую.</summary>
    static void ForecastsCameTrue(List<(long Tick, GameEvent E)> events)
    {
        string all = string.Join("; ", events.Select(x => $"{x.Tick} {x.E}"));
        foreach (var (tick, e) in events.Where(x => x.E.Kind == "встреча скоро"))
            Assert.True(events.Any(x => x.E.Kind is "уступил" or "встреча плечом" && x.Tick == e.At && x.E.Id == e.Id && x.E.Other == e.Other),
                $"обещанная в {tick} встреча №{e.Id} и №{e.Other} в {e.At} — была: " + all);
    }

    [Test("13.5")]
    public static void Side_is_left_when_water_is_on_the_right()
    {
        // второй идёт на запад: справа от него север (ряд 9)
        foreach (var (water, side) in new[] { (-1, "влево"), (1, "вправо") })
        {
            var g = Trail(60, water);
            var (a, b) = Pair(g, 2, 19);
            var y = Of(Go(g, a, 19, b, 2), "уступил").Single();
            Assert.Equal(side, y.E.Text, water < 0 ? "вода справа — влево" : "вода слева — вправо");
        }
    }

    [Test("13.5")]
    public static void The_bigger_number_yields_whoever_steps_first()
    {
        foreach (var (delayA, delayB, what) in new[] { (0, 8, "первым к шагу — меньший номер"), (8, 0, "первым к шагу — больший номер") })
        {
            var g = Trail(60);
            var (a, b) = Pair(g, 2, 19);
            var events = new List<GameEvent>();
            for (int t = 1; t <= 1000; t++)
            {
                if (t == delayA + 1) g.Submit($"cheat walk {a.Id} 19 {Row}");
                if (t == delayB + 1) g.Submit($"cheat walk {b.Id} 2 {Row}");
                g.Tick();
                events.AddRange(g.DrainEvents());
            }
            var y = events.Single(e => e.Kind == "уступил");
            Assert.Equal(b.Id, y.Id, what + ": уступает больший номер");
        }
    }

    [Probe("встречные: сквозь не проходят")]
    [Test("13.5")]
    public static void Two_stepping_into_one_cell_from_both_sides_in_one_tick_meet()
    {
        // 18 клеток между ними: через клетку друг от друга оба входят в среднюю (11, 10) в один тик.
        // Прежде занятость строилась раз в начале тика — второй не видел первого и они расходились сквозь друг друга
        // Первому до клетки второго — целый шаг, больше yield_ticks: второй стоит, пока первый не прошёл, и уступает один раз
        var alone = Trail(60);
        var (a0, b0) = Pair(alone, 2, 20);
        int soloB = Go(alone, a0, -1, b0, 2).ArriveB;
        var g = Trail(60);
        var (a, b) = Pair(g, 2, 20);
        Assert.True(g.Submit($"cheat walk {a.Id} 20 {Row}").Ok, "первый");
        Assert.True(g.Submit($"cheat walk {b.Id} 2 {Row}").Ok, "второй");
        var events = new List<(long Tick, GameEvent E)>();
        long yieldAt = -1, passedAt = -1, movedAt = -1;
        int arriveB = -1;
        (int, int) stand = (0, 0);
        for (int t = 1; t <= 3000 && ((a.X, a.Y) != (20, Row) || arriveB < 0); t++)
        {
            long tick = g.W.Tick;
            var bWas = (b.X, b.Y);
            g.Tick();
            foreach (var e in g.DrainEvents()) events.Add((tick, e));
            if (yieldAt < 0 && events.Any(x => x.E.Kind == "уступил")) (yieldAt, stand) = (tick, (b.X, b.Y));
            if (yieldAt >= 0 && passedAt < 0 && (a.X, a.Y) == stand) passedAt = tick;
            if (yieldAt >= 0 && movedAt < 0 && (b.X, b.Y) != bWas) movedAt = tick;
            if (arriveB < 0 && (b.X, b.Y) == (2, Row)) arriveB = t;
        }
        Assert.Equal(1, events.Count(x => x.E.Kind == "уступил"), "встреча есть, и одна: " + string.Join("; ", events.Select(x => $"{x.Tick} {x.E}")));
        Assert.True(passedAt > yieldAt + Yield, $"первому до второго дольше уступки: прошёл в {passedAt}, уступка с {yieldAt}");
        Assert.True(movedAt > passedAt, $"второй тронулся ({movedAt}) только после того, как первый прошёл ({passedAt})");
        Assert.True(arriveB >= soloB + Yield, $"и пришёл не раньше, чем без встречи + yield_ticks: {arriveB} против {soloB} + {Yield}");
        var y = events.First(x => x.E.Kind == "уступил");
        var soon = events.Single(x => x.E.Kind == "встреча скоро");
        Assert.Equal(y.Tick, soon.E.At, "и эту встречу видно заранее");
        Assert.Equal((y.E.X, y.E.Y), (soon.E.X, soon.E.Y), "с той клеткой, где уступающий встанет: в предсказании меньший номер шагает первым, как в тике");
    }

    [Test("13.5")]
    public static void Meeting_known_later_than_10_ticks_comes_without_forecast()
    {
        // первый уже идёт; второго посылают навстречу, когда до встречи меньше 10 тиков
        var g = Trail(60);
        var (a, b) = Pair(g, 2, 11);
        Assert.True(g.Submit($"cheat walk {a.Id} 19 {Row}").Ok, "первый идёт");
        var events = new List<(long, GameEvent)>();
        bool sent = false;
        for (int t = 0; t < 2000 && events.All(x => x.Item2.Kind != "уступил"); t++)
        {
            long cost = Meetings_Cost(g, a);
            if (!sent && (a.X, a.Y) == (10, Row) && cost - a.Progress <= 5000)
            {
                Assert.True(g.Submit($"cheat walk {b.Id} 2 {Row}").Ok, "второй навстречу");
                sent = true;
            }
            long tick = g.W.Tick;
            g.Tick();
            foreach (var e in g.DrainEvents()) events.Add((tick, e));
        }
        Assert.True(sent, "второго послали");
        Assert.Equal(1, events.Count(x => x.Item2.Kind == "уступил"), "встреча — в её тик");
        Assert.Equal(0, events.Count(x => x.Item2.Kind == "встреча скоро"), "предсказания нет: путь дали позже, чем за 10 тиков");
    }

    /// <summary>Цена шага жителя в следующую клетку — по тем же числам, что у ядра (13.4): клетка тропы, прямой шаг.</summary>
    static long Meetings_Cost(Game g, Resident r) => r.PathAt < r.Path.Count ? (long)g.PathChoiceCost(r.X, r.Y, [r.Path[r.PathAt]], free: true) / 1000 : 0;

    [Test("вопрос 9")]
    public static void Save_in_the_middle_of_a_yield_gives_the_same_game()
    {
        var whole = Trail(60);
        var (wa, wb) = Pair(whole, 2, 19);
        var all = Go(whole, wa, 19, wb, 2);
        var g = Trail(60);
        var (a, b) = Pair(g, 2, 19);
        Assert.True(g.Submit($"cheat walk {a.Id} 19 {Row}").Ok, "первый");
        Assert.True(g.Submit($"cheat walk {b.Id} 2 {Row}").Ok, "второй");
        int t = 0;
        while (b.Hold == 0 && t++ < 2000) g.Tick();
        for (int k = 0; k < 5; k++) g.Tick();
        Assert.True(b.Hold is > 0 and < Yield, $"посреди уступки: стоять ещё {b.Hold}");
        var loaded = Game.Load(T, g.Save());
        Assert.Equal(g.Hash(), loaded.Hash(), "после загрузки — тот же хэш");
        var lb = loaded.FindResident(b.Id)!;
        Assert.Equal(b.Hold, lb.Hold, "уступка — в сохранении");
        var la = loaded.FindResident(a.Id)!;
        for (int k = 0; k < 3000 && ((la.X, la.Y) != (19, Row) || (lb.X, lb.Y) != (2, Row)); k++) loaded.Tick();
        for (int k = 0; k < 3000 && ((wa.X, wa.Y) != (19, Row) || (wb.X, wb.Y) != (2, Row)); k++) whole.Tick();
        Assert.True((la.X, la.Y, lb.X, lb.Y) == (19, Row, 2, Row), "после загрузки оба дошли");
        Assert.Equal(whole.W.Tick, loaded.W.Tick, "пришли в тот же тик");
        Assert.Equal(whole.Hash(), loaded.Hash(), "и та же игра");
        Assert.True(all.ArriveB > 0, "без сохранения тоже пришли");
    }

    [Test("вопрос 9")]
    public static void Broken_yield_in_a_save_is_named()
    {
        var g = Trail(60);
        var (a, b) = Pair(g, 2, 19);
        Assert.True(g.Submit($"cheat walk {a.Id} 19 {Row}").Ok, "первый");
        g.Tick();
        foreach (var (hold, path, what) in new[] { (-1, true, "меньше нуля"), (Yield + 1, true, "дольше yield_ticks"), (3, false, "стоит, а пути нет") })
        {
            var root = JsonNode.Parse(g.Save())!;
            var res = root["state"]!["residents"]!.AsArray().First(x => (int)x!["id"]! == (path ? a.Id : b.Id))!;
            res["hold"] = hold;
            var e = Assert.Throws<SaveException>(() => Game.Load(T, root.ToJsonString()), what);
            Assert.Contains("уступка", e.Message, what + ": отказ называет уступку");
        }
    }

    [Test("разведка 03: ноль выделений в тике")]
    public static void Walking_in_a_crowd_with_meetings_on_allocates_nothing()
    {
        // шестеро идут рядом в одну сторону — занятость и предсказание считают каждый тик, встреч нет
        var g = Trail(60);
        for (int k = 0; k < 6; k++)
        {
            var r = g.W.Residents[k];
            (r.X, r.Y) = (1 + k % 2, Row - 2 + k / 2 * 2);
            Assert.True(g.Submit($"cheat walk {r.Id} 30 {r.Y}").Ok, "идут на восток");
        }
        g.Advance(30);
        long before = GC.GetAllocatedBytesForCurrentThread();
        g.Advance(300);
        long bytes = GC.GetAllocatedBytesForCurrentThread() - before;
        Assert.True(g.W.Residents.Take(6).All(r => r.PathAt < r.Path.Count), "ещё идут");
        Assert.Equal(0L, bytes, "шаг с занятостью и предсказанием встреч ничего не выделяет");
    }
}
