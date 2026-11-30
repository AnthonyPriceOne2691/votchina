using Votchina.Core;
using Votchina.Core.Balance;

namespace Votchina.Tools.Stand;

/// <summary>Источник или сток товара с этапом, с которого он работает.</summary>
public sealed record Flow(string Good, string Stage, string What, bool Renewable = true, bool Trade = false);

/// <summary>Слой 0, семейство Б: достижимость, выход из нуля, источник и сток, нужна ли постройка.</summary>
public static class ChainChecks
{
    /// <summary>lv — уровни находок из stand/checks.json; null — файл не прочитан, у таких находок «нет числа».</summary>
    public static List<Finding> Run(BalanceData b, Levels? lv)
    {
        var f = new List<Finding>();
        (List<Flow> Sources, List<Flow> Sinks)? flows = null;
        Steps.Run(f, "Б", "потоки", () => flows = Flows(b));
        if (flows is not { } fl) return f; // без потоков дальше считать нечего — сбой уже в отчёте
        Steps.Run(f, "Б", "источники и стоки", () => SourceSink(b, fl.Sources, fl.Sinks, lv, f));
        Steps.Run(f, "Б", "достижимость", () => Reachable(b, f));
        Steps.Run(f, "Б", "выход из нуля", () => Bootstrap(b, fl.Sources, f));
        Steps.Run(f, "Б", "нужность", () => Needed(b, fl.Sinks, f));
        Steps.Run(f, "Б", "сезоны", () => SeasonUse(b, lv, f));
        Steps.Run(f, "Б", "торг", () => TradeLists(b, lv, f));
        return f;
    }

    static string RecipeStage(Building bl, Recipe r) => r.Stage is { } s ? Stages.Later(s, bl.Stage) : bl.Stage;

    /// <summary>Все источники и стоки товаров по правилам механики.</summary>
    public static (List<Flow> Sources, List<Flow> Sinks) Flows(BalanceData b)
    {
        var src = new List<Flow>();
        var snk = new List<Flow>();
        StockSources(b, src);
        foreach (var bl in b.AllBuildings) BuildingFlows(b, bl, src, snk);
        RuleSinks(b, snk);
        TradeFlows(b, src, snk);
        return (src, snk);
    }

    static void StockSources(BalanceData b, List<Flow> src)
    {
        foreach (var (id, ps) in b.Start.Stock.Goods)
            if (Seasons.All.Any(s => ps.Get(s) is { Raw: > 0 }))
                src.Add(new(id, Stages.Later(b.Good(id)?.Stage ?? "0а", ps.EffectiveStage), "стартовый запас", Renewable: false));
    }

    static void BuildingFlows(BalanceData b, Building bl, List<Flow> src, List<Flow> snk)
    {
        foreach (string g in bl.Cost.Keys) snk.Add(new(g, bl.Stage, $"стройка: {bl.Name}"));
        foreach (string g in bl.Upkeep.Keys) snk.Add(new(g, bl.Stage, $"расход: {bl.Name}"));
        if (bl.Field)
        {
            src.Add(new("grain", bl.Stage, $"поле: {bl.Name}"));
            snk.Add(new("grain", b.Farming.Field.Stage, "семена"));
        }
        foreach (var r in bl.Recipes)
        {
            string rs = RecipeStage(bl, r);
            foreach (string g in r.Out.Keys) src.Add(new(g, rs, bl.Name));
            foreach (string g in r.In.Keys) snk.Add(new(g, rs, bl.Name));
        }
    }

    /// <summary>Стоки по правилам людей: едят, топят, лечат, мостят, вооружают.</summary>
    static void RuleSinks(BalanceData b, List<Flow> snk)
    {
        foreach (var g in b.AllGoods.Where(g => g.Nutrition is not null))
            snk.Add(new(g.Id, Stages.Later(g.Stage, b.People.Hunger.Stage), "едят"));
        var fw = b.Seasons.People.FirewoodPerHouse;
        if (Seasons.All.Any(s => fw.Get(s) is { Raw: > 0 }))
            snk.Add(new("firewood", fw.EffectiveStage, "топят избы"));
        snk.Add(new("herbs", b.People.Healer.Stage, "лечение"));
        snk.Add(new("plank", b.Buildings.Construction.RoadPavedPlanks.EffectiveStage, "мостовые"));
        string war = b.Role("warrior")?.Stage ?? "6";
        foreach (var g in b.AllGoods.Where(g => g.Equipment))
            snk.Add(new(g.Id, Stages.Later(g.Stage, war), "снаряжение воинов"));
    }

