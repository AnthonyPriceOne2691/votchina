using System.Text;
using Votchina.Core;
using Votchina.Core.Balance;

namespace Votchina.Tools.Stand;

/// <summary>
/// Таблицы чисел для документов: имя блока → строки Markdown из balance/*.json (решено 29.11: числа живут
/// в таблицах баланса, таблицы в документах собираются из них). Порядок строк — порядок записей в таблицах,
/// поэтому сборка устойчива: те же таблицы — тот же текст. Числа — по-русски, единицы и пометки — из таблиц.
/// </summary>
public static class DocTables
{
    /// <summary>Имена блоков. Новая таблица — имя сюда и ветка в Build.</summary>
    public static readonly string[] Names = ["seasons", "start-stock", "buildings", "trade-levels"];

    static readonly Season[] Year = [Season.Spring, Season.Summer, Season.Autumn, Season.Winter];

    const string Open = "открыто";
    const string SeasonHead = "| | Весна | Лето | Осень | Зима | Пометка | Заметка |";
    const string SeasonRule = "|---|---|---|---|---|---|---|";

    /// <summary>Строки таблицы; null — такого имени нет.</summary>
    public static List<string>? Build(string name, BalanceData b) => name switch
    {
        "seasons" => Seasons(b),
        "start-stock" => StartStock(b),
        "buildings" => Buildings(b),
        "trade-levels" => TradeLevels(b),
        _ => null,
    };

    // ---------- механика §4: профиль сезона карты (seasons.json целиком) ----------

    static List<string> Seasons(BalanceData b)
    {
        var rows = new List<string> { SeasonHead, SeasonRule };
        foreach (var e in b.Entries.Where(e => e.Path.StartsWith("seasons.", StringComparison.Ordinal)))
        {
            if (e is PS p) rows.Add(SeasonRow(p, p.Title));
            else if (e is SeasonList l) rows.Add(Row([Cap(l.Title), .. Year.Select(s => GoodNames(b, l[s])), l.St.Ru(), l.Note ?? ""]));
        }
        return rows;
    }

    // ---------- механика §5: запас на старте (start.json, stock и field) ----------

    static List<string> StartStock(BalanceData b)
    {
        var rows = new List<string> { SeasonHead, SeasonRule };
        foreach (var (id, p) in b.Start.Stock.Goods) rows.Add(SeasonRow(p, p.Name ?? b.Good(id)?.Name ?? id));
        rows.Add(SeasonRow(b.Start.Field.RipePlots, b.Start.Field.RipePlots.Title));
        return rows;
    }

    static string SeasonRow(PS p, string title) =>
        Row([Cap(title) + (p.Unit == "×" ? "" : $" ({p.Unit})"), .. Year.Select(s => Value(p.Get(s), p.Unit)), p.St.Ru(), p.Note ?? ""]);

    // ---------- механика §12: постройки (buildings.json) ----------

    static List<string> Buildings(BalanceData b)
    {
        var rows = new List<string>
        {
            "| Постройка | Размер | Стоимость | Стройка, ч | Работники | Что делает | Этап | Пометка |",
            "|---|---|---|---|---|---|---|---|",
        };
        foreach (var x in b.Buildings.Buildings)
            rows.Add(Row([Cap(x.Name), Size(x), Cost(b, x), x.BuildHours is { } h ? Num(h) : Open, Workers(b, x), Does(b, x), x.Stage, x.St.Ru()]));
        return rows;
    }

    static string Size(Building x) =>
        string.Join("×", x.Size.Select(n => Ru.Num((long)n))) + (x.Place is { } p ? ", " + p : "");

    static string Cost(BalanceData b, Building x)
    {
        var parts = x.Cost.Select(c => Amount(b, c.Key, c.Value)).ToList();
        if (x.Kuna is { } k) parts.Add(Kuna(k));
        return Join(parts);
    }

    static string Workers(BalanceData b, Building x) =>
        Join(x.Workers.Select(w => $"{b.Role(w.Role)?.Name ?? w.Role} ×{Ru.Num((long)w.N)}{(w.Max is { } m ? "–" + Ru.Num((long)m) : "")}"));

    /// <summary>Что делает постройка: рецепты, свойства из таблицы, заметка таблицы.</summary>
    static string Does(BalanceData b, Building x)
    {
        var parts = x.Recipes.Select(r => RecipeText(b, r)).Concat(Facts(b, x)).ToList();
        if (x.Effects.Length > 0) parts.Add("свойства: " + string.Join(", ", x.Effects));
        if (x.Note is { } n) parts.Add(n);
        return Join(parts, "; ");
    }

    static IEnumerable<string> Facts(BalanceData b, Building x)
    {
        if (x.Places is { } places) yield return "мест: " + Num(places);
        if (x.Storage is { } storage) yield return "хранит нош: " + Num(storage);
        if (x.Herd is { } herd) yield return "стадо: до " + Num(herd);
        if (x.Radius is { } radius) yield return "радиус: " + Num(radius);
        if (x.Field) yield return "клиньев: до " + Value(b.Farming.Field.PlotsPerGumno.V, "клин");
        if (x.Upkeep.Count > 0) yield return "расход в сутки: " + GoodsText(b, x.Upkeep);
        if (x.NeedHouses is { } houses) yield return "можно строить от " + Houses(houses);
        if (x.UpgradeOf is { } up) yield return "ступень после: " + (b.Building(up)?.Name ?? up);
    }

