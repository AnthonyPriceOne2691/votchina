using Votchina.Core;

namespace Votchina.Tools.Stand;

/// <summary>Ориентиры плана и выводы документов против бумажной модели.</summary>
public static class BandChecks
{
    public static List<Finding> Targets(TargetsFile t, Paper p, EdgeRule rule)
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
            var v = Judge(m.Lo, m.Hi, x.Norm, x.Edge, rule);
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

    /// <summary>
    /// Промежуток расчёта против полосы: целиком в норме — «в норме». «На грани» — по правилу из stand/checks.json (target_edge):
    /// «краем» — хоть один край в полосе «на грани» или в норме, «целиком» — оба края. Иначе «мимо». У точки правила совпадают.
    /// </summary>
    public static Verdict Judge(double lo, double hi, Band? norm, Band? edge, EdgeRule rule)
    {
        norm ??= new Band();
        if (norm.Has(lo) && norm.Has(hi)) return Verdict.Ok;
        var wide = edge ?? norm;
        bool InWide(double x) => wide.Has(x) || norm.Has(x);
        bool edgeHit = rule == EdgeRule.Whole ? InWide(lo) && InWide(hi) : InWide(lo) || InWide(hi);
        return edgeHit ? Verdict.Edge : Verdict.Miss;
    }

    /// <summary>
    /// Вывод документа против расчёта. Если расчёт — точка, она должна лечь в промежуток документа (с допуском).
    /// Если расчёт — промежуток («лёгкая — тяжёлая работа»), каждый край сверяется со своим краем документа.
    /// «На грани» — в пределах допуска × edgeMult (stand/checks.json, claim_edge), дальше — «мимо».
    /// </summary>
    public static Verdict JudgeClaim(Metric m, double lo, double hi, double tol, double edgeMult)
    {
        static bool Near(double x, double want, double t) => Math.Abs(x - want) <= Math.Abs(want) * t + 1e-9;
        double wide = edgeMult * tol;
        if (Math.Abs(m.Lo - m.Hi) < 1e-9)
        {
            if (m.Lo >= lo * (1 - tol) - 1e-9 && m.Lo <= hi * (1 + tol) + 1e-9) return Verdict.Ok;
            if (m.Lo >= lo * (1 - wide) - 1e-9 && m.Lo <= hi * (1 + wide) + 1e-9) return Verdict.Edge;
            return Verdict.Miss;
        }
        if (Near(m.Lo, lo, tol) && Near(m.Hi, hi, tol)) return Verdict.Ok;
        if (Near(m.Lo, lo, wide) && Near(m.Hi, hi, wide)) return Verdict.Edge;
        return Verdict.Miss;
    }

    public static List<Finding> Claims(ClaimsFile c, Paper p, double edgeMult)
    {
        var f = new List<Finding>();
        foreach (var x in c.Claims)
        {
            if (!p.Metrics.TryGetValue(x.Metric, out var m))
            {
                f.Add(new("В", $"В:{x.Id}", Verdict.NoNumber, x.Stage, $"вывод «{x.Text}» не проверить", MissingReason(p, x.Metric)));
                continue;
            }
            var v = JudgeClaim(m, x.Lo, x.Hi, x.TolPct / 100, edgeMult);
            string want = Math.Abs(x.Lo - x.Hi) < 1e-9 ? Ru.Num(x.Lo) : $"{Ru.Num(x.Lo)}–{Ru.Num(x.Hi)}";
            f.Add(new("В", $"В:{x.Id}", v, x.Stage, $"{x.Ref}: «{x.Text}»",
                $"в документе {want}, по таблицам {m.Show(2)} {m.Unit} (допуск {Ru.Num(x.TolPct)} %)" + (x.Note is null ? "" : $". {x.Note}"),
                v == Verdict.Ok ? null : "поправить вывод в документе или числа — решает владелец"));
        }
        return f;
    }
}
