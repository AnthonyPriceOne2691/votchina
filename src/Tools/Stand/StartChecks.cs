using Votchina.Core;
using Votchina.Core.Balance;

namespace Votchina.Tools.Stand;

/// <summary>Слой 0, семейство С: старт в семь человек.</summary>
public static class StartChecks
{
    public static List<Finding> Run(BalanceData b, Paper p, ChecksFile rules)
    {
        var f = new List<Finding>();
        int people = b.Start.People.Sum(x => x.N);
        double places = p.Metrics.TryGetValue("start.places", out var pl) ? pl.Lo : 0;

        // С1. Состав старта и места в избах
        if (people == 0)
            f.Add(new("С1", "С1", Verdict.Miss, "1", "на старте нет людей", "start.json, people"));
        else if (places < people)
            f.Add(new("С1", "С1", Verdict.Miss, "1", "на старте людям не хватает мест в избах", $"{people} жителей, мест {places}"));
        else if (places - people < 1)
            f.Add(new("С1", "С1:no-free-place", rules.Levels.Of(l => l.NoFreePlace), "2", "на старте нет свободного места", "первый новый житель не придёт, пока не построят избу (механика §6.4)"));
        else
            f.Add(new("С1", "С1", Verdict.Ok, "1", "старт: люди и места",
                $"{people} жителей, мест {Ru.Num(places, 0)}, свободно {Ru.Num(places - people, 0)}: первый новый житель придёт без новой избы"));

        // С6. Поражение не на старте (закон 12)
        try
        {
            double below = b.People.Defeat.Below.D;
            f.Add(people >= below
                ? new("С6", "С6", Verdict.Ok, "2", "поражение не срабатывает на старте", $"жителей {people}, поражение — меньше {Ru.Num(below, 0)}")
                : new("С6", "С6", Verdict.Miss, "2", "поражение срабатывает на старте", $"жителей {people}, порог {below}"));
        }
        catch (MissingNumberException) { }

        // С7. Из стартового запаса можно поставить лесорубов и плотницкий двор (закон 14)
        var woodBuildings = b.AllBuildings
            .Where(bl => bl.Recipes.Any(r => r.Out.ContainsKey("log") && r.In.Count == 0) || bl.Recipes.Any(r => r.Out.ContainsKey("plank")))
            .ToList();
        foreach (var s in Seasons.All)
        {
            var need = new Dictionary<string, double>(StringComparer.Ordinal);
            foreach (var bl in woodBuildings)
                foreach (var (g, n) in bl.Cost) need[g] = need.GetValueOrDefault(g) + n.ToDouble();
            var lack = need.Where(kv => Stock(b, kv.Key, s) < kv.Value).Select(kv => $"{b.Good(kv.Key)?.Name}: нужно {Ru.Num(kv.Value, 0)}, есть {Ru.Num(Stock(b, kv.Key, s), 0)}").ToList();
            string st = s.FirstStage();
            if (lack.Count > 0)
                f.Add(new("С7", $"С7:{s.Key()}", Verdict.Miss, st, $"{s.Ru()}: из стартового запаса не поставить {string.Join(" и ", woodBuildings.Select(x => x.Name))}",
                    string.Join("; ", lack) + " — закон 14, тупик"));
            else if (s == Season.Summer)
                f.Add(new("С7", "С7", Verdict.Ok, "2", $"из стартового запаса ставятся {string.Join(" и ", woodBuildings.Select(x => x.Name))}", "закон 14 держится во всех сезонах"));
        }
        f.Add(FitsAfterWood(b, woodBuildings));

        // С3. Запас еды до своей еды; полоса — stand/checks.json, start_food_margin
        var band = rules.StartFoodMargin;
        foreach (var s in Seasons.All)
        {
            string k = s.Key(), st = s.FirstStage();
            if (!p.Metrics.TryGetValue($"start.bread_days.{k}", out var bread) || !p.Metrics.TryGetValue($"start.first_own_food_days.{k}", out var own))
                continue;
            double margin = bread.Lo - own.Hi;
            var v = BandChecks.Judge(margin, margin, band.Norm, band.Edge, EdgeRule.Whole);
            f.Add(new("С3", $"С3:{k}", v, st, $"{s.Ru()}: хлеба на старте {Ru.Num(bread.Lo, 1)} сут., своя еда к {own.Show()} сут.",
                $"запас до своей еды: {Ru.Num(margin, 1)} сут. (норма — {band.Norm.Show()}{(band.Edge is null ? "" : $", на грани — {band.Edge.Show()}")})"));
        }
        return f;
    }

    static double Stock(BalanceData b, string g, Season s) => b.Start.Stock.Goods.TryGetValue(g, out var ps) ? ps.Get(s)?.ToDouble() ?? 0 : 0;

    /// <summary>Что ещё влезает в стартовые материалы после лесорубов и плотников — по порядку разумного игрока.</summary>
    static Finding FitsAfterWood(BalanceData b, List<Building> wood)
    {
        var s = Season.Summer;
        var left = new Dictionary<string, double>(StringComparer.Ordinal)
        {
            ["log"] = Stock(b, "log", s),
            ["plank"] = Stock(b, "plank", s),
        };
        foreach (var bl in wood)
            foreach (var (g, n) in bl.Cost) left[g] = left.GetValueOrDefault(g) - n.ToDouble();
        string[] order = ["fishery", "gumno", "mill", "bakery", "garden", "hunters", "healer", "foragers", "house"];
        var fit = new List<string>();
        var miss = new List<string>();
        foreach (string id in order)
        {
            if (b.Building(id) is not { } bl) continue;
            bool ok = bl.Cost.All(c => left.GetValueOrDefault(c.Key) >= c.Value.ToDouble());
            if (ok)
            {
                foreach (var (g, n) in bl.Cost) left[g] -= n.ToDouble();
                fit.Add(bl.Name);
            }
            else miss.Add(bl.Name);
        }
        return new("С7", "С7:fits", Verdict.Info, "2", "лето: что ещё ставится из стартовых брёвен и тёса",
            $"после лесорубов и плотников хватает на: {string.Join(", ", fit)}; остаётся брёвен {Ru.Num(left["log"], 0)}, тёса {Ru.Num(left["plank"], 0)}" +
            (miss.Count > 0 ? $"; уже не хватает на: {string.Join(", ", miss)}" : ""));
    }
}
