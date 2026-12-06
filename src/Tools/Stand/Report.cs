using System.Text;
using System.Text.Json;
using Votchina.Core;

namespace Votchina.Tools.Stand;

/// <summary>Отчёты слоя 0: сводка для сессии (до 40 строк), страница владельцу, данные для «до и после».</summary>
public static class Report
{
    static string Sentence(string t)
    {
        t = t.Trim();
        if (t.Length == 0) return t;
        t = char.ToUpperInvariant(t[0]) + t[1..];
        return t.EndsWith('.') || t.EndsWith('?') || t.EndsWith('!') ? t : t + ".";
    }

    static string Counts(IEnumerable<Finding> fs)
    {
        var list = fs.ToList();
        int C(Verdict v) => list.Count(x => x.Verdict == v);
        return $"в норме {C(Verdict.Ok)} · на грани {C(Verdict.Edge)} · мимо {C(Verdict.Miss)} · нет числа {C(Verdict.NoNumber)} · справочно {C(Verdict.Info)} · принято {C(Verdict.Accepted)}";
    }

    static string Thresholds(Layer0Result r) => r.ThresholdsLine.Length > 0 ? r.ThresholdsLine : "пороги: не сверялись";

    /// <summary>Последние прогоны отдельных команд (Runs): не посчитаны — так и сказано, а не молчание.</summary>
    static IReadOnlyList<string> RunLines(Layer0Result r) => r.RunLines ?? ["прогоны команд: не сверялись"];

    public static string Digest(Layer0Result r)
    {
        var sb = new StringBuilder();
        var gate = r.InGate.ToList();
        string upTo = UpTo(r);
        sb.AppendLine($"СТЕНД · слой 0 · {DateTime.Now:dd.MM.yyyy HH:mm} · таблицы {r.TablesHash} · {Ru.Num(r.Seconds, 2)} с ");
        sb.AppendLine(Thresholds(r)); // пустая строка отпечатков — «не сверялись», а не молчание (проверка 30.11)
        sb.AppendLine($"проверено   {r.Coverage}");
        sb.AppendLine($"всего       {Counts(r.Findings)}");
        sb.AppendLine($"этапы {upTo}{new string(' ', Math.Max(1, 6 - upTo.Length))}{Counts(gate)}");
        foreach (string l in RunLines(r)) sb.AppendLine(l); // «мимо» отдельных команд — в шапке, а не только разделом owner.md (проверка 30.11)
        void Block(string title, IEnumerable<Finding> fs, int max)
        {
            var l = fs.ToList();
            if (l.Count == 0) return;
            sb.AppendLine(title);
            foreach (var x in l.Take(max)) sb.AppendLine($"  {x.Check,-3} эт.{x.Stage,-2} {x.Title}");
            if (l.Count > max) sb.AppendLine($"  … ещё {l.Count - max}");
        }
        Block($"МИМО, этапы {upTo}", gate.Where(x => x.Verdict == Verdict.Miss), 12);
        Block($"НА ГРАНИ, этапы {upTo}", gate.Where(x => x.Verdict == Verdict.Edge), 8);
        var open = gate.Where(x => x.Verdict == Verdict.NoNumber).ToList();
        if (open.Count > 0)
            sb.AppendLine($"НЕТ ЧИСЛА, этапы {upTo} ({open.Count}): " + string.Join("; ", open.Take(10).Select(x => x.Title.Replace("нет числа: ", "", StringComparison.Ordinal))) + (open.Count > 10 ? "; …" : ""));
        var later = r.Findings.Where(x => !x.UpTo(r.GateStage)).ToList();
        sb.AppendLine($"ПОЗЖЕ, этапы {LaterStages(r)}: мимо {later.Count(x => x.Verdict == Verdict.Miss)} · на грани {later.Count(x => x.Verdict == Verdict.Edge)} · нет числа {later.Count(x => x.Verdict == Verdict.NoNumber)} — подробно в owner.md");
        return sb.ToString().TrimEnd();
    }

