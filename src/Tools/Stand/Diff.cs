using System.Text;
using System.Text.Json;
using System.Text.Json.Serialization;
using Votchina.Core;

namespace Votchina.Tools.Stand;

/// <summary>
/// Снимок слоя 0 для сравнения: находки, метрики и пропуски бумажной модели («метрика ← число (этап)»). Из свежего
/// прогона или из reports/…/layer0.json. Из отчёта сверяются все разделы, кроме seconds: это время счёта, а не
/// состояние проекта (тест держит список разделов). Missing null — пропусков в отчёте нет, их не сверяем.
/// </summary>
public sealed record Snapshot(string Tables, IReadOnlyList<Finding> Findings, IReadOnlyList<Metric> Metrics, IReadOnlyList<string>? Missing = null)
{
    public static Snapshot Of(Layer0Result r) =>
        new(r.TablesHash, r.Findings, r.Paper?.Metrics.Values.OrderBy(m => m.Id, StringComparer.Ordinal).ToList() ?? [],
            r.Paper?.Missing.Select(m => Gap(m.Metric, m.Param, m.Stage)).ToList());

    /// <summary>Пропуск бумажной модели строкой — так он идёт в сверку.</summary>
    public static string Gap(string metric, string param, string stage) => $"{metric} ← {param} ({stage})";

    /// <summary>Вид файла: метрик и пропусков может не быть (бумажная модель не посчиталась), остальное обязательно.</summary>
    sealed record File(string Tables, List<Finding> Findings, List<Metric>? Metrics = null, List<MissingEntry>? Missing = null);

    sealed record MissingEntry(string Metric, string Param, string Stage);

    /// <summary>
    /// Отчёт пишет верхние поля строчными (tables, findings), а поля находок и метрик — как в C#. Чтение строгое:
    /// нет поля или пусто там, где пусто не бывает, — отказ с местом в файле, а не ложные «перемены» или падение.
    /// </summary>
    static readonly JsonSerializerOptions Read = new()
    {
        PropertyNameCaseInsensitive = true,
        NumberHandling = JsonNumberHandling.AllowNamedFloatingPointLiterals,
        RespectNullableAnnotations = true,
        RespectRequiredConstructorParameters = true,
        AllowDuplicateProperties = false,
    };

    /// <summary>layer0.json, как его пишет Report.Write. Не тот вид — InvalidDataException с причиной.</summary>
    public static Snapshot Load(string path) => Parse(System.IO.File.ReadAllText(path));

    public static Snapshot Parse(string json)
    {
        File? f;
        try { f = JsonSerializer.Deserialize<File>(json, Read); }
        catch (JsonException e) { throw new InvalidDataException("не отчёт слоя 0: " + e.Message, e); }
        if (f is null) throw new InvalidDataException("пустой отчёт");
        // Строгое чтение не смотрит внутрь списков: null в списке — тоже отказ, а не падение дальше.
        if (f.Findings.Contains(null!) || (f.Metrics?.Contains(null!) ?? false) || (f.Missing?.Contains(null!) ?? false))
            throw new InvalidDataException("не отчёт слоя 0: пустая запись (null) в findings, metrics или missing");
        return new(f.Tables, f.Findings, f.Metrics ?? [], f.Missing?.Select(m => Gap(m.Metric, m.Param, m.Stage)).ToList());
    }
}

