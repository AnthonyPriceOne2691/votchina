using Votchina.Core;
using Votchina.Core.Balance;
using Votchina.Core.Rules;

namespace Votchina.Tools.Stand;

/// <summary>
/// Бумажная модель: цены от труда (механика §15.1, правило — Core.Rules.Prices) и две проверки цен
/// из разведки 3 — 01, §6. Д4 — наши цены против «уроков» Правды; Д10 — «насос денег»: ни один товар
/// не приносит гостям больше нескольких цен часа за час вложенного труда. Пороги — stand/checks.json.
/// </summary>
public sealed partial class Paper
{
    void PricesM()
    {
        string st = b.Trade.Prices.Stage;
        IReadOnlyDictionary<string, Prices.Unit?>? market = null;
        Try("price", st, () => market = Prices.Market(b));
        if (market is null) return;
        foreach (var g in b.AllGoods)
        {
            if (market[g.Id] is not { } u) continue;
            var src = Prices.MarketSource(b, g.Id)!;
            Put($"price.{g.Id}", u.Kuna.D(), "куна", $"{g.Name}: цена на рынке", st,
                $"по источнику «{src.Name}»: (часы на штуку + носка) × цена часа × поправка {Ru.Num(Prices.Mult(b, src.Building, g.Id).D())} + сырьё; " +
                $"труда в штуке {Ru.Num(u.Hours.D())} ч (механика §15.1)");
        }
        Try("price.anchor", st, () => Anchor(market, st));
        PerHour(market, st);
    }

    /// <summary>Д4: воз дров к голове скота по нашим ценам, делённое на то же по «урокам» Правды.</summary>
    void Anchor(IReadOnlyDictionary<string, Prices.Unit?> market, string st)
    {
        var p = b.Trade.Prices;
        if (market.GetValueOrDefault("firewood") is not { } fw || market.GetValueOrDefault("livestock") is not { } head)
        {
            Findings.Add(new("Д4", "Д4:cart_to_head", Verdict.NoNumber, st, "воз дров к голове скота: не посчитать", "нет цены дров или скота — нет их рецепта"));
            return;
        }
        double ours = p.CartBundles.D * fw.Kuna.D() / head.Kuna.D();
        double pravda = p.AnchorFirewoodCart.D / p.AnchorPig.D;
        double ratio = ours / pravda;
        Put("price.anchor.cart_to_head", ratio, "раз", "воз дров к голове скота: наши цены против «уроков» Правды", st,
            $"({Ru.Num(p.CartBundles.D)} вязанок × {Ru.Num(fw.Kuna.D(), 3)} куны) ÷ {Ru.Num(head.Kuna.D(), 3)} куны = {Ru.Num(ours, 2)}; " +
            $"у Правды воз {Ru.Num(p.AnchorFirewoodCart.D)} ÷ свинья {Ru.Num(p.AnchorPig.D)} = {Ru.Num(pravda, 2)}");
        var band = rules.PriceAnchor;
        var v = BandChecks.Judge(ratio, ratio, band.Norm, band.Edge, EdgeRule.Whole);
        Findings.Add(new("Д4", "Д4:cart_to_head", v, st, $"воз дров к голове скота против Правды: {Ru.Num(ratio, 2)}",
            $"наши {Ru.Num(ours, 2)}, у Правды {Ru.Num(pravda, 2)}; норма {band.Norm.Show()} (stand/checks.json, price_anchor)",
            v == Verdict.Ok ? null : "цены от труда разошлись с «уроками» Правды больше, чем задано: смотреть часы рецептов дров и скота"));
    }

