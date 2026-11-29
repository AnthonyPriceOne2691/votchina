using System.Text.Json;
using System.Text.Json.Nodes;
using Votchina.Tools.Stand;

namespace Votchina.Tests;

/// <summary>
/// ./stand.sh diff — сверка «до → после» для заявок судье. Она должна называть каждую перемену
/// и молчать, когда перемен нет: иначе судья не отличит заявку от шума.
/// </summary>
public static class DiffTests
{
    static string Stand(string name) => File.ReadAllText(Path.Combine(Repo.Root, "stand", name + ".json"));

    static Layer0Result Real() => Layer0.Run(Repo.ReadBalance, Stand);

    [Test]
    public static void Same_state_has_no_changes()
    {
        var a = Snapshot.Of(Real());
        Assert.Contains("итог: изменений нет", Diff.Text(a, Snapshot.Of(Real()), "до", "после"), "два прогона одних таблиц");
    }

    [Test]
    public static void Changed_number_shows_verdict_text_and_metric()
    {
        var before = Snapshot.Of(Real());
        var after = Snapshot.Of(Layer0.Run(n => n == "start"
            ? Patch(Repo.ReadBalance(n), r => r["stock"]!["goods"]!["bread"]!["summer"] = 1)
            : Repo.ReadBalance(n), Stand));
        string d = Diff.Text(before, after, "до", "после");
        Assert.Contains("С3:summer: в норме → мимо", d, "вердикт с ключом, было и стало");
        Assert.Contains("start.bread_days.summer:", d, "число метрики");
        Assert.Contains("ТЕКСТЫ НАХОДОК", d, "текст находки поменялся вместе с числом");
        Assert.False(d.Contains("изменений нет", StringComparison.Ordinal), "перемена есть — итог её называет");
    }

    [Test("каждое поле находки и метрики: его перемену сверка называет")]
    public static void Every_field_change_is_seen()
    {
        var f = new Finding("С3", "С3:summer", Verdict.Ok, "0б", "заголовок", "текст", "поправить");
        var m = new Metric("start.x", 1, 2, "дн", "название", "0б", "как");
        foreach (var (field, f2) in Mutants(f))
            Changed(Diff.Text(S([f], [m]), S([f2], [m]), "до", "после"), "находка, поле " + field);
        foreach (var (field, m2) in Mutants(m))
            Changed(Diff.Text(S([f], [m]), S([f], [m2]), "до", "после"), "метрика, поле " + field);
    }

    [Test("свежая проверка 29.11: «никогда» ↔ число — перемена, шум порядка действий — нет")]
    public static void Never_to_number_is_a_change()
    {
        double inf = double.PositiveInfinity;
        var pairs = new (Metric A, Metric B, string What)[]
        {
            (M("w", inf, inf), M("w", 40, 40), "«никогда» → 40"),
            (M("w", 40, 40), M("w", inf, inf), "40 → «никогда»"),
            (M("w", 5, inf), M("w", 5, 50), "верхний край: «никогда» → 50"),
            (M("w", 5, 50), M("w", 5, inf), "верхний край: 50 → «никогда»"),
            (M("w", double.NaN, 1), M("w", 1, 1), "не число → число"),
            (M("w", 100, 100), M("w", 100.5, 100.5), "100 → 100,5: допуск — до девятого знака, а не в доли"),
        };
        foreach (var (a, b, what) in pairs)
            Assert.Equal("w: " + a.Show(3) + " → " + b.Show(3) + " дн · метрика w", BlockOf(Diff.Text(S([], [a]), S([], [b]), "до", "после"), "ЧИСЛА МЕТРИК"), what);
        Assert.Contains("итог: изменений нет", Diff.Text(S([], [M("w", 0.1 + 0.2, inf)]), S([], [M("w", 0.3, inf)]), "до", "после"), "0,1 + 0,2 и 0,3 — одно число");
        Assert.Contains("итог: изменений нет", Diff.Text(S([], [M("w", double.NaN, double.NaN)]), S([], [M("w", double.NaN, double.NaN)]), "до", "после"), "не число и там и там — не перемена");
    }

