using System.Collections.Immutable;
using System.Collections;
using System.Reflection;
using System.Text.Json;
using System.Text.Json.Serialization;
using System.Text.RegularExpressions;

namespace Votchina.Core.Balance;

/// <summary>Все таблицы баланса разом. Код только читает их (план, «Таблицы баланса»).</summary>
public sealed class BalanceData
{
    public required TimeFile Time { get; init; }
    public required MapFile Map { get; init; }
    public required SeasonsFile Seasons { get; init; }
    public required StartFile Start { get; init; }
    public required PeopleFile People { get; init; }
    public required FarmingFile Farming { get; init; }
    public required GoodsFile Goods { get; init; }
    public required RolesFile Roles { get; init; }
    public required BuildingsFile Buildings { get; init; }
    public required LogisticsFile Logistics { get; init; }
    public required TradeFile Trade { get; init; }
    public required MoneyFile Money { get; init; }
    public required ThreatsFile Threats { get; init; }
    public required RegionsFile Regions { get; init; }

    /// <summary>Отпечаток таблиц: первые 8 знаков SHA-256 по текстам всех balance/*.json — как «таблицы …» в отчёте стенда.</summary>
    [JsonIgnore] public string Fingerprint { get; internal set; } = "";

    /// <summary>Все числа с путём, пометкой и этапом — по порядку обхода.</summary>
    [JsonIgnore] public IReadOnlyList<Entry> Entries { get; internal set; } = [];

    public IEnumerable<Good> AllGoods => Goods.Goods;
    public IEnumerable<Role> AllRoles => Roles.Roles;
    public IEnumerable<Building> AllBuildings => Buildings.Buildings;

    public Good? Good(string id) => Goods.Goods.FirstOrDefault(g => g.Id == id);
    public Role? Role(string id) => Roles.Roles.FirstOrDefault(r => r.Id == id);
    public Building? Building(string id) => Buildings.Buildings.FirstOrDefault(b => b.Id == id);
    public Building BuildingOrThrow(string id) =>
        Building(id) ?? throw new KeyNotFoundException($"нет постройки «{id}» в buildings.json");
    public Region? Region(string id) => Regions.Regions.FirstOrDefault(r => r.Id == id);
    public Region RegionOrThrow(string id) =>
        Region(id) ?? throw new KeyNotFoundException($"нет края «{id}» в regions.json");
    public Good GoodOrThrow(string id) =>
        Good(id) ?? throw new KeyNotFoundException($"нет товара «{id}» в goods.json");
}

public sealed record LoadError(string File, string Path, long? Line, string Text);

public sealed record LoadResult(BalanceData? Data, IReadOnlyList<LoadError> Errors)
{
    public bool Ok => Data is not null && Errors.Count == 0;
}

public static class BalanceLoader
{
    public static readonly ImmutableArray<string> Files =
        ["time", "map", "seasons", "start", "people", "farming", "goods", "roles", "buildings", "logistics", "trade", "money", "threats", "regions"];

    public static JsonSerializerOptions Options { get; } = MakeOptions();

    static JsonSerializerOptions MakeOptions()
    {
        var o = new JsonSerializerOptions
        {
            PropertyNamingPolicy = JsonNamingPolicy.SnakeCaseLower,
            UnmappedMemberHandling = JsonUnmappedMemberHandling.Disallow,
            RespectNullableAnnotations = true,
            RespectRequiredConstructorParameters = true,
            ReadCommentHandling = JsonCommentHandling.Disallow,
            AllowTrailingCommas = false,
            AllowDuplicateProperties = false, // повтор поля молча брал последнее значение (свежая проверка 29.11)
            WriteIndented = true,
            Encoder = System.Text.Encodings.Web.JavaScriptEncoder.UnsafeRelaxedJsonEscaping,
        };
        o.Converters.Add(new FxJsonConverter());
        o.Converters.Add(new JsonStringEnumConverter<St>(namingPolicy: null, allowIntegerValues: false));
        o.MakeReadOnly(populateMissingResolver: true);
        return o;
    }

