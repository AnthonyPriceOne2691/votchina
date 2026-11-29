using System.Text.Json.Nodes;
using System.Text.RegularExpressions;
using Votchina.Core;
using Votchina.Core.Balance;

namespace Votchina.Tools.Stand;

/// <summary>
/// Слой 0, семейство К: согласованность документов, данных и реестров (план, «Стенд», «Согласованность»).
/// К1 — реестр возможностей против таблиц; К2 — открытые вопросы со сроком; К3 — ушедшие слова в живых документах.
/// Реестры написаны агентами и читаются нестрого (JsonNode): обязательные поля проверяются здесь.
/// Уровни находок и этап проекта — из stand/checks.json (levels, stage_gate): их решает судья.
/// </summary>
public static class ConsistencyChecks
{
    /// <summary>Живые документы для сверки слов. Журналы, записки и разведка — история, там старые слова законны.</summary>
    public static readonly string[] LivingDocs = ["план.md", "механика ядра.md", "производство.md", "визуальный стиль.md"];

    /// <summary>rules — stand/checks.json; null — файл не прочитан: у находок «нет числа», сроки вопросов не сверяются.</summary>
    public static List<Finding> Run(BalanceData b, Func<string, string?> readStand, Func<string, string[]?>? readDoc, ChecksFile? rules)
    {
        var f = new List<Finding>();
        var lv = rules?.Levels;
        if (Parse(readStand("features"), "features", lv, f) is { } features) Steps.Run(f, "К", "реестр возможностей", () => Features(b, features, lv, f));
        if (Parse(readStand("questions"), "questions", lv, f) is { } questions) Steps.Run(f, "К", "реестр вопросов", () => Questions(questions, rules, f));
        if (readDoc is { } rd && Parse(readStand("glossary"), "glossary", lv, f) is { } glossary) Steps.Run(f, "К", "ушедшие слова", () => Obsolete(glossary, rd, lv, f));
        return f;
    }

    /// <summary>Повтор поля в реестре — ошибка чтения (К0), а не тихая подмена и не падение стенда.</summary>
    static readonly System.Text.Json.JsonDocumentOptions NoDuplicates = new() { AllowDuplicateProperties = false };

    static JsonNode? Parse(string? text, string name, Levels? lv, List<Finding> f)
    {
        if (text is null) return null; // файла нет — проверка не идёт, это видно в «проверено»
        try { return JsonNode.Parse(text, null, NoDuplicates); }
        catch (System.Text.Json.JsonException e)
        {
            f.Add(new("К0", $"К0:{name}", lv.Of(l => l.K0Unreadable), "0а", $"stand/{name}.json не читается", e.Message));
            return null;
        }
    }

    // ---------- К1. Реестр возможностей ----------

    static void Features(BalanceData b, JsonNode root, Levels? lv, List<Finding> f)
    {
        var list = root["features"]?.AsArray().OfType<JsonObject>().ToList() ?? [];
        var byId = new Dictionary<string, JsonObject>(StringComparer.Ordinal);
        foreach (var x in list)
        {
            string id = (string?)x["id"] ?? "";
            string? stage = (string?)x["stage"];
            if (id.Length == 0 || !Stages.IsKnown(stage))
            {
                f.Add(new("К1", $"К1:bad:{id}", lv.Of(l => l.K1Bad), "0а", $"реестр возможностей: запись без id или с неизвестным этапом «{stage}»", id));
                continue;
            }
            if (!byId.TryAdd(id, x))
                f.Add(new("К1", $"К1:dup:{id}", lv.Of(l => l.K1Dup), "0а", $"реестр возможностей: повтор id «{id}»", ""));
        }

        void Same(string kind, string id, string name, string stage)
        {
            var hit = byId.TryGetValue(id, out var x) ? x : byId.GetValueOrDefault("role_" + id) is { } r && kind == "роль" ? r : null;
            if (hit is null)
                f.Add(new("К1", $"К1:missing:{id}", lv.Of(l => l.K1Missing), stage, $"в реестре возможностей нет: {name} ({kind})", $"id «{id}» есть в balance, а в stand/features.json — нет"));
            else if ((string?)hit["stage"] != stage)
                f.Add(new("К1", $"К1:stage:{id}", lv.Of(l => l.K1Stage), stage, $"{name}: этап в реестре «{hit["stage"]}», в таблицах «{stage}»", "один из двух неверен"));
        }
        foreach (var bl in b.AllBuildings) Same("постройка", bl.Id, bl.Name, bl.Stage);
        foreach (var g in b.AllGoods) Same("товар", g.Id, g.Name, g.Stage);
        foreach (var r in b.AllRoles) Same("роль", r.Id, r.Name, r.Stage);

        foreach (var (id, x) in byId)
        {
            string stage = (string)x["stage"]!;
            foreach (string need in x["needs"]?.AsArray().Select(n => (string?)n ?? "") ?? [])
            {
                if (!byId.TryGetValue(need, out var y))
                    f.Add(new("К1", $"К1:need:{id}:{need}", lv.Of(l => l.K1Need), stage, $"«{x["name"]}» опирается на «{need}», которого нет в реестре", ""));
                else if (Stages.Index((string)y["stage"]!) > Stages.Index(stage))
                    f.Add(new("К1", $"К1:later:{id}:{need}", lv.Of(l => l.K1Later), stage,
                        $"«{x["name"]}» (этап {stage}) опирается на «{y["name"]}» (этап {y["stage"]})",
                        "зависимость задом наперёд: либо возможность приходит частями по этапам, либо этап указан неверно"));
            }
        }
        f.Add(new("К1", "К1", Verdict.Info, "0а", "реестр возможностей прочитан", $"записей {byId.Count}"));
    }

