using System.Collections.Immutable;
using System.Reflection;
using System.Security.Cryptography;
using System.Text;
using Votchina.Core.Maps;

namespace Votchina.Core.Sim;

/// <summary>
/// Формат сохранения (вопрос 9, журнал решений 29.11): первое поле файла — номер формата; старый файл игра не грузит
/// и прямо об этом пишет. Рядом с номером — отпечаток схемы: схема поменялась без нового номера — тест красный.
/// До конца этапа 3 формат можно ломать, переводов со старых нет.
/// </summary>
public static class SaveFormat
{
    /// <summary>Номер формата сейчас.</summary>
    public const int Number = 5;

    /// <summary>История: номер → отпечаток схемы. Новая схема — новый номер и строка в конец.</summary>
    public static readonly ImmutableArray<(int Number, string Fingerprint)> History =
    [
        (1, "3024276aed01e762"),
        (2, "d7e37c4e6ad00be1"),
        (3, "b072b810688b792f"),
        (4, "15b1b01ecbccff98"),
        (5, "44e1b8b43a835eb7"),
    ];

    /// <summary>Отпечаток схемы сохранения: имена и типы полей всех записей файла и номера видов в слоях карты.</summary>
    public static string Fingerprint() => Fingerprint(typeof(SaveFile));

    /// <summary>Отпечаток схемы с корнем root — для подсадок в тестах.</summary>
    public static string Fingerprint(Type root)
    {
        var sb = new StringBuilder();
        var seen = new HashSet<Type>();
        Describe(root, sb, seen);
        foreach (var e in new[] { typeof(Land), typeof(TreeKind), typeof(Item), typeof(Surface) }) DescribeEnum(e, sb);
        // слои карты идут в файл base64 — их ширина в байтах тоже схема (2 байта → 4 — другой файл)
        foreach (var p in typeof(MapData).GetProperties().Where(p => p.PropertyType.IsArray).OrderBy(p => p.Name, StringComparer.Ordinal))
            sb.Append("layer ").Append(p.Name).Append(':').Append(p.PropertyType.GetElementType()!.Name).Append(';');
        return Convert.ToHexStringLower(SHA256.HashData(Encoding.UTF8.GetBytes(sb.ToString())))[..16];
    }

    static void Describe(Type t, StringBuilder sb, HashSet<Type> seen)
    {
        if (!seen.Add(t)) return;
        sb.Append(t.Name).Append('{');
        var props = t.GetProperties(BindingFlags.Public | BindingFlags.Instance).OrderBy(p => p.Name, StringComparer.Ordinal).ToList();
        foreach (var p in props) sb.Append(p.Name).Append(':').Append(TypeName(p.PropertyType)).Append(';');
        sb.Append('}');
        foreach (var p in props)
            foreach (var inner in Inner(p.PropertyType))
            {
                if (inner.IsEnum) DescribeEnum(inner, sb);
                else if (inner.Namespace == typeof(SaveFile).Namespace) Describe(inner, sb, seen);
            }
    }

    static IEnumerable<Type> Inner(Type t)
    {
        yield return t;
        if (t.IsArray) foreach (var x in Inner(t.GetElementType()!)) yield return x;
        if (t.IsGenericType) foreach (var a in t.GetGenericArguments()) foreach (var x in Inner(a)) yield return x;
    }

    static string TypeName(Type t)
    {
        if (t.IsArray) return TypeName(t.GetElementType()!) + "[]";
        if (!t.IsGenericType) return t.Name;
        string name = t.Name[..t.Name.IndexOf('`', StringComparison.Ordinal)];
        return name + "<" + string.Join(",", t.GetGenericArguments().Select(TypeName)) + ">";
    }

    static void DescribeEnum(Type e, StringBuilder sb)
    {
        sb.Append(e.Name).Append('(');
        foreach (string n in Enum.GetNames(e)) sb.Append(n).Append('=').Append(Convert.ToInt64(Enum.Parse(e, n), System.Globalization.CultureInfo.InvariantCulture)).Append(',');
        sb.Append(')');
    }
}

/// <summary>Файл сохранения. Порядок полей — порядок в файле: номер формата первым.</summary>
public sealed class SaveFile
{
    public required int Format { get; init; }
    public required SaveHead Head { get; init; }
    public required StateDto State { get; init; }
    public required StatsDto Stats { get; init; }
}

/// <summary>Шапка: её одной хватает списку сохранений. Таблицы — отпечаток balance/*.json, как у стенда.</summary>
public sealed class SaveHead
{
    public required string Tables { get; init; }
    public required string Region { get; init; }
    public required string Season { get; init; }
    public required int Size { get; init; }
    public required string Time { get; init; }
    public required int People { get; init; }
    public required string Hash { get; init; }
}