    public static LoadResult LoadDir(string dir) =>
        Load(name => File.ReadAllText(System.IO.Path.Combine(dir, name + ".json")));

    /// <summary>Загрузить из любого источника: имя файла без «.json» → текст. Тесты подменяют текст.</summary>
    public static LoadResult Load(Func<string, string> read)
    {
        var errors = new List<LoadError>();
        var texts = new Dictionary<string, string>(StringComparer.Ordinal);
        string Text(string name) => texts.TryGetValue(name, out var t) ? t : texts[name] = read(name);
        T? One<T>(string name) where T : class => ReadFile<T>(name, Text, errors);

        var time = One<TimeFile>("time");
        var map = One<MapFile>("map");
        var seasons = One<SeasonsFile>("seasons");
        var start = One<StartFile>("start");
        var people = One<PeopleFile>("people");
        var farming = One<FarmingFile>("farming");
        var goods = One<GoodsFile>("goods");
        var roles = One<RolesFile>("roles");
        var buildings = One<BuildingsFile>("buildings");
        var logistics = One<LogisticsFile>("logistics");
        var trade = One<TradeFile>("trade");
        var money = One<MoneyFile>("money");
        var threats = One<ThreatsFile>("threats");
        var regions = One<RegionsFile>("regions");

        if (errors.Count > 0) return new(null, errors);

        var data = new BalanceData
        {
            Time = time!, Map = map!, Seasons = seasons!, Start = start!, People = people!, Farming = farming!,
            Goods = goods!, Roles = roles!, Buildings = buildings!, Logistics = logistics!, Trade = trade!,
            Money = money!, Threats = threats!, Regions = regions!,
        };
        CheckBuildings(data, errors);
        CheckHonest(data, errors);
        LoadChecks.Whole(data, errors);
        if (errors.Count > 0) return new(null, errors);
        data.Entries = EntryIndex.Build(data);
        data.Fingerprint = Fingerprint(n => texts.TryGetValue(n, out var t) ? t : "");
        return new(data, errors);
    }

    /// <summary>Пашня в честности карты (3.5): места под клин (farm_plots) или, пока их нет, клетки пашни (farm_cells) — хоть одно.</summary>
    static void CheckHonest(BalanceData data, List<LoadError> errors)
    {
        var h = data.Map.Honest;
        if (h.FarmPlots is null && h.FarmCells is null)
            errors.Add(new("map.json", "map.honest.farm_plots", null, "нет ни farm_plots (места под клин), ни farm_cells (клетки пашни) — честности нечем мерить пашню"));
    }

    /// <summary>
    /// Смысл построек, который схема одна не держит (заявка «дерево построек»): место — из известных, а место в радиусе работы —
    /// с радиусом; кусок линии — 1×1; родитель в дереве есть, он не позже этапом и кругов нет — значит, от старта открывается всё.
    /// Полоса зазора задана, метры закладки — от нуля и меньше карты, дверь — на передней стене (заявка «сдвиг двери»).
    /// </summary>
    static void CheckBuildings(BalanceData data, List<LoadError> errors)
    {
        var c = data.Buildings.Construction;
        if (c.SideMargin is null && c.Gap is null)
            errors.Add(new("buildings.json", "buildings.construction.side_margin", null,
                "нет полосы зазора (14.9): нужно side_margin — полоса с боков и сзади, м, — или прежний gap"));
        else if (c.SideMargin is not null && c.Gap is not null)
            // поле, что молча не в счёт, — тот же класс, что тихий выход из проверки (проверка core/door 30.11)
            errors.Add(new("buildings.json", "buildings.construction.gap", null,
                "заданы и gap, и side_margin: полосы теперь — side_margin с боков и сзади и front_margin перед дверью, gap больше не в счёт — убери его"));
        LoadChecks.Construction(data, errors);
        foreach (var bl in data.Buildings.Buildings)
        {
            CheckPlace(bl, errors);
            if (bl.Line && bl.Size is not [1, 1])
                errors.Add(new("buildings.json", $"buildings.{bl.Id}.size", null,
                    $"кусок линии (line) — постройка 1×1, а не {string.Join("×", bl.Size)}: ломаную кладут кусками по клетке"));
            CheckDoor(data, bl, errors);
            CheckOutline(bl, errors);
            CheckParent(data, bl, errors);
        }
    }