    // ---------- К2. Вопросы со сроком ----------

    static void Questions(JsonNode root, ChecksFile? rules, List<Finding> f)
    {
        var lv = rules?.Levels;
        string? current = rules?.StageGate.Current;
        var list = root["questions"]?.AsArray().OfType<JsonObject>().ToList() ?? [];
        int open = 0;
        foreach (var q in list)
        {
            string id = (string?)q["id"] ?? "?";
            string status = (string?)q["status"] ?? "";
            string? by = (string?)q["decide_by"];
            if (status == "решён") continue;
            open++;
            if (!Stages.IsKnown(by))
            {
                f.Add(new("К2", $"К2:nodate:{id}", lv.Of(l => l.K2NoDate), "0а", $"вопрос без срока: {q["title"]}", "у открытого вопроса должен быть этап, до которого его решить"));
                continue;
            }
            if (current is not null && Stages.AtMost(by!, current))
                f.Add(new("К2", $"К2:due:{id}", lv.Of(l => l.K2Due), by!, $"вопрос надо решить до этапа {by}: {q["title"]}",
                    $"{q["text"]} Совет: {q["advice"]}"));
        }
        f.Add(new("К2", "К2", Verdict.Info, "0а", "реестр вопросов прочитан",
            $"вопросов {list.Count}, открыто {open}" + (current is null ? "; сроки не сверены — этап проекта не прочитан (stand/checks.json)" : $"; этап проекта {current}")));
    }

    // ---------- К3. Ушедшие слова в живых документах ----------

    static void Obsolete(JsonNode root, Func<string, string[]?> readDoc, Levels? lv, List<Finding> f)
    {
        var words = root["obsolete"]?.AsArray().OfType<JsonObject>().ToList() ?? [];
        int hits = 0, docs = 0;
        foreach (string doc in LivingDocs)
        {
            var lines = readDoc(doc);
            if (lines is null) continue;
            docs++;
            foreach (var w in words)
            {
                string replaced = (string?)w["replaced_by"] ?? "";
                var forms = new[] { (string?)w["word"] ?? "" }.Concat(w["also"]?.AsArray().Select(a => (string?)a ?? "") ?? [])
                    .Where(s => s.Length > 0).ToList();
                var ok = w["ok_phrases"]?.AsArray().Select(a => (string?)a ?? "").Where(s => s.Length > 0).ToList() ?? [];
                var rx = new Regex(@"(?<!\w)(" + string.Join("|", forms.Select(Regex.Escape)) + @")(?!\w)", RegexOptions.IgnoreCase | RegexOptions.CultureInvariant);
                for (int i = 0; i < lines.Length; i++)
                {
                    string line = lines[i];
                    // «Возраста нет», «без семьи», «возраст … ушли» — объяснение, что слова больше нет, а не старое слово.
                    var hit = rx.Matches(line).FirstOrDefault(m => !Explained(line, m));
                    if (hit is null) continue;
                    // Строка, где рядом названа замена или стоит законный оборот, — тоже объяснение.
                    if (replaced.Length > 0 && line.Contains(replaced, StringComparison.OrdinalIgnoreCase)) continue;
                    if (ok.Any(o => line.Contains(o, StringComparison.OrdinalIgnoreCase))) continue;
                    hits++;
                    f.Add(new("К3", $"К3:{doc}:{i + 1}:{w["word"]}", lv.Of(l => l.K3Obsolete), "0а",
                        $"{doc}, строка {i + 1}: ушедшее слово «{hit.Value}»",
                        $"с {w["since"]} вместо него — «{replaced}»: {Trim(line)}"));
                }
            }
        }
        f.Add(new("К3", "К3", Verdict.Info, "0а", "сверка ушедших слов", $"документов {docs}, слов {words.Count}, мест {hits}"));
    }

    static readonly char[] ClauseEnd = ['.', ';', '!', '?'];

    /// <summary>Отрицание перед словом: «нет детей», «без семьи», «вместо довольства» — через одно слово самое большее.</summary>
    static readonly Regex NegBefore = new(@"(?<!\w)(нет|без|вместо)\s+(\w+\s+)?$", RegexOptions.IgnoreCase | RegexOptions.CultureInvariant);

    /// <summary>Отрицание после слова в той же части предложения, не дальше 40 знаков: «возраста нет», «толпа … ушли», «убраны».</summary>
    static readonly Regex NegAfter = new(@"^[^.;!?]{0,40}?(?<!\w)(нет|убран\w*|ушл\w*|ушёл|отмен\w*|устарел\w*|не нужн\w*)(?!\w)", RegexOptions.IgnoreCase | RegexOptions.CultureInvariant);

    static bool Explained(string line, Match m)
    {
        int from = m.Index == 0 ? 0 : line.LastIndexOfAny(ClauseEnd, m.Index - 1) + 1;
        return NegBefore.IsMatch(line[from..m.Index]) || NegAfter.IsMatch(line[(m.Index + m.Length)..]);
    }

    static string Trim(string line)
    {
        line = line.Trim();
        return line.Length <= 140 ? line : line[..140] + "…";
    }
}
