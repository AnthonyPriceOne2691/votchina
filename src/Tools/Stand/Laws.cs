using System.Text.RegularExpressions;
using Votchina.Core;

namespace Votchina.Tools.Stand;

/// <summary>
/// stand/laws.json — законы «всегда верно» (механика §22). Файл судьи: вносит и меняет только он, после — ./stand.sh lock
/// (файл под отпечатками). Код проверки и подсадки закона — с ядром его этапа (законы 15 и 16 — этап 1); схема — здесь.
/// </summary>
public sealed partial class LawsFile
{
    public string? About { get; init; }
    public required Law[] Laws { get; init; }

    // \A и \z, а не ^ и $: «$» пропускал перевод строки в конце id (проверка 30.11)
    [GeneratedRegex(@"\A[a-z0-9]+(-[a-z0-9]+)*\z")]
    private static partial Regex IdRx();

    /// <summary>Ошибки схемы: повтор id или номера, пустые поля, неизвестный этап, решение не из папки судьи, закон без подсадки.</summary>
    public IEnumerable<string> Problems()
    {
        foreach (var g in Laws.GroupBy(l => l.Id).Where(g => g.Count() > 1)) yield return $"закон «{g.Key}» записан дважды";
        foreach (var g in Laws.GroupBy(l => l.N).Where(g => g.Count() > 1)) yield return $"номер закона {g.Key} записан дважды";
        foreach (var l in Laws)
            foreach (string p in l.Problems(IdRx())) yield return $"закон {l.N} «{l.Id}»: {p}";
    }
}

/// <summary>
/// Закон: что всегда верно (text), когда это проверять (when), с какого этапа, решения судьи (decisions: первое ввело
/// закон, дальше — поправки), какие подсадки обязаны его покраснить (каждая станет тестом [Probe("закон N")], когда придёт
/// код), что закон нарочно не судит (exceptions), где он молчит, а держат обычные тесты (quiet), и слова закона (words).
/// </summary>
public sealed class Law
{
    public const string DecisionDir = "stand/judge/decisions/";

    public required string Id { get; init; }
    public required int N { get; init; }
    public required string Name { get; init; }
    public required string Text { get; init; }
    public required string When { get; init; }
    public required string Stage { get; init; }
    public required string[] Decisions { get; init; }
    public required string[] Probes { get; init; }
    public string[]? Exceptions { get; init; }
    public string[]? Quiet { get; init; }
    public Dictionary<string, string>? Words { get; init; }

    internal IEnumerable<string> Problems(Regex id)
    {
        if (!id.IsMatch(Id)) yield return "id — латиница, цифры и дефисы";
        if (N <= 0) yield return "номер — из механики §22, больше нуля";
        if (string.IsNullOrWhiteSpace(Name) || string.IsNullOrWhiteSpace(Text) || string.IsNullOrWhiteSpace(When)) yield return "нужны name, text и when";
        if (!Stages.IsKnown(Stage)) yield return $"этап «{Stage}» неизвестен";
        if (Decisions.Length == 0) yield return "нужно решение судьи: decisions — хотя бы одно";
        foreach (string d in Decisions.Where(d => !IsDecision(d)))
            yield return $"решение «{d}» — файл .md прямо в {DecisionDir}, без «/» и «..» после";
        if (Probes.Length == 0 || Probes.Any(string.IsNullOrWhiteSpace))
            yield return "нужна хотя бы одна подсадка: закон, который не может покраснеть, ничего не проверяет";
        if (Exceptions?.Any(string.IsNullOrWhiteSpace) == true) yield return "пустое исключение";
        if (Quiet?.Any(string.IsNullOrWhiteSpace) == true) yield return "пустое место в quiet";
        if (Words?.Any(w => string.IsNullOrWhiteSpace(w.Key) || string.IsNullOrWhiteSpace(w.Value)) == true) yield return "слово закона без слова или смысла";
    }

    /// <summary>Решение судьи — файл .md прямо в папке решений: без подпапок и без выхода из неё через «..» (проверка 30.11).</summary>
    public static bool IsDecision(string path)
    {
        if (!path.StartsWith(DecisionDir, StringComparison.Ordinal)) return false;
        string name = path[DecisionDir.Length..];
        return name.Length > ".md".Length && name.EndsWith(".md", StringComparison.Ordinal)
               && !name.Contains('/', StringComparison.Ordinal) && !name.Contains('\\', StringComparison.Ordinal) && !name.Contains("..", StringComparison.Ordinal)
               && name.Trim().Length == name.Length;
    }
}
