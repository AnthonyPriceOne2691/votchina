using System.Reflection;
using System.Text.Json.Nodes;
using Votchina.Core;
using Votchina.Core.Balance;
using Votchina.Core.Sim;

namespace Votchina.Tests;

/// <summary>Края ядра по находкам проверки 30.11: порча сохранения, закон 1 для кун, переполнения, границы чисел и случая.</summary>
public static class CoreEdgeTests
{
    static JsonNode SaveOf(Game g) => JsonNode.Parse(g.Save())!;

    [Probe("сохранение: учёт часа")]
    [Test("закон 1")]
    public static void Tampered_hour_ledger_is_a_save_error_not_a_crash_later()
    {
        var g = TestWorld.New();
        g.Submit("cheat give log 3");
        var root = SaveOf(g);
        root["stats"]!["settlements"]![0]!["hour_start"]!["log"] = 41;
        var e = Assert.Throws<SaveException>(() => Game.Load(TestWorld.B, root.ToJsonString()), "начало часа поправили руками");
        Assert.Contains("начало часа", e.Message);
        root = SaveOf(g);
        root["stats"]!["settlements"]![0]!["settlement"] = 7;
        Assert.Contains("поселения 7", Assert.Throws<SaveException>(() => Game.Load(TestWorld.B, root.ToJsonString()), "учёт чужого поселения").Message);
        root = SaveOf(g);
        root["stats"]!["settlements"]![0]!["hour"]![0]!["why"] = "Eaten";
        Assert.Throws<SaveException>(() => Game.Load(TestWorld.B, root.ToJsonString()), "приход записан как «съедено»");
        Assert.Equal(g.Hash(), Game.Load(TestWorld.B, g.Save()).Hash(), "честный файл грузится");
    }

    static string LoadError(JsonNode root, string what) =>
        Assert.Throws<SaveException>(() => Game.Load(TestWorld.B, root.ToJsonString()), what).Message;

    [Test("вопрос 9")]
    public static void Broken_map_size_is_a_save_error()
    {
        // 600 ловят и слои карты; 0, −5 и 100 000 — только сама проверка размера (вторая проверка 30.11)
        foreach (int size in new[] { 0, -5, 600, 100_000 })
        {
            var root = SaveOf(TestWorld.New());
            root["state"]!["map"]!["size"] = size;
            root["state"]!["settings"]!["size"] = size;
            root["head"]!["size"] = size;
            string e = LoadError(root, $"карта {size} клеток");
            Assert.Contains($"карта {size} клеток — бывает от", e, $"карта {size}: отказ называет размер");
        }
    }

    [Probe("сохранение: учёт часа")]
    [Test("закон 1")]
    public static void Settlement_ledger_is_there_once_for_each_settlement()
    {
        var g = TestWorld.New();
        g.Submit("cheat give log 3");
        var root = SaveOf(g);
        var list = root["stats"]!["settlements"]!.AsArray();
        list.Add(list[0]!.DeepClone());
        Assert.Contains("записан дважды", LoadError(root, "учёт поселения дважды"));
        root = SaveOf(g);
        root["stats"]!["settlements"]!.AsArray().Clear();
        Assert.Contains("не у всех", LoadError(root, "учёта нет"));
        foreach (int id in new[] { 0, -1, 7 })
        {
            root = SaveOf(g);
            root["stats"]!["settlements"]![0]!["settlement"] = id;
            Assert.Contains($"учёт поселения {id}: такого поселения нет", LoadError(root, $"учёт поселения {id}"));
        }
    }

    [Test("вопрос 9")]
    public static void Impossible_state_in_a_save_is_named_not_left_to_the_hash()
    {
        // хэш ловит любую правку, но файл с верным хэшем пишет и игра с ошибкой — тогда держат проверки (перебор 30.11)
        var g = TestWorld.New();
        g.Submit("cheat give log 3");
        foreach (var (what, edit, says) in new (string, Action<JsonNode>, string)[]
        {
            ("житель за картой", r => r["state"]!["residents"]![0]!["x"] = 999, "вне карты"),
            ("житель выше карты", r => r["state"]!["residents"]![0]!["y"] = -1, "вне карты"),
            ("выучка в минусе", r => r["state"]!["residents"]![0]!["training"] = -1, "выучка -1"),
            ("рыба в минусе", r => r["state"]!["map"]!["waters"]![0]!["fish"] = -1, "рыбы −1"),
            ("клеток водоёма меньше", r => r["state"]!["map"]!["waters"]![0]!["cells"] = 35, "записано клеток 35, а в слое воды 36"),
            ("амбар на краю", r => r["state"]!["buildings"]![0]!["cx"] = 100, "за край карты"),
            ("тик в минусе", r => r["state"]!["tick"] = -1, "тик -1"),
        })
        {
            var root = SaveOf(g);
            edit(root);
            Assert.Contains(says, LoadError(root, what), what);
        }
        var day = SaveOf(g);
        var row = day["stats"]!["settlements"]![0]!["day"]!.AsArray().First(x => (string?)x!["why"] == "Start")!;
        row["amount"] = -1;
        Assert.Contains("за сутки", LoadError(day, "стартовый запас за сутки с минусом"), "знак причины сверяется и в учёте за сутки");
    }

