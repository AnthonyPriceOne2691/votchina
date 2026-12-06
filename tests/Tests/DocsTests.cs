using System.Text.Json.Nodes;
using Votchina.Core;
using Votchina.Core.Balance;
using Votchina.Tools.Stand;

namespace Votchina.Tests;

/// <summary>
/// Таблицы чисел в документах собираются из balance/*.json (решено 29.11): ./stand.sh docs переписывает только
/// строки между метками, а К4 говорит «мимо», когда блок разошёлся с данными или метки не собрать.
/// </summary>
public static class DocsTests
{
    const string Doc = "механика ядра.md";

    static readonly string[] Tail = ["```", "<!-- stand:table buildings -->", "```", "Хвост без перевода строки"];

    static string Stand(string name) => File.ReadAllText(Path.Combine(Repo.Root, "stand", name + ".json"));

    static BalanceData Data(Func<string, string>? read = null) =>
        BalanceLoader.Load(read ?? Repo.ReadBalance).Data ?? throw new InvalidOperationException("таблицы не загрузились");

    /// <summary>Документ-проба: проза с чертой, все блоки со старым содержимым, метка внутри ``` и хвост без перевода строки.</summary>
    static string Sample()
    {
        var lines = new List<string> { "# Проба", "", "Текст до | с чертой.", "" };
        foreach (string name in DocTables.Names)
            lines.AddRange([$"<!-- stand:table {name} -->", "| старое | 1 |", "<!-- /stand:table -->", "", $"Проза после {name}."]);
        lines.AddRange(Tail);
        return string.Join("\n", lines);
    }

    static Layer0Result Run(string text, Func<string, string>? readBalance = null) =>
        Layer0.Run(readBalance ?? Repo.ReadBalance, Stand, name => name == Doc ? text.Split('\n') : null);

    static Finding? Get(Layer0Result r, string key) => r.Findings.FirstOrDefault(f => f.Key == key);

    static string K4(Layer0Result r) =>
        string.Join("; ", r.Findings.Where(f => f.Check == "К4" && f.Verdict == Verdict.Miss).Select(f => $"{f.Key}: {f.Text}"));

    static string BreadSummer55(string name)
    {
        string json = Repo.ReadBalance(name);
        if (name != "start") return json;
        var root = JsonNode.Parse(json)!;
        root["stock"]!["goods"]!["bread"]!["summer"] = 55;
        return root.ToJsonString();
    }

    [Probe("К4")]
    [Test]
    public static void K4_block_goes_stale_when_a_number_changes()
    {
        string fresh = DocBlocks.Render(Sample(), Data()).Text;
        Assert.Equal("", K4(Run(fresh)), "только что собранные таблицы не краснеют");
        var r = Run(fresh, BreadSummer55);
        var f = Get(r, $"К4:stale:{Doc}:start-stock");
        Assert.True(f is not null, "нет находки К4 по блоку start-stock. Есть: " + K4(r));
        Assert.Equal(Verdict.Miss, f!.Verdict, "хлеб летом 55 вместо 50 — блок устарел");
        Assert.Contains("в документе «50», в данных «55»", f.Text, "находка называет оба числа");
        Assert.True(Get(r, $"К4:stale:{Doc}:seasons") is null, "блоки, чьи числа не менялись, свежие");
    }

    [Test]
    public static void Docs_run_twice_gives_the_same_text()
    {
        var first = DocBlocks.Render(Sample(), Data());
        Assert.True(first.Changed(Sample()), "первый прогон заполнил блоки");
        Assert.Equal(DocTables.Names.Length, first.Blocks.Count, "блоков столько, сколько имён; метка в ``` — не блок");
        var second = DocBlocks.Render(first.Text, Data());
        Assert.Equal(first.Text, second.Text, "второй прогон ничего не меняет");
        Assert.True(second.Blocks.All(x => x.Fresh) && second.Problems.Count == 0, "после сборки все блоки свежие");
    }

    [Test]
    public static void Unpaired_or_unknown_marker_is_a_finding()
    {
        Assert.Equal(Verdict.Miss, Get(Run("<!-- stand:table seasons -->\n| старое |\n\nПроза."), $"К4:marker:{Doc}:seasons:unclosed")?.Verdict,
            "открытая метка без закрывающей");
        Assert.Equal(Verdict.Miss, Get(Run("Проза.\n<!-- /stand:table -->"), $"К4:marker:{Doc}:close:2")?.Verdict, "закрывающая метка без открывающей");
        Assert.Equal(Verdict.Miss, Get(Run("<!-- stand:table no-such -->\n<!-- /stand:table -->"), $"К4:marker:{Doc}:no-such")?.Verdict, "неизвестное имя блока");
        Assert.Equal(Verdict.Miss, Get(Run("<!-- stand:table seasons\n-->"), $"К4:marker:{Doc}:bad:1")?.Verdict, "метка не одной строкой");
        string open = "<!-- stand:table seasons -->\nПроза, которую нельзя потерять.\n";
        Assert.Equal(open, DocBlocks.Render(open, Data()).Text, "блок без закрывающей метки не переписывается");
    }