/// <summary>
/// Сверка «до → после» по каждой находке и метрике: что ушло, что пришло, какой вердикт, текст или число поменялись.
/// Её кладут в заявку судье, а судья повторяет одной командой: ./stand.sh diff &lt;layer0.json «до»&gt;.
/// Перемена, которую сверка не назвала, для судьи — «изменений нет»: поэтому каждое поле находки и метрики
/// входит в какой-то блок, а итог считает все блоки и таблицы (тесты держат и то и другое).
/// </summary>
public static class Diff
{
    public static string Text(Snapshot a, Snapshot b, string fromLabel, string toLabel)
    {
        var fa = ByKey(a.Findings, x => x.Key, "находка", fromLabel);
        var fb = ByKey(b.Findings, x => x.Key, "находка", toLabel);
        var ma = ByKey(a.Metrics, m => m.Id, "метрика", fromLabel);
        var mb = ByKey(b.Metrics, m => m.Id, "метрика", toLabel);
        bool gaps = a.Missing is not null && b.Missing is not null; // в отчёте без раздела missing пропуски не сверяем
        var ga = (a.Missing ?? []).ToHashSet(StringComparer.Ordinal);
        var gb = (b.Missing ?? []).ToHashSet(StringComparer.Ordinal);
        var both = Common(fa, fb);
        var bothM = Common(ma, mb);
        (string Title, List<string> Lines)[] blocks =
        [
            ("ВЕРДИКТЫ", both.Where(k => fa[k].Verdict != fb[k].Verdict)
                .Select(k => $"{k}: {fa[k].Verdict.Ru()} → {fb[k].Verdict.Ru()} · {fb[k].Title}").ToList()),
            ("НОВЫЕ НАХОДКИ", Only(fb, fa).Select(k => $"{k} [{fb[k].Verdict.Ru()}] {fb[k].Title}").ToList()),
            ("УШЛИ НАХОДКИ", Only(fa, fb).Select(k => $"{k} [{fa[k].Verdict.Ru()}] {fa[k].Title}").ToList()),
            ("ТЕКСТЫ НАХОДОК", both.SelectMany(k => Fields(k, Words(fa[k]), Words(fb[k]))).ToList()),
            ("ЧИСЛА МЕТРИК", bothM.Where(k => !Same(ma[k].Lo, mb[k].Lo) || !Same(ma[k].Hi, mb[k].Hi))
                .Select(k => $"{k}: {ma[k].Show(3)} → {mb[k].Show(3)} {mb[k].Unit} · {mb[k].Title}").ToList()),
            ("НОВЫЕ МЕТРИКИ", Only(mb, ma).Select(k => $"{k}: {mb[k].Show(3)} {mb[k].Unit} · {mb[k].Title}").ToList()),
            ("УШЛИ МЕТРИКИ", Only(ma, mb).Select(k => $"{k}: было {ma[k].Show(3)} {ma[k].Unit} · {ma[k].Title}").ToList()),
            ("ОПИСАНИЯ МЕТРИК", bothM.SelectMany(k => Fields(k, Words(ma[k]), Words(mb[k]))).ToList()),
            ("НЕ ПОСЧИТАНО: НОВОЕ", gaps ? gb.Except(ga).Order(StringComparer.Ordinal).ToList() : []),
            ("НЕ ПОСЧИТАНО: УШЛО", gaps ? ga.Except(gb).Order(StringComparer.Ordinal).ToList() : []),
        ];

        var sb = new StringBuilder();
        sb.AppendLine($"СРАВНЕНИЕ · {fromLabel} → {toLabel}");
        sb.AppendLine($"таблицы {a.Tables} → {b.Tables}; находок {a.Findings.Count} → {b.Findings.Count}; метрик {a.Metrics.Count} → {b.Metrics.Count}");
        foreach (var (title, lines) in blocks)
        {
            if (lines.Count == 0) continue;
            sb.AppendLine($"{title} ({lines.Count})");
            foreach (string l in lines) sb.AppendLine("  " + l);
        }
        sb.Append(Total(!string.Equals(a.Tables, b.Tables, StringComparison.Ordinal), blocks));
        return sb.ToString();
    }

    /// <summary>Итог называет каждый непустой блок и перемену таблиц: «изменений нет» — только когда нет ничего.</summary>
    static string Total(bool tables, (string Title, List<string> Lines)[] blocks)
    {
        var named = blocks.Where(x => x.Lines.Count > 0).Select(x => $"{x.Title.ToLowerInvariant()} {x.Lines.Count}").ToList();
        if (named.Count == 0) return tables ? "итог: таблицы другие, а находки и метрики те же" : "итог: изменений нет";
        return $"итог: таблицы {(tables ? "другие" : "те же")}; " + string.Join(", ", named);
    }

    /// <summary>Поля находки, кроме ключа и вердикта (у них свои блоки). Новое поле находки — сюда, иначе его перемену не видно.</summary>
    static (string Name, string Value)[] Words(Finding x) =>
        [("проверка", x.Check), ("этап", x.Stage), ("заголовок", x.Title), ("текст", x.Text), ("как поправить", x.Fix ?? "")];

    /// <summary>Поля метрики, кроме имени и чисел (у них свои блоки).</summary>
    static (string Name, string Value)[] Words(Metric x) =>
        [("название", x.Title), ("единица", x.Unit), ("этап", x.Stage), ("как считается", x.How)];

    static IEnumerable<string> Fields(string key, (string Name, string Value)[] a, (string Name, string Value)[] b) =>
        a.Zip(b).Where(p => !string.Equals(p.First.Value, p.Second.Value, StringComparison.Ordinal))
            .Select(p => $"{key}, {p.First.Name}: «{p.First.Value}» → «{p.Second.Value}»");

    /// <summary>По ключу. Повтор ключа — отказ с подписью отчёта: иначе одна из двух записей молча выпала бы из сверки.</summary>
    static Dictionary<string, T> ByKey<T>(IEnumerable<T> items, Func<T, string> key, string what, string label)
    {
        var d = new Dictionary<string, T>(StringComparer.Ordinal);
        foreach (var x in items)
            if (!d.TryAdd(key(x), x))
                throw new InvalidDataException($"{label}: {what} «{key(x)}» в отчёте дважды — сверять нельзя");
        return d;
    }

    static List<string> Common<T>(Dictionary<string, T> x, Dictionary<string, T> y) =>
        x.Keys.Intersect(y.Keys, StringComparer.Ordinal).Order(StringComparer.Ordinal).ToList();

    static IEnumerable<string> Only<T>(Dictionary<string, T> x, Dictionary<string, T> y) =>
        x.Keys.Except(y.Keys, StringComparer.Ordinal).Order(StringComparer.Ordinal);

