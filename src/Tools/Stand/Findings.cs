using System.Reflection;
using System.Text.Json;
using System.Text.Json.Serialization;
using Votchina.Core;
using Votchina.Core.Balance;

namespace Votchina.Tools.Stand;

/// <summary>
/// Оценка проверки. Законы и порядок в данных краснеют («мимо»), ориентиры дают полосу.
/// В отчёт layer0.json вердикт пишется словом. Числа закреплены: ими записаны отчёты до 30.11, в том числе
/// сохранённые в заявках судье, — не перенумеровывать (тест).
/// </summary>
[JsonConverter(typeof(VerdictJson))]
public enum Verdict
{
    [JsonStringEnumMemberName("в норме")] Ok = 0,
    [JsonStringEnumMemberName("на грани")] Edge = 1,
    [JsonStringEnumMemberName("мимо")] Miss = 2,
    [JsonStringEnumMemberName("нет числа")] NoNumber = 3,
    [JsonStringEnumMemberName("справочно")] Info = 4,
    [JsonStringEnumMemberName("принято владельцем")] Accepted = 5,
}

/// <summary>
/// Пишет словом. Читает строго: слово из списка — как есть, без регистра и перечислений через запятую; число 0–5 —
/// только числом JSON (так записаны старые отчёты), не строкой «2». Остальное — отказ.
/// </summary>
public sealed class VerdictJson : JsonConverter<Verdict>
{
    static readonly Dictionary<string, Verdict> ByWord = Enum.GetValues<Verdict>().ToDictionary(Word, StringComparer.Ordinal);

    /// <summary>Слово вердикта в отчёте — из атрибута JsonStringEnumMemberName.</summary>
    public static string Word(Verdict v) =>
        typeof(Verdict).GetField(v.ToString())?.GetCustomAttribute<JsonStringEnumMemberNameAttribute>()?.Name
        ?? throw new InvalidOperationException($"у вердикта {v} нет слова для отчёта");

    public override Verdict Read(ref Utf8JsonReader reader, Type typeToConvert, JsonSerializerOptions options) => reader.TokenType switch
    {
        JsonTokenType.String when ByWord.TryGetValue(reader.GetString() ?? "", out var v) => v,
        JsonTokenType.Number when reader.TryGetInt32(out int n) && Enum.IsDefined((Verdict)n) => (Verdict)n,
        _ => throw new JsonException($"вердикта «{Raw(ref reader)}» нет в списке"),
    };

    static string Raw(ref Utf8JsonReader reader) => reader.TokenType switch
    {
        JsonTokenType.String => reader.GetString() ?? "",
        JsonTokenType.Number => System.Text.Encoding.UTF8.GetString(reader.HasValueSequence ? System.Buffers.BuffersExtensions.ToArray(reader.ValueSequence) : reader.ValueSpan),
        _ => reader.TokenType.ToString(),
    };

    public override void Write(Utf8JsonWriter writer, Verdict value, JsonSerializerOptions options) => writer.WriteStringValue(Word(value));
}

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
public sealed record Finding(string Check, string Key, Verdict Verdict, string Stage, string Title, string Text, [property: JsonRequired] string? Fix = null)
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
        ["А1", "А2", "А3", "А4", "А5", "А7", "Б1", "Б2", "Б3", "Б4", "С1", "С3", "С6", "С7", "Т0", "Т2", "Т3", "О", "В", "Д1", "К0", "К1", "К2", "К4", "К5", "Д4", "Д10",
         "speed", // не слой 0: ./stand.sh speed говорит «мимо» про нечестную карту
         "закон 17", // законы слоя 0 (механика §22): проверка зовётся по закону, подсадки — [Probe("закон N")]
         "закон 15", // не слой 0: снимки прогонов (EntryLaw) — обстрел закладками в тестах
         "maps"]; // не слой 0: ./stand.sh maps — честность карт на 1000 зёрен × 3 размера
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
