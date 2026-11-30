using Votchina.Core.Balance;

namespace Votchina.Tools.Stand;

/// <summary>
/// Закон 17 «дерево построек» (механика §22; решение судьи stand/judge/decisions/2026-11-30-закон-дерево-построек.md),
/// слой 0, при каждой загрузке таблиц:
/// (а) у каждого родителя (unlocked_by) не больше трёх построек-детей;
/// (б) без родителя — ровно девять стартовых построек и торжок;
/// (в) постройка, чьё место (place) честность карты не обещает, никого не открывает — обещаны только «у воды» и «у леса».
/// Чего загрузчик и так не пустит (нет родителя, сам себе родитель, круг, этап родителя позже), закон не повторяет.
/// Правила — не числа баланса: их меняет судья. Список корней, предел детей и обещанные места сверяет со словами закона
/// в stand/laws.json тест (TreeLawTests): правка здесь мимо судьи — красный тест.
/// </summary>
public static class TreeLaw
{
    public const string Check = "закон 17";
    public const int N = 17;
    public const string Stage = "1";

    /// <summary>(а) Больше детей у одного родителя не бывает.</summary>
    public const int MaxChildren = 3;

    /// <summary>(б) Корни дерева: девять стартовых и торжок, которого открывает только число изб.</summary>
    public static readonly string[] Roots = ["barn", "house", "woodcutters", "gumno", "fishery", "hunters", "foragers", "garden", "healer", "torzhok"];

    /// <summary>(в) Места, которые обещает честность карты (механика 3.5).</summary>
    public static readonly string[] PromisedPlaces = ["у воды", "у леса"];

    public static List<Finding> Run(BalanceData b)
    {
        var f = new List<Finding>();
        var all = b.AllBuildings.ToList();
        string Name(string id) => all.FirstOrDefault(x => x.Id == id)?.Name ?? id;

        // (а) не больше трёх детей
        foreach (var g in all.Where(x => x.UnlockedBy is not null).GroupBy(x => x.UnlockedBy!, StringComparer.Ordinal).Where(g => g.Count() > MaxChildren).OrderBy(g => g.Key, StringComparer.Ordinal))
            f.Add(Miss($"{Check}:а:{g.Key}", $"у «{Name(g.Key)}» {RuWords.Count(g.Count(), "постройка-ребёнок", "постройки-детей", "построек-детей")} — больше трёх",
                $"открывает: {string.Join(", ", g.Select(x => x.Name))}", "у родителя не больше трёх детей: перевесить лишнего на другого родителя"));

        // (б) корни — ровно список
        foreach (var x in all.Where(x => x.UnlockedBy is null && !Roots.Contains(x.Id)))
            f.Add(Miss($"{Check}:б:лишний:{x.Id}", $"«{x.Name}» без родителя — лишний корень дерева",
                $"без родителя только {string.Join(", ", Roots.Select(Name))}", "дать родителя (unlocked_by) или — через судью — расширить список старта"));
        foreach (var x in all.Where(x => x.UnlockedBy is not null && Roots.Contains(x.Id)))
            f.Add(Miss($"{Check}:б:с родителем:{x.Id}", $"стартовая «{x.Name}» получила родителя «{Name(x.UnlockedBy!)}»",
                "стартовые и торжок открыты со старта: родителя у них нет", "убрать unlocked_by или — через судью — сузить список старта"));
        foreach (string id in Roots.Where(id => all.All(x => x.Id != id)))
            f.Add(Miss($"{Check}:б:нет:{id}", $"корня «{id}» нет в таблице построек", "стартовая постройка или торжок пропали из buildings.json", null));

        // (в) по месту открывает только место с гарантией карты
        foreach (var p in all.Where(x => x.Place is not null && !PromisedPlaces.Contains(x.Place)))
        {
            var kids = all.Where(x => x.UnlockedBy == p.Id).ToList();
            if (kids.Count > 0)
                f.Add(Miss($"{Check}:в:{p.Id}", $"«{p.Name}» («{p.Place}») открывает {string.Join(", ", kids.Select(k => $"«{k.Name}»"))}",
                    $"честность карты обещает только {string.Join(" и ", PromisedPlaces.Select(x => $"«{x}»"))}: места «{p.Place}» на карте может не быть, и дерево встанет",
                    "открывать такой постройкой нельзя: перевесить детей на постройку без места или с обещанным местом"));
        }

        if (f.Count == 0)
            f.Add(new(Check, Check, Verdict.Ok, Stage, "дерево построек по закону",
                $"построек {all.Count}, корней {Roots.Length}; детей у родителя не больше трёх; по месту открывают только {string.Join(" и ", PromisedPlaces.Select(x => $"«{x}»"))}"));
        return f;
    }

    static Finding Miss(string key, string title, string text, string? fix) => new(Check, key, Verdict.Miss, Stage, title, text, fix);
}
