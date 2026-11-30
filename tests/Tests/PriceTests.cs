using System.Text.Json.Nodes;
using Votchina.Core;
using Votchina.Core.Balance;
using Votchina.Core.Rules;
using Votchina.Tools.Stand;

namespace Votchina.Tests;

/// <summary>
/// 15.1 Цена от труда и проверки цен Д4, Д10. Сверяем устройство правила соотношениями,
/// а не сегодняшними ценами: геймдизайнер двигает часы рецептов, а правило должно держаться.
/// </summary>
public static class PriceTests
{
    static string Stand(string name) => File.ReadAllText(Path.Combine(Repo.Root, "stand", name + ".json"));

    static string Patch(string json, Action<JsonNode> act)
    {
        var root = JsonNode.Parse(json)!;
        act(root);
        return root.ToJsonString();
    }

    static BalanceData Data(string? file = null, Action<JsonNode>? act = null) =>
        BalanceLoader.Load(n => n == file && act is not null ? Patch(Repo.ReadBalance(n), act) : Repo.ReadBalance(n)).Data
        ?? throw new InvalidOperationException("таблицы не загрузились");

    static Layer0Result Run(string file, Action<JsonNode> act) =>
        Layer0.Run(n => n == file ? Patch(Repo.ReadBalance(n), act) : Repo.ReadBalance(n), Stand);

    static JsonNode Recipe(JsonNode root, string building, string recipe) =>
        root["buildings"]!.AsArray().First(x => (string?)x!["id"] == building)!["recipes"]!.AsArray().First(r => (string?)r!["id"] == recipe)!;

    static double K(IReadOnlyDictionary<string, Prices.Unit?> m, string good) => m[good]!.Value.Kuna.ToDouble();

    [Test("15.1")]
    public static void Price_15_1_joint_output_shares_hours_and_inputs()
    {
        var b = Data();
        var m = Prices.Market(b);
        // мясник: мясо и шкура делят поровну часы и скот; разница цены — только в носке (ноша мяса больше)
        var p = b.Trade.Prices;
        double carryGap = p.CarryHoursPerLoad.D / b.Good("hides")!.Carry.ToDouble() - p.CarryHoursPerLoad.D / b.Good("meat")!.Carry.ToDouble();
        Assert.Near(carryGap * p.HourKuna.D, K(m, "hides") - K(m, "meat"), 0.002, "шкура дороже мяса ровно на разницу носки");
    }

    [Test("15.1")]
    public static void Price_15_1_market_source_and_natural_mult()
    {
        var b = Data();
        Assert.Equal("butcher", Prices.MarketSource(b, "meat")?.Building.Id, "мясо идёт на рынок по мяснику — источнику зрелого города");
        Assert.Equal(Fx.One, Prices.Mult(b, b.Building("butcher")!, "meat"), "мясо мясника — не природное");
        Assert.Equal(b.Trade.Prices.NaturalMult.Value, Prices.Mult(b, b.Building("hunters")!, "meat"), "дичь охотников — природное");
        Assert.True(Prices.Market(b)["salt"] is null, "у привоза нет рецепта — нет и цены, а не ноль");
        Assert.True(Prices.Market(b)["famine"] is null, "голодная еда — рецепт с условием, это не источник цены");
    }

    [Test("15.1")]
    public static void Price_15_1_inputs_go_at_market_price()
    {
        var b = Data();
        var m = Prices.Market(b);
        var r = b.Building("carpentry")!.Recipes.First(x => x.Out.ContainsKey("plank"));
        var p = b.Trade.Prices;
        double units = r.Out["plank"].ToDouble();
        double expect = (r.Hours.ToDouble() / units + p.CarryHoursPerLoad.D / b.Good("plank")!.Carry.ToDouble()) * p.HourKuna.D
                        + r.In["log"].ToDouble() / units * K(m, "log");
        Assert.Near(expect, K(m, "plank"), 0.002, "тёс: свой труд плюс брёвна по цене рынка (с поправкой ×1,1)");
        var slow = Prices.Market(Data("buildings", root => Recipe(root, "woodcutters", "logs")["hours"] = 4));
        Assert.True(K(slow, "plank") > K(m, "plank"), "бревно дороже — тёс дороже");
    }

    [Test("15.1")]
    public static void Price_15_1_cycle_in_recipes_is_a_finding_not_a_hang()
    {
        var r = Run("buildings", root => Recipe(root, "woodcutters", "logs")["in"] = new JsonObject { ["plank"] = 1 });
        Assert.True(r.Findings.Any(f => f.Key == "Т0:price" && f.Verdict == Verdict.Miss), "круг «бревно ← тёс ← бревно» — находка Т0, а не зависание");
    }

    [Probe("Д4")]
    [Test("15.1")]
    public static void D4_anchor_catches_cheap_firewood()
    {
        var r = Run("buildings", root => Recipe(root, "cattle_yard", "raise")["hours"] = 80);
        Assert.Equal(Verdict.Miss, r.Findings.FirstOrDefault(f => f.Key == "Д4:cart_to_head")?.Verdict,
            "голова скота в десять раз дороже — воз дров против неё вчетверо дешевле, чем у Правды");
    }

