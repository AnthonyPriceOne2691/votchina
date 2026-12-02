using System.Text.Json.Nodes;
using System.Text.RegularExpressions;

namespace Votchina.Tools.Stand;

/// <summary>
/// К3 — ушедшие слова и слова «вместо» (use_instead_of) в живых документах, по шапке словаря (stand/glossary.json,
/// meta.matching). Правила сверки (проверка 30.11):
/// - целые слова без учёта регистра и ё/е; граница слова — буква или цифра: подчёркивание разметки «_слово_» словом не
///   считается; неразрывный пробел — как обычный; пробел внутри оборота — любые пробелы и перевод строки, поэтому оборот
///   на стыке двух строк документа тоже находится (находка — на строке, где он начат);
/// - ушедшее слово законно, если рядом отметка (<see cref="Before"/>, <see cref="After"/>) или место внутри его ok_phrases;
/// - слова «вместо»: строго у «решён» и «в документах», подсказка у «предложен», у «открыт» не проверяются; отметки не
///   спасают, законный оборот — ok_phrases термина, только своё место; место внутри названия термина — не находка;
/// - одно место — одна находка: из слов, что накрывают место, — длинное; место ушедшей формы «вместо» не судит —
///   его судит список ушедших, с отметками;
/// - запись словаря, что не читается (не объект, статус не из кода, поле не список строк), — находка К0, а не тихий выход
///   слова из сверки.
/// </summary>
public static class GlossaryChecks
{
    /// <summary>
    /// Отметки ушедших: перед словом — через одно слово самое большее; после — в той же части предложения, не дальше 40 знаков;
    /// «…» — любое окончание. Источник — код (решение судьи 30.11, «словарь — вопросы»); шапка пишет те же списки
    /// (meta.matching.legit_markers) — сверяет тест.
    /// </summary>
    public static readonly string[] Before = ["нет", "без", "вместо"];
    public static readonly string[] After = ["нет", "убран…", "ушл…", "ушёл", "отмен…", "устарел…", "не нужн…"];

    /// <summary>Статусы терминов, которые знает код; шапка (meta.statuses) пишет те же — иначе К0.</summary>
    public static readonly string[] Strict = ["решён", "в документах"];
    public const string Hint = "предложен";
    public const string Open = "открыт";
    public static readonly string[] Known = [.. Strict, Hint, Open];

    const string Letter = @"[\p{L}\p{Nd}]";
    const RegexOptions Opts = RegexOptions.IgnoreCase | RegexOptions.CultureInvariant;
    static readonly Regex Never = new("(?!)");
    static readonly char[] ClauseEnd = ['.', ';', '!', '?'];
    static readonly Regex NegBefore = new($@"(?<!{Letter})({Alt(Before)})\s+({Letter}+\s+)?$", Opts);
    static readonly Regex NegAfter = new($@"^[^.;!?]{{0,40}}?(?<!{Letter})({Alt(After)})(?!{Letter})", Opts);

    internal sealed record Gone(string Word, List<string> Forms, string Replaced, string Since, List<string> Ok);

    internal sealed record Term(string Id, string Word, string? Status, List<string> Names, List<string> Avoid, List<string> Ok);

    /// <summary>Анахронизм (список anachronisms): слово с формами, уровень записи («не было», «не подтверждено»…), почему.</summary>
    internal sealed record Anachronism(string Word, List<string> Forms, string Level, string Why, List<string> Ok);

    /// <summary>Словарь, как его поняла сверка, и счёт мест для «проверено».</summary>
    internal sealed class Glossary
    {
        public List<Gone> Gone { get; } = [];
        public List<Term> Terms { get; } = [];
        public List<Anachronism> Anachronisms { get; } = [];
        public int AnachronismHits { get; set; }
        public int Docs { get; set; }
        public int Hits { get; set; }
        public int Phrases { get; set; }
        public int StrictHits { get; set; }
        public int Hints { get; set; }
    }

    // ---------- чтение словаря ----------

