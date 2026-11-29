using System.Reflection;
using System.Runtime.CompilerServices;
using Votchina.Core;
using Votchina.Core.Maps;
using Votchina.Core.Sim;

namespace Votchina.Tests;

/// <summary>Мир партии: старт (§5), время (§1), учёт (законы 1, 2), команды с отказами (закон 6), стройка (14.1), сезон (закон 13).</summary>
public static class WorldTests
{
    [Test("§5")]
    public static void Start_7_people_barn_two_houses_and_season_stock()
    {
        var g = TestWorld.New(Season.Summer);
        var b = TestWorld.B;
        Assert.Equal(2, g.W.Residents.Count(r => r.Role == "builder"), "строителей двое");
        Assert.Equal(5, g.W.Residents.Count(r => r.Role == "carrier"), "носильщиков пятеро");
        Assert.Equal(1, g.W.Buildings.Count(x => x.Type == "barn" && x.Built), "амбар");
        Assert.Equal(2, g.W.Buildings.Count(x => x.Type == "house" && x.Built), "две избы");
        Assert.True(g.W.Residents.All(r => r.House != 0), "все семеро живут в избах (8 мест)");
        var s = g.Observe();
        foreach (var (id, ps) in b.Start.Stock.Goods)
        {
            Fx want = ps[Season.Summer];
            Fx have = s.Stock.FirstOrDefault(x => x.Good == id)?.Amount ?? Fx.Zero;
            Assert.Equal(want, have, $"летний стартовый запас «{id}»");
        }
        Assert.Equal(b.Start.Money.Kuna.Value, s.Kuna, "казна на старте");
        int r = b.Map.Honest.StartClearingCells.Value.Whole32;
        foreach (var x in g.W.Buildings)
            Assert.True(MapData.Dist2(x.X, x.Y, g.W.Map.StartX, g.W.Map.StartY) <= r * r, $"{x.Type} №{x.Id} на поляне старта");
        Assert.True(g.Observe().FoodDays is { } d && d > Fx.Of(10), $"дни еды считаются: {g.Observe().FoodDays}");
    }

    [Test("§1")]
    public static void Start_at_dawn_and_clock_counts_hours_and_days()
    {
        var g = TestWorld.New(Season.Summer);
        Assert.Equal("сутки 1, 05:00", g.Clock.Show(g.W.Tick), "партия начинается на рассвете (летом в 5)");
        Assert.True(g.Observe().Light, "на рассвете светло");
        g.Advance(g.Clock.HourTicks * 16L);
        Assert.Equal("сутки 1, 21:00", g.Clock.Show(g.W.Tick), "через 16 часов");
        Assert.False(g.Observe().Light, "в 21 летом темно");
        g.Advance(g.Clock.HourTicks * 3L + g.Clock.HourTicks / 2);
        Assert.Equal("сутки 2, 00:30", g.Clock.Show(g.W.Tick), "полночь — новые сутки");
        Assert.Equal(6000, g.Clock.DayTicks, "сутки — 6000 тиков (10 минут на ×1)");
        var w = TestWorld.New(Season.Winter);
        Assert.Equal("сутки 1, 09:00", w.Clock.Show(w.W.Tick), "зимой светает в 9");
    }

    [Test("закон 1")]
    public static void Ledger_balances_every_hour()
    {
        var g = TestWorld.New();
        for (int h = 0; h < 30; h++)
        {
            Assert.True(g.Submit("cheat give log 3").Ok, "чит: брёвна");
            Assert.True(g.Submit("cheat take bread 0,5").Ok, "чит: хлеб");
            g.Advance(g.Clock.HourTicks);
        }
        Assert.Equal(Fx.Of(40 + 90), g.Observe().Stock.First(x => x.Good == "log").Amount, "брёвна: 40 + 30 × 3");
    }