    [Test("решение судьи 29.11: Д10 без пар молчал")]
    public static void D10_without_pairs_is_no_number()
    {
        var r = Run("trade", root =>
        {
            root["guests_buy"]!["goods"] = new JsonArray();
            root["guests_buy"]!["food_surplus"] = false;
        });
        Assert.Equal(Verdict.NoNumber, r.Findings.FirstOrDefault(f => f.Key == "Д10")?.Verdict, "гостям нечего продать — «нет числа», а не тишина и не «в норме»");
        Assert.Equal("гости не покупают ни одного товара", r.Findings.First(f => f.Key == "Д10").Text, "без «0 товаров»");
    }

    [Test("проверка ведущего 29.11: цена у гостей не посчиталась ни у одного товара — «нет числа» у товара, без общей второй")]
    public static void D10_open_prices_are_not_reported_twice()
    {
        var r = Run("trade", root =>
        {
            root["guests_buy"]!["goods"] = new JsonArray("honey"); // мёд — с вывозной надбавкой, а она открыта
            root["guests_buy"]!["food_surplus"] = false;
            root["prices"]!["export_mult"]!.AsObject().Remove("v");
        });
        Assert.Equal(Verdict.NoNumber, r.Findings.FirstOrDefault(f => f.Key == "Д10:honey")?.Verdict, "надбавка открыта — у мёда «нет числа»");
        Assert.True(r.Findings.All(f => f.Key != "Д10"), "общей «нет числа» сверху нет — она повторила бы то же число");
    }

    [Test("проверка ведущего 30.11: пар нет, у одного товара цена «нет числа» — общая молчала и про остальные")]
    public static void D10_partly_open_prices_keep_the_general_no_number()
    {
        string? none = Prices.Market(Data()).Where(kv => kv.Value is null).Select(kv => kv.Key).Order(StringComparer.Ordinal).FirstOrDefault();
        Assert.True(none is not null, "в таблицах нет товара без цены — подсадить его иначе");
        var r = Run("trade", root =>
        {
            root["guests_buy"]!["goods"] = new JsonArray("honey", none); // мёд — «нет числа» (надбавка открыта), второй — без цены
            root["guests_buy"]!["food_surplus"] = false;
            root["prices"]!["export_mult"]!.AsObject().Remove("v");
        });
        Assert.Equal(Verdict.NoNumber, r.Findings.FirstOrDefault(f => f.Key == "Д10:honey")?.Verdict, "у мёда своя «нет числа»");
        var all = r.Findings.FirstOrDefault(f => f.Key == "Д10");
        Assert.Equal(Verdict.NoNumber, all?.Verdict, $"у «{none}» своей находки нет — общая «нет числа» говорит и за него");
        Assert.Equal("гости покупают 2 товара: у 1 товара цена у гостей не посчиталась, у остальных нет цены у гостей и источника с трудом", all!.Text, "текст");
    }

    [Test("проверка ведущего 30.11: тексты Д10 без пар — падеж и оба случая")]
    public static void D10_no_pairs_texts()
    {
        foreach (var (goods, open, want) in new (int, int, string)[]
                 {
                     (0, 0, "гости не покупают ни одного товара"),
                     (1, 0, "гости покупают 1 товар, но ни у одного нет цены у гостей и источника с трудом"),
                     (5, 0, "гости покупают 5 товаров, но ни у одного нет цены у гостей и источника с трудом"),
                     (21, 0, "гости покупают 21 товар, но ни у одного нет цены у гостей и источника с трудом"),
                     (2, 1, "гости покупают 2 товара: у 1 товара цена у гостей не посчиталась, у остальных нет цены у гостей и источника с трудом"),
                     (5, 2, "гости покупают 5 товаров: у 2 товаров цена у гостей не посчиталась, у остальных нет цены у гостей и источника с трудом"),
                     (22, 21, "гости покупают 22 товара: у 21 товара цена у гостей не посчиталась, у остальных нет цены у гостей и источника с трудом"),
                 })
            Assert.Equal(want, Paper.NoPairs(goods, open), $"товаров {goods}, «нет числа» {open}");
    }

    [Test("проверка ведущего 30.11: «у каждого» — по итоговому списку гостей, а не по строке таблицы")]
    public static void D10_counts_the_final_guest_list()
    {
        var r = Run("trade", root =>
        {
            root["guests_buy"]!["goods"] = new JsonArray("honey", "honey"); // повтор: в итоговом списке мёд один
            root["guests_buy"]!["food_surplus"] = false;
            root["prices"]!["export_mult"]!.AsObject().Remove("v");
        });
        Assert.Equal(Verdict.NoNumber, r.Findings.FirstOrDefault(f => f.Key == "Д10:honey")?.Verdict, "у мёда своя «нет числа»");
        Assert.True(r.Findings.All(f => f.Key != "Д10"), "своя «нет числа» у каждого товара итогового списка — общей нет, хотя в строке таблицы мёд дважды");
    }

    [Probe("Д10")]
    [Test("15.1")]
    public static void D10_catches_a_money_pump()
    {
        var open = Layer0.Run(Repo.ReadBalance, Stand);
        Assert.Equal(Verdict.NoNumber, open.Findings.FirstOrDefault(f => f.Key == "Д10:honey")?.Verdict, "надбавка открыта — «нет числа», а не «в норме»");
        var r = Run("trade", root => root["prices"]!["export_mult"]!["v"] = 3);
        Assert.Equal(Verdict.Miss, r.Findings.FirstOrDefault(f => f.Key == "Д10:honey:beekeepers")?.Verdict,
            "мёд у гостей втрое дороже — час бортника приносит больше двух цен часа");
    }
}