    internal static Glossary Read(JsonNode root, Levels? lv, List<Finding> f)
    {
        var g = new Glossary();
        HeaderStatuses(root, lv, f);
        foreach (var (n, o) in Records(root, "obsolete", lv, f))
        {
            string word = Text(o, "word");
            if (word.Length == 0)
            {
                f.Add(K0(lv, $"К0:glossary:obsolete:{n}", $"stand/glossary.json: obsolete, запись {n} — без word",
                    $"записано {Cut(o.ToJsonString())}; запись в сверку не идёт"));
                continue;
            }
            g.Gone.Add(new(word, [word, .. List(o, "also", word, lv, f)], Text(o, "replaced_by"), Text(o, "since"), List(o, "ok_phrases", word, lv, f)));
        }
        foreach (var (n, a) in Records(root, "anachronisms", lv, f))
        {
            string word = Text(a, "word");
            if (word.Length == 0)
            {
                f.Add(K0(lv, $"К0:glossary:anachronisms:{n}", $"stand/glossary.json: anachronisms, запись {n} — без word",
                    $"записано {Cut(a.ToJsonString())}; запись в сверку не идёт"));
                continue;
            }
            g.Anachronisms.Add(new(word, [word, .. List(a, "also", word, lv, f)], Text(a, "level"), Text(a, "why"), List(a, "ok_phrases", word, lv, f)));
        }
        foreach (var (_, t) in Records(root, "terms", lv, f))
        {
            string id = Text(t, "id") is { Length: > 0 } s ? s : "?", word = Text(t, "word") is { Length: > 0 } w ? w : id;
            g.Terms.Add(new(id, word, Status(t, id, word, lv, f), [word, .. List(t, "also", id, lv, f)],
                List(t, "use_instead_of", id, lv, f), List(t, "ok_phrases", id, lv, f)));
        }
        return g;
    }

    /// <summary>Статусы шапки — ровно те, что знает код: лишний — термины с ним тихо выпали бы из сверки (проверка 30.11).</summary>
    static void HeaderStatuses(JsonNode root, Levels? lv, List<Finding> f)
    {
        if (root["meta"]?["statuses"] is not JsonObject st)
        {
            f.Add(K0(lv, "К0:glossary:meta:statuses", "stand/glossary.json: в шапке нет statuses", $"код знает статусы {string.Join(", ", Known)}"));
            return;
        }
        foreach (string s in st.Select(kv => kv.Key).Where(s => !Known.Contains(s)))
            f.Add(K0(lv, $"К0:glossary:meta:statuses:{s}", $"stand/glossary.json: в шапке статус «{s}», а код стенда его не знает",
                $"код знает {string.Join(", ", Known)}: термины со статусом «{s}» в сверку не идут — нужна заявка, код и шапка вместе"));
        foreach (string s in Known.Where(s => !st.ContainsKey(s)))
            f.Add(K0(lv, $"К0:glossary:meta:statuses:{s}", $"stand/glossary.json: в шапке нет статуса «{s}», который знает код", "шапка и код расходятся"));
    }

    /// <summary>Статус термина — из тех, что знает код; иначе К0 и null: «вместо» у термина не проверяется, и это видно.</summary>
    static string? Status(JsonObject t, string id, string word, Levels? lv, List<Finding> f)
    {
        string? status = t["status"] is JsonValue v && v.TryGetValue(out string? s) ? s : null;
        if (status is not null && Known.Contains(status)) return status;
        // не строка — сырой JSON: «статус 5», «статус null», а не пустые «» (проверка 30.11)
        string shown = status is not null ? $"«{status}»" : t.TryGetPropertyValue("status", out var raw) ? Cut(raw?.ToJsonString() ?? "null") : "— нет поля";
        f.Add(K0(lv, $"К0:glossary:{id}:status", $"stand/glossary.json: у «{word}» статус {shown} не из списка",
            $"статусы — {string.Join(", ", Known)}; пока статус не из них, «вместо» у термина не проверяется"));
        return null;
    }