    [Test]
    public static void Text_outside_markers_is_left_alone()
    {
        string before = "Начало | с чертой\r\n| своя | таблица |\r\n\r\n```\r\n<!-- stand:table seasons -->\r\n```\r\n";
        string open = "<!-- stand:table buildings -->\r\n", close = "<!-- /stand:table -->\r\n";
        string after = "Хвост с пробелами   \r\n\tи без перевода строки";
        var r = DocBlocks.Render(before + open + "старое\r\n" + close + after, Data());
        Assert.True(r.Text.StartsWith(before + open, StringComparison.Ordinal), "текст до блока и метка не тронуты");
        Assert.True(r.Text.EndsWith(close + after, StringComparison.Ordinal), "метка и текст после блока не тронуты");
        Assert.False(r.Text.Contains("старое", StringComparison.Ordinal), "между метками — только сборка");
        Assert.False(r.Text.Replace("\r\n", "", StringComparison.Ordinal).Contains('\n', StringComparison.Ordinal), "в блоке переводы строки как у документа");
        Assert.Equal(1, r.Blocks.Count, "метка в ``` — не блок");
    }

    // ---------- разбор «stand docs» 29.11: пять мелочей генератора ----------

    static string Row(string table, string first) =>
        DocTables.Build(table, Data())!.First(r => r.StartsWith("| " + first + " |", StringComparison.Ordinal));

    [Test("разбор stand docs 29.11: огород «по очереди»")]
    public static void Rotating_recipe_shows_one_amount_per_set()
    {
        string garden = Row("buildings", "Огород");
        Assert.Contains("по очереди из набора сезона: ", garden, "огород даёт за цикл один овощ из набора");
        Assert.False(garden.Contains("репа ×1, капуста ×1", StringComparison.Ordinal), "не «репа и капуста и лук и горох» за цикл: " + garden);
    }

    [Probe("К4")]
    [Test("разбор stand docs 29.11: генератор молча пропускал то, чего не умеет показать")]
    public static void K4_data_the_table_cannot_show_is_a_finding()
    {
        string fresh = DocBlocks.Render(Sample(), Data()).Text;
        Assert.Equal("", K4(Run(fresh)), "сейчас таблицы показывают все поля данных");
        // подсадка: генератор «разучился» показывать стадо скотного двора
        string[] shown = DocTables.Fields[typeof(Building)].Shown;
        int i = Array.IndexOf(shown, "Herd");
        shown[i] = "—";
        try
        {
            var f = Get(Run(fresh), $"К4:stale:{Doc}:buildings:unshown");
            Assert.True(f is not null, "нет находки о непоказанном поле. Есть: " + K4(Run(fresh)));
            Assert.Equal(Verdict.Miss, f!.Verdict, "поле с данными, которого таблица не показывает, — «мимо» (уровень К4:stale)");
            Assert.Contains("buildings.cattle_yard.herd", f.Text, "находка называет поле");
        }
        finally
        {
            shown[i] = "Herd";
        }
    }

    [Test("разбор stand docs 29.11: генератор молча пропускал то, чего не умеет показать")]
    public static void Every_schema_field_is_shown_or_skipped_on_purpose()
    {
        foreach (var (type, (shown, skipped)) in DocTables.Fields)
        {
            var fields = DocTables.DataProperties(type).Select(p => p.Name).ToList();
            var unknown = fields.Where(n => !shown.Contains(n) && !skipped.Contains(n)).ToList();
            Assert.True(unknown.Count == 0, $"{type.Name}: новое поле схемы — реши, как его показывает таблица документа (DocTables.Fields): " + string.Join(", ", unknown));
            var stale = shown.Concat(skipped).Where(n => !fields.Contains(n)).ToList();
            Assert.True(stale.Count == 0, $"{type.Name}: в DocTables.Fields названы поля, которых в схеме нет: " + string.Join(", ", stale));
        }
    }

