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

    [GeneratedRegex("^[a-z0-9]+(-[a-z0-9]+)*$")]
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
/// Закон: что всегда верно (text), когда это проверять (when), с какого этапа, чьё решение судьи, какие подсадки обязаны
/// его покраснить (каждая станет тестом Probe, когда придёт код) и что закон нарочно не судит (exceptions).
/// </summary>
public sealed class Law
{
    public required string Id { get; init; }
    public required int N { get; init; }
    public required string Name { get; init; }
    public required string Text { get; init; }
    public required string When { get; init; }
    public required string Stage { get; init; }
    public required string Decision { get; init; }
    public required string[] Probes { get; init; }
    public string[]? Exceptions { get; init; }

    internal IEnumerable<string> Problems(Regex id)
    {
        if (!id.IsMatch(Id)) yield return "id — латиница, цифры и дефисы";
        if (N <= 0) yield return "номер — из механики §22, больше нуля";
        if (string.IsNullOrWhiteSpace(Name) || string.IsNullOrWhiteSpace(Text) || string.IsNullOrWhiteSpace(When)) yield return "нужны name, text и when";
        if (!Stages.IsKnown(Stage)) yield return $"этап «{Stage}» неизвестен";
        if (!Decision.StartsWith("stand/judge/decisions/", StringComparison.Ordinal) || !Decision.EndsWith(".md", StringComparison.Ordinal))
            yield return "decision — решение судьи: stand/judge/decisions/….md";
        if (Probes.Length == 0 || Probes.Any(string.IsNullOrWhiteSpace))
            yield return "нужна хотя бы одна подсадка: закон, который не может покраснеть, ничего не проверяет";
    }
}
