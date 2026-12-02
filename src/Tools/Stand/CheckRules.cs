using System.Text.Json.Serialization;
using Votchina.Core;
using Votchina.Core.Balance;

namespace Votchina.Tools.Stand;

// Пороги проверок слоя 0 — stand/checks.json. До 29.11.2026 они жили в коде стенда, и их можно было
// поменять без судьи: отпечатки видят только файлы (решение судьи 29.11, «Сборщику — долги»).
// Здесь только форма файла; числа, правила и уровни меняет сессия-судья.

/// <summary>
/// Уровень находки, которая не закон: держит ли она этап. Законы («мимо» всегда) в этот список не входят —
/// их не ослабить ни судье, ни сборщику, их держат подсадки.
/// </summary>
[JsonConverter(typeof(LevelJson))]
public enum Level
{
    [JsonStringEnumMemberName("мимо")] Miss,
    [JsonStringEnumMemberName("на грани")] Edge,
    [JsonStringEnumMemberName("справочно")] Info,
}

/// <summary>Числом уровень не пишется: «мимо», «на грани» или «справочно».</summary>
public sealed class LevelJson() : JsonStringEnumConverter<Level>(namingPolicy: null, allowIntegerValues: false);

/// <summary>Когда промежуток расчёта «на грани»: хоть одним краем в полосе «на грани» или целиком.</summary>
[JsonConverter(typeof(EdgeRuleJson))]
public enum EdgeRule
{
    [JsonStringEnumMemberName("краем")] AnyEnd,
    [JsonStringEnumMemberName("целиком")] Whole,
}

public sealed class EdgeRuleJson() : JsonStringEnumConverter<EdgeRule>(namingPolicy: null, allowIntegerValues: false);

/// <summary>Полоса проверки, как у ориентира: «в норме», шире — «на грани», дальше — «мимо».</summary>
public sealed class BandParam : Param
{
    public required Band Norm { get; init; }
    public Band? Edge { get; init; }
}

/// <summary>Правило суда словом.</summary>
public sealed class RuleEntry : Entry
{
    public required EdgeRule Rule { get; init; }
}

/// <summary>Этап проекта и ворота слоя 0: этап держат «мимо» этапов до Gate включительно.</summary>
public sealed class StageGate : Entry
{
    /// <summary>Этап, на котором проект сейчас: открытые вопросы со сроком не позже него — находка К2.</summary>
    public required string Current { get; init; }

    /// <summary>«Мимо» этапов до этого включительно держат этап (план, этап 0а: «нет „мимо“ по этапам 0–2»).</summary>
    public required string Gate { get; init; }
}

/// <summary>Уровни находок, которые не законы. Ключ в файле — начало ключа находки в отчёте.</summary>
public sealed class Levels : Entry
{
    [JsonPropertyName("А2:accepted-dup")] public required Level AcceptedDup { get; init; }
    /// <summary>Ступень продаёт товар позднего этапа: по правилу 15.1 гости повезут его с этапа товара (решение судьи 30.11).</summary>
    [JsonPropertyName("А5:sells")] public required Level A5Sells { get; init; }
    [JsonPropertyName("А7:openmark")] public required Level OpenMark { get; init; }
    /// <summary>
    /// ./stand.sh maps: карта честна не с первой попытки генератора — починка на этом зерне не справилась (решение судьи
    /// 2026-11-30-карта-не-с-первой-попытки: номер зерна — не причина судить иначе, чем тест ядра на зёрнах 1–50).
    /// </summary>
    [JsonPropertyName("maps:retry")] public required Level MapsRetry { get; init; }
    [JsonPropertyName("Б3:onlystart")] public required Level OnlyStart { get; init; }
    [JsonPropertyName("Б4:season")] public required Level SeasonIdle { get; init; }
    [JsonPropertyName("Б5")] public required Level OneBuilding { get; init; }
    [JsonPropertyName("С1:no-free-place")] public required Level NoFreePlace { get; init; }
    [JsonPropertyName("Д0")] public required Level AlwaysNotSold { get; init; }
    [JsonPropertyName("К0")] public required Level K0Unreadable { get; init; }
    [JsonPropertyName("К1:bad")] public required Level K1Bad { get; init; }
    [JsonPropertyName("К1:dup")] public required Level K1Dup { get; init; }
    [JsonPropertyName("К1:missing")] public required Level K1Missing { get; init; }
    [JsonPropertyName("К1:stage")] public required Level K1Stage { get; init; }
    [JsonPropertyName("К1:need")] public required Level K1Need { get; init; }
    [JsonPropertyName("К1:later")] public required Level K1Later { get; init; }
    [JsonPropertyName("К2:nodate")] public required Level K2NoDate { get; init; }
    [JsonPropertyName("К2:due")] public required Level K2Due { get; init; }
    [JsonPropertyName("К3")] public required Level K3Obsolete { get; init; }
    /// <summary>К5: анахронизм из списка anachronisms словаря в живом документе (решение судьи 30.11, «словарь — вопросы», 6).</summary>
    [JsonPropertyName("К5")] public required Level K5Anachronism { get; init; }
    [JsonPropertyName("К4:stale")] public required Level K4Stale { get; init; }
    [JsonPropertyName("К4:marker")] public required Level K4Marker { get; init; }
    [JsonPropertyName("Т14")] public required Level T14BuildHours { get; init; }