    [Test("разбор stand docs 29.11: пометка ячейки")]
    public static void Cell_mark_shows_when_it_differs_from_the_row()
    {
        Assert.Equal("", StatusMarks(Row("trade-levels", "Торжок")), "пометки ячеек как у строки — не повторяются");
        var b = Data(n => n == "trade" ? Patch(Repo.ReadBalance(n), r => r["levels"]![0]!["toll"]!["st"] = "решено") : Repo.ReadBalance(n));
        string row = DocTables.Build("trade-levels", b)!.First(r => r.StartsWith("| Торжок |", StringComparison.Ordinal));
        Assert.Contains("5 кун (решено)", row, "мыт решён, а ступень — прикидка: пометка у числа");
        // геймдизайнер 30.11: железо у торжка — товар позже ступени помечен этапом (правило 15.1), и это не пометка ячейки
        var iron = Data(n => n == "trade" ? Patch(Repo.ReadBalance(n), r => r["levels"]![0]!["sells"]!.AsArray().Add("iron")) : Repo.ReadBalance(n));
        string late = DocTables.Build("trade-levels", iron)!.First(r => r.StartsWith("| Торжок |", StringComparison.Ordinal));
        Assert.Contains($"(с этапа {iron.Good("iron")!.Stage})", late, "железо — с этапа своего товара: пометка этапа на месте");
        Assert.Equal("", StatusMarks(late), "и её не принимают за пометку ячейки");
    }

    /// <summary>Пометки ячеек в строке — «(прикидка)», «(решено)» и остальные из St, через запятую; пометка этапа «(с этапа N)» — не она.</summary>
    static string StatusMarks(string row) =>
        string.Join(", ", Enum.GetValues<St>().Select(s => $"({s.Ru()})").Where(m => row.Contains(m, StringComparison.Ordinal)));

    [Test("разбор stand docs 29.11: §7.2 «Еда — сытность» — в блок")]
    public static void Food_table_lists_every_food_from_data()
    {
        var b = Data();
        var rows = DocTables.Build("food", b)!;
        var foods = b.AllGoods.Where(g => g.Nutrition is not null).ToList();
        var body = rows.Skip(2).Select(Cells).ToList();
        Assert.Equal(foods.Count, body.Count, "строка на каждую еду");
        for (int i = 0; i < foods.Count; i++)
        {
            var (g, c) = (foods[i], body[i]);
            Assert.True(string.Equals(g.Name, c[0], StringComparison.OrdinalIgnoreCase), $"еда «{g.Name}», а в строке «{c[0]}»");
            Assert.Equal(g.FoodKind ?? "—", c[2], $"вид еды у «{g.Name}» — из goods.json");
            Assert.Equal(g.Stage, c[3], $"этап у «{g.Name}»");
            Assert.Equal(g.St.Ru(), c[4], $"пометка у «{g.Name}»");
            Assert.Equal(g.Note ?? "", c[5], $"заметка у «{g.Name}»");
        }
        Assert.Contains("| Мясо | 1,2 | мясо |", rows.First(r => r.StartsWith("| Мясо", StringComparison.Ordinal)), "сытность и вид еды из goods.json");
        Assert.Contains("| Репа | 0,5 | овощи |", rows.First(r => r.StartsWith("| Репа", StringComparison.Ordinal)), "сытность дробью и вид еды");
    }

    [Test("проверка ведущего 29.11: в таблице запаса «не показано» видит и число по сезону")]
    public static void Start_stock_unshown_sees_season_numbers()
    {
        var b = Data();
        Assert.Equal(0, DocTables.Unshown("start-stock", b).Count, "сейчас таблица запаса показывает всё");
        // Новое поле start.field.sown_plots (число по сезону), которого таблица не выводит: берём чужую запись и даём ей путь.
        var ps = b.Entries.OfType<PS>().First(e => e.Path.StartsWith("seasons.", StringComparison.Ordinal));
        typeof(Entry).GetProperty(nameof(Entry.Path))!.SetValue(ps, "start.field.sown_plots");
        Assert.Equal("start.field.sown_plots (PS)", string.Join("; ", DocTables.Unshown("start-stock", b)), "число по сезону, которого нет в строках таблицы, — не показано");
    }

    [Test("разбор stand docs 29.11: у избы посадника пустая цена при «открыто»")]
    public static void Empty_cost_of_an_open_building_says_open()
    {
        Assert.Equal("открыто", Cells(Row("buildings", "Изба посадника"))[2], "цена не «—» (даром), а «открыто» (числа нет)");
        var b = Data(n => n == "buildings" ? Patch(Repo.ReadBalance(n), r => r["buildings"]!.AsArray().First(x => (string?)x!["id"] == "posadnik")!["st"] = "прикидка") : Repo.ReadBalance(n));
        string row = DocTables.Build("buildings", b)!.First(r => r.StartsWith("| Изба посадника |", StringComparison.Ordinal));
        Assert.Equal("—", Cells(row)[2], "пустая цена у решённой постройки — «—»");
    }

