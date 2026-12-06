using System.Collections;
using System.Reflection;
using System.Text;
using System.Text.Json.Serialization;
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
    /// <summary>Имена блоков. Новая таблица — имя сюда, ветка в Build и в Unshown.</summary>
    public static readonly string[] Names = ["seasons", "start-stock", "buildings", "trade-levels", "food", "tracks", "meet"];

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
        "food" => Food(b),
        "tracks" => Numbers(b, b.Map.Tracks, TracksPath),
        "meet" => Numbers(b, b.Map.Meet, MeetPath),
        _ => null,
    };

    // ---------- что таблица не показывает (К4: генератор не пропускает данные молча) ----------

    /// <summary>Поля, которые таблица показывает, и поля, которые не показывает нарочно, — по виду записи.</summary>
    public static readonly IReadOnlyDictionary<Type, (string[] Shown, string[] Skipped)> Fields = new Dictionary<Type, (string[], string[])>
    {
        // id — внутреннее имя, в таблице — name; ref — ссылка на сам документ
        // дерево — в таблицу построек следом (UnlockedBy, Line; согласие программиста стенда 30.11)
        [typeof(Building)] = (["Name", "Size", "Cost", "Kuna", "BuildHours", "Workers", "Recipes", "Effects", "Upkeep", "Field", "Place", "Places",
            "Storage", "Herd", "Radius", "NeedHouses", "UpgradeOf", "Stage", "St", "Note"], ["Id", "Ref", "UnlockedBy", "Line", "DoorOffset", "Outline", "Ridge"]),
        [typeof(Recipe)] = (["In", "Out", "Kuna", "Hours", "Per", "Season", "Rotate", "When", "Stage", "Note"], ["Id"]),
        [typeof(Worker)] = (["Role", "N", "Max"], []),
        [typeof(TradeLevel)] = (["Building", "VisitDays", "Toll", "Sells", "Stage", "St", "Note"], ["Ref"]),
        // таблица сытности: вид товара у еды всегда «еда»; ноша и единица — логистика, им место в своей таблице;
        // признак голодной еды показывает столбец «вид еды»
        [typeof(Good)] = (["Name", "Nutrition", "FoodKind", "Stage", "St", "Note"], ["Id", "Kind", "Unit", "Carry", "Length", "Equipment", "Famine", "Ref"]),
        // число раздела (тропы, встречные): строка — одно число; свой этап и ссылка — в заметке, если они не как у раздела
        [typeof(P)] = (["Name", "V", "Unit", "St", "Note", "Stage", "Ref"], []),
    };

    /// <summary>Что есть в данных таблицы, а таблица не показывает: путь и вид. Пусто — показано всё.</summary>
    public static List<string> Unshown(string name, BalanceData b) => name switch
    {
        "seasons" => b.Entries.Where(e => e.Path.StartsWith("seasons.", StringComparison.Ordinal) && e is not PS and not SeasonList)
            .Select(e => $"{e.Path} ({e.GetType().Name})").ToList(),
        "start-stock" => StartUnshown(b),
        "buildings" => b.Buildings.Buildings.SelectMany(x => Unshown(x, $"buildings.{x.Id}")
            .Concat(x.Recipes.SelectMany(r => Unshown(r, $"buildings.{x.Id}.recipes.{r.Id}")))
            .Concat(x.Workers.SelectMany(w => Unshown(w, $"buildings.{x.Id}.workers.{w.Role}")))).ToList(),
        "trade-levels" => b.Trade.Levels.SelectMany(l => Unshown(l, $"trade.levels.{l.Building}")).ToList(),
        "food" => b.AllGoods.Where(g => g.Nutrition is not null).SelectMany(g => Unshown(g, $"goods.{g.Id}")).ToList(),
        "tracks" => NumbersUnshown(b, TracksPath),
        "meet" => NumbersUnshown(b, MeetPath),
        _ => [],
    };

    /// <summary>Поля схемы, которые несут данные: записываемые, без индекса, не JsonIgnore.</summary>
    public static IEnumerable<PropertyInfo> DataProperties(Type t) =>
        t.GetProperties(BindingFlags.Public | BindingFlags.Instance)
            .Where(p => p.CanWrite && p.GetIndexParameters().Length == 0 && !p.IsDefined(typeof(JsonIgnoreAttribute)));

    /// <summary>Поля записи с данными, которых нет ни в показанных, ни в нарочно пропущенных (Fields).</summary>
    public static IEnumerable<string> Unshown(object item, string path)
    {
        var (shown, skipped) = Fields[item.GetType()];
        foreach (var p in DataProperties(item.GetType()))
            if (!shown.Contains(p.Name) && !skipped.Contains(p.Name) && HasData(p.GetValue(item)))
                yield return $"{path}.{EntryIndex.JsonName(p.Name)}";
    }

    static bool HasData(object? v) => v switch
    {
        null => false,
        bool x => x,
        string s => s.Length > 0,
        ICollection c => c.Count > 0,
        _ => true,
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

    /// <summary>Строки таблицы запаса: запас по товарам и спелые делянки. «Не показано» сверяется с ними, а не с видом записи.</summary>
    static List<(PS P, string Title)> StartRows(BalanceData b) =>
    [
        .. b.Start.Stock.Goods.Select(kv => (kv.Value, kv.Value.Name ?? b.Good(kv.Key)?.Name ?? kv.Key)),
        (b.Start.Field.RipePlots, b.Start.Field.RipePlots.Title),
    ];

    static List<string> StartStock(BalanceData b) => [SeasonHead, SeasonRule, .. StartRows(b).Select(r => SeasonRow(r.P, r.Title))];

    /// <summary>Записи start.stock и start.field, которых нет в строках таблицы, — любого вида, и числа по сезону тоже.</summary>
    static List<string> StartUnshown(BalanceData b)
    {
        var shown = StartRows(b).Select(r => (object)r.P).ToHashSet(ReferenceEqualityComparer.Instance);
        return b.Entries.Where(e => (e.Path.StartsWith("start.stock.", StringComparison.Ordinal) || e.Path.StartsWith("start.field.", StringComparison.Ordinal)) && !shown.Contains(e))
            .Select(e => $"{e.Path} ({e.GetType().Name})").ToList();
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
        // пустая цена у постройки с пометкой «открыто» — не «даром», а «числа нет» (изба посадника)
        return parts.Count == 0 && x.St == St.Open ? Open : Join(parts);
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
        if (r.Rotate) outs.Add(RotateText(b, r.Out));
        else if (r.Out.Count > 0) outs.Add(GoodsText(b, r.Out));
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
        if (r.When is { } w) tags.Add("только в " + w);
        if (r.Stage is { } st) tags.Add("с этапа " + st);
        if (r.Note is { } n) tags.Add(n);
        return tags;
    }

    /// <summary>
    /// Выход «по очереди» (огород): за цикл — одно количество одного товара из набора сезона, а не все сразу
    /// (разбор «stand docs» 29.11: «репа ×1, капуста ×1…» читалось как четыре овоща за цикл).
    /// </summary>
    static string RotateText(BalanceData b, Dictionary<string, Fx> outs)
    {
        var amounts = outs.Values.Distinct().ToList();
        string names = outs.Count > 1
            ? string.Join(", ", outs.Keys.SkipLast(1).Select(g => b.Good(g)?.Name ?? g)) + " или " + (b.Good(outs.Keys.Last())?.Name ?? outs.Keys.Last())
            : Join(outs.Keys.Select(g => b.Good(g)?.Name ?? g));
        return amounts.Count == 1
            ? $"по очереди из набора сезона: {names} ×{Num(amounts[0])}"
            : "по очереди из набора сезона: " + string.Join(" или ", outs.Select(g => Amount(b, g.Key, g.Value)));
    }

    // ---------- механика §7.2: еда и сытность (goods.json) ----------

    static List<string> Food(BalanceData b)
    {
        var rows = new List<string>
        {
            "| Еда | Сытность | Вид еды | Этап | Пометка | Заметка |",
            "|---|---|---|---|---|---|",
        };
        foreach (var g in b.AllGoods.Where(g => g.Nutrition is not null))
            rows.Add(Row([Cap(g.Name), Num(g.Nutrition!.Value), g.FoodKind ?? "—", g.Stage, g.St.Ru(), g.Note ?? ""]));
        return rows;
    }

    // ---------- механика 13.10 и 13.5: тропы и встречные (map.json, разделы tracks и meet; заявка ведущего 02.12) ----------

    const string TracksPath = "map.tracks";
    const string MeetPath = "map.meet";

    /// <summary>Записи раздела таблиц по пути — в порядке полей раздела (как их обходит EntryIndex).</summary>
    static IEnumerable<Entry> SectionEntries(BalanceData b, string path) =>
        b.Entries.Where(e => e.Path.StartsWith(path + ".", StringComparison.Ordinal));

    /// <summary>
    /// Числа раздела: строка — одно число (название, число, единица, пометка, заметка), порядок — как поля раздела.
    /// Шапка, порядок и место блоков — уговор с геймдизайнером 02.12. Нет раздела — одна шапка.
    /// </summary>
    static List<string> Numbers(BalanceData b, Section? section, string path)
    {
        var rows = new List<string> { "| | Число | Ед. | Пометка | Заметка |", "|---|---|---|---|---|" };
        foreach (var p in SectionEntries(b, path).OfType<P>())
            rows.Add(Row([Cap(p.Title), p.V is { } v ? Num(v) : Open, p.Unit, p.St.Ru(), NumberNote(p, section)]));
        return rows;
    }

    /// <summary>Заметка числа; свой этап и ссылка — в скобках, если они не как у раздела: «… (с этапа 2; механика 14.6)».</summary>
    static string NumberNote(P p, Section? section)
    {
        var tags = new List<string>();
        if (p.Stage is { } stage && stage != section?.Stage) tags.Add("с этапа " + stage);
        if (p.Ref is { } r && r != section?.Ref) tags.Add(r);
        string note = p.Note ?? "";
        if (tags.Count == 0) return note;
        string t = "(" + string.Join("; ", tags) + ")";
        return note.Length == 0 ? t : note + " " + t;
    }

    /// <summary>Чего таблица чисел не показывает: запись раздела не одним числом (вид — в скобках) и поле числа вне Fields.</summary>
    static List<string> NumbersUnshown(BalanceData b, string path) =>
        [.. SectionEntries(b, path).SelectMany(e => e is P p ? Unshown(p, p.Path) : [$"{e.Path} ({e.GetType().Name})"])];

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
            // товар позже ступени гости везут со своего этапа (механика 15.1): «оружие (с этапа 6)»
            string levelStage = l.Stage ?? at?.Stage ?? "4";
            string sells = (before.Length > 0 ? "ещё " : "") + Join(l.Sells.Except(before, StringComparer.Ordinal)
                .Select(id => (b.Good(id)?.Name ?? id) + (b.Good(id)?.Stage is { } gs && Stages.Index(gs) > Stages.Index(levelStage) ? $" (с этапа {gs})" : "")));
            string can = Join(new[] { at?.NeedHouses is { } n ? "от " + Houses(n) : null, l.Stage is { } ls && ls != at?.Stage ? "с этапа " + ls : null }.OfType<string>());
            rows.Add(Row([Cap(at?.Name ?? l.Building), can, Marked(Visits(l.VisitDays), l.VisitDays.St, l.St), sells,
                Marked(l.Toll.V is { } t ? Kuna(t) : Open, l.Toll.St, l.St), l.St.Ru(), l.Note ?? ""]));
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

    /// <summary>Ячейка со своей пометкой, если она не та, что у строки: «5 кун (решено)». «Открыто» не повторяется.</summary>
    static string Marked(string cell, St own, St row) => own == row || cell == Open ? cell : $"{cell} ({own.Ru()})";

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