    /// <summary>Записи раздела с номерами с 1: не список — К0; запись не объект — К0, а не тихий пропуск.</summary>
    static List<(int N, JsonObject O)> Records(JsonNode root, string field, Levels? lv, List<Finding> f)
    {
        if (root[field] is not JsonArray arr)
        {
            f.Add(K0(lv, $"К0:glossary:{field}", $"stand/glossary.json: {field} — не список", $"записано {Cut(root[field]?.ToJsonString() ?? "null")}"));
            return [];
        }
        var list = new List<(int N, JsonObject O)>();
        for (int i = 0; i < arr.Count; i++)
            if (arr[i] is JsonObject o) list.Add((i + 1, o));
            else f.Add(K0(lv, $"К0:glossary:{field}:{i + 1}", $"stand/glossary.json: {field}, запись {i + 1} — не объект",
                $"записано {Cut(arr[i]?.ToJsonString() ?? "null")}; запись в сверку не идёт"));
        return list;
    }

    /// <summary>Список строк поля: поля нет — пусто; null, не список или элемент не строка — К0, и в сверку идут только строки.</summary>
    static List<string> List(JsonObject o, string field, string who, Levels? lv, List<Finding> f)
    {
        if (!o.TryGetPropertyValue(field, out var node)) return [];
        var items = node is JsonArray arr ? arr.Select(a => a is JsonValue v && v.TryGetValue(out string? s) ? s : null).ToList() : null;
        if (items is null || items.Contains(null))
            f.Add(K0(lv, $"К0:glossary:{who}:{field}", $"stand/glossary.json: у «{who}» {field} — не список строк",
                $"нужен список строк, а записано {Cut(node?.ToJsonString() ?? "null")}; что не строка, в сверку не идёт"));
        return [.. (items ?? []).OfType<string>().Where(s => s.Trim().Length > 0)];
    }

    static string Text(JsonObject o, string field) => o[field] is JsonValue v && v.TryGetValue(out string? s) ? s.Trim() : "";

    static Finding K0(Levels? lv, string key, string title, string text) => new("К0", key, lv.Of(l => l.K0Unreadable), "0а", title, text);

    static string Cut(string s) => s.Length <= 80 ? s : s[..80] + "…";

    // ---------- сверка документов ----------

    /// <summary>Ушедшие слова: место без отметки рядом и не внутри ok_phrases — находка; одна на слово в строке.</summary>
    internal static void Obsolete(Glossary g, Func<string, string[]?> readDoc, Levels? lv, List<Finding> f)
    {
        var words = g.Gone.Select(w => (W: w, Rx: Words(w.Forms), Ok: Words(w.Ok))).ToList();
        foreach (string doc in ConsistencyChecks.LivingDocs)
        {
            var lines = readDoc(doc);
            if (lines is null) continue;
            g.Docs++;
            for (int i = 0; i < lines.Length; i++)
            {
                var (text, shown, len) = Joined(lines, i);
                foreach (var (w, rx, okRx) in words)
                {
                    var ok = Spans(okRx, text);
                    var hit = rx.Matches(text).FirstOrDefault(m => m.Index < len && !Inside(ok, m) && !Explained(text, len, m));
                    if (hit is null) continue;
                    g.Hits++;
                    f.Add(new("К3", $"К3:{doc}:{i + 1}:{w.Word}", lv.Of(l => l.K3Obsolete), "0а",
                        $"{doc}, строка {i + 1}: ушедшее слово «{Show(shown, hit)}»",
                        $"с {w.Since} вместо него — «{w.Replaced}»: {Trim(lines[i])}"));
                }
            }
        }
    }

    /// <summary>Слова «вместо»: строгие и подсказки; место внутри названия термина, внутри оборота или на ушедшей форме — не находка.</summary>
    internal static void InsteadOf(Glossary g, Func<string, string[]?> readDoc, Levels? lv, List<Finding> f)
    {
        var names = Words(g.Terms.SelectMany(t => t.Names));
        var gone = Words(g.Gone.SelectMany(o => o.Forms));
        var avoid = Avoid(g);
        g.Phrases = avoid.Count;
        foreach (string doc in ConsistencyChecks.LivingDocs)
        {
            var lines = readDoc(doc);
            if (lines is null) continue;
            for (int i = 0; i < lines.Length; i++)
            {
                var (text, shown, len) = Joined(lines, i);
                var inNames = Spans(names, text);
                var taken = Spans(gone, text); // место ушедшей формы судит список ушедших, с отметками (проверка 30.11)
                foreach (var a in avoid)
                {
                    var ok = Spans(a.OkRx, text);
                    var hit = a.Rx.Matches(text).FirstOrDefault(m => m.Index < len && !Inside(inNames, m) && !Inside(ok, m) && !Overlaps(taken, m));
                    if (hit is null) continue;
                    taken.Add((hit.Index, hit.Index + hit.Length));
                    if (a.Strict) g.StrictHits++;
                    else g.Hints++;
                    f.Add(new("К3", $"К3:вместо:{doc}:{i + 1}:{a.Word}", a.Strict ? lv.Of(l => l.K3Obsolete) : Verdict.Info, "0а",
                        $"{doc}, строка {i + 1}: «{Show(shown, hit)}» — словарь {(a.Strict ? "велит" : "советует")}: {string.Join(" или ", a.Use.Distinct())}",
                        $"stand/glossary.json, use_instead_of: {Trim(lines[i])}"));
                }
            }
        }
    }