    static string Patch(string json, Action<JsonNode> act)
    {
        var root = JsonNode.Parse(json)!;
        act(root);
        return root.ToJsonString();
    }

    static List<string> Cells(string row) => row.Trim().Trim('|').Split('|').Select(c => c.Trim()).ToList();

    // ---------- заявка ведущего 02.12: тропы (13.10) и встречные (13.5) — блоки из разделов map.json ----------

    static readonly (string Table, string Path)[] SectionTables = [("tracks", "map.tracks"), ("meet", "map.meet")];

    static BalanceData MapPatched(Action<JsonNode> act) => Data(n => n == "map" ? Patch(Repo.ReadBalance(n), act) : Repo.ReadBalance(n));

    /// <summary>Заметка из строки числа; строка — по названию числа.</summary>
    static string NoteOf(BalanceData b, string table, P p) =>
        Cells(DocTables.Build(table, b)!.Single(r => string.Equals(Cells(r)[0], p.Name, StringComparison.OrdinalIgnoreCase)))[4];

    [Test("заявка ведущего 02.12: таблицы троп (13.10) и встречных (13.5) — каждое число раздела map.json строкой")]
    public static void Tracks_and_meet_tables_show_every_number_of_their_section()
    {
        var b = Data();
        foreach (var (table, path) in SectionTables)
        {
            var entries = b.Entries.Where(e => e.Path.StartsWith(path + ".", StringComparison.Ordinal)).ToList();
            Assert.True(entries.Count > 0 && entries.All(e => e is P), $"{path}: раздел есть, и в нём одни числа");
            var rows = DocTables.Build(table, b)!;
            Assert.Equal("| | Число | Ед. | Пометка | Заметка |", rows[0], $"{table}: шапка — уговор с геймдизайнером 02.12");
            var body = rows.Skip(2).Select(Cells).ToList();
            Assert.Equal(entries.Count, body.Count, $"{table}: строка на каждое число раздела");
            for (int i = 0; i < entries.Count; i++)
            {
                var (p, c) = ((P)entries[i], body[i]);
                Assert.True(string.Equals(p.Name, c[0], StringComparison.OrdinalIgnoreCase), $"{p.Path}: строка {i + 1} — «{c[0]}», а по порядку полей «{p.Name}»");
                Assert.Equal(Ru.Num(p.Value.ToDecimal()), c[1], $"{p.Path}: число");
                Assert.Equal(p.Unit, c[2], $"{p.Path}: единица");
                Assert.Equal(p.St.Ru(), c[3], $"{p.Path}: пометка");
                Assert.True(c[4].StartsWith(p.Note ?? "", StringComparison.Ordinal), $"{p.Path}: заметка «{p.Note}», а в строке «{c[4]}»");
            }
        }
    }

    [Test("уговор с геймдизайнером 02.12: свой этап и ссылка числа — в заметке, в скобках, если они не как у раздела")]
    public static void Section_number_shows_its_own_stage_and_ref_in_the_note()
    {
        var b = MapPatched(m =>
        {
            var (meet, tracks) = (m["meet"]!, m["tracks"]!);
            meet["yield_ticks"]!["stage"] = "2";
            meet["yield_ticks"]!["ref"] = meet["ref"]!.DeepClone();
            meet["abreast_from"]!["stage"] = meet["stage"]!.DeepClone();
            meet["abreast_from"]!["ref"] = "механика 14.6";
            meet["yield_wear"]!.AsObject().Remove("ref");
            tracks["cap"]!["ref"] = tracks["ref"]!.DeepClone();
            tracks["new_path"]!["stage"] = "3";
            tracks["new_path"]!["ref"] = "механика 14.6";
        });
        var (mt, tr) = (b.Map.Meet!, b.Map.Tracks!);
        static string With(P p, string tags) => (p.Note is { } n ? n + " " : "") + tags;
        Assert.Equal(With(mt.YieldTicks, "(с этапа 2)"), NoteOf(b, "meet", mt.YieldTicks), "свой этап — в скобках, ссылка как у раздела — нет");
        Assert.Equal(With(mt.AbreastFrom, "(механика 14.6)"), NoteOf(b, "meet", mt.AbreastFrom), "ссылка на другой раздел — в скобках, этап как у раздела — нет");
        Assert.Equal(mt.YieldWear.Note ?? "", NoteOf(b, "meet", mt.YieldWear), "без своего этапа и ссылки — одна заметка");
        Assert.Equal(tr.Cap.Note ?? "", NoteOf(b, "tracks", tr.Cap), "ссылка как у своего раздела, а не у соседнего, — не пишется");
        Assert.Equal(With(tr.NewPath, "(с этапа 3; механика 14.6)"), NoteOf(b, "tracks", tr.NewPath), "этап и ссылка вместе — через точку с запятой");
    }