    [Probe("закон 1: куны")]
    [Test("закон 1")]
    public static void Probe_kuna_changed_past_the_ledger_breaks_law_1()
    {
        var g = TestWorld.New();
        var s = g.Settlement(1);
        typeof(Settlement).GetProperty(nameof(Settlement.Kuna))!.SetValue(s, s.Kuna + Fx.Of(7)); // семь кун из ниоткуда
        var e = Assert.Throws<LawBrokenException>(() => g.Advance(g.Clock.HourTicks + 1), "на границе часа");
        Assert.Equal(1, e.Law, "закон 1");
        Assert.Contains("куны", e.Message);
    }

    [Test("разведка 03: переполнение")]
    public static void Overflow_is_a_refusal_not_an_exception()
    {
        var g = TestWorld.New();
        string before = g.Hash();
        Assert.Equal("too_much", g.Submit("cheat give log 9223372036854775").Code, "чит на 9·10¹⁵ брёвен");
        Assert.Equal("bad_command", g.Submit("cheat give log 99999999999999999999").Code, "число не помещается");
        Assert.Equal("edge", g.Submit("build house 2000000000 -2000000000 359").Code, "середина за краем на 20 000 км");
        Assert.Equal(before, g.Hash(), "отказы ничего не поменяли");
        Assert.Throws<FormatException>(() => CommandScript.Run(g, "wait 9223372036854775807d"), "ожидание на 9·10¹⁸ суток");
        Assert.Throws<FormatException>(() => CommandScript.Run(g, "wait 1001d"), "больше 1000 суток за раз");
        var e = Assert.Throws<FormatException>(() => CommandScript.Run(g, "# проверка стенда\nwait 99999999999999999d"), "пример проверки стенда 30.11");
        Assert.Contains("строка 2", e.Message, "с номером строки, по-русски — не OverflowException");
        e = Assert.Throws<FormatException>(() => CommandScript.Run(g, "@9223372036854775807 cancel 1"), "команда через 9·10¹⁸ тиков");
        Assert.Contains("не дальше 1000 суток", e.Message, "у «@» тот же потолок, что у wait");
        Assert.Equal(before, g.Hash(), "отказы сценария тоже ничего не поменяли");
        foreach (string line in new[] { "wait 5", "@100 cancel 1" })
        {
            var o = g.Submit(line);
            Assert.Equal("bad_command", o.Code, line);
            Assert.Contains("строка сценария (файл команд или вход play", o.Text, $"«{line}» игре: подсказка, что это строка сценария и где она работает");
        }
        Assert.Contains("wait и @ — строки сценария (файл команд, вход play)", g.Submit("dance").Text, "и в общей подсказке");
        Assert.Equal("", CommandScript.Run(g, "cheat give log 1", hash: false).Hash, "шаг без хэша — для входа play");
        Assert.Equal(16, CommandScript.Run(g, "cheat give log 1").Hash.Length, "по умолчанию хэш есть");
    }

    [Test("вопрос 8")]
    public static void Fx_whole_refuses_a_fraction()
    {
        Assert.Equal(250L, Fx.Of(250).Whole, "250");
        Assert.Equal(-3, Fx.Of(-3).Whole32, "−3");
        var e = Assert.Throws<InvalidOperationException>(() => _ = Fx.FromDecimal(2.5m).Whole, "2,5 — не целое");
        Assert.Contains("2,5", e.Message);
        Assert.Throws<OverflowException>(() => _ = Fx.Of(3_000_000_000).Whole32, "3 млрд в int не влезают");
    }