    [Probe("закон 1")]
    [Test("закон 1")]
    public static void Probe_stock_changed_past_the_ledger_breaks_law_1()
    {
        var g = TestWorld.New();
        var barn = g.W.Buildings.First(x => x.Stock is not null);
        var raw = (long[])typeof(Inventory).GetField("raw", BindingFlags.NonPublic | BindingFlags.Instance)!.GetValue(barn.Stock)!;
        raw[g.Good("bread")] += 1000; // мера хлеба из ниоткуда — мимо учёта
        var e = Assert.Throws<LawBrokenException>(() => g.Advance(g.Clock.HourTicks + 1), "на границе часа (событие часа — в первом тике часа)");
        Assert.Equal(1, e.Law, "закон 1");
        Assert.Contains("bread", e.Message);
    }

    [Probe("закон 2")]
    [Test("закон 2")]
    public static void Ledger_never_goes_below_zero()
    {
        var g = TestWorld.New();
        var barn = g.W.Buildings.First(x => x.Stock is not null);
        var e = Assert.Throws<LawBrokenException>(() => Ledger.Take(g, barn, g.Good("plank"), Fx.Of(11), Why.Used), "тёса 10, забрать 11");
        Assert.Equal(2, e.Law, "закон 2");
        Assert.Throws<LawBrokenException>(() => Ledger.Kuna(g, g.Settlement(1), Fx.Of(-51), Why.Wage), "казна 50, расход 51");
        Assert.Throws<LawBrokenException>(() => Ledger.Add(g, barn, 0, Fx.One, Why.Eaten), "«съедено» — это расход, не приход");
        var o = g.Submit("cheat take plank 11");
        Assert.Equal("not_enough", o.Code, "игроку — отказ команды, а не исключение");
    }

    [Test("закон 6")]
    public static void Refused_commands_change_nothing()
    {
        var g = TestWorld.New();
        g.Submit("build house 16 26");
        string before = g.Hash();
        (string Cmd, string Code)[] cases =
        [
            ("build terem 10 10", "unknown_building"), ("build posadnik 10 10", "not_buildable"), ("build torg 10 10", "upgrade_only"),
            ("build torzhok 10 10", "needs_houses"), ("build house 31 10", "out_of_map"), ("build house -1 10", "out_of_map"),
            ("build house 2 2", "water"), ("build house 1 27", "bog"), ("build house 8 29", "stone"), ("build house 13 20", "tree"),
            ("build house 16 26", "occupied"), ("build fishery 14 2", "not_near_water"), ("build hunters 6 10", "not_near_forest"),
            ("cancel 999", "unknown_id"), ("cancel 1", "built"), ("cheat give gold 5", "unknown_good"), ("cheat take bread 999", "not_enough"),
            ("cheat give log 0", "bad_amount"), ("sing a song", "bad_command"), ("build house x 3", "bad_command"),
            ("build house 10 10 4", "bad_rotation"), ("build barn 29 10 1", "tree"),
        ];
        foreach (var (cmd, code) in cases)
        {
            var o = g.Submit(cmd);
            Assert.False(o.Ok, $"«{cmd}» выполнилась");
            Assert.Equal(code, o.Code, $"код отказа «{cmd}» ({o.Text})");
            Assert.Equal(before, g.Hash(), $"отказ «{cmd}» поменял состояние");
        }
        Assert.Equal(cases.Length, g.DrainEvents().Count(e => e.Kind == "refused"), "каждый отказ — событие для показа");
        Assert.True(g.Submit("build house 10 10").Ok, "годное место");
        Assert.True(g.Hash() != before, "выполненная команда хэш меняет — сравнение не пустое");
    }