    /// <summary>
    /// Сдвиг двери (14.5) меньше половины передней стены: дверь на стене, а не за углом. Целые сантиметры — общая проверка
    /// пометки [Whole(100)] (<see cref="LoadChecks"/>).
    /// </summary>
    static void CheckDoor(BalanceData data, Building bl, List<LoadError> errors)
    {
        if (bl.DoorOffset is not { } off || data.Map.Size.CellM.V is not { } cellM || bl.Size is not [int w, ..]) return;
        if (Math.Abs(off.Raw) * 2 >= (cellM * w).Raw)
            errors.Add(new("buildings.json", $"buildings.{bl.Id}.door_offset", null,
                $"дверь сдвинута на {off} м, а от середины передней стены до угла {cellM * w / 2} м: дверь должна быть на стене"));
    }

    /// <summary>
    /// Обвод основания (физика): у каждого куска x и z — по два числа, «от» меньше «до», в целых сантиметрах и не дальше
    /// 50 м от середины участка — иначе опора и занятые клетки считались бы по выдумке; хоть один кусок непроходимый (не
    /// ходовой и не куча) — по ним кольцо перепада и занятые клетки; кусок не бывает сразу ходовым и кучей — по куче не ходят.
    /// </summary>
    static void CheckOutline(Building bl, List<LoadError> errors)
    {
        if (bl.Outline is not { } parts) return;
        if (parts.Length == 0) errors.Add(new("buildings.json", $"buildings.{bl.Id}.outline", null, "обвод без кусков: убери поле или задай куски"));
        else if (parts.All(p => p.Walk || p.Pile))
            errors.Add(new("buildings.json", $"buildings.{bl.Id}.outline", null,
                "в обводе только ходовые куски и кучи стройки: стены постройки тело не пропускают — задай их куском без walk и pile"));
        for (int k = 0; k < parts.Length; k++)
        {
            if (parts[k].Walk && parts[k].Pile)
                errors.Add(new("buildings.json", $"buildings.{bl.Id}.outline[{k}]", null, "кусок и ходовой, и куча стройки: по куче не ходят — оставь одно"));
            foreach (var (axis, v) in new[] { ("x", parts[k].X), ("z", parts[k].Z) })
            {
                string at = $"buildings.{bl.Id}.outline[{k}].{axis}";
                if (v.Length != 2 || v[0] >= v[1])
                    errors.Add(new("buildings.json", at, null, $"нужно два числа «от» и «до», «от» меньше: [{string.Join(", ", v)}]"));
                else if (v.Any(x => !(x * 100L).IsWhole || Math.Abs(x.Raw) > 50 * Fx.Scale))
                    errors.Add(new("buildings.json", at, null, $"[{string.Join(", ", v)}]: в целых сантиметрах и не дальше 50 м от середины участка"));
            }
        }
    }