    /// <summary>Все уровни с ключом из файла — для тестов устройства.</summary>
    public IEnumerable<(string Key, Level Level)> All() =>
        typeof(Levels).GetProperties()
            .Where(p => p.PropertyType == typeof(Level))
            .Select(p => (((JsonPropertyNameAttribute)Attribute.GetCustomAttribute(p, typeof(JsonPropertyNameAttribute))!).Name, (Level)p.GetValue(this)!));
}

/// <summary>
/// Пороги самопроверки окна, метры (решение судьи 30.11 «пороги высот окна»; заявки клиента 30.11 «пороги окна в checks»
/// и «допуски дыма и опоры окна»). Судит по ним окно: оно берёт stand/checks.json ресурсом при сборке и читает ключи строго.
/// Стенд их не судит, а держит под отпечатками и читает строго: нет раздела, ключа или числа — стенд красный.
/// Имена ключей — уговор с окном (тест держит список), единица — «м»: окно читает метры.
/// </summary>
public sealed class WindowChecks
{
    /// <summary>Высота земли окна против ядра в серединах клеток вдали от воды, p95 (game/code/SceneCheck.cs).</summary>
    public required P P95M { get; init; }
    /// <summary>То же, наибольшее.</summary>
    public required P MaxM { get; init; }
    /// <summary>То же у воды — вода ближе двух клеток, наибольшее.</summary>
    public required P NearWaterMaxM { get; init; }
    /// <summary>Шар комка дыма глубже этого в треугольниках постройки или в земле — «сквозь» (game/code/Smoke.cs).</summary>
    public required P SmokeInsideM { get; init; }
    /// <summary>Земля под контуром основания выше основания — не больше этого.</summary>
    public required P PadM { get; init; }
    /// <summary>Земля под контуром ниже низа основания больше этого — зазор: постройка не на опоре.</summary>
    public required P GapSlackM { get; init; }

    /// <summary>Пороги с ключом из файла — все числа раздела, и новые тоже.</summary>
    public IEnumerable<(string Key, P P)> All() =>
        typeof(WindowChecks).GetProperties()
            .Where(p => p.PropertyType == typeof(P))
            .Select(p => (EntryIndex.JsonName(p.Name), (P)p.GetValue(this)!));
}