    [Test("14.1")]
    public static void Rule_14_1_no_building_on_trees_and_sites_can_be_cancelled()
    {
        var g = TestWorld.New();
        Assert.Equal("tree", g.Submit("build house 12 19").Code, "угол избы на сосне (13, 20)");
        g.DrainEvents();
        var ok = g.Submit("build house 10 10");
        Assert.True(ok.Ok && ok.Id > 0, ok.Text);
        var site = g.FindBuilding(ok.Id)!;
        Assert.False(site.Built, "это стройка, а не готовая изба");
        Assert.Equal("site_placed", g.DrainEvents().Single().Kind, "показу — «стройка заложена»");
        Assert.True(g.Submit($"cancel {ok.Id}").Ok, "стройку снимаем");
        Assert.True(g.FindBuilding(ok.Id) is null, "стройки нет");
        Assert.Equal("unknown_id", g.Submit($"cancel {ok.Id}").Code, "второй раз — нечего снимать");
    }

    [Test("решение владельца 29.11: поворот")]
    public static void Building_can_be_turned_when_placed()
    {
        var g = TestWorld.New();
        var o = g.Submit("build barn 10 6 1");
        Assert.True(o.Ok, o.Text);
        var barn = g.FindBuilding(o.Id)!;
        Assert.Equal((2, 3), (barn.W, barn.H), "амбар 3×2 на четверть оборота — 2×3");
        Assert.Equal((9, 7), barn.Entry, "вход повёрнутого на четверть — с запада, посередине стороны");
        Assert.Equal((11, 12), g.FindBuilding(g.Submit("build house 10 10").Id)!.Entry, "без поворота — снизу, посередине");
        var b = Game.Load(TestWorld.B, g.Save());
        Assert.Equal(1, b.FindBuilding(o.Id)!.Rot, "поворот сохраняется");
    }

    [Test("выбор геймдизайнера 29.11: вход")]
    public static void Entry_cell_must_be_dry_and_free()
    {
        var g = TestWorld.New();
        Assert.Equal("entry_blocked", g.Submit("build house 1 6 2").Code, "вход на север, а там озеро");
        var site = g.Submit("build house 10 10");
        Assert.True(site.Ok, site.Text);
        var (ex, ey) = g.FindBuilding(site.Id)!.Entry;
        Assert.Equal("blocks_entry", g.Submit($"build house {ex} {ey}").Code, "новая изба закрыла бы вход старой");
        Assert.Equal("entry_blocked", g.Submit("build house 10 8").Code, "вход (11, 10) упёрся бы в стройку 10 10");
        foreach (var b in g.W.Buildings.Where(x => x.Built))
            Assert.True(g.W.Map.Walkable(b.Entry.X, b.Entry.Y), $"у постройки старта №{b.Id} перед входом суша");
    }

    /// <summary>Тестовая карта с карманом луга x 4–7, y 12–16 в кольце воды; open — проход в две клетки на восток (8, 14–15).</summary>
    static Game Pocket(bool open)
    {
        var m = TestWorld.Map();
        for (int y = 11; y <= 17; y++)
            for (int x = 3; x <= 8; x++)
            {
                bool ring = x == 3 || x == 8 || y == 11 || y == 17;
                bool gap = open && x == 8 && y is 14 or 15;
                int i = m.Index(x, y);
                m.LandLayer[i] = (byte)(ring && !gap ? Land.Water : Land.Meadow);
                m.WaterLayer[i] = (byte)(ring && !gap ? 1 : 0);
            }
        return Game.New(TestWorld.B, new Settings(1, 32, Season.Summer), m);
    }

    [Test("14.5")]
    public static void Rule_14_5_entry_reachable_and_nobody_locked_in()
    {
        Assert.Equal("unreachable", Pocket(open: false).Submit("build house 5 12").Code, "изба в кармане за водой: до входа не дойти от амбара");
        var g = Pocket(open: true);
        Assert.True(g.Submit("build house 5 12").Ok, "через проход дойти можно");
        string before = g.Hash();
        var o = g.Submit("build house 8 14");
        Assert.Equal("locks_entry", o.Code, "изба в проходе заперла бы избу в кармане: " + o.Text);
        Assert.Equal(before, g.Hash(), "отказ ничего не меняет");
        Assert.True(g.Submit("build house 9 12").Ok, "рядом с проходом, не закрывая его, — можно");
    }