    /// <summary>
    /// Торг с гостями. Гости продают и покупают товар с позднейшего из двух этапов — ступени торга и самого товара
    /// (заявка геймдизайнера 30.11, своё): оружие и броня в списке ступени этапа 4 приходят с этапа 6, к воинам, а не
    /// «копятся без пользы» два этапа. Так — у всех потоков гостей, как уже было у излишков еды.
    /// </summary>
    static void TradeFlows(BalanceData b, List<Flow> src, List<Flow> snk)
    {
        string tradeStage = b.Trade.GuestsBuy.Stage;
        string With(string stage, string good) => Stages.Later(stage, b.Good(good)?.Stage ?? stage);
        foreach (var lv in b.Trade.Levels)
        {
            string ls = lv.Stage ?? b.Building(lv.Building)?.Stage ?? tradeStage;
            foreach (string g in lv.Sells) src.Add(new(g, With(ls, g), $"гости ({b.Building(lv.Building)?.Name})", Trade: true));
        }
        foreach (string g in b.Trade.Always.Goods) src.Add(new(g, With(b.Trade.Always.Stage, g), "гости, всегда", Trade: true));
        if (b.Trade.Veg.SellsMissing)
            foreach (string g in Seasons.All.SelectMany(s => b.Seasons.GardenSet[s]).Distinct())
                src.Add(new(g, With(b.Trade.Veg.Stage, g), "гости: овощи не из набора", Trade: true));
        foreach (string g in b.Trade.GuestsBuy.Goods) snk.Add(new(g, With(tradeStage, g), "продажа гостям", Trade: true));
        if (b.Trade.GuestsBuy.FoodSurplus)
            foreach (var g in b.AllGoods.Where(g => g.Nutrition is not null))
                snk.Add(new(g.Id, With(tradeStage, g.Id), "продажа гостям (излишки еды)", Trade: true));
        // деньги: гости платят серебром, клады дают серебро
        src.Add(new("silver", With(tradeStage, "silver"), "гости платят серебром", Trade: true));
        src.Add(new("silver", b.Money.Treasure.Stage, "клады"));
    }

    // ---------- Б3. У товара есть источник и сток ----------

    static void SourceSink(BalanceData b, List<Flow> src, List<Flow> snk, Levels? lv, List<Finding> f)
    {
        foreach (var g in b.AllGoods)
        {
            var so = src.Where(x => x.Good == g.Id).ToList();
            var si = snk.Where(x => x.Good == g.Id).ToList();
            string Names(IEnumerable<Flow> fl) => string.Join("; ", fl.Select(x => $"{x.What} (эт. {x.Stage})").Distinct());

            if (so.Count == 0)
            {
                f.Add(new("Б3", $"Б3:nosource:{g.Id}", Verdict.Miss, g.Stage, $"товар «{g.Name}»: нет источника",
                    si.Count > 0 ? $"нужен для: {Names(si)}; взять негде" : "ни источника, ни применения"));
                continue;
            }
            if (si.Count == 0)
            {
                f.Add(new("Б3", $"Б3:nosink:{g.Id}", Verdict.Miss, Earliest(so), $"товар «{g.Name}»: нет применения",
                    $"появляется ({Names(so)}), но ни на что не идёт — копится без пользы"));
                continue;
            }
            string firstSrc = Earliest(so), firstSnk = Earliest(si);
            var renew = so.Where(x => x.Renewable).ToList();
            if (renew.Count == 0)
                f.Add(new("Б3", $"Б3:onlystart:{g.Id}", lv.Of(l => l.OnlyStart), g.Stage, $"{g.Name}: только стартовый запас", "своего источника нет: кончится — взять негде"));
            if (Stages.Index(firstSrc) < Stages.Index(firstSnk))
                f.Add(new("Б3", $"Б3:piles:{g.Id}", Verdict.Miss, firstSrc, $"товар «{g.Name}» копится без пользы с этапа {firstSrc} до этапа {firstSnk}",
                    $"источник: {Names(so.Where(x => x.Stage == firstSrc))}; первое применение: {Names(si.Where(x => x.Stage == firstSnk))}"));
            else if (Stages.Index(firstSnk) < Stages.Index(firstSrc))
                f.Add(new("Б3", $"Б3:early:{g.Id}", Verdict.Miss, firstSnk, $"{g.Name}: нужен с этапа {firstSnk}, а взять можно с {firstSrc}",
                    $"применение: {Names(si.Where(x => x.Stage == firstSnk))}"));
            if (si.All(x => x.Trade))
                f.Add(new("Б3", $"Б3:onlytrade:{g.Id}", Verdict.Info, firstSnk, $"{g.Name}: применение только продажа", Names(si)));
        }
    }