    /// <summary>
    /// К5 — анахронизмы в живых документах (решение судьи 2026-11-30-словарь-вопросы-проверки, вопрос 6): слова из списка
    /// anachronisms с формами — по тем же правилам, что ушедшие: целые слова, отметка рядом (<see cref="Before"/>,
    /// <see cref="After"/>) или место внутри ok_phrases — законно («Монет нет», «вместо полиции»). Справка не живой документ:
    /// там история. Уровень — ключ «К5» в stand/checks.json.
    /// </summary>
    internal static void Anachronisms(Glossary g, Func<string, string[]?> readDoc, Levels? lv, List<Finding> f)
    {
        var words = g.Anachronisms.Select(a => (A: a, Rx: Words(a.Forms), Ok: Words(a.Ok))).ToList();
        int docs = 0;
        foreach (string doc in ConsistencyChecks.LivingDocs)
        {
            var lines = readDoc(doc);
            if (lines is null) continue;
            docs++;
            for (int i = 0; i < lines.Length; i++)
            {
                var (text, shown, len) = Joined(lines, i);
                foreach (var (a, rx, okRx) in words)
                {
                    var ok = Spans(okRx, text);
                    var hit = rx.Matches(text).FirstOrDefault(m => m.Index < len && !Inside(ok, m) && !Explained(text, len, m));
                    if (hit is null) continue;
                    g.AnachronismHits++;
                    f.Add(new("К5", $"К5:{doc}:{i + 1}:{a.Word}", lv.Of(l => l.K5Anachronism), "0а",
                        $"{doc}, строка {i + 1}: анахронизм «{Show(shown, hit)}»",
                        $"{a.Level}: {a.Why}: {Trim(lines[i])}"));
                }
            }
        }
        f.Add(new("К5", "К5", Verdict.Info, "0а", "сверка анахронизмов", $"документов {docs}, слов {g.Anachronisms.Count}, мест {g.AnachronismHits}"));
    }

    /// <summary>Строка «проверено» для К3: счёт мест обоих шагов.</summary>
    internal static Finding Summary(Glossary g) => new("К3", "К3", Verdict.Info, "0а", "сверка ушедших слов и слов «вместо»",
        $"документов {g.Docs}, слов {g.Gone.Count}, мест {g.Hits}; «вместо» — слов {g.Phrases}, мест {g.StrictHits}, подсказок {g.Hints}");

    /// <summary>
    /// Слова «вместо» по терминам; одно слово у нескольких терминов — одна запись: строгое, если строго хоть у одного.
    /// Слово, которое уже в ушедших, здесь не проверяется. Порядок — сначала строгие, потом подсказки, внутри — длинные
    /// первыми: место берёт длинное слово («водяная мельница», а не «мельница» внутри неё), а строгое слово внутри длинной
    /// подсказки не прячется под ней (проверка 30.11).
    /// </summary>
    static List<Avoided> Avoid(Glossary g)
    {
        var gone = g.Gone.SelectMany(o => o.Forms).Select(Norm).ToHashSet(StringComparer.OrdinalIgnoreCase);
        var avoid = new Dictionary<string, Avoided>(StringComparer.OrdinalIgnoreCase);
        foreach (var t in g.Terms)
        {
            bool strict = t.Status is not null && Strict.Contains(t.Status);
            if (!strict && t.Status != Hint) continue; // «открыт» и статус не из кода (К0) — не проверяются
            foreach (string w in t.Avoid.Where(w => !gone.Contains(Norm(w))))
            {
                string key = Norm(w);
                var a = avoid.TryGetValue(key, out var had) ? had : avoid[key] = new Avoided(w);
                a.Strict |= strict;
                a.Use.Add($"{t.Word} ({t.Status})");
                a.Ok.AddRange(t.Ok);
            }
        }
        return [.. avoid.Values.OrderByDescending(a => a.Strict).ThenByDescending(a => Norm(a.Word).Length).ThenBy(a => a.Word, StringComparer.Ordinal)];
    }