/// <summary>stand/checks.json целиком.</summary>
public sealed class ChecksFile : Section
{
    /// <summary>Т2: выход верхней постройки цепочки ÷ потребность нижней.</summary>
    public required BandParam ChainRatio { get; init; }
    /// <summary>С3: запас стартового хлеба сверх срока своей еды, сутки.</summary>
    public required BandParam StartFoodMargin { get; init; }
    /// <summary>Б5: источник еды кормит не меньше хлебной цепочки во столько раз, а предел природы открыт.</summary>
    public required P OneBuilding { get; init; }
    /// <summary>Т14: часы стройки ÷ правило «около часа на ношу»; вне промежутка — находка.</summary>
    public required PR BuildHoursPerLoad { get; init; }
    /// <summary>Вывод документа «на грани», пока расхождение не больше допуска × это число.</summary>
    public required P ClaimEdge { get; init; }
    /// <summary>Ориентир «на грани»: промежуток расчёта краем или целиком в полосе «на грани».</summary>
    public required RuleEntry TargetEdge { get; init; }
    public required StageGate StageGate { get; init; }
    public required Levels Levels { get; init; }
    /// <summary>Д4: наши цены против «уроков» Правды — воз дров к голове скота, делённое на то же у Правды.</summary>
    public required BandParam PriceAnchor { get; init; }
    /// <summary>Д10: сколько цен часа приносит гостям час труда, вложенный в товар.</summary>
    public required BandParam PricePerHour { get; init; }
    /// <summary>Пороги самопроверки окна: судит по ним окно, стенд держит их под отпечатками.</summary>
    public required WindowChecks Window { get; init; }

    /// <summary>Чего строгий загрузчик не ловит: этапы из списка, полосы по порядку, метры окна.</summary>
    public IEnumerable<string> Problems()
    {
        foreach (var (name, s) in new[] { ("stage_gate.current", StageGate.Current), ("stage_gate.gate", StageGate.Gate) })
            if (!Stages.IsKnown(s)) yield return $"{name}: неизвестный этап «{s}» (этапы — {string.Join(", ", Stages.Order)})";
        foreach (var (name, bp) in new[] { ("chain_ratio", ChainRatio), ("start_food_margin", StartFoodMargin), ("price_anchor", PriceAnchor), ("price_per_hour", PricePerHour) })
        {
            if (bp.Norm.Lo is null && bp.Norm.Hi is null) yield return $"{name}.norm: у полосы нет ни «lo», ни «hi»";
            foreach (var (part, band) in new[] { ("norm", bp.Norm), ("edge", bp.Edge) })
                if (band is { Lo: { } lo, Hi: { } hi } && lo > hi) yield return $"{name}.{part}: «lo» {lo} больше «hi» {hi}";
        }
        if (BuildHoursPerLoad is { Lo: { } l, Hi: { } h } && l > h) yield return "build_hours_per_load: «lo» больше «hi»";
        // Порог без числа молча выключал проверку (проверка ведущего 29.11: без one_building.v Б5 не считался вовсе,
        // без claim_edge.v вместо 25 выводов была одна находка). В файле порогов открытых чисел нет — каждое обязано быть.
        foreach (var e in EntryIndex.Build(this, "stand.checks"))
        {
            if (e is P { V: null }) yield return $"{e.Path}: нет числа «v» — порог без числа выключил бы проверку";
            if (e is PR { Lo: null } or PR { Hi: null }) yield return $"{e.Path}: нужны оба края, «lo» и «hi» — без края проверка выключилась бы";
        }
        // Окно читает «v» в метрах: «2» с единицей «см» оно поняло бы как 2 м — допуск в сто раз шире, и молча.
        foreach (var (key, p) in Window.All())
        {
            if (p.Unit != "м") yield return $"window.{key}: единица «{p.Unit}», а окно читает метры — нужна «м»";
            if (p.V is { } v && v < Fx.Zero) yield return $"window.{key}: {v} — допуск окна не бывает меньше нуля";
        }
    }
}

public static class LevelNames
{
    public static Verdict ToVerdict(this Level l) => l switch
    {
        Level.Miss => Verdict.Miss,
        Level.Edge => Verdict.Edge,
        _ => Verdict.Info,
    };

    /// <summary>Уровень из файла; файл не прочитан — «нет числа»: находка видна, но решить её уровень некому.</summary>
    public static Verdict Of(this Levels? levels, Func<Levels, Level> pick) => levels is null ? Verdict.NoNumber : pick(levels).ToVerdict();
}