/// <summary>Состояние — всё, что входит в хэш.</summary>
public sealed class StateDto
{
    public required SettingsDto Settings { get; init; }
    public required long Tick { get; init; }
    public required int NextId { get; init; }
    public required long NextSeq { get; init; }
    public required string Rng { get; init; }
    public required EvDto[] Events { get; init; }
    public required MapDto Map { get; init; }
    public required SettlementDto[] Settlements { get; init; }
    public required BuildingDto[] Buildings { get; init; }
    public required ResidentDto[] Residents { get; init; }
    public required PathRequestDto[] PathRequests { get; init; }
}

/// <summary>Запрос пути в очереди (механика 13.7): цель — номер клетки.</summary>
public sealed class PathRequestDto
{
    public required long Seq { get; init; }
    public required int Resident { get; init; }
    public required int To { get; init; }
    public required bool Free { get; init; }
    /// <summary>Постройка, к входу которой путь (по полю); 0 — цель клетка.</summary>
    public required int Building { get; init; }
}

public sealed class SettingsDto
{
    /// <summary>Зерно — строкой hex: числа больше 2^53 в JSON ненадёжны.</summary>
    public required string Seed { get; init; }
    public required int Size { get; init; }
    public required string Season { get; init; }
    public required string Region { get; init; }
    public required bool Hunger { get; init; }
    public required bool Disease { get; init; }
}

public sealed class EvDto
{
    public required long Tick { get; init; }
    public required long Seq { get; init; }
    public required EvKind Kind { get; init; }
    public required long A { get; init; }
    public required long B { get; init; }
}

/// <summary>Слои карты — base64: высота и плодородие по 2 байта (младший первым), остальные по байту.</summary>
public sealed class MapDto
{
    public required int Size { get; init; }
    public required int StartX { get; init; }
    public required int StartY { get; init; }
    public required string Height { get; init; }
    public required string Land { get; init; }
    public required string Fertility { get; init; }
    public required string Trees { get; init; }
    public required string Growth { get; init; }
    public required string Items { get; init; }
    public required string Water { get; init; }
    public required string Surface { get; init; }
    /// <summary>Счёт хождения — в тысячных прохода, по 4 байта, младший первым.</summary>
    public required string Wear { get; init; }
    public required WaterDto[] Waters { get; init; }
}

public sealed class WaterDto
{
    public required int Id { get; init; }
    public required bool River { get; init; }
    public required int Cells { get; init; }
    public required Fx Fish { get; init; }
}

public sealed class SettlementDto
{
    public required int Id { get; init; }
    public required Fx Kuna { get; init; }
}

public sealed class BuildingDto
{
    public required int Id { get; init; }
    public required int Settlement { get; init; }
    public required string Type { get; init; }
    /// <summary>Середина в сантиметрах от угла карты и угол в градусах (механика 14.5); клетки и вход считаются при загрузке.</summary>
    public required int Cx { get; init; }
    public required int Cy { get; init; }
    public required int Angle { get; init; }
    public required bool Built { get; init; }
    /// <summary>Высота основания, см (физика: опора) — середина высшей и низшей земли под следом при закладке; при загрузке сверяется с землёй.</summary>
    public required int Base { get; init; }
    /// <summary>Запас по ключам товаров (не по номерам: новая строка в goods.json не сдвигает сохранения); null — запаса нет.</summary>
    public required Dictionary<string, Fx>? Stock { get; init; }
}

public sealed class ResidentDto
{
    public required int Id { get; init; }
    public required int Settlement { get; init; }
    public required string Role { get; init; }
    public required int House { get; init; }
    public required int X { get; init; }
    public required int Y { get; init; }
    public required int Training { get; init; }
    public required string? Service { get; init; }
    public required string[] Gear { get; init; }
    /// <summary>Путь — номера клеток по порядку; PathAt — следующая; Progress — тысячные тика к шагу в неё.</summary>
    public required int[] Path { get; init; }
    public required int PathAt { get; init; }
    public required long Progress { get; init; }
    public required int Target { get; init; }
    public required int TargetBuilding { get; init; }
    public required bool Free { get; init; }
    public required long PathSeq { get; init; }
    /// <summary>Тиков ещё стоять, уступив встречному на узкой тропе (механика 13.5); 0 — идёт.</summary>
    public required int Hold { get; init; }
}

/// <summary>Учёт для амбарной книги: в файле есть, в хэш не входит.</summary>
public sealed class StatsDto
{
    public required FlowsDto[] Settlements { get; init; }
}

public sealed class FlowsDto
{
    public required int Settlement { get; init; }
    /// <summary>Запасы на начало часа (для закона 1); «kuna» — казна.</summary>
    public required Dictionary<string, Fx> HourStart { get; init; }
    public required FlowDto[] Hour { get; init; }
    public required FlowDto[] Day { get; init; }
    public required FlowDto[] Yesterday { get; init; }
}

public sealed class FlowDto
{
    public required string Good { get; init; }
    public required Why Why { get; init; }
    public required Fx Amount { get; init; }
}