    [Test("свежая проверка 29.11: новые и ушедшие находки и метрики — каждая своим блоком")]
    public static void New_and_gone_are_named()
    {
        var a = S([F("А1"), F("Б2")], [M("m.old", 1, 1), M("m.both", 2, 2)]);
        var b = S([F("Б2"), F("В3", Verdict.Miss)], [M("m.both", 2, 2), M("m.new", 3, 4)]);
        string d = Diff.Text(a, b, "до", "после");
        Assert.Equal("В3 [мимо] заголовок В3", BlockOf(d, "НОВЫЕ НАХОДКИ"), "новая находка");
        Assert.Equal("А1 [в норме] заголовок А1", BlockOf(d, "УШЛИ НАХОДКИ"), "ушедшая находка");
        Assert.Equal("m.new: 3–4 дн · метрика m.new", BlockOf(d, "НОВЫЕ МЕТРИКИ"), "новая метрика");
        Assert.Equal("m.old: было 1 дн · метрика m.old", BlockOf(d, "УШЛИ МЕТРИКИ"), "ушедшая метрика");
        Assert.Contains("итог: таблицы те же; новые находки 1, ушли находки 1, новые метрики 1, ушли метрики 1", d, "итог считает каждый блок");
    }

    [Test("свежая проверка 29.11: описание метрики поменялось — блок с полем, было и стало")]
    public static void Metric_description_change_is_named()
    {
        var b = new Metric("m", 1, 1, "дн", "метрика m", "2", "иначе");
        string d = Diff.Text(S([], [M("m", 1, 1)]), S([], [b]), "до", "после");
        Assert.Equal("m, этап: «0б» → «2» | m, как считается: «как m» → «иначе»", BlockOf(d, "ОПИСАНИЯ МЕТРИК"), "поля описания");
        Assert.Contains("итог: таблицы те же; описания метрик 2", d, "итог");
    }

    [Test("свежая проверка 29.11: другие таблицы при тех же находках — не «изменений нет»")]
    public static void Tables_change_alone_is_named()
    {
        var f = F("А1");
        Assert.Contains("итог: таблицы другие, а находки и метрики те же", Diff.Text(S([f], [], "c656d1b3"), S([f], [], "deadbeef"), "до", "после"), "только таблицы");
        Assert.Contains("итог: таблицы другие; вердикты 1", Diff.Text(S([f], [], "c656d1b3"), S([F("А1", Verdict.Miss)], [], "deadbeef"), "до", "после"), "таблицы и вердикт");
    }