    /// <summary>
    /// Место — из известных. Радиус работы — целое число клеток от 1 до 256 у любой постройки, где он есть (ядро берёт его
    /// целым: лесорубы, лечец, церковь, рудокопы — с этапа 1 и позже), а у мест по радиусу он ещё и обязателен.
    /// </summary>
    static void CheckPlace(Building bl, List<LoadError> errors)
    {
        if (bl.Place is { } pl && !Building.KnownPlaces.Contains(pl))
        {
            errors.Add(new("buildings.json", $"buildings.{bl.Id}.place", null,
                $"неизвестное место «{pl}»: можно {string.Join(", ", Building.KnownPlaces.Select(p => $"«{p}»"))}"));
            return;
        }
        bool needs = bl.Place is { } place && Building.RadiusPlaces.Contains(place);
        if (bl.Radius is { } r ? r is { IsWhole: true, Raw: > 0 and <= Building.RadiusMax * Fx.Scale } : !needs) return;
        string why = needs ? $"«{bl.Place}» ищут в радиусе работы от середины, а радиус {(bl.Radius is { } x ? $"— {x}" : "не задан")}" : $"радиус работы — {bl.Radius}";
        errors.Add(new("buildings.json", $"buildings.{bl.Id}.radius", null, $"{why}: нужно целое число клеток от 1 до {Building.RadiusMax}"));
    }

    /// <summary>
    /// Родитель есть, кругов нет, родитель этапом не позже постройки (иначе до его этапа её не открыть).
    /// На поле — одна ошибка, главная: стенд сверяет находки по ключу, и повтор ключа — отказ сверки (stand diff).
    /// </summary>
    static void CheckParent(BalanceData data, Building bl, List<LoadError> errors)
    {
        if (bl.UnlockedBy is not { } parent) return;
        string at = $"buildings.{bl.Id}.unlocked_by";
        if (data.Building(parent) is not { } p)
            errors.Add(new("buildings.json", at, null, $"нет постройки «{parent}», которая должна её открыть"));
        else if (Circle(data, bl) is { } circle)
            errors.Add(new("buildings.json", at, null, $"круг в дереве построек: {circle} — ничто из него не откроется"));
        // незнакомый этап здесь не сравнить — его называет стенд (А5)
        else if (Stages.IsKnown(p.Stage) && Stages.IsKnown(bl.Stage) && Stages.Index(p.Stage) > Stages.Index(bl.Stage))
            errors.Add(new("buildings.json", at, null,
                $"её открывает «{parent}» этапа {p.Stage}, а сама она — этапа {bl.Stage}: на этапе {bl.Stage} её не открыть"));
    }

    /// <summary>
    /// Идём от постройки к родителям; вернулись к ней — круг (текстом), дошли до корня — null. Круг называет один раз
    /// его первая по порядку в файле постройка: встретили постройку выше по файлу — молчим (круг, если он есть, назовёт она),
    /// и хвост, что ведёт в круг, но сам в нём не лежит, тоже молчит.
    /// </summary>
    static string? Circle(BalanceData data, Building start)
    {
        var all = data.Buildings.Buildings;
        int first = Array.IndexOf(all, start);
        var path = new List<string> { start.Id };
        var cur = start;
        for (int step = 0; step < all.Length; step++) // круг из N построек находится на шаге N − 1
        {
            if (cur.UnlockedBy is not { } parent || data.Building(parent) is not { } next || Array.IndexOf(all, next) < first) return null;
            path.Add(next.Id);
            if (next.Id == start.Id) return string.Join(" → ", path);
            cur = next;
        }
        return null; // хвост: дальше по цепочке круг, но не через неё
    }

    /// <summary>Отпечаток таблиц по текстам файлов: имя, перевод строки, текст (CRLF → LF), перевод строки — по порядку Files.</summary>
    public static string Fingerprint(Func<string, string> text)
    {
        var sb = new System.Text.StringBuilder();
        foreach (string name in Files)
            sb.Append(name).Append('\n').Append(text(name).Replace("\r\n", "\n", StringComparison.Ordinal)).Append('\n');
        return Convert.ToHexStringLower(System.Security.Cryptography.SHA256.HashData(System.Text.Encoding.UTF8.GetBytes(sb.ToString())))[..8];
    }