    static string RecipeText(BalanceData b, Recipe r)
    {
        var outs = new List<string>();
        if (r.Out.Count > 0) outs.Add(GoodsText(b, r.Out));
        if (r.Kuna is { } k) outs.Add(Kuna(k));
        var sb = new StringBuilder();
        if (r.In.Count > 0) sb.Append(GoodsText(b, r.In)).Append(" → ");
        sb.Append(Join(outs)).Append(" за ").Append(Num(r.Hours)).Append(" ч");
        var tags = RecipeTags(b, r);
        if (tags.Count > 0) sb.Append(" (").Append(string.Join(", ", tags)).Append(')');
        return sb.ToString();
    }

    static List<string> RecipeTags(BalanceData b, Recipe r)
    {
        var tags = new List<string>();
        if (r.Per != "работник") tags.Add("часы — " + r.Per);
        if (r.Season is { } s) tags.Add("× сезон: " + (b.Seasons.Yield(s)?.Name ?? s));
        if (r.Rotate) tags.Add("по очереди");
        if (r.When is { } w) tags.Add("только в " + w);
        if (r.Stage is { } st) tags.Add("с этапа " + st);
        if (r.Note is { } n) tags.Add(n);
        return tags;
    }

    // ---------- механика §15.1: ступени торга (trade.json, levels; изб — из buildings.json) ----------

    static List<string> TradeLevels(BalanceData b)
    {
        var rows = new List<string>
        {
            "| Ступень | Можно строить | Гости приезжают | Продают | Мыт за приезд | Пометка | Заметка |",
            "|---|---|---|---|---|---|---|",
        };
        string[] before = [];
        foreach (var l in b.Trade.Levels)
        {
            var at = b.Building(l.Building);
            string sells = (before.Length > 0 ? "ещё " : "") + GoodNames(b, l.Sells.Except(before, StringComparer.Ordinal).ToArray());
            rows.Add(Row([Cap(at?.Name ?? l.Building), at?.NeedHouses is { } n ? "от " + Houses(n) : "—", Visits(l.VisitDays), sells,
                l.Toll.V is { } t ? Kuna(t) : Open, l.St.Ru(), l.Note ?? ""]));
            before = l.Sells;
        }
        return rows;
    }

    static string Visits(PR p)
    {
        if (p.Lo is not { } lo || p.Hi is not { } hi) return Open;
        if (lo == hi && lo == Fx.One) return "раз в " + p.Unit;
        string n = lo == hi ? Num(lo) : $"{Num(lo)}–{Num(hi)}";
        return $"раз в {n} {(p.Unit == "сутки" ? "суток" : p.Unit)}";
    }

    // ---------- запись чисел ----------

    static string Num(Fx v) => Ru.Num(v.ToDecimal());

    static string Value(Fx? v, string unit) => v is not { } x ? Open : unit == "×" ? "×" + Num(x) : Num(x);

    static string Amount(BalanceData b, string good, Fx n) => $"{b.Good(good)?.Name ?? good} ×{Num(n)}";

    static string GoodsText(BalanceData b, Dictionary<string, Fx> goods) => Join(goods.Select(g => Amount(b, g.Key, g.Value)));

    static string GoodNames(BalanceData b, string[] ids) => Join(ids.Select(id => b.Good(id)?.Name ?? id));

    static string Join(IEnumerable<string> parts, string sep = ", ")
    {
        string s = string.Join(sep, parts);
        return s.Length == 0 ? "—" : s;
    }

    static string Kuna(Fx v) => Num(v) + " " + (v.IsWhole ? Plural(v.Raw / Fx.Scale, "куна", "куны", "кун") : "куны");

    /// <summary>«от 8 изб», «от 21 избы».</summary>
    static string Houses(Fx v)
    {
        long n = v.Raw / Fx.Scale;
        return Num(v) + (v.IsWhole && n % 10 == 1 && n % 100 != 11 ? " избы" : " изб");
    }

    static string Plural(long n, string one, string few, string many)
    {
        long t = Math.Abs(n) % 100, u = t % 10;
        if (t is >= 11 and <= 14) return many;
        return u == 1 ? one : u is >= 2 and <= 4 ? few : many;
    }

    static string Cap(string s) => s.Length == 0 ? s : char.ToUpperInvariant(s[0]) + s[1..];

    /// <summary>Строка таблицы: черта в тексте экранируется, перевод строки — в пробел.</summary>
    static string Row(string[] cells) => "| " + string.Join(" | ", cells.Select(Esc)) + " |";

    static string Esc(string s) => s.Replace("|", "\\|", StringComparison.Ordinal).Replace('\r', ' ').Replace('\n', ' ').Trim();
}