    sealed class Avoided(string word)
    {
        public string Word { get; } = word;
        public Regex Rx { get; } = Words([word]);
        public bool Strict { get; set; }
        public List<string> Use { get; } = [];
        public List<string> Ok { get; } = [];
        Regex? okRx;
        public Regex OkRx => okRx ??= Words(Ok);
    }

    // ---------- слова и места ----------

    /// <summary>Текст для сверки: ё/е сведены. Длина та же — места совпадают с исходным.</summary>
    static string Norm(string s) => s.Replace('ё', 'е').Replace('Ё', 'Е');

    /// <summary>Целые слова и обороты: граница — буква или цифра; пробел внутри оборота — любые пробелы и перевод строки.</summary>
    static Regex Words(IEnumerable<string> forms)
    {
        var list = forms.Select(x => Norm(x).Trim()).Where(x => x.Length > 0).Distinct(StringComparer.OrdinalIgnoreCase).OrderByDescending(x => x.Length).ToList();
        // без слов — ничего не ловит: пустая группа «()» нашла бы пустое место в каждой строке
        return list.Count == 0 ? Never : new($"(?<!{Letter})(" + string.Join("|", list.Select(Pattern)) + $")(?!{Letter})", Opts);
    }

    /// <summary>
    /// Оборот — слова через любые пробелы: \s в .NET ловит и неразрывный пробел, и перевод строки; режем оборот словаря
    /// тоже по любому пробелу — неразрывный пробел в самом словаре тоже пробел.
    /// </summary>
    static string Pattern(string phrase) => string.Join(@"\s+", Regex.Split(phrase.Trim(), @"\s+").Where(w => w.Length > 0).Select(Regex.Escape));

    /// <summary>Отметки — для регулярного выражения: «…» — любое окончание.</summary>
    static string Alt(IEnumerable<string> markers) =>
        string.Join("|", markers.Select(m => Pattern(Norm(m)).Replace("…", Letter + "*", StringComparison.Ordinal)));

    /// <summary>Строка i и следующая через перевод строки: оборот на стыке находится; len — длина строки i (находка — там, где начато).</summary>
    static (string Text, string Shown, int Len) Joined(string[] lines, int i)
    {
        string shown = lines[i] + (i + 1 < lines.Length ? "\n" + lines[i + 1] : "");
        return (Norm(shown), shown, lines[i].Length);
    }

    static List<(int Index, int End)> Spans(Regex rx, string text) => [.. rx.Matches(text).Select(m => (m.Index, m.Index + m.Length))];

    static bool Inside(List<(int Index, int End)> spans, Match m) => spans.Any(s => s.Index <= m.Index && m.Index + m.Length <= s.End);

    static bool Overlaps(List<(int Index, int End)> spans, Match m) => spans.Any(s => s.Index < m.Index + m.Length && m.Index < s.End);

    /// <summary>Отметка рядом с ушедшим словом: в его строке, а у оборота на стыке — вместе со следующей строкой.</summary>
    static bool Explained(string text, int len, Match m)
    {
        string ctx = m.Index + m.Length <= len ? text[..len] : text;
        int from = m.Index == 0 ? 0 : ctx.LastIndexOfAny(ClauseEnd, m.Index - 1) + 1;
        return NegBefore.IsMatch(ctx[from..m.Index]) || NegAfter.IsMatch(ctx[(m.Index + m.Length)..]);
    }

    static string Show(string shown, Match m) => shown.Substring(m.Index, m.Length).Replace('\n', ' ');

    static string Trim(string line)
    {
        line = line.Trim();
        return line.Length <= 140 ? line : line[..140] + "…";
    }
}