    static readonly JsonSerializerOptions JsonOut = new()
    {
        WriteIndented = true,
        Encoder = System.Text.Encodings.Web.JavaScriptEncoder.UnsafeRelaxedJsonEscaping,
        NumberHandling = System.Text.Json.Serialization.JsonNumberHandling.AllowNamedFloatingPointLiterals,
    };

    /// <summary>Этапы до ворот включительно: «0–2» (ворота — stand/checks.json, stage_gate).</summary>
    static string UpTo(Layer0Result r) => $"0–{r.GateStage}";

    /// <summary>Этапы после ворот: «2а–8» (свежая проверка 29.11: находки 2а и 2б шли под подписью «3–8»).</summary>
    static string LaterStages(Layer0Result r)
    {
        int next = Stages.Index(r.GateStage) + 1;
        return next < Stages.Order.Length ? $"{Stages.Order[next]}–{Stages.Order[^1]}" : "—";
    }

    static readonly string[] ReportFiles = ["digest.txt", "owner.md", "layer0.json"];

    /// <summary>Старый отчёт не должен пережить упавший прогон: перед прогоном файлы последнего отчёта убираются.</summary>
    public static void Clear(string root)
    {
        string dir = Path.Combine(root, "reports", "latest");
        if (!Directory.Exists(dir)) return;
        foreach (string name in ReportFiles) File.Delete(Path.Combine(dir, name));
    }

    public static List<string> Write(string root, Layer0Result r)
    {
        string dir = Path.Combine(root, "reports", "latest");
        Directory.CreateDirectory(dir);
        string digest = Path.Combine(dir, "digest.txt");
        string owner = Path.Combine(dir, "owner.md");
        string json = Path.Combine(dir, "layer0.json");
        File.WriteAllText(digest, Digest(r) + "\n");
        // последние прогоны отдельных команд — разделами владельцу: замер скорости и честность карт
        var runs = r.RunFiles ?? Runs.Read(dir); // check читает файлы прогонов один раз — здесь их не перечитывает
        File.WriteAllText(owner, Owner(r) + RunSection(runs, Runs.Speed, "Скорость ядра — последний замер") + RunSection(runs, Runs.Maps, "Честность карт — последний прогон"));
        File.WriteAllText(json, JsonSerializer.Serialize(new
        {
            tables = r.TablesHash,
            seconds = r.Seconds,
            findings = r.Findings,
            metrics = r.Paper?.Metrics.Values.OrderBy(m => m.Id, StringComparer.Ordinal),
            missing = r.Paper?.Missing.Select(m => new { metric = m.Metric, param = m.Param, stage = m.Stage }),
        }, JsonOut));
        return [digest, owner, json];
    }

    static string RunSection(IEnumerable<Runs.RunFile> runs, Runs.Kind k, string title) =>
        runs.FirstOrDefault(f => f.Kind == k) is { } f
            ? f.Error is not null ? Section(title, [$"reports/latest/{k.File} не прочесть: {f.Error}"]) : Section(title, f.Lines ?? [])
            : "";

    /// <summary>Последний прогон отдельной команды (reports/latest/*.txt): шапка с датой и строки — списком.</summary>
    static string Section(string title, string[] lines) =>
        lines.Length == 0 ? "" : $"\n## {title}\n\n" + string.Join("\n", lines.Where(l => l.Trim().Length > 0).Select(l => "- " + l.Trim())) + "\n";