    [Probe("К4")]
    [Test("заявка ведущего 02.12: блок троп или встречных устаревает, когда меняется число раздела")]
    public static void K4_tracks_or_meet_block_goes_stale_when_a_section_number_changes()
    {
        string fresh = DocBlocks.Render(Sample(), Data()).Text;
        Assert.Equal("", K4(Run(fresh)), "только что собранные таблицы не краснеют");
        // у meet — уступка с ношей: yield_ticks + 10 = 25 тиков был бы короче уступки с ношей 22, и таблицы не загрузились бы (13.5)
        foreach (var (table, other, key) in new[] { ("tracks", "meet", "road_from"), ("meet", "tracks", "yield_loaded_ticks") })
        {
            decimal was = (decimal)JsonNode.Parse(Repo.ReadBalance("map"))![table]![key]!["v"]!;
            var r = Run(fresh, n => n == "map" ? Patch(Repo.ReadBalance(n), m => m[table]![key]!["v"] = was + 10) : Repo.ReadBalance(n));
            var f = Get(r, $"К4:stale:{Doc}:{table}");
            Assert.True(f is not null, $"нет находки К4 по блоку {table}. Есть: " + K4(r));
            Assert.Equal(Verdict.Miss, f!.Verdict, $"map.{table}.{key} на 10 больше — блок устарел");
            Assert.Contains($"в документе «{Ru.Num(was)}», в данных «{Ru.Num(was + 10)}»", f.Text, "находка называет оба числа");
            Assert.True(Get(r, $"К4:stale:{Doc}:{other}") is null, $"блок {other}, чьи числа не менялись, свежий");
        }
    }

    [Probe("К4")]
    [Test("заявка ведущего 02.12: таблица чисел раздела не пропускает молча то, чего не умеет показать")]
    public static void K4_section_data_the_table_cannot_show_is_a_finding()
    {
        string fresh = DocBlocks.Render(Sample(), Data()).Text;
        Assert.Equal("", K4(Run(fresh)), "сейчас таблицы троп и встречных показывают всё");
        var b = Data();
        // подсадка 1: генератор «разучился» показывать заметку числа
        string[] shown = DocTables.Fields[typeof(P)].Shown;
        int i = Array.IndexOf(shown, "Note");
        shown[i] = "—";
        try
        {
            var r = Run(fresh);
            foreach (var (table, path) in SectionTables)
            {
                var noted = b.Entries.OfType<P>().First(e => e.Path.StartsWith(path + ".", StringComparison.Ordinal) && e.Note is not null);
                var f = Get(r, $"К4:stale:{Doc}:{table}:unshown");
                Assert.True(f is not null, $"нет находки о непоказанной заметке в {table}. Есть: " + K4(r));
                Assert.Equal(Verdict.Miss, f!.Verdict, "поле с данными, которого таблица не показывает, — «мимо» (уровень К4:stale)");
                Assert.Contains(noted.Path + ".note", f.Text, "находка называет поле");
            }
        }
        finally
        {
            shown[i] = "Note";
        }
        // подсадка 2: в разделе запись не одним числом (промежуток) — таблица её не показывает и говорит об этом
        var pr = b.Entries.OfType<PR>().First();
        typeof(Entry).GetProperty(nameof(Entry.Path))!.SetValue(pr, "map.meet.yield_span");
        Assert.Equal("map.meet.yield_span (PR)", string.Join("; ", DocTables.Unshown("meet", b)), "промежуток в разделе встречных — не показан");
    }

    [Test("решение 29.11")]
    public static void Mechanics_doc_tables_come_from_data()
    {
        var r = DocBlocks.Render(File.ReadAllText(Path.Combine(Repo.Root, "docs", Doc)), Data());
        Assert.True(r.Problems.Count == 0, "метки в механике целы: " + string.Join("; ", r.Problems.Select(p => $"{p.Line}: {p.Title}")));
        foreach (string name in DocTables.Names)
            Assert.True(r.Blocks.Any(x => x.Name == name), $"в механике есть блок «{name}»");
    }
}