    [Test("свежая проверка 29.11: отчёт чужого вида — отказ с причиной, а не падение или ложные перемены")]
    public static void Foreign_report_is_refused()
    {
        const string ok = """
            {"tables":"t","findings":[{"Check":"А1","Key":"А1","Verdict":"в норме","Stage":"0а","Title":"т","Text":"х","Fix":null}],
             "metrics":[{"Id":"m","Lo":1,"Hi":"Infinity","Unit":"дн","Title":"т","Stage":"1","How":"к"}],"missing":[]}
            """;
        var good = Snapshot.Parse(ok);
        Assert.Equal(Verdict.Ok, good.Findings[0].Verdict, "образец читается");
        Assert.True(double.IsPositiveInfinity(good.Metrics[0].Hi), "«никогда» читается");
        Assert.Equal(Verdict.Miss, Snapshot.Parse(ok.Replace("\"в норме\"", "2", StringComparison.Ordinal)).Findings[0].Verdict, "старый отчёт: вердикт числом");
        string gap = ok.Replace("\"missing\":[]", "\"missing\":[{\"metric\":\"m\",\"param\":\"p\",\"stage\":\"1\"}]", StringComparison.Ordinal);
        Assert.Equal("m ← p (1)", string.Join("; ", Snapshot.Parse(gap).Missing ?? ["раздела нет"]), "пропуски читаются из файла");
        var bad = new (string What, string Json)[]
        {
            ("пустой файл", ""),
            ("null", "null"),
            ("массив", "[]"),
            ("нет находок", """{"tables":"t"}"""),
            ("находки null", """{"tables":"t","findings":null}"""),
            ("нет таблиц", ok.Replace("\"tables\":\"t\",", "", StringComparison.Ordinal)),
            ("нет ключа", ok.Replace("\"Key\":\"А1\",", "", StringComparison.Ordinal)),
            ("ключ null", ok.Replace("\"Key\":\"А1\"", "\"Key\":null", StringComparison.Ordinal)),
            ("нет этапа", ok.Replace("\"Stage\":\"0а\",", "", StringComparison.Ordinal)),
            ("нет «как поправить»", ok.Replace(",\"Fix\":null", "", StringComparison.Ordinal)),
            ("вердикт чужим словом", ok.Replace("\"в норме\"", "\"красный\"", StringComparison.Ordinal)),
            ("вердикт именем из C#", ok.Replace("\"в норме\"", "\"Miss\"", StringComparison.Ordinal)),
            ("вердикт числом строкой", ok.Replace("\"в норме\"", "\"2\"", StringComparison.Ordinal)),
            ("вердикты через запятую", ok.Replace("\"в норме\"", "\"в норме, мимо\"", StringComparison.Ordinal)),
            ("вердикт другим регистром", ok.Replace("\"в норме\"", "\"В НОРМЕ\"", StringComparison.Ordinal)),
            ("вердикт числом вне списка", ok.Replace("\"в норме\"", "17", StringComparison.Ordinal)),
            ("вердикт меньше нуля", ok.Replace("\"в норме\"", "-1", StringComparison.Ordinal)),
            ("вердикт дробью", ok.Replace("\"в норме\"", "2.0", StringComparison.Ordinal)),
            ("поле дважды", ok.Replace("\"Verdict\":\"в норме\"", "\"Verdict\":\"мимо\",\"Verdict\":\"в норме\"", StringComparison.Ordinal)),
            ("пустая находка в списке", ok.Replace("\"Fix\":null}]", "\"Fix\":null},null]", StringComparison.Ordinal)),
            ("пустая метрика в списке", ok.Replace("\"How\":\"к\"}]", "\"How\":\"к\"},null]", StringComparison.Ordinal)),
            ("пустой пропуск в списке", ok.Replace("\"missing\":[]", "\"missing\":[null]", StringComparison.Ordinal)),
            ("пропуск без числа", ok.Replace("\"missing\":[]", "\"missing\":[{\"metric\":\"m\",\"stage\":\"1\"}]", StringComparison.Ordinal)),
            ("нет числа метрики", ok.Replace("\"Lo\":1,", "", StringComparison.Ordinal)),
            ("нет описания метрики", ok.Replace(",\"How\":\"к\"", "", StringComparison.Ordinal)),
        };
        foreach (var (what, json) in bad)
        {
            Assert.False(json == ok, what + ": подмена не сработала — образец поменялся?");
            Assert.Throws<InvalidDataException>(() => Snapshot.Parse(json), what);
        }
        var twice = Assert.Throws<InvalidDataException>(() => Diff.Text(S([], []), S([F("А1"), F("А1")], []), "до", "после"), "ключ дважды — одна запись выпала бы молча");
        Assert.Contains("после: находка «А1»", twice.Message, "отказ называет отчёт, где ключ дважды");
    }

    [Test("свежая проверка 29.11: не тот файл — код 2 и строка без полного пути")]
    public static void Run_refuses_with_code_2()
    {
        string dir = Path.Combine(Path.GetTempPath(), "votchina-diff-" + Guid.NewGuid().ToString("N"));
        Directory.CreateDirectory(dir);
        string bad = Path.Combine(dir, "layer0.json");
        File.WriteAllText(bad, """{"tables":"t"}""");
        var err = new StringWriter();
        var old = Console.Error;
        try
        {
            Console.SetError(err);
            Assert.Equal(2, DiffCommand.Run(Repo.Root, bad, bad), "чужой вид");
            Assert.Equal(2, DiffCommand.Run(Repo.Root, Path.Combine(dir, "нет.json"), null), "нет файла");
        }
        finally
        {
            Console.SetError(old);
            Directory.Delete(dir, recursive: true);
        }
        string msg = err.ToString();
        Assert.Contains("не отчёт слоя 0", msg, "причина названа");
        Assert.Contains("нет файла отчёта", msg, "причина названа");
        Assert.False(msg.Contains(dir, StringComparison.Ordinal), "полного пути в сообщении нет: " + msg);
    }