    [Test("§12")]
    public static void Near_water_and_near_forest()
    {
        var g = TestWorld.New();
        Assert.True(g.Submit("build fishery 6 2").Ok, "рыбаки у озера: клетка (5, 2) — вода с рыбой");
        Assert.Equal("not_near_water", g.Submit("build fishery 6 6").Code, "только углом к воде — не у воды");
        Assert.True(g.Submit("build hunters 17 4").Ok, "охотники у ельника: деревьев в радиусе 10 больше 40");
        Assert.Equal("not_near_forest", g.Submit("build foragers 7 12").Code, "собиратели в чистом поле");
    }

    [Test("закон 13")]
    public static void Season_is_fixed_for_the_whole_game()
    {
        var setter = typeof(World).GetProperty(nameof(World.Settings))!.SetMethod!;
        Assert.True(setter.ReturnParameter.GetRequiredCustomModifiers().Contains(typeof(IsExternalInit)), "настройки партии задаются только при создании");
        Assert.True(typeof(Settings).GetProperty(nameof(Settings.Season))!.SetMethod!.ReturnParameter.GetRequiredCustomModifiers().Contains(typeof(IsExternalInit)),
            "сезон в настройках — только при создании");
        var g = TestWorld.New(Season.Autumn);
        g.Advance(g.Clock.DayTicks * 3L);
        Assert.Equal(Season.Autumn, g.W.Settings.Season, "через трое суток та же осень");
    }

    [Test]
    public static void Events_go_by_tick_then_by_number()
    {
        var q = new Agenda();
        var r = Rng.Create(4, "test");
        var all = new List<Ev>();
        for (int i = 1; i <= 500; i++)
        {
            var e = new Ev(r.Next(50), i, EvKind.Hour, i, 0);
            all.Add(e);
            q.Push(e);
        }
        var want = all.OrderBy(e => e.Tick).ThenBy(e => e.Seq).ToList();
        Assert.True(q.InOrder().SequenceEqual(want), "для сохранения — по порядку (тик, номер)");
        var got = new List<Ev>();
        for (long t = 0; t < 50; t++)
            while (q.TryPopDue(t, out var e)) got.Add(e);
        Assert.True(got.SequenceEqual(want), "срабатывают по (тик, номер): кто раньше поставлен в тот же тик — раньше");
        Assert.Equal(0, q.Count, "очередь пуста");
    }

    [Test]
    public static void Summary_reads_like_the_barn_book()
    {
        var g = TestWorld.New();
        string text = g.Observe().ToText();
        Assert.Contains("сутки 1, 05:00", text);
        Assert.Contains("строитель 2", text);
        Assert.Contains("носильщик 5", text);
        Assert.Contains("в избах 7 из 8 мест", text);
        Assert.Contains("казна: 50 кун", text);
    }
}

/// <summary>Скорость ядра (разведка 03): тик не выделяет память — сборка мусора не даёт рывков, а прогоны стенда не тормозят.</summary>
public static class TickBudgetTests
{
    static long Allocated(Action act)
    {
        long before = GC.GetAllocatedBytesForCurrentThread();
        act();
        return GC.GetAllocatedBytesForCurrentThread() - before;
    }

    [Test("разведка 03: ноль выделений в тике")]
    public static void Ticks_allocate_nothing()
    {
        var g = TestWorld.New();
        g.Advance(g.Clock.DayTicks); // прогрев: очередь и списки выросли до своего размера
        long bytes = Allocated(() => g.Advance(g.Clock.DayTicks * 3L));
        Assert.Equal(0L, bytes, "трое суток тиков — ноль байт");
    }

    [Probe("ядро: тик без выделений")]
    [Test("разведка 03: ноль выделений в тике")]
    public static void Probe_allocation_meter_sees_an_allocation()
    {
        byte[]? keep = null;
        Assert.True(Allocated(() => keep = new byte[1000]) >= 1000, "мера видит выделение");
        Assert.True(keep is not null, "выделение не выброшено компилятором");
    }
}