    /// <summary>
    /// Числа равны до девятого знака: порядок действий в коде не должен давать «изменений».
    /// Бесконечность («никогда») — только точно: ∞ − 40 = ∞, и допуск в долях от ∞ проглотил бы переход.
    /// </summary>
    static bool Same(double x, double y) =>
        x.Equals(y) || (double.IsFinite(x) && double.IsFinite(y)
                        && Math.Abs(x - y) <= 1e-9 * Math.Max(1, Math.Max(Math.Abs(x), Math.Abs(y))));
}

/// <summary>
/// ./stand.sh diff &lt;layer0.json «до»&gt; [&lt;layer0.json «после»&gt;] — без второго: с нынешним состоянием проекта.
/// Относительные пути — от корня проекта: stand.sh сначала переходит в него.
/// </summary>
public static class DiffCommand
{
    /// <summary>
    /// Не тот файл — строка с подписью файла и код 2. Любой другой сбой — тоже одна строка и код 2, без трассы стека:
    /// в трассе полные пути, а вывод кладут в заявки.
    /// </summary>
    public static int Run(string root, string from, string? to) => Run(root, from, to, Layer0.Run);

    /// <summary>То же со своим счётом «сейчас» — тест подкладывает в него сбой.</summary>
    public static int Run(string root, string from, string? to, Func<string, Layer0Result> now)
    {
        string a = Path.GetFullPath(from);
        string? b = to is null ? null : Path.GetFullPath(to);
        var (la, lb) = b is null ? (Label(root, a), "сейчас") : Labels(root, a, b);
        try
        {
            var before = Load(a, la);
            var after = b is null ? Snapshot.Of(now(root)) : Load(b, lb);
            Console.WriteLine(Diff.Text(before, after, la, lb));
            return 0;
        }
        catch (InvalidDataException e)
        {
            Console.Error.WriteLine(e.Message);
            return 2;
        }
        catch (Exception e) when (e is not OutOfMemoryException) // нарочно любой: сбой — строкой без трассы, а не падением с путями
        {
            string home = Environment.GetFolderPath(Environment.SpecialFolder.UserProfile);
            string msg = home.Length > 0 ? e.Message.Replace(home, "~", StringComparison.Ordinal) : e.Message;
            Console.Error.WriteLine($"сверка не удалась: {e.GetType().Name}: {msg}");
            return 2;
        }
    }

    static Snapshot Load(string path, string label)
    {
        if (!File.Exists(path)) throw new InvalidDataException($"нет файла отчёта: {label}");
        try { return Snapshot.Load(path); }
        catch (InvalidDataException e) { throw new InvalidDataException($"{label}: {e.Message}", e); }
        catch (IOException e) { throw new InvalidDataException($"{label}: файл не читается ({e.GetType().Name})", e); }
        catch (UnauthorizedAccessException e) { throw new InvalidDataException($"{label}: нет доступа к файлу", e); }
    }

    /// <summary>
    /// Подпись файла без личного: внутри проекта — путь от корня, в домашней папке — от «~», в других местах —
    /// последние <paramref name="tail"/> части. Часть с именем пользователя или «Users» — «…»: вывод кладут
    /// в заявки, а репозиторий публичный (гейт коммита не пускает /Users/…).
    /// </summary>
    public static string Label(string root, string path, int tail = 2)
    {
        string full = Path.GetFullPath(path);
        if (Inside(root, full) is { } rel) return Clean(rel);
        string home = Environment.GetFolderPath(Environment.SpecialFolder.UserProfile);
        if (home.Length > 0 && Inside(home, full) is { } own) return "~/" + Clean(own);
        var parts = full.Split(Path.DirectorySeparatorChar, StringSplitOptions.RemoveEmptyEntries);
        return Clean(string.Join(Path.DirectorySeparatorChar, parts.TakeLast(tail)));
    }

    /// <summary>Подписи пары: хвост растёт, пока подписи двух разных файлов не разойдутся.</summary>
    public static (string From, string To) Labels(string root, string from, string to)
    {
        bool same = string.Equals(Path.GetFullPath(from), Path.GetFullPath(to), StringComparison.Ordinal);
        for (int tail = 2; ; tail++)
        {
            var (a, b) = (Label(root, from, tail), Label(root, to, tail));
            if (same || a != b || tail >= 64) return (a, b);
        }
    }

    /// <summary>Путь от папки или null, если файл не в ней (в том числе через «..»).</summary>
    static string? Inside(string dir, string full)
    {
        string rel = Path.GetRelativePath(dir, full);
        bool outside = rel == ".." || rel.StartsWith(".." + Path.DirectorySeparatorChar, StringComparison.Ordinal) || Path.IsPathRooted(rel);
        return outside ? null : rel;
    }

    /// <summary>Временные папки сессий называются по пути проекта, с именем пользователя внутри, — их тоже в «…».</summary>
    static string Clean(string rel)
    {
        string user = Environment.UserName;
        bool Personal(string p) => p == "Users" || (user.Length >= 3 && p.Contains(user, StringComparison.OrdinalIgnoreCase));
        return string.Join('/', rel.Split(Path.DirectorySeparatorChar).Select(p => Personal(p) ? "…" : p));
    }
}