    [Test("свежая проверка 29.11: сбой сверки — строка без трассы и без домашней папки, код 2")]
    public static void Run_failure_is_one_line()
    {
        string dir = Path.Combine(Path.GetTempPath(), "votchina-diff-" + Guid.NewGuid().ToString("N"));
        string home = Environment.GetFolderPath(Environment.SpecialFolder.UserProfile);
        var err = new StringWriter();
        var old = Console.Error;
        try
        {
            Report.Write(dir, Real());
            Console.SetError(err);
            int code = DiffCommand.Run(Repo.Root, Path.Combine(dir, "reports", "latest", "layer0.json"), null,
                _ => throw new InvalidOperationException("сбой в " + Path.Combine(home, "секрет")));
            Assert.Equal(2, code, "сбой — код 2");
        }
        finally
        {
            Console.SetError(old);
            Directory.Delete(dir, recursive: true);
        }
        string msg = err.ToString();
        Assert.Contains("сверка не удалась: InvalidOperationException: сбой в ~/секрет", msg, "одна строка с причиной");
        Assert.False(msg.Contains(home + "/", StringComparison.Ordinal) || msg.Contains("   at ", StringComparison.Ordinal), "без домашней папки и трассы: " + msg);
    }

    [Test("свежая проверка 29.11: пропуски бумажной модели («метрика ← число») сверяются")]
    public static void Missing_numbers_are_compared()
    {
        var a = new Snapshot("t", [], [], [Snapshot.Gap("start.x", "start.a", "0б")]);
        var b = new Snapshot("t", [], [], [Snapshot.Gap("start.x", "start.b", "0б")]);
        string d = Diff.Text(a, b, "до", "после");
        Assert.Equal("start.x ← start.b (0б)", BlockOf(d, "НЕ ПОСЧИТАНО: НОВОЕ"), "новый пропуск");
        Assert.Equal("start.x ← start.a (0б)", BlockOf(d, "НЕ ПОСЧИТАНО: УШЛО"), "ушедший пропуск");
        Assert.Contains("итог: изменений нет", Diff.Text(a, new Snapshot("t", [], [], null), "до", "после"), "отчёт без раздела missing — пропуски не сверяем");
        var open = Snapshot.Of(Layer0.Run(n => n == "start"
            ? Patch(Repo.ReadBalance(n), r => r["stock"]!["goods"]!["bread"]!["summer"] = null)
            : Repo.ReadBalance(n), Stand));
        Assert.True(open.Missing?.Any(g => g.Contains("bread", StringComparison.Ordinal)) == true,
            "свежий прогон отдаёт пропуски в сверку: " + string.Join("; ", open.Missing ?? []));
    }

    [Test("свежая проверка 29.11: каждый раздел отчёта сверяется или нарочно вне сверки")]
    public static void Every_report_section_is_compared()
    {
        string[] compared = ["tables", "findings", "metrics", "missing"];
        string[] outside = ["seconds"]; // время счёта, а не состояние проекта
        string dir = Path.Combine(Path.GetTempPath(), "votchina-diff-" + Guid.NewGuid().ToString("N"));
        try
        {
            Report.Write(dir, Real());
            var sections = JsonNode.Parse(File.ReadAllText(Path.Combine(dir, "reports", "latest", "layer0.json")))!.AsObject().Select(kv => kv.Key).ToList();
            Assert.Equal(string.Join(", ", compared.Concat(outside).Order(StringComparer.Ordinal)), string.Join(", ", sections.Order(StringComparer.Ordinal)),
                "новый раздел layer0.json — в сверку (Snapshot и Diff.Text) или сюда, в «вне сверки», с причиной");
        }
        finally
        {
            Directory.Delete(dir, recursive: true);
        }
    }