    public static T? ReadFile<T>(string name, Func<string, string> read, List<LoadError> errors) where T : class
    {
        string text;
        try { text = read(name); }
        catch (Exception e) when (e is IOException or UnauthorizedAccessException)
        {
            errors.Add(new(name + ".json", "", null, "файл не прочитан: " + e.Message));
            return null;
        }
        try
        {
            var value = JsonSerializer.Deserialize<T>(text, Options);
            if (value is null) errors.Add(new(name + ".json", "$", null, "пустой файл"));
            // Пометки «не пусто» у элементов списка System.Text.Json не сверяет: [null] проходил в данные и ронял проверки
            // дальше (stand/laws.json, accepted.json, balance/goods.json; проверка 30.11). Пустой элемент — ошибка схемы.
            else
            {
                using var doc = JsonDocument.Parse(text);
                if (NullInList(doc.RootElement, "$") is { } at)
                {
                    errors.Add(new(name + ".json", at, null, "пустой элемент списка (null)"));
                    return null;
                }
                // и значения словарей: «"bread": null» в start.json проходил в данные (вторая проверка ядра 30.11)
                if (LoadChecks.NullInMap(value, "$") is { } empty)
                {
                    errors.Add(new(name + ".json", empty, null, "пустое значение (null) — нужно число или убрать строку"));
                    return null;
                }
            }
            return value;
        }
        catch (JsonException e)
        {
            errors.Add(new(name + ".json", e.Path ?? "", e.LineNumber is { } l ? l + 1 : null, Translate(e.Message)));
            return null;
        }
    }

    /// <summary>Путь первого null внутри списка, в глубину; null — пустых элементов нет.</summary>
    static string? NullInList(JsonElement e, string path)
    {
        if (e.ValueKind == JsonValueKind.Object)
        {
            foreach (var p in e.EnumerateObject())
                if (NullInList(p.Value, $"{path}.{p.Name}") is { } deeper) return deeper;
        }
        else if (e.ValueKind == JsonValueKind.Array)
        {
            int i = 0;
            foreach (var x in e.EnumerateArray())
            {
                string at = $"{path}[{i++}]";
                if (x.ValueKind == JsonValueKind.Null) return at;
                if (NullInList(x, at) is { } deeper) return deeper;
            }
        }
        return null;
    }

    /// <summary>Сообщения System.Text.Json — по-русски, чтобы владелец и сессия понимали сразу.</summary>
    public static string Translate(string msg)
    {
        var m = Regex.Match(msg, @"The JSON property '([^']+)' could not be mapped to any \.NET member contained in type '([^']+)'");
        if (m.Success) return $"лишнее поле «{m.Groups[1].Value}» (опечатка или поля нет в схеме {ShortType(m.Groups[2].Value)})";
        int inc = msg.IndexOf("missing required properties including:", StringComparison.Ordinal);
        if (inc >= 0)
        {
            var names = Regex.Matches(msg[inc..], "'([^']+)'").Select(x => $"«{x.Groups[1].Value}»");
            return "нет обязательного поля: " + string.Join(", ", names);
        }
        if (msg.Contains("null", StringComparison.OrdinalIgnoreCase) && msg.Contains("nullability", StringComparison.OrdinalIgnoreCase))
            return "пусто (null) там, где нужно значение";
        if (msg.Contains("uplicate propert", StringComparison.Ordinal))
        {
            var dup = Regex.Match(msg, "'([^']+)'");
            return dup.Success ? $"поле «{dup.Groups[1].Value}» записано дважды — в объекте поле одно" : "поле записано дважды — в объекте поле одно";
        }
        m = Regex.Match(msg, @"The JSON value could not be converted to ([^.\s]+(\.[^.\s]+)*)");
        if (m.Success) return $"значение не того вида (ждали {ShortType(m.Groups[1].Value)})";
        // наши собственные сообщения (FxJsonConverter) уже по-русски; путь System.Text.Json дописывает сам
        int cut = msg.IndexOf(" Path:", StringComparison.Ordinal);
        return cut > 0 ? msg[..cut] : msg;
    }