    static string Earliest(IEnumerable<Flow> fl) => fl.Select(x => x.Stage).MinBy(Stages.Index)!;

    // ---------- Б1. Всё можно построить от старта ----------

    static void Reachable(BalanceData b, List<Finding> f)
    {
        int before = f.Count;
        foreach (string stage in Stages.Order)
        {
            int si = Stages.Index(stage);
            bool Avail(string s) => Stages.Index(s) <= si;
            var have = new HashSet<string>(StringComparer.Ordinal);
            foreach (var (id, ps) in b.Start.Stock.Goods)
                if (Seasons.All.Any(s => ps.Get(s) is { Raw: > 0 })) have.Add(id);
            var (src, _) = Flows(b);
            foreach (var x in src.Where(x => x.Trade && Avail(x.Stage))) have.Add(x.Good);
            if (Avail(b.Money.Treasure.Stage)) have.Add("silver");

            var built = new HashSet<string>(StringComparer.Ordinal);
            bool grew = true;
            while (grew)
            {
                grew = false;
                foreach (var bl in b.AllBuildings.Where(x => Avail(x.Stage) && !built.Contains(x.Id)))
                {
                    if (!bl.Cost.Keys.All(have.Contains)) continue;
                    if (bl.UpgradeOf is { } up && !built.Contains(up)) continue;
                    built.Add(bl.Id);
                    grew = true;
                }
                foreach (var bl in b.AllBuildings.Where(x => built.Contains(x.Id)))
                {
                    if (bl.Field && have.Add("grain")) grew = true;
                    foreach (var r in bl.Recipes.Where(r => Avail(RecipeStage(bl, r)) && r.In.Keys.All(have.Contains)))
                        foreach (string g in r.Out.Keys)
                            if (have.Add(g)) grew = true;
                }
            }
            foreach (var bl in b.AllBuildings.Where(x => x.Stage == stage && !built.Contains(x.Id)))
            {
                var lack = bl.Cost.Keys.Where(g => !have.Contains(g)).Select(g => b.Good(g)?.Name ?? g);
                f.Add(new("Б1", $"Б1:{bl.Id}", Verdict.Miss, stage, $"{bl.Name} не построить на своём этапе",
                    $"не достать: {string.Join(", ", lack)}"));
            }
        }
        if (f.Count == before)
            f.Add(new("Б1", "Б1", Verdict.Ok, "0а", "всё строится от старта", "каждую постройку можно поставить на её этапе"));
    }

    // ---------- Б2. Выход из нуля ----------

    static void Bootstrap(BalanceData b, List<Flow> src, List<Finding> f)
    {
        var rules = b.Start.Bootstrap.Select(r => r.Good).ToHashSet(StringComparer.Ordinal);
        foreach (var bl in b.AllBuildings)
        {
            foreach (var r in bl.Recipes)
                foreach (string g in r.Out.Keys.Where(bl.Cost.ContainsKey))
                {
                    string rs = RecipeStage(bl, r);
                    bool other = src.Any(x => x.Good == g && x.Renewable && x.What != bl.Name && Stages.Index(x.Stage) <= Stages.Index(rs));
                    if (other || rules.Contains(g)) continue;
                    f.Add(new("Б2", $"Б2:{g}", Verdict.Miss, rs, $"{b.Good(g)?.Name}: цепочка нужна сама себе, правила выхода из нуля нет",
                        $"постройка «{bl.Name}» стоит товара «{b.Good(g)?.Name}» и сама его добывает. Потратил последнее на другое — добыть больше нечем, тупик (план, «Никаких тупиков»)",
                        "правило в start.json, bootstrap: например, постройка без этого материала или неприкосновенный запас"));
                }
            if (bl.Field)
            {
                bool other = src.Any(x => x.Good == "grain" && x.Renewable && !x.What.StartsWith("поле", StringComparison.Ordinal)
                                          && Stages.Index(x.Stage) <= Stages.Index(bl.Stage));
                if (!other && !rules.Contains("grain"))
                    f.Add(new("Б2", "Б2:grain", Verdict.Miss, bl.Stage, "зерно: первый сев только из запаса, правила выхода из нуля нет",
                        "семена поле оставляет само, но первые клинья сеют из стартового зерна. Смолол его всё — сеять нечем, гости зерно не продают: тупик",
                        "правило в start.json, bootstrap: например, гумно первым берёт семена на свои клинья, мельница — только сверх них"));
            }
        }
    }