    [Test]
    public static void Rng_range_reaches_both_ends_and_chance_edges_hold()
    {
        var r = Rng.Create(2, "test");
        bool lo = false, hi = false;
        for (int i = 0; i < 2000; i++)
        {
            int v = r.Range(1, 6);
            Assert.True(v is >= 1 and <= 6, $"кость: {v}");
            lo |= v == 1;
            hi |= v == 6;
        }
        Assert.True(lo && hi, "у кости выпадают и 1, и 6 — верхняя граница входит");
        Assert.Equal(5, r.Range(5, 5), "отрезок из одного числа");
        var m = Rng.Create(1, "map");
        int[] got = [m.Range(1, 6), m.Range(1, 6), m.Range(1, 6), m.Range(1, 6), m.Range(0, 99), m.Range(0, 99)];
        Assert.Equal(FrozenRange, string.Join(" ", got), "первые броски потока карты при зерне 1 записаны: от них зависят все карты");
        for (int i = 0; i < 10_000; i++)
        {
            Assert.False(r.Chance(Fx.Zero), "доля 0 — никогда");
            Assert.True(r.Chance(Fx.One), "доля 1 — всегда");
            Assert.False(r.ChancePct(Fx.Zero), "0 % — никогда");
            Assert.True(r.ChancePct(Fx.Of(100)), "100 % — всегда");
        }
    }

    const string FrozenRange = "4 2 3 6 78 95";

    [Test("§7.8")]
    public static void Famine_food_is_not_in_food_days()
    {
        var g = TestWorld.New();
        Fx? before = g.Observe().FoodDays;
        Assert.True(g.Submit("cheat give famine 100").Ok, "голодная еда в амбаре");
        Assert.Equal(before, g.Observe().FoodDays, "голодная еда — последнее средство, дни еды не растут (выбор геймдизайнера 29.11)");
        Assert.True(g.Submit("cheat give bread 10").Ok, "хлеб");
        Assert.True(g.Observe().FoodDays > before, "а хлеб — растут");
    }

    [Test("закон 5")]
    public static void World_rng_numbers_continue_after_load()
    {
        var a = TestWorld.New();
        for (int i = 0; i < 37; i++) a.W.Rng.NextU32(); // числа, вытянутые до сохранения
        var b = Game.Load(TestWorld.B, a.Save());
        for (int i = 0; i < 100; i++) Assert.Equal(a.W.Rng.NextU32(), b.W.Rng.NextU32(), "после загрузки поток мира продолжается с того же места");
    }

    [Probe("таблицы: место постройки")]
    [Test("§12")]
    public static void Unknown_place_in_buildings_is_a_load_error()
    {
        var r = BalanceLoader.Load(n => n == "buildings"
            ? Repo.ReadBalance(n).Replace("\"place\": \"у воды\"", "\"place\": \"у вод\"", StringComparison.Ordinal)
            : Repo.ReadBalance(n));
        Assert.False(r.Ok, "опечатка в месте постройки грузится молча — «у вод» стал бы «где угодно»");
        Assert.Contains("у вод", string.Join(" ", r.Errors.Select(e => e.Text)));
        Assert.True(BalanceLoader.LoadDir(Repo.Balance).Ok, "настоящие таблицы грузятся: места только «у воды» и «у леса»");
    }

    [Probe("сохранение: учёт часа")]
    [Test("закон 1")]
    public static void Kuna_row_and_yesterday_signs_are_checked_at_load()
    {
        var g = TestWorld.New();
        g.Advance(g.Clock.DayTicks + 1); // сутки закрыты: стартовый запас — в учёте «за вчера»
        var root = SaveOf(g);
        root["stats"]!["settlements"]![0]!["hour_start"]!["kuna"] = 41;
        Assert.Contains("kuna", LoadError(root, "казна на начало часа поправлена руками"), "строка кун — последняя, её тоже сверяют");
        root = SaveOf(g);
        var row = root["stats"]!["settlements"]![0]!["yesterday"]!.AsArray().First(x => (string?)x!["why"] == "Start")!;
        row["amount"] = -1;
        Assert.Contains("за вчера", LoadError(root, "стартовый запас за вчера с минусом"), "знак причины — и в учёте за вчера");
    }

    [Test("разведка 03: переполнение")]
    public static void Script_and_cheat_limits_hold_exactly_at_the_edge()
    {
        var g = TestWorld.New();
        long day = g.Clock.DayTicks;
        Assert.Contains("не дальше 1000 суток", Assert.Throws<FormatException>(() => CommandScript.Run(g, $"@{g.W.Tick + 1000 * day + 1} cancel 1"), "@ на тик дальше 1000 суток").Message);
        Assert.Throws<FormatException>(() => CommandScript.Run(g, "wait 1000d1"), "мусор после числа");
        var r = CommandScript.Run(g, $"@{g.W.Tick + 1000 * day} cheat give log 1");
        Assert.True(r.Lines[^1].Outcome is { Ok: true }, "ровно 1000 суток — можно");
        Assert.True(g.Submit("cheat give log 1000000").Ok, "чит ровно 1 000 000 — можно");
        Assert.Equal("too_much", g.Submit("cheat give log 1000000,001").Code, "на тысячную больше — нельзя");
    }
}
