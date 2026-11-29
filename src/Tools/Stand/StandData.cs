using System.Text.Json;
using Votchina.Core.Balance;

namespace Votchina.Tools.Stand;

// Данные стенда (папка stand/). Ориентиры, выводы документов, допущения и пороги меняет
// не сессия-сборщик, а сессия-судья по заявке (план, «Стенд»; CLAUDE.md).

/// <summary>Допущения бумажной модели: чего нет в документах, а считать надо.</summary>
public sealed class Assumptions : Section
{
    public required P HeavyShare { get; init; }
    public required P Fertility { get; init; }
    public required P FieldLaborDays { get; init; }
    public required P HaulBaseCells { get; init; }
    public required P HaulPerResidentCells { get; init; }
    public required P HaulOverheadHours { get; init; }
    public required P HealerResponseHours { get; init; }
    public required P HealerWalkCells { get; init; }
    public required P FullnessAtEmpty { get; init; }
    public required P MaterialsPerNewResident { get; init; }
    public required P HerbsCity { get; init; }
    /// <summary>Доли сытости по источнику в эталонном летнем городе: ключ — постройка.</summary>
    public required Dictionary<string, P> FoodMixSummer { get; init; }
    public required int[] CitySizes { get; init; }
}

public sealed class Band
{
    public double? Lo { get; init; }
    public double? Hi { get; init; }

    public bool Has(double x) => (Lo is null || x >= Lo - 1e-9) && (Hi is null || x <= Hi + 1e-9);

    public string Show() => (Lo, Hi) switch
    {
        ({ } lo, { } hi) => $"{Votchina.Core.Ru.Num(lo)}–{Votchina.Core.Ru.Num(hi)}",
        ({ } lo, null) => $"от {Votchina.Core.Ru.Num(lo)}",
        (null, { } hi) => $"до {Votchina.Core.Ru.Num(hi)}",
        _ => "любое",
    };
}

/// <summary>Ориентир плана как данные (план, «Ориентиры»).</summary>
public sealed class Target
{
    public required string Id { get; init; }
    public required string Title { get; init; }
    public required string Text { get; init; }
    public required string Stage { get; init; }
    /// <summary>Какие слои стенда его меряют: 0 — бумага, 2 — сценарии, 4 — эталонные города, 5 — боты.</summary>
    public required int[] Layers { get; init; }
    /// <summary>Число бумажной модели, по которому слой 0 видит ориентир заранее.</summary>
    public string? Paper { get; init; }
    public string? Unit { get; init; }
    public Band? Norm { get; init; }
    public Band? Edge { get; init; }
    public required St St { get; init; }
    public string? Ref { get; init; }
    public string? Note { get; init; }
}

public sealed class TargetsFile
{
    public required Target[] Targets { get; init; }
}

/// <summary>Вывод документа («вывод» в механике), который бумажная модель пересчитывает.</summary>
public sealed class Claim
{
    public required string Id { get; init; }
    public required string Ref { get; init; }
    public required string Text { get; init; }
    public required string Metric { get; init; }
    public required string Stage { get; init; }
    public required double Lo { get; init; }
    public required double Hi { get; init; }
    public double TolPct { get; init; } = 10;
    public string? Note { get; init; }
}

public sealed class ClaimsFile
{
    public required Claim[] Claims { get; init; }
}

/// <summary>Находка, которую владелец принял как есть: в отчёте «принято», этап не держит.</summary>
public sealed class AcceptedItem
{
    public required string Key { get; init; }
    public required string Date { get; init; }
    public required string Why { get; init; }
}

public sealed class AcceptedFile
{
    public required AcceptedItem[] Accepted { get; init; }
}

public sealed record StandData(Assumptions Assumptions, TargetsFile Targets, ClaimsFile Claims, AcceptedFile Accepted);

public static class StandDataLoader
{
    public static (StandData? Data, List<LoadError> Errors) Load(string standDir) =>
        Load(name => File.ReadAllText(Path.Combine(standDir, name + ".json")));

    public static (StandData? Data, List<LoadError> Errors) Load(Func<string, string> read)
    {
        var errors = new List<LoadError>();
        var assumptions = BalanceLoader.ReadFile<Assumptions>("assumptions", read, errors);
        var targets = BalanceLoader.ReadFile<TargetsFile>("targets", read, errors);
        var claims = BalanceLoader.ReadFile<ClaimsFile>("claims", read, errors);
        var accepted = BalanceLoader.ReadFile<AcceptedFile>("accepted", read, errors);
        if (errors.Count > 0) return (null, errors);
        EntryIndex.Build(assumptions!, "stand.assumptions");
        return (new StandData(assumptions!, targets!, claims!, accepted!), errors);
    }
}

public static class StandPaths
{
    /// <summary>Корень проекта: вверх от текущей папки, потом от сборки, до Votchina.slnx.</summary>
    public static string FindRoot()
    {
        foreach (string start in new[] { Environment.CurrentDirectory, AppContext.BaseDirectory })
        {
            var dir = new DirectoryInfo(start);
            while (dir is not null)
            {
                if (File.Exists(Path.Combine(dir.FullName, "Votchina.slnx"))) return dir.FullName;
                dir = dir.Parent;
            }
        }
        throw new InvalidOperationException("Не нашёл корень проекта (Votchina.slnx).");
    }

    public static JsonSerializerOptions Json => BalanceLoader.Options;
}