    static string Owner(Layer0Result r)
    {
        var sb = new StringBuilder();
        var gate = r.InGate.ToList();
        string upTo = UpTo(r);
        sb.AppendLine($"# Стенд, слой 0 — {DateTime.Now:dd.MM.yyyy}");
        sb.AppendLine();
        sb.AppendLine($"Таблицы `{r.TablesHash}`. Счёт за {Ru.Num(r.Seconds, 2)} с. {Thresholds(r)}.");
        sb.AppendLine();
        sb.AppendLine($"- Всего: {Counts(r.Findings)}.");
        sb.AppendLine($"- Этапы {upTo} (их «мимо» держит этап {r.CurrentStage}): {Counts(gate)}.");
        foreach (string l in RunLines(r)) sb.AppendLine($"- {Sentence(l)}");
        sb.AppendLine();

        void Section(string title, IEnumerable<Finding> fs)
        {
            var l = fs.ToList();
            if (l.Count == 0) return;
            sb.AppendLine($"## {title}");
            sb.AppendLine();
            foreach (var x in l)
            {
                sb.AppendLine($"- **{x.Title}** — этап {x.Stage}, {x.Check}. {Sentence(x.Text)}{(x.Fix is null ? "" : $" Как поправить: {Sentence(x.Fix)}")} `{x.Key}`");
            }
            sb.AppendLine();
        }

        Section($"Мимо — этапы {upTo}", gate.Where(x => x.Verdict == Verdict.Miss));
        Section($"На грани — этапы {upTo}", gate.Where(x => x.Verdict == Verdict.Edge));
        Section($"Нет числа — нужно к этапам {upTo}", gate.Where(x => x.Verdict == Verdict.NoNumber));
        Section("Толкования сборщика — подтвердить", r.Findings.Where(x => x.Verdict == Verdict.Info && x.Key.StartsWith("А7:guess", StringComparison.Ordinal)));
        Section("Прощено оборотами — какие места", r.Findings.Where(GlossaryChecks.Forgiven));
        Section("Принято владельцем", r.Findings.Where(x => x.Verdict == Verdict.Accepted));

        if (r.Paper is { } p)
        {
            sb.AppendLine("## Бумажная модель: главное");
            sb.AppendLine();
            sb.AppendLine("| Что | Весна | Лето | Осень | Зима |");
            sb.AppendLine("|---|---|---|---|---|");
            void Row(string title, string id, int dec = 1)
            {
                string Cell(Season s) => p.Metrics.TryGetValue($"{id}.{s.Key()}", out var m) ? m.Show(dec) : "—";
                sb.AppendLine($"| {title} | {Cell(Season.Spring)} | {Cell(Season.Summer)} | {Cell(Season.Autumn)} | {Cell(Season.Winter)} |");
            }
            Row("еды на человека в сутки, мер хлеба", "need.food_day", 2);
            Row("хлеба на старте хватит жителям старта, сутки", "start.bread_days");
            Row("первая своя еда, сутки", "start.first_own_food_days");
            Row("первый свой хлеб с поля, сутки", "start.first_bread_days");
            Row("рыбак кормит жителей", "feed.per_worker.fishery");
            Row("охотник кормит жителей", "feed.per_worker.hunters");
            Row("огородник кормит жителей", "feed.per_worker.garden");
            Row("собиратель кормит жителей", "feed.per_worker.foragers");
            Row("работник хлебной цепочки кормит жителей", "feed.per_worker.bread_chain");
            Row("больных в сытом городе с лечцом, %", "disease.sick_share.fed", 2);
            Row("лечец лечит за день", "healer.treats_per_day");
            sb.AppendLine();
            sb.AppendLine("Летний город:");
            sb.AppendLine();
            foreach (var m in p.Metrics.Values.Where(m => m.Id.StartsWith("city.", StringComparison.Ordinal) || m.Id.StartsWith("haul.carriers", StringComparison.Ordinal) || m.Id.StartsWith("grow.", StringComparison.Ordinal)))
                sb.AppendLine($"- {m.Title}: **{m.Show()} {m.Unit}**");
            sb.AppendLine();
            if (p.Missing.Count > 0)
            {
                sb.AppendLine("Не посчитано — нет чисел: " + string.Join("; ", p.Missing.Select(x => $"{x.Metric} ← {x.Param}").Distinct()) + ".");
                sb.AppendLine();
            }
        }

        var later = r.Findings.Where(x => !x.UpTo(r.GateStage)).ToList();
        sb.AppendLine($"## Позже — этапы {LaterStages(r)}, коротко");
        sb.AppendLine();
        foreach (var g in later.Where(x => x.Verdict is Verdict.Miss or Verdict.Edge or Verdict.NoNumber).GroupBy(x => x.Stage))
            sb.AppendLine($"- Этап {g.Key}: " + string.Join("; ", g.Select(x => $"{x.Title} ({x.Verdict.Ru()})")) + ".");
        sb.AppendLine();
        return sb.ToString();
    }
}
