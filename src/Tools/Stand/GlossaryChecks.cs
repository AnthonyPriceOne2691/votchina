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

    /// <summary>
    /// Отметки анахронизмов — уже, чем у ушедших (проверка 30.11: «убран…» прощал «убранство», «отмен…» — «отменный», а
    /// «нет» в 40 знаках — всё подряд): перед словом — те же, через одно слово самое большее; после — только «нет», тоже
    /// через одно слово самое большее и без знаков между («Монет нет», «кирпичных труб тоже нет»). Прочее законное —
    /// ok_phrases записи. Шапка (meta.matching.legit_markers_k5) пишет те же списки — сверяет тест.
    /// </summary>
    public static readonly string[] K5Before = ["нет", "без", "вместо"];
    public static readonly string[] K5After = ["нет"];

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
    static readonly Regex K5NegBefore = new($@"(?<!{Letter})({Alt(K5Before)})\s+({Letter}+\s+)?$", Opts);
    static readonly Regex K5NegAfter = new($@"^\s+({Letter}+\s+)?({Alt(K5After)})(?!{Letter})", Opts);

    /// <summary>Окончания прилагательного из двух букв: основа такого слова — без них («водяная» → «водян»).</summary>
    static readonly string[] AdjectiveEnds = ["ая", "яя", "ое", "ее", "ые", "ие", "ый", "ий", "ой"];

    /// <summary>
    /// Падежные окончания существительных и прилагательных, ё сведено к е; пустое — голая основа («монет», «мельниц»).
    /// «ия», «ию», «ием», «ии» — у слов на «-ие» («чаепития»).
    /// </summary>
    static readonly string[] Endings =
    [
        "", "а", "я", "о", "е", "ы", "и", "у", "ю", "ь", "й",
        "ой", "ей", "ою", "ею", "ом", "ем", "ам", "ям", "ами", "ями", "ах", "ях", "ов", "ев",
        "ый", "ий", "ая", "яя", "ое", "ее", "ые", "ие", "ого", "его", "ому", "ему", "ым", "им", "ую", "юю", "ых", "их", "ыми", "ими",
        "ия", "ию", "ием", "ии",
    ];

    static readonly string EndingGroup = "(?:" + string.Join("|", Endings.OrderByDescending(e => e.Length).Select(Regex.Escape)) + ")";

    internal sealed record Gone(string Word, List<string> Forms, string Replaced, string Since, List<string> Ok);

    internal sealed record Term(string Id, string Word, string? Status, List<string> Names, List<string> Avoid, List<string> Ok);

    /// <summary>Анахронизм (список anachronisms): слово с формами, уровень записи («не было», «не подтверждено»…), почему.</summary>
    internal sealed record Anachronism(string Word, List<string> Forms, string Level, string Why, List<string> Ok);

    /// <summary>
    /// Место находки слова «вместо» в документе: начало и конец — от начала документа, строки через «\n»; строгая ли,
    /// и что советует словарь.
    /// </summary>
    internal sealed record Place(string Doc, int Start, int End, bool Strict, string Advice, Finding Finding);

    /// <summary>Словарь, как его поняла сверка, и счёт мест для «проверено».</summary>
    internal sealed class Glossary
    {
        public List<Gone> Gone { get; } = [];
        public List<Term> Terms { get; } = [];
        public List<Anachronism> Anachronisms { get; } = [];
        /// <summary>Места находок «вместо»: анахронизм на том же месте — одна находка, а не две (проверка 30.11).</summary>
        public List<Place> InsteadPlaces { get; } = [];
        public int AnachronismHits { get; set; }
        public int Docs { get; set; }
        public int Hits { get; set; }
        public int Phrases { get; set; }
        public int StrictHits { get; set; }
        public int Hints { get; set; }
        /// <summary>
        /// Места, которые погасил только оборот из ok_phrases (<see cref="Forgiven(Finding)"/>), — у каждого шага свой счёт: ушедшие
        /// слова, слова «вместо» (оба — К3) и анахронизмы (К5). Один общий счёт К3 в строке «проверено» читался как часть
        /// группы «вместо» (досмотр forgiven 06.12).
        /// </summary>
        public int ForgivenGone { get; set; }
        public int ForgivenInstead { get; set; }
        public int ForgivenK5 { get; set; }
    }

    /// <summary>
    /// Прощённое оборотом (решение судьи 02.12, «узкие отметки анахронизмов»): место, которое без оборота из ok_phrases было
    /// бы находкой, — справочная запись с ключом «К3:прощено:…» или «К5:прощено:…». Счёт — «прощено оборотами: N» в сводке
    /// К3 (у каждого шага свой) и К5 (строка «проверено»), места — разделом owner.md: новый оборот, погасивший находку, виден по счёту.
    /// </summary>
    public static bool Forgiven(Finding x) =>
        x.Key.StartsWith("К3:прощено:", StringComparison.Ordinal) || x.Key.StartsWith("К5:прощено:", StringComparison.Ordinal);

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

    /// <summary>
    /// Ушедшие слова: место без отметки рядом и не внутри ok_phrases — находка; одна на слово в строке. Нет находки, а место
    /// погасил оборот, — прощено (<see cref="Forgiven(Finding)"/>), тоже одно на слово в строке.
    /// </summary>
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
                    var open = rx.Matches(text).Where(m => m.Index < len && !Explained(text, len, m)).ToList();
                    var hit = open.FirstOrDefault(m => !Inside(ok, m));
                    if (hit is null)
                    {
                        if (open.Count == 0) continue;
                        g.ForgivenGone++;
                        f.Add(ForgivenPlace("К3", $"К3:прощено:{doc}:{i + 1}:{w.Word}", doc, i, shown, ok, open[0],
                            $"ушедшее слово, с {w.Since} вместо него — «{w.Replaced}»", lines[i]));
                        continue;
                    }
                    g.Hits++;
                    f.Add(new("К3", $"К3:{doc}:{i + 1}:{w.Word}", lv.Of(l => l.K3Obsolete), "0а",
                        $"{doc}, строка {i + 1}: ушедшее слово «{Show(shown, hit)}»",
                        $"с {w.Since} вместо него — «{w.Replaced}»: {Trim(lines[i])}"));
                }
            }
        }
    }

    /// <summary>
    /// Слова «вместо»: строгие и подсказки; место внутри названия термина, внутри оборота или на ушедшей форме — не находка.
    /// Прощено (<see cref="Forgiven(Finding)"/>) — только место внутри оборота: название термина и ушедшая форма — не оборот.
    /// </summary>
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
            var starts = LineStarts(lines);
            for (int i = 0; i < lines.Length; i++)
            {
                var (text, shown, len) = Joined(lines, i);
                var inNames = Spans(names, text);
                var taken = Spans(gone, text); // место ушедшей формы судит список ушедших, с отметками (проверка 30.11)
                foreach (var a in avoid)
                {
                    var ok = Spans(a.OkRx, text);
                    var open = a.Rx.Matches(text).Where(m => m.Index < len && !Inside(inNames, m) && !Overlaps(taken, m)).ToList();
                    var hit = open.FirstOrDefault(m => !Inside(ok, m));
                    string advice = $"словарь {(a.Strict ? "велит" : "советует")}: {string.Join(" или ", a.Use.Distinct())}";
                    if (hit is null)
                    {
                        if (open.Count == 0) continue;
                        g.ForgivenInstead++;
                        f.Add(ForgivenPlace("К3", $"К3:прощено:вместо:{doc}:{i + 1}:{a.Word}", doc, i, shown, ok, open[0],
                            $"слово «вместо» — {advice}", lines[i]));
                        continue;
                    }
                    taken.Add((hit.Index, hit.Index + hit.Length));
                    if (a.Strict) g.StrictHits++;
                    else g.Hints++;
                    var finding = new Finding("К3", $"К3:вместо:{doc}:{i + 1}:{a.Word}", a.Strict ? lv.Of(l => l.K3Obsolete) : Verdict.Info, "0а",
                        $"{doc}, строка {i + 1}: «{Show(shown, hit)}» — {advice}", $"stand/glossary.json, use_instead_of: {Trim(lines[i])}");
                    f.Add(finding);
                    var (start, end) = At(starts, i, hit);
                    g.InsteadPlaces.Add(new(doc, start, end, a.Strict, advice, finding));
                }
            }
        }
    }

    /// <summary>
    /// К5 — анахронизмы в живых документах (решение судьи 2026-11-30-словарь-вопросы-проверки, вопрос 6): слова из списка
    /// anachronisms со всеми падежными формами (<see cref="Inflected"/>), целыми словами. Законно — узкая отметка рядом
    /// (<see cref="K5Before"/>, <see cref="K5After"/>) или место внутри ok_phrases («Монет нет», «вместо полиции»).
    /// Справка не живой документ: там история. Уровень — ключ «К5» в stand/checks.json.
    /// Одно место — одна находка (проверка 30.11: «кремль», «монета» давали и К3 «вместо», и К5): место берёт находка
    /// строже, при равных — К3 «вместо», она говорит, чем заменить; почему слово — анахронизм, дописано в её текст.
    /// В «мест» — находки К5. Прощено (<see cref="Forgiven(Finding)"/>) — место, которое без оборота было бы находкой К5,
    /// даже если его держит находка К3 «вместо»: счёт — у каждой проверки свой.
    /// </summary>
    internal static void Anachronisms(Glossary g, Func<string, string[]?> readDoc, Levels? lv, List<Finding> f)
    {
        var words = g.Anachronisms.Select(a => (A: a, Rx: InflectedWords(a.Forms), Ok: Words(a.Ok))).ToList();
        var level = lv.Of(l => l.K5Anachronism);
        int docs = 0;
        foreach (string doc in ConsistencyChecks.LivingDocs)
        {
            var lines = readDoc(doc);
            if (lines is null) continue;
            docs++;
            var starts = LineStarts(lines);
            for (int i = 0; i < lines.Length; i++)
            {
                var (text, shown, len) = Joined(lines, i);
                foreach (var (a, rx, okRx) in words)
                {
                    var ok = Spans(okRx, text);
                    var open = rx.Matches(text).Where(m => m.Index < len && !Explained(text, len, m, K5NegBefore, K5NegAfter)).ToList();
                    var hit = open.FirstOrDefault(m => !Inside(ok, m));
                    string why = $"{a.Level}: {a.Why}";
                    if (hit is null)
                    {
                        if (open.Count == 0) continue;
                        g.ForgivenK5++;
                        f.Add(ForgivenPlace("К5", $"К5:прощено:{doc}:{i + 1}:{a.Word}", doc, i, shown, ok, open[0], $"анахронизм — {why}", lines[i]));
                        continue;
                    }
                    var (start, end) = At(starts, i, hit);
                    var k3 = g.InsteadPlaces.FirstOrDefault(p => p.Doc == doc && p.Start < end && start < p.End);
                    if (k3 is not null && Weight(k3.Finding.Verdict) >= Weight(level))
                    {
                        // место — у К3 «вместо»: к её тексту — почему это ещё и анахронизм
                        var merged = k3.Finding with { Text = $"{k3.Finding.Text}; анахронизм — {why}" };
                        f[f.IndexOf(k3.Finding)] = merged;
                        g.InsteadPlaces[g.InsteadPlaces.IndexOf(k3)] = k3 with { Finding = merged };
                        continue;
                    }
                    if (k3 is not null)
                    {
                        // К5 строже: место берёт она, совет словаря — в её текст
                        f.Remove(k3.Finding);
                        g.InsteadPlaces.Remove(k3);
                        if (k3.Strict) g.StrictHits--;
                        else g.Hints--;
                    }
                    g.AnachronismHits++;
                    f.Add(new("К5", $"К5:{doc}:{i + 1}:{a.Word}", level, "0а",
                        $"{doc}, строка {i + 1}: анахронизм «{Show(shown, hit)}»",
                        $"{why}{(k3 is null ? "" : $"; {k3.Advice}")}: {Trim(lines[i])}"));
                }
            }
        }
        f.Add(new("К5", "К5", Verdict.Info, "0а", "сверка анахронизмов",
            $"документов {docs}, слов {g.Anachronisms.Count}, мест {g.AnachronismHits}; прощено оборотами: {g.ForgivenK5}"));
    }

    /// <summary>
    /// Прощённое место: одно на слово в строке и только когда у слова в этой строке находки нет; m — первое такое место.
    /// В заголовке — слово и оборот, как в документе.
    /// </summary>
    static Finding ForgivenPlace(string check, string key, string doc, int i, string shown, List<(int Index, int End)> ok, Match m, string what, string line)
    {
        var (from, to) = ok.First(s => s.Index <= m.Index && m.Index + m.Length <= s.End);
        return new(check, key, Verdict.Info, "0а", $"{doc}, строка {i + 1}: «{Show(shown, m)}» прощено оборотом «{shown[from..to].Replace('\n', ' ')}»",
            $"{what}; без оборота — находка: {Trim(line)}");
    }

    /// <summary>Строгость вердикта для «одно место — одна находка»: «мимо», потом «нет числа», «на грани», «справочно».</summary>
    static int Weight(Verdict v) => v switch
    {
        Verdict.Miss => 3,
        Verdict.NoNumber => 2,
        Verdict.Edge => 1,
        _ => 0,
    };

    /// <summary>
    /// Начало каждой строки в документе, собранном через «\n» (string.Join("\n", lines)): место в строке i с позицией p —
    /// это starts[i] + p. Тест сверяет с собранным документом (проверка 02.12, порча M13: начала без перевода строки
    /// сливали оборот на стыке с местом через строку).
    /// </summary>
    public static int[] LineStarts(string[] lines)
    {
        var s = new int[lines.Length];
        for (int i = 1; i < lines.Length; i++) s[i] = s[i - 1] + lines[i - 1].Length + 1;
        return s;
    }

    /// <summary>Место находки в документе: К3 «вместо» и К5 считают его одной функцией, поэтому и сверяют одинаково.</summary>
    static (int Start, int End) At(int[] starts, int i, Match m) => (starts[i] + m.Index, starts[i] + m.Index + m.Length);

    /// <summary>Строка «проверено» для К3: у каждого шага — счёт мест и прощённых оборотами, в своей группе.</summary>
    internal static Finding Summary(Glossary g) => new("К3", "К3", Verdict.Info, "0а", "сверка ушедших слов и слов «вместо»",
        $"документов {g.Docs}, слов {g.Gone.Count}, мест {g.Hits}, прощено оборотами: {g.ForgivenGone}; «вместо» — слов {g.Phrases}, мест {g.StrictHits}, подсказок {g.Hints}, прощено оборотами: {g.ForgivenInstead}");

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

    /// <summary>Слова записи анахронизма со всеми формами (<see cref="Inflected"/>) — целыми словами, длинные первыми.</summary>
    static Regex InflectedWords(IEnumerable<string> forms)
    {
        var list = forms.Select(x => Norm(x).Trim()).Where(x => x.Length > 0).Distinct(StringComparer.OrdinalIgnoreCase)
            .OrderByDescending(x => x.Length).Select(Inflected).Distinct(StringComparer.Ordinal).ToList();
        return list.Count == 0 ? Never : new($"(?<!{Letter})(" + string.Join("|", list) + $")(?!{Letter})", Opts);
    }

    /// <summary>
    /// Слово или оборот со всеми падежными формами (проверка 30.11: «картошки», «водяную мельницу», «полицию», «чаем»
    /// проходили — искались только формы из also): каждое слово — основа и окончание существительного или прилагательного
    /// (<see cref="Endings"/>). Основа — слово без окончания прилагательного из двух букв («ая», «ый»…), иначе без последней
    /// гласной, «ь» или «й»; слово в две буквы и короче («в») — как есть. Беглую гласную («картошек», «досок», «угля»)
    /// правило не видит: такие формы пишут в also.
    /// </summary>
    static string Inflected(string phrase) => string.Join(@"\s+", Regex.Split(phrase.Trim(), @"\s+").Where(w => w.Length > 0).Select(Inflect));

    static string Inflect(string w)
    {
        if (w.Length <= 2) return Regex.Escape(w);
        string stem = w.Length > 4 && AdjectiveEnds.Any(e => w.EndsWith(e, StringComparison.OrdinalIgnoreCase)) ? w[..^2]
            : "аяоеыиуюьй".Contains(char.ToLowerInvariant(w[^1]), StringComparison.Ordinal) ? w[..^1]
            : w;
        return Regex.Escape(stem) + EndingGroup;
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
    static bool Explained(string text, int len, Match m) => Explained(text, len, m, NegBefore, NegAfter);

    /// <summary>То же с отметками before и after — у анахронизмов свои, уже (<see cref="K5Before"/>, <see cref="K5After"/>).</summary>
    static bool Explained(string text, int len, Match m, Regex before, Regex after)
    {
        string ctx = m.Index + m.Length <= len ? text[..len] : text;
        int from = m.Index == 0 ? 0 : ctx.LastIndexOfAny(ClauseEnd, m.Index - 1) + 1;
        return before.IsMatch(ctx[from..m.Index]) || after.IsMatch(ctx[(m.Index + m.Length)..]);
    }

    static string Show(string shown, Match m) => shown.Substring(m.Index, m.Length).Replace('\n', ' ');

    static string Trim(string line)
    {
        line = line.Trim();
        return line.Length <= 140 ? line : line[..140] + "…";
    }
}
