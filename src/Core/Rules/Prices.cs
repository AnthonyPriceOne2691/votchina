using Votchina.Core.Balance;

namespace Votchina.Core.Rules;

/// <summary>
/// 15.1 Цена от труда, как в KaM Remake: цена = (часы труда + носка на ношу) × цена часа × поправка + сырьё.
/// Часы — на штуку товара. У совместного выхода (мясник: мясо и шкура; бортник: мёд и воск) часы и сырьё делятся
/// поровну на штуку; у огорода «по очереди» — на штуку своего овоща. Поправка множится только на труд, сырьё идёт по цене рынка.
/// На рынок товар идёт по источнику зрелого города — рецепту самого позднего этапа (мясо и шкура — по мяснику).
/// Вывозная надбавка — не цена товара, а цена у гостей (SaleKuna).
/// </summary>
public static class Prices
{
    /// <summary>Цена штуки в кунах и труд в ней: часы с ноской и трудом сырья.</summary>
    public readonly record struct Unit(Fx Kuna, Fx Hours);

    /// <summary>Источник товара с трудом: рецепт постройки или поле гумна (зерно).</summary>
    public sealed record Source(Building Building, Recipe? Recipe)
    {
        public string Stage => Recipe?.Stage is { } s ? Stages.Later(s, Building.Stage) : Building.Stage;
        public string Name => Recipe is null ? $"{Building.Name}, поле" : Building.Name;
    }

    /// <summary>
    /// Все источники товара с трудом работника. Рецепт с условием (в голод) и «за постройку» — не источник цены;
    /// у привоза, денег и товаров без рецепта источника нет — цены нет.
    /// </summary>
    public static List<Source> Sources(BalanceData b, string good)
    {
        var list = new List<Source>();
        foreach (var bl in b.AllBuildings)
        {
            if (bl.Field && good == Field.Crop) list.Add(new Source(bl, null));
            foreach (var r in bl.Recipes.Where(r => r.When is null && r.ByWorker && r.Out.ContainsKey(good)))
                list.Add(new Source(bl, r));
        }
        return list;
    }

    /// <summary>Источник цены на рынке: самый поздний этап, в равенстве — первый в таблице.</summary>
    public static Source? MarketSource(BalanceData b, string good)
    {
        Source? best = null;
        foreach (var s in Sources(b, good))
            if (best is null || Stages.Index(s.Stage) > Stages.Index(best.Stage)) best = s;
        return best;
    }

    /// <summary>Цены рынка без вывозной надбавки — по всем товарам таблицы; нет источника или сырья без цены — нет и цены.</summary>
    public static IReadOnlyDictionary<string, Unit?> Market(BalanceData b)
    {
        var memo = new Dictionary<string, Unit?>(StringComparer.Ordinal);
        var path = new HashSet<string>(StringComparer.Ordinal);
        Unit? Get(string good)
        {
            if (memo.TryGetValue(good, out var known)) return known;
            if (!path.Add(good)) throw new InvalidOperationException($"цена товара «{good}» зависит сама от себя: круг в рецептах");
            var src = MarketSource(b, good);
            var price = src is null ? null : From(b, src, good, Get);
            path.Remove(good);
            memo[good] = price;
            return price;
        }
        foreach (var g in b.AllGoods) Get(g.Id);
        return memo;
    }

    /// <summary>Цена и труд штуки товара от этого источника; сырьё — по цене рынка (market).</summary>
    public static Unit? From(BalanceData b, Source src, string good, Func<string, Unit?> market)
    {
        var p = b.Trade.Prices;
        Fx carry = p.CarryHoursPerLoad.Value / b.GoodOrThrow(good).Carry;
        Fx work, inKuna = Fx.Zero, inHours = Fx.Zero;
        if (src.Recipe is not { } r)
        {
            work = Field.LaborHours(b) / Field.NetYield(b, Fx.One); // поле: работа клина ÷ чистый урожай при плодородии 1
        }
        else
        {
            Fx units = r.Rotate ? r.Out[good] : r.Out.Values.Aggregate(Fx.Zero, (a, x) => a + x);
            work = r.Hours / units;
            foreach (var (g, n) in r.In.OrderBy(kv => kv.Key, StringComparer.Ordinal))
            {
                if (market(g) is not { } u) return null;
                inKuna += u.Kuna * n / units;
                inHours += u.Hours * n / units;
            }
        }
        return new Unit((work + carry) * p.HourKuna.Value * Mult(b, src.Building, good) + inKuna, work + carry + inHours);
    }

    /// <summary>Поправка на труд: природное, древесное, ценные овощи (механика §15.1).</summary>
    public static Fx Mult(BalanceData b, Building bl, string good)
    {
        var p = b.Trade.Prices;
        Fx m = Fx.One;
        if (p.NaturalFrom.Ids.Contains(bl.Id)) m *= p.NaturalMult.Value;
        if (p.WoodGoods.Ids.Contains(good)) m *= p.WoodMult.Value;
        if (p.ValuedVeg.Ids.Contains(good)) m *= p.VegValuedMult.Value;
        return m;
    }

    /// <summary>Цена у гостей: рынок × вывозная надбавка у вывозных товаров. Надбавка открыта — числа нет.</summary>
    public static Fx SaleKuna(BalanceData b, string good, Unit market) =>
        b.Trade.Prices.ExportGoods.Ids.Contains(good) ? market.Kuna * b.Trade.Prices.ExportMult.Value : market.Kuna;
}