    static string ShortType(string t)
    {
        int i = t.LastIndexOf('.');
        string s = i >= 0 ? t[(i + 1)..] : t;
        return s switch
        {
            "Fx" => "число",
            "String" => "строку",
            "Boolean" => "да/нет",
            "Int32" => "целое число",
            "St" => "пометку: решено, история, прикидка, вывод, толкование, открыто, допущение",
            _ => s,
        };
    }
}

/// <summary>Fx из числа JSON: точно, не больше трёх знаков после запятой.</summary>
public sealed class FxJsonConverter : JsonConverter<Fx>
{
    public override Fx Read(ref Utf8JsonReader reader, Type typeToConvert, JsonSerializerOptions options)
    {
        if (reader.TokenType != JsonTokenType.Number)
            throw new JsonException("ждали число");
        if (!reader.TryGetDecimal(out decimal d))
            throw new JsonException("число вне границ");
        try { return Fx.FromDecimal(d); }
        catch (FormatException e) { throw new JsonException(e.Message); }
    }

    public override void Write(Utf8JsonWriter writer, Fx value, JsonSerializerOptions options) =>
        writer.WriteNumberValue(value.ToDecimal());
}

/// <summary>Обходит таблицы и проставляет каждому числу путь («people.hunger.loss_awake») и этап.</summary>
public static class EntryIndex
{
    public static string JsonName(string clrName) => JsonNamingPolicy.SnakeCaseLower.ConvertName(clrName);

    public static List<Entry> Build(BalanceData data) => Build(data, "");

    /// <summary>Индекс для любого корня с числами (стенд берёт его для своих допущений).</summary>
    public static List<Entry> Build(object root, string prefix)
    {
        var list = new List<Entry>();
        WalkObject(root, prefix, null, list);
        return list;
    }

    static void WalkObject(object obj, string path, string? stage, List<Entry> list)
    {
        var type = obj.GetType();
        if (type.GetProperty("Stage")?.GetValue(obj) is string own) stage = own;
        foreach (var prop in type.GetProperties(BindingFlags.Public | BindingFlags.Instance))
        {
            if (prop.GetIndexParameters().Length > 0) continue;
            if (prop.IsDefined(typeof(JsonIgnoreAttribute))) continue;
            if (!prop.CanWrite) continue; // вычисляемые свойства не данные
            object? value = prop.GetValue(obj);
            if (value is null) continue;
            string sub = path.Length == 0 ? JsonName(prop.Name) : path + "." + JsonName(prop.Name);
            Visit(value, sub, stage, list);
        }
    }

    static void Visit(object value, string path, string? stage, List<Entry> list)
    {
        switch (value)
        {
            case string or Fx or bool or int or long or Enum:
                return;
            case Entry e:
                e.Path = path;
                e.EffectiveStage = e.Stage ?? stage ?? "";
                list.Add(e);
                return;
            case IDictionary dict:
                foreach (string key in dict.Keys.Cast<object>().Select(k => k.ToString()!).Order(StringComparer.Ordinal))
                {
                    object? v = dict[key];
                    if (v is not null) Visit(v, path + "." + key, stage, list);
                }
                return;
            case IEnumerable seq:
                int i = 0;
                foreach (object? item in seq)
                {
                    if (item is not null) Visit(item, path + "." + (KeyOf(item) ?? i.ToString()), stage, list);
                    i++;
                }
                return;
            default:
                if (value.GetType().Namespace?.StartsWith("Votchina", StringComparison.Ordinal) == true)
                    WalkObject(value, path, stage, list);
                return;
        }
    }

    static string? KeyOf(object item)
    {
        foreach (string name in new[] { "Id", "Building", "Role", "Good" })
            if (item.GetType().GetProperty(name)?.GetValue(item) is string s) return s;
        return null;
    }
}
