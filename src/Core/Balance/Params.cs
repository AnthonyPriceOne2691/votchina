using System.Text.Json.Serialization;

namespace Votchina.Core.Balance;

/// <summary>Пометка числа (механика §0). «Толкование» — догадка сессии, ждёт подтверждения владельца.</summary>
public enum St
{
    [JsonStringEnumMemberName("решено")] Decided,
    [JsonStringEnumMemberName("история")] History,
    [JsonStringEnumMemberName("прикидка")] Estimate,
    [JsonStringEnumMemberName("вывод")] Derived,
    [JsonStringEnumMemberName("толкование")] Interpretation,
    [JsonStringEnumMemberName("открыто")] Open,
    [JsonStringEnumMemberName("допущение")] Assumption,
}

public static class StNames
{
    public static string Ru(this St st) => st switch
    {
        St.Decided => "решено",
        St.History => "история",
        St.Estimate => "прикидка",
        St.Derived => "вывод",
        St.Interpretation => "толкование",
        St.Open => "открыто",
        _ => "допущение",
    };
}

/// <summary>Числа нет: оно «открыто». Бумажная модель ловит это и пишет, чего не хватает.</summary>
public sealed class MissingNumberException(string path) : Exception($"числа нет (открыто): {path}")
{
    public string ParamPath { get; } = path;
}

/// <summary>Запись таблицы с пометкой. Путь и этап проставляет загрузчик.</summary>
public abstract class Entry
{
    public required St St { get; init; }
    public string? Name { get; init; }
    public string? Ref { get; init; }
    public string? Note { get; init; }
    public string? Stage { get; init; }

    [JsonIgnore] public string Path { get; internal set; } = "";
    [JsonIgnore] public string EffectiveStage { get; internal set; } = "";
    [JsonIgnore] public string Title => Name ?? Path;
}

/// <summary>Число с единицей.</summary>
public abstract class Param : Entry
{
    public required string Unit { get; init; }
}

/// <summary>Одно число: {"v": 4, "unit": "сытость/ч", "st": "прикидка"}. Без "v" — открыто.</summary>
public sealed class P : Param
{
    public Fx? V { get; init; }
    [JsonIgnore] public Fx Value => V ?? throw new MissingNumberException(Path);
    [JsonIgnore] public double D => Value.ToDouble();
    [JsonIgnore] public bool IsOpen => V is null;
}

/// <summary>Число по сезону карты: {"spring": …, "summer": …, "autumn": …, "winter": …}.</summary>
public sealed class PS : Param
{
    public Fx? Spring { get; init; }
    public Fx? Summer { get; init; }
    public Fx? Autumn { get; init; }
    public Fx? Winter { get; init; }

    public Fx? Get(Season s) => s switch
    {
        Season.Spring => Spring,
        Season.Summer => Summer,
        Season.Autumn => Autumn,
        _ => Winter,
    };

    public Fx this[Season s] => Get(s) ?? throw new MissingNumberException($"{Path}.{s.Key()}");
    public double D(Season s) => this[s].ToDouble();
}

/// <summary>Промежуток «от и до»: {"lo": 12, "hi": 24}.</summary>
public sealed class PR : Param
{
    public Fx? Lo { get; init; }
    public Fx? Hi { get; init; }
    [JsonIgnore] public Fx LoValue => Lo ?? throw new MissingNumberException(Path + ".lo");
    [JsonIgnore] public Fx HiValue => Hi ?? throw new MissingNumberException(Path + ".hi");
    [JsonIgnore] public double DLo => LoValue.ToDouble();
    [JsonIgnore] public double DHi => HiValue.ToDouble();
}

/// <summary>Список имён из таблиц (товары или постройки) с пометкой: {"ids": ["fish", "furs"], "st": "решено"}.</summary>
public sealed class IdList : Entry
{
    public required string[] Ids { get; init; }
}

/// <summary>Список по сезону карты (набор огорода).</summary>
public sealed class SeasonList : Entry
{
    public required string[] Spring { get; init; }
    public required string[] Summer { get; init; }
    public required string[] Autumn { get; init; }
    public required string[] Winter { get; init; }

    public string[] this[Season s] => s switch
    {
        Season.Spring => Spring,
        Season.Summer => Summer,
        Season.Autumn => Autumn,
        _ => Winter,
    };
}

/// <summary>Раздел таблицы: этап по умолчанию для своих чисел и ссылка на документ.</summary>
public abstract class Section
{
    public required string Stage { get; init; }
    public string? Ref { get; init; }
}
