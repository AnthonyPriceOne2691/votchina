using Votchina.Core;
using Votchina.Core.Balance;

namespace Votchina.Tools.Stand;

/// <summary>Слой 0, семейство С: старт в семь человек.</summary>
public static class StartChecks
{
    public static List<Finding> Run(BalanceData b, Paper p)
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
            f.Add(new("С1", "С1", Verdict.Edge, "2", "на старте нет свободного места", "первый новый житель не придёт, пока не построят избу (механика §6.4)"));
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

        // С3. Запас еды до своей еды
        foreach (var s in Seasons.All)
        {
            string k = s.Key(), st = s.FirstStage();
            if (!p.Metrics.TryGetValue($"start.bread_days.{k}", out var bread) || !p.Metrics.TryGetValue($"start.first_own_food_days.{k}", out var own))
                continue;
            double margin = bread.Lo - own.Hi;
            var v = margin >= 3 ? Verdict.Ok : margin >= 0 ? Verdict.Edge : Verdict.Miss;
            f.Add(new("С3", $"С3:{k}", v, st, $"{s.Ru()}: хлеба на старте {Ru.Num(bread.Lo, 1)} сут., своя еда к {own.Show()} сут.",
                $"запас до своей еды: {Ru.Num(margin, 1)} сут. (норма — от 3)"));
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

/// <summary>Ориентиры плана и выводы документов против бумажной модели.</summary>
public static class BandChecks
{
    public static List<Finding> Targets(TargetsFile t, Paper p)
    {
        var f = new List<Finding>();
        foreach (var x in t.Targets)
        {
            if (x.Paper is null)
            {
                f.Add(new("О", $"О:{x.Id}", Verdict.Info, x.Stage, $"ориентир «{x.Title}» меряют слои {string.Join(", ", x.Layers)}",
                    $"{x.Text}. Слой 0 его не считает"));
                continue;
            }
            if (!p.Metrics.TryGetValue(x.Paper, out var m))
            {
                f.Add(new("О", $"О:{x.Id}", Verdict.NoNumber, x.Stage, $"ориентир «{x.Title}»: не посчитать", MissingReason(p, x.Paper)));
                continue;
            }
            if (x.Norm is not { } norm || (norm.Lo is null && norm.Hi is null))
            {
                // Без полосы суд молча писал «в норме» (свежая проверка 29.11).
                f.Add(new("О", $"О:{x.Id}", Verdict.NoNumber, x.Stage, $"ориентир «{x.Title}»: нет полосы нормы",
                    $"{m.Show()} {m.Unit}; полосу ставит судья в stand/targets.json"));
                continue;
            }
            var v = Judge(m, x.Norm, x.Edge);
            f.Add(new("О", $"О:{x.Id}", v, x.Stage, $"ориентир «{x.Title}»: {m.Show()} {m.Unit}",
                $"норма {x.Norm?.Show() ?? "—"}{(x.Edge is null ? "" : $", на грани {x.Edge.Show()}")} {x.Unit}. {m.Title}. Как считали: {m.How}"));
        }
        return f;
    }

    /// <summary>
    /// Почему метрики нет: недосчитанный блок бумажной модели, чьё имя по частям входит в имя метрики
    /// («hunger.summer» → «hunger.warn_to_death_days.summer»); если такого нет — все недосчитанные блоки.
    /// </summary>
    static string MissingReason(Paper p, string metric)
    {
        string[] parts = metric.Split('.');
        var own = p.Missing.Where(mm => IsSubsequence(mm.Metric.Split('.'), parts)).Select(mm => mm.Param).Distinct().ToList();
        if (own.Count > 0) return "нет чисел: " + string.Join(", ", own);
        var all = p.Missing.Select(mm => $"{mm.Metric} ← {mm.Param}").Distinct().ToList();
        return all.Count > 0 ? $"нет метрики {metric}; не досчитаны блоки: {string.Join("; ", all)}" : $"нет метрики {metric}";
    }

    static bool IsSubsequence(string[] small, string[] big)
    {
        int i = 0;
        foreach (string s in big)
            if (i < small.Length && s == small[i]) i++;
        return i == small.Length;
    }

    /// <summary>Промежуток метрики против полосы: целиком в норме — норма; хоть краем в полосе «на грани» — на грани.</summary>
    public static Verdict Judge(Metric m, Band? norm, Band? edge)
    {
        norm ??= new Band();
        if (norm.Has(m.Lo) && norm.Has(m.Hi)) return Verdict.Ok;
        var wide = edge ?? norm;
        if (wide.Has(m.Lo) || wide.Has(m.Hi) || norm.Has(m.Lo) || norm.Has(m.Hi)) return Verdict.Edge;
        return Verdict.Miss;
    }

    /// <summary>
    /// Вывод документа против расчёта. Если расчёт — точка, она должна лечь в промежуток документа (с допуском).
    /// Если расчёт — промежуток («лёгкая — тяжёлая работа»), каждый край сверяется со своим краем документа.
    /// </summary>
    public static Verdict JudgeClaim(Metric m, double lo, double hi, double tol)
    {
        static bool Near(double x, double want, double t) => Math.Abs(x - want) <= Math.Abs(want) * t + 1e-9;
        if (Math.Abs(m.Lo - m.Hi) < 1e-9)
        {
            if (m.Lo >= lo * (1 - tol) - 1e-9 && m.Lo <= hi * (1 + tol) + 1e-9) return Verdict.Ok;
            if (m.Lo >= lo * (1 - 2 * tol) - 1e-9 && m.Lo <= hi * (1 + 2 * tol) + 1e-9) return Verdict.Edge;
            return Verdict.Miss;
        }
        if (Near(m.Lo, lo, tol) && Near(m.Hi, hi, tol)) return Verdict.Ok;
        if (Near(m.Lo, lo, 2 * tol) && Near(m.Hi, hi, 2 * tol)) return Verdict.Edge;
        return Verdict.Miss;
    }

    public static List<Finding> Claims(ClaimsFile c, Paper p)
    {
        var f = new List<Finding>();
        foreach (var x in c.Claims)
        {
            if (!p.Metrics.TryGetValue(x.Metric, out var m))
            {
                f.Add(new("В", $"В:{x.Id}", Verdict.NoNumber, x.Stage, $"вывод «{x.Text}» не проверить", MissingReason(p, x.Metric)));
                continue;
            }
            var v = JudgeClaim(m, x.Lo, x.Hi, x.TolPct / 100);
            string want = Math.Abs(x.Lo - x.Hi) < 1e-9 ? Ru.Num(x.Lo) : $"{Ru.Num(x.Lo)}–{Ru.Num(x.Hi)}";
            f.Add(new("В", $"В:{x.Id}", v, x.Stage, $"{x.Ref}: «{x.Text}»",
                $"в документе {want}, по таблицам {m.Show(2)} {m.Unit} (допуск {Ru.Num(x.TolPct)} %)" + (x.Note is null ? "" : $". {x.Note}"),
                v == Verdict.Ok ? null : "поправить вывод в документе или числа — решает владелец"));
        }
        return f;
    }
}
