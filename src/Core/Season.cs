using System.Collections.Immutable;

namespace Votchina.Core;

/// <summary>Сезон карты: выбирается при создании и в партии не меняется (решено 29.11).</summary>
public enum Season { Spring, Summer, Autumn, Winter }

public static class Seasons
{
    public static readonly ImmutableArray<Season> All = [Season.Spring, Season.Summer, Season.Autumn, Season.Winter];

    public static string Key(this Season s) => s switch
    {
        Season.Spring => "spring",
        Season.Summer => "summer",
        Season.Autumn => "autumn",
        _ => "winter",
    };

    public static string Ru(this Season s) => s switch
    {
        Season.Spring => "весна",
        Season.Summer => "лето",
        Season.Autumn => "осень",
        _ => "зима",
    };

    /// <summary>С какого этапа нужен сезон: лето — с этапа 2, остальные — с этапа 3 (план).</summary>
    public static string FirstStage(this Season s) => s == Season.Summer ? "2" : "3";
}