    [Test]
    public static void Report_file_reads_back_the_same()
    {
        var r = Real();
        Assert.True(r.Paper!.Metrics.Values.Any(m => double.IsPositiveInfinity(m.Hi)), "в отчёте есть «никогда» — проверяем и его");
        string tmp = Path.Combine(Path.GetTempPath(), "votchina-diff-" + Guid.NewGuid().ToString("N"));
        try
        {
            Report.Write(tmp, r);
            string file = Path.Combine(tmp, "reports", "latest", "layer0.json");
            Assert.Contains("итог: изменений нет", Diff.Text(Snapshot.Load(file), Snapshot.Of(r), "файл", "прогон"), "отчёт из файла — тот же, что прогон");
            string raw = File.ReadAllText(file);
            Assert.Contains("\"Verdict\": \"в норме\"", raw, "вердикт в отчёте — словом");
            var kinds = JsonNode.Parse(raw)!["findings"]!.AsArray().Select(x => x!["Verdict"]!.GetValueKind()).Distinct().ToList();
            Assert.Equal(JsonValueKind.String, kinds.Single(), "вердикта числом в новом отчёте нет");
        }
        finally
        {
            Directory.Delete(tmp, recursive: true);
        }
    }

    [Test("отчёты, сохранённые в заявках судье, читаются и сейчас — в старых вердикт записан числом")]
    public static void Saved_reports_still_read()
    {
        var files = Directory.EnumerateFiles(Path.Combine(Repo.Root, "stand"), "layer0.json", SearchOption.AllDirectories).ToList();
        Assert.True(files.Count > 0, "в stand/ есть сохранённые отчёты");
        foreach (string f in files)
            Assert.True(Snapshot.Load(f).Findings.Count > 0, "читается: " + Path.GetRelativePath(Repo.Root, f));
    }

    [Test("вердикт в отчёте: числа старых отчётов закреплены, новые пишут словом")]
    public static void Verdict_numbers_and_words_are_pinned()
    {
        var pinned = new (Verdict V, int N, string Word)[]
        {
            (Verdict.Ok, 0, "в норме"), (Verdict.Edge, 1, "на грани"), (Verdict.Miss, 2, "мимо"),
            (Verdict.NoNumber, 3, "нет числа"), (Verdict.Info, 4, "справочно"), (Verdict.Accepted, 5, "принято владельцем"),
        };
        Assert.Equal(pinned.Length, Enum.GetValues<Verdict>().Length, "новый вердикт — допиши сюда, со следующим числом");
        foreach (var (v, n, word) in pinned)
        {
            Assert.Equal(n, (int)v, $"{v}: число из старых отчётов");
            Assert.Equal(v, JsonSerializer.Deserialize<Verdict>(n.ToString(System.Globalization.CultureInfo.InvariantCulture)), $"{v}: читается числом");
            Assert.Equal(v, JsonSerializer.Deserialize<Verdict>(JsonSerializer.Serialize(v)), $"{v}: пишется и читается");
            Assert.Equal(word, JsonSerializer.Deserialize<string>(JsonSerializer.Serialize(v)), $"{v}: пишется словом");
        }
    }