    /// <summary>
    /// Д10: что гости покупают — по каждому источнику товара: цена у гостей ÷ труд штуки от этого источника ÷ цена часа.
    /// Цена у гостей одна на товар (по рынку), а труд у источников разный: охотничье мясо продаётся по цене мясника.
    /// </summary>
    void PerHour(IReadOnlyDictionary<string, Prices.Unit?> market, string st)
    {
        var p = b.Trade.Prices;
        var gb = b.Trade.GuestsBuy;
        var goods = gb.Goods.Concat(gb.FoodSurplus ? b.AllGoods.Where(g => g.Nutrition is not null).Select(g => g.Id) : [])
            .Distinct(StringComparer.Ordinal).ToList();
        var band = rules.PricePerHour;
        int pairs = 0, off = 0, open = 0;
        (double V, string What) worst = (0, "");
        foreach (string g in goods)
        {
            if (market.GetValueOrDefault(g) is not { } m) continue; // цены нет — гостям не продать
            string name = b.Good(g)!.Name;
            double sale;
            try { sale = Prices.SaleKuna(b, g, m).D(); }
            catch (MissingNumberException e)
            {
                open++;
                Findings.Add(new("Д10", $"Д10:{g}", Verdict.NoNumber, st, $"{name}: цену у гостей не посчитать", $"нет числа: {e.ParamPath}"));
                continue;
            }
            foreach (var src in Prices.Sources(b, g))
            {
                if (Prices.From(b, src, g, x => market.GetValueOrDefault(x)) is not { } u) continue;
                double per = sale / u.Hours.D() / p.HourKuna.D;
                pairs++;
                Put($"price.per_hour.{g}.{src.Building.Id}", per, "раз", $"{name} ({src.Name}): цен часа за час труда у гостей", st,
                    $"цена у гостей {Ru.Num(sale, 3)} куны ÷ труд штуки {Ru.Num(u.Hours.D())} ч ÷ цена часа {Ru.Num(p.HourKuna.D)}");
                if (per > worst.V) worst = (per, $"{name} ({src.Name})");
                var v = BandChecks.Judge(per, per, band.Norm, band.Edge, EdgeRule.Whole);
                if (v == Verdict.Ok) continue;
                off++;
                Findings.Add(new("Д10", $"Д10:{g}:{src.Building.Id}", v, st, $"{name} ({src.Name}): {Ru.Num(per, 2)} цены часа за час труда",
                    $"норма {band.Norm.Show()} (stand/checks.json, price_per_hour)", "насос денег: продавать гостям выгоднее любого труда — смотреть надбавки и часы рецепта"));
            }
        }
        if (pairs == 0)
        {
            // Решение судьи 29.11: без единой пары проверка молчала, будто насосов нет; это «нет числа», а не «в норме».
            // Общую не пишем, только когда своя «нет числа» (Д10:товар) есть у каждого товара гостей: тогда она их повторила бы.
            // Проверка ведущего 30.11: у одного товара цена «нет числа», у остальных цены нет — без общей они молчали.
            if (open == 0 || open < goods.Count)
                Findings.Add(new("Д10", "Д10", Verdict.NoNumber, st, "насосы денег не проверить: нет ни одной пары «товар — источник»", NoPairs(goods.Count, open)));
        }
        else if (off == 0)
            Findings.Add(new("Д10", "Д10", Verdict.Ok, st, "насосов денег нет",
                $"пар «товар — источник» {pairs}; больше всех — {worst.What}: {Ru.Num(worst.V, 2)} цены часа за час, норма {band.Norm.Show()}"));
    }

    /// <summary>Почему у Д10 нет пар: сколько товаров берут гости и у скольких цена у гостей «нет числа».</summary>
    public static string NoPairs(int goods, int open) => (goods, open) switch
    {
        (0, _) => "гости не покупают ни одного товара",
        (_, 0) => $"гости покупают {RuWords.Count(goods, "товар", "товара", "товаров")}, но ни у одного нет цены у гостей и источника с трудом",
        _ => $"гости покупают {RuWords.Count(goods, "товар", "товара", "товаров")}: у {RuWords.Count(open, "товара", "товаров", "товаров")} " +
             "цена у гостей не посчиталась, у остальных нет цены у гостей и источника с трудом",
    };
}
