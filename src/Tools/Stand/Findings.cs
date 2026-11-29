using Votchina.Core;
using Votchina.Core.Balance;

namespace Votchina.Tools.Stand;

/// <summary>Оценка проверки. Законы и порядок в данных краснеют («мимо»), ориентиры дают полосу.</summary>
public enum Verdict { Ok, Edge, Miss, NoNumber, Info, Accepted }

public static class VerdictNames
{
    public static string Ru(this Verdict v) => v switch
    {
        Verdict.Ok => "в норме",
        Verdict.Edge => "на грани",
        Verdict.Miss => "мимо",
        Verdict.NoNumber => "нет числа",
        Verdict.Info => "справочно",
        _ => "принято владельцем",
    };
}

/// <summary>
/// Находка слоя 0. Key — постоянное имя («Б3:hides»): по нему владелец принимает находку (stand/accepted.json).
/// Stage — этап, к которому это важно. Check — номер проверки из «разведки 2 — 15», приложение А.
/// </summary>
public sealed record Finding(string Check, string Key, Verdict Verdict, string Stage, string Title, string Text, string? Fix = null)
{
    public bool UpTo(string stage) => Stages.IsKnown(Stage) && Stages.AtMost(Stage, stage);
}

/// <summary>Число бумажной модели. Lo и Hi — края промежутка; у точного числа они равны.</summary>
public sealed record Metric(string Id, double Lo, double Hi, string Unit, string Title, string Stage, string How)
{
    public string Show(int decimals = 1) =>
        double.IsPositiveInfinity(Lo) ? "никогда" :
        double.IsPositiveInfinity(Hi) ? $"от {Ru.Num(Lo, decimals)} до «никогда»" :
        Ru.Range(Lo, Hi, decimals);
}

/// <summary>
/// Проверки слоя 0, которые умеют сказать «мимо». У каждой обязана быть подсадка — тест с атрибутом Probe,
/// который подсовывает ей нарушение её класса и требует «мимо» (по «Контуру»: проверка, которая не может
/// покраснеть, ничего не проверяет). Новая проверка без подсадки валит тест покрытия.
/// </summary>
public static class CheckRegistry
{
    public static readonly string[] Red =
        ["А1", "А2", "А3", "А4", "А5", "А7", "Б1", "Б2", "Б3", "Б4", "С1", "С3", "С6", "С7", "Т0", "Т2", "Т3", "О", "В", "Д1", "К0", "К1", "К2", "К4", "Д4", "Д10"];
}

/// <summary>
/// Шаг проверки не роняет стенд: исключение становится находкой Т0 с причиной, а найденное до сбоя остаётся.
/// Свежая проверка 29.11: сбой в проверках А, Б или К ронял весь стенд, и на месте оставался старый отчёт.
/// </summary>
public static class Steps
{
    public static void Run(List<Finding> f, string family, string step, Action act)
    {
        try { act(); }
        catch (MissingNumberException e)
        {
            f.Add(new("Т0", $"Т0:{family}:{step}", Verdict.NoNumber, "0а", $"{family}: шаг «{step}» не досчитан — нет числа", e.ParamPath));
        }
        catch (Exception e) when (e is InvalidOperationException or KeyNotFoundException or NullReferenceException or ArgumentException
                                      or IndexOutOfRangeException or FormatException or DivideByZeroException or OverflowException)
        {
            f.Add(new("Т0", $"Т0:{family}:{step}", Verdict.Miss, "0а", $"стенд не досчитал: {family}, шаг «{step}»",
                $"{e.GetType().Name}: {e.Message}", "найденное до сбоя — в отчёте; чинить данные или код"));
        }
    }
}