    [Test("репозиторий публичный: личных путей в заявках нет")]
    public static void Label_has_no_personal_path()
    {
        string home = Environment.GetFolderPath(Environment.SpecialFolder.UserProfile);
        string user = Environment.UserName;
        Assert.Equal("stand/judge/x.json", DiffCommand.Label(Repo.Root, Path.Combine(Repo.Root, "stand", "judge", "x.json")), "внутри проекта — путь от корня");
        Assert.Equal("~/копия/до/layer0.json", DiffCommand.Label(Repo.Root, Path.Combine(home, "копия", "до", "layer0.json")), "в домашней папке — от «~»");
        Assert.Equal("до/layer0.json", DiffCommand.Label(Repo.Root, "/opt/копия/до/layer0.json"), "в других местах — две последние части");
        Assert.Equal("копия/layer0.json", DiffCommand.Label(Repo.Root, "/opt/копия/до/../layer0.json"), "«..» раскрыт до подписи");
        Assert.Equal("…/layer0.json", DiffCommand.Label(Repo.Root, $"/private/tmp/tmp-{user}-Documents-votchina/layer0.json"), "папка с именем пользователя — «…»");
        string up = DiffCommand.Label(Repo.Root, Path.Combine(Repo.Root, "stand", "..", "..", "x", "layer0.json"));
        Assert.False(up.Contains("..", StringComparison.Ordinal), "«..» раскрыт: " + up);
        Assert.True(up == "x/layer0.json" || up.EndsWith("/x/layer0.json", StringComparison.Ordinal), "«..» раскрыт: " + up); // копия вне дома — ровно «x/layer0.json»
        Assert.False(up.Contains(user, StringComparison.OrdinalIgnoreCase), "имени пользователя нет: " + up);
    }

    [Test("свежая проверка 29.11: две копии подписаны по-разному")]
    public static void Two_copies_get_different_labels()
    {
        Assert.Equal(("a/до/layer0.json", "b/до/layer0.json"), DiffCommand.Labels(Repo.Root, "/opt/a/до/layer0.json", "/opt/b/до/layer0.json"), "хвост растёт, пока не разойдутся");
        Assert.Equal(("до/layer0.json", "до/layer0.json"), DiffCommand.Labels(Repo.Root, "/opt/a/до/layer0.json", "/opt/a/до/layer0.json"), "один файл — одна подпись");
    }

    static Finding F(string key, Verdict v = Verdict.Ok) => new(key, key, v, "0б", "заголовок " + key, "текст " + key);

    static Metric M(string id, double lo, double hi) => new(id, lo, hi, "дн", "метрика " + id, "0б", "как " + id);

    static Snapshot S(IReadOnlyList<Finding> f, IReadOnlyList<Metric> m, string tables = "t1") => new(tables, f, m);

    static void Changed(string diff, string what)
    {
        Assert.False(diff.Contains("изменений нет", StringComparison.Ordinal), what + ": перемена не видна\n" + diff);
        Assert.False(diff.Contains("находки и метрики те же", StringComparison.Ordinal), what + ": перемена не видна\n" + diff);
    }

    /// <summary>Строки блока сверки («ЧИСЛА МЕТРИК (2)» и под ним строки с отступом) через « | »; нет блока — пусто.</summary>
    static string BlockOf(string diff, string title)
    {
        var lines = diff.Split('\n');
        int i = Array.FindIndex(lines, l => l.StartsWith(title + " (", StringComparison.Ordinal));
        return i < 0 ? "" : string.Join(" | ", lines.Skip(i + 1).TakeWhile(l => l.StartsWith("  ", StringComparison.Ordinal)).Select(l => l.Trim()));
    }

    /// <summary>Копии записи, в каждой одно поле другое. Поле нового типа — допиши подмену в Other.</summary>
    static IEnumerable<(string Field, T Copy)> Mutants<T>(T x) where T : notnull
    {
        var ctor = typeof(T).GetConstructors().Single();
        var ps = ctor.GetParameters();
        var values = ps.Select(p => typeof(T).GetProperty(p.Name!)!.GetValue(x)).ToArray();
        for (int i = 0; i < ps.Length; i++)
        {
            var copy = (object?[])values.Clone();
            copy[i] = Other(values[i], ps[i].ParameterType);
            yield return (ps[i].Name!, (T)ctor.Invoke(copy));
        }
    }

    static object Other(object? v, Type t) => v switch
    {
        string s => s + "·",
        double d => d + 1,
        Verdict vd => vd == Verdict.Ok ? Verdict.Miss : Verdict.Ok,
        null when t == typeof(string) => "·",
        _ => throw new InvalidOperationException($"нет подмены для поля типа {t.Name}: допиши Other"),
    };

    static string Patch(string json, Action<JsonNode> act)
    {
        var root = JsonNode.Parse(json)!;
        act(root);
        return root.ToJsonString();
    }
}