    // ---------- Б4. Постройка нужна ----------

    static void Needed(BalanceData b, List<Flow> sinks, List<Finding> f)
    {
        var sinkGoods = sinks.Select(x => x.Good).ToHashSet(StringComparer.Ordinal);
        foreach (var bl in b.AllBuildings)
        {
            bool useful = bl.Effects.Length > 0 || bl.Field || bl.Recipes.Any(r => r.Kuna is not null || r.Out.Keys.Any(sinkGoods.Contains));
            if (!useful)
                f.Add(new("Б4", $"Б4:{bl.Id}", Verdict.Miss, bl.Stage, $"{bl.Name}: ни товара в дело, ни действия", "строить незачем"));
        }
    }

    /// <summary>Сезон карты не меняется (решено 29.11): постройка, у которой в сезоне всё по нулям, на такой карте бесполезна.</summary>
    static void SeasonUse(BalanceData b, Levels? lv, List<Finding> f)
    {
        foreach (var s in Seasons.All)
        {
            foreach (var bl in b.AllBuildings.Where(x => x.Effects.Length == 0))
            {
                bool any = bl.Field
                    ? b.Seasons.Nature.FieldGrowth.Get(s) is { Raw: > 0 }
                    : bl.Recipes.Any(r => r.Season is null || b.Seasons.Yield(r.Season)?.Get(s) is { Raw: > 0 });
                if (any || (bl.Recipes.Length == 0 && !bl.Field)) continue;
                string st = Stages.Later(bl.Stage, s.FirstStage());
                f.Add(new("Б4", $"Б4:season:{s.Key()}:{bl.Id}", lv.Of(l => l.SeasonIdle), st, $"{s.Ru()}: постройка «{bl.Name}» на такой карте ничего не даёт",
                    "сезон карты не меняется: прятать из меню стройки, дать другое дело или так и задумано?"));
            }
        }
    }

    /// <summary>Торговые списки согласны друг с другом.</summary>
    static void TradeLists(BalanceData b, Levels? lv, List<Finding> f)
    {
        var first = b.Trade.Levels.FirstOrDefault();
        if (first is null) return;
        foreach (string g in b.Trade.Always.Goods.Where(g => !first.Sells.Contains(g)))
            f.Add(new("Д0", $"Д0:always:{g}", lv.Of(l => l.AlwaysNotSold), b.Trade.Always.Stage,
                $"«{b.Good(g)?.Name} у гостей есть всегда», а торжок его не продаёт",
                $"механика §15: «соль и немного железа есть всегда», но в таблице ступеней железо — с торга. Что верно?"));
        var p = b.Trade.Prices;
        if (p.Markup.V is not { } m || p.MarkupTrusted.V is not { } mt)
            f.Add(new("Д1", "Д1", Verdict.NoNumber, p.Stage, "нет числа: наценка гостей",
                "trade.prices.markup или markup_trusted открыты — разницу покупки и продажи не проверить"));
        else if (mt.Raw <= 0 || m.Raw <= 0)
            f.Add(new("Д1", "Д1", Verdict.Miss, p.Stage, "купить у гостей не дороже, чем продать", "круг «купил и продал» даст прибыль"));
        else
            f.Add(new("Д1", "Д1", Verdict.Ok, p.Stage, "покупка дороже продажи при любом доверии",
                $"разница {mt}–{m} %: круг «купил и тут же продал» в убыток"));
    }
}
