using System.Collections;
using System.Reflection;
using System.Text.Json;
using System.Text.Json.Serialization;

namespace Votchina.Core.Balance;

/// <summary>
/// Число этого поля ядро берёт целым — клетки, тики, штуки; Scale 100 — метры, которые ядро считает в сантиметрах.
/// Дробное — ошибка загрузки с путём, а не падение игры позже на Whole32 (проверка ядра 30.11: около 15 таких мест).
/// </summary>
[AttributeUsage(AttributeTargets.Property)]
public sealed class WholeAttribute(int scale = 1) : Attribute
{
    public int Scale { get; } = scale;

    /// <summary>
    /// Пометки не на тех полях: проверка целых умеет P, PR, PS и Fx — пометка на другом типе ничего бы не проверила.
    /// Сверка схемы, без данных: «тип.поле: тип».
    /// </summary>
    public static IReadOnlyList<string> Misplaced(IEnumerable<Type> types)
    {
        ArgumentNullException.ThrowIfNull(types);
        var found = new List<string>();
        foreach (var t in types)
            foreach (var p in t.GetProperties(BindingFlags.Public | BindingFlags.Instance))
            {
                if (!p.IsDefined(typeof(WholeAttribute), false)) continue;
                var pt = Nullable.GetUnderlyingType(p.PropertyType) ?? p.PropertyType;
                if (pt != typeof(Fx) && pt != typeof(P) && pt != typeof(PR) && pt != typeof(PS)) found.Add($"{t.Name}.{p.Name}: {pt.Name}");
            }
        return found;
    }
}

/// <summary>
/// Проверки разобранных таблиц, которые схема одна не держит: null значением словаря (start.json: «"bread": null» проходил
/// в данные и ронял прогон) и целые числа там, где ядро берёт целое. Обход — по классам схемы, массивам и словарям.
/// </summary>
internal static class LoadChecks
{
    /// <summary>Путь первого пустого значения словаря в разобранном файле; null — пустых нет.</summary>
    public static string? NullInMap(object node, string path)
    {
        if (IsMap(node))
        {
            foreach (object kv in (IEnumerable)node)
            {
                var t = kv.GetType();
                string at = $"{path}.{t.GetProperty("Key")!.GetValue(kv)}";
                if (t.GetProperty("Value")!.GetValue(kv) is not { } v) return at;
                if (NullInMap(v, at) is { } deeper) return deeper;
            }
            return null;
        }
        if (node is Array items)
        {
            for (int i = 0; i < items.Length; i++)
                if (items.GetValue(i) is { } item && NullInMap(item, $"{path}[{i}]") is { } deeper) return deeper;
            return null;
        }
        if (!IsModel(node)) return null;
        foreach (var (name, value, _) in Fields(node))
            if (NullInMap(value, $"{path}.{name}") is { } deeper) return deeper;
        return null;
    }

    /// <summary>
    /// Дробные числа в полях с пометкой «целое» — по всем файлам таблиц: только свойства-файлы (TimeFile, MapFile…), без
    /// вычисляемых AllBuildings, AllGoods, AllRoles — иначе на одну дробь две ошибки, вторая про несуществующий файл.
    /// И правила множителей шага, без которых игра падает при создании, а не при загрузке, и числа троп.
    /// </summary>
    public static void Whole(BalanceData data, List<LoadError> errors)
    {
        foreach (var p in typeof(BalanceData).GetProperties(BindingFlags.Public | BindingFlags.Instance))
        {
            if (p.PropertyType.Namespace != typeof(BalanceData).Namespace || p.GetValue(data) is not { } file) continue;
            string name = JsonNamingPolicy.SnakeCaseLower.ConvertName(p.Name);
            Whole(file, name, name + ".json", errors);
        }
        Walk(data.Time.Walk, errors);
        if (data.Map.Tracks is { } t) Tracks(t, errors);
        if (data.Map.Meet is { } m) Meet(m, data, errors);
    }

    /// <summary>
    /// Числа встречных (13.5) — при загрузке, как у троп (проверка core/physics 30.11: yield_ticks −1 грузился, и свежее
    /// сохранение потом не грузилось). Без раздела tracks нет ширины троп — «узко» было бы везде, и класть уступке некуда.
    /// abreast_from больше нуля; уступка — от 1 тика и не дольше игрового часа; уступка с ношей — так же и не меньше простой
    /// (13.5: с ношей уступающий стоит дольше); лишняя натоптанность — от нуля.
    /// </summary>
    static void Meet(MeetSection m, BalanceData data, List<LoadError> errors)
    {
        var bad = new List<(string Name, string Text)>();
        if (data.Map.Tracks is null) bad.Add(("", "встречным нужен раздел tracks: узко или плечом — по ширине тропы, а её даёт он"));
        if (m.AbreastFrom.V is { } wide && wide.Raw <= 0) bad.Add((".abreast_from", $"{wide} м: плечом — от ширины больше нуля, иначе узко не бывает"));
        var hour = data.Time.Clock.HourTicks.V;
        if (m.YieldTicks.V is { } ticks)
        {
            if (ticks.Raw < Fx.Scale) bad.Add((".yield_ticks", $"{ticks}: уступка — от 1 тика; меньше — не уступка, и сохранение с ней не грузится"));
            else if (hour is { } h && ticks > h)
                bad.Add((".yield_ticks", $"{ticks}: уступка — не дольше игрового часа, {h} тиков: это шаг в обочину, а не стоянка"));
        }
        if (m.YieldLoadedTicks.V is { } loaded) Loaded(loaded, m.YieldTicks.V, hour, bad);
        if (m.YieldWear.V is { } wear && wear.Raw < 0) bad.Add((".yield_wear", $"{wear}: лишняя натоптанность шага в обочину — от нуля"));
        foreach (var (name, text) in bad) errors.Add(new("map.json", "map.meet" + name, null, text));
    }

    /// <summary>Уступка с ношей перед ношей (13.5): от 1 тика, не дольше игрового часа и не меньше простой уступки yield_ticks.</summary>
    static void Loaded(Fx loaded, Fx? plain, Fx? hour, List<(string Name, string Text)> bad)
    {
        const string at = ".yield_loaded_ticks";
        if (loaded.Raw < Fx.Scale) bad.Add((at, $"{loaded}: уступка с ношей — от 1 тика; меньше — не уступка"));
        else if (hour is { } h && loaded > h) bad.Add((at, $"{loaded}: уступка с ношей — не дольше игрового часа, {h} тиков: это отход к краю, а не стоянка"));
        else if (plain is { } p && loaded < p) bad.Add((at, $"{loaded}: уступка с ношей — не меньше простой (yield_ticks {p}): с ношей уступающий стоит дольше (13.5)"));
    }

    /// <summary>
    /// Числа троп (13.10, 14.6) — при загрузке, а не странным ходом игры (проверка core/tracks 30.11): распад за час — больше
    /// нуля и не больше 1; keep — доля от 0 до 1; пороги по возрастанию — path_from больше нуля, road_from выше, cap не ниже
    /// road_from и в тысячных помещается в int (натоптанность — int в тысячных прохода); тропа к постройке new_path — от
    /// порога тропы до cap, иначе она не тропа; ширины — от нуля и по возрастанию: на них стоят отрезки ширины ступеней.
    /// </summary>
    static void Tracks(TracksSection t, List<LoadError> errors)
    {
        if (t.Decay.V is not { } decay || t.Keep.V is not { } keep || t.PathFrom.V is not { } path || t.RoadFrom.V is not { } road
            || t.Cap.V is not { } cap || t.NewPath.V is not { } fresh || t.WidthPath.V is not { } w0 || t.WidthRoad.V is not { } w1
            || t.WidthMax.V is not { } w2)
            return; // пустое число — ошибка загрузчика раньше
        var bad = new List<(string Name, string Text)>();
        if (decay.Raw <= 0 || decay.Raw > Fx.Scale) bad.Add(("decay", $"{decay}: натоптанность за час × decay — больше 0 и не больше 1"));
        if (keep.Raw < 0 || keep.Raw > Fx.Scale) bad.Add(("keep", $"{keep}: ступень уходит ниже доли порога — доля от 0 до 1"));
        if (path.Raw <= 0) bad.Add(("path_from", $"{path}: порог тропы — больше нуля, иначе тропа — вся трава"));
        if (road <= path) bad.Add(("road_from", $"{road}: порог дороги — выше порога тропы, {path}"));
        if (cap < road) bad.Add(("cap", $"{cap}: больше не копится — не ниже порога дороги, {road}, иначе дорога не встанет"));
        else if (cap.Raw > int.MaxValue) bad.Add(("cap", $"{cap}: натоптанность — int в тысячных прохода, больше {int.MaxValue / Fx.Scale} проходов в int не уместить"));
        if (fresh < path || fresh > cap) bad.Add(("new_path", $"{fresh}: тропа к постройке (14.6) — от порога тропы, {path}, до cap, {cap}"));
        if (w0.Raw < 0) bad.Add(("width_path", $"{w0} м: ширина — от нуля"));
        if (w1 < w0) bad.Add(("width_road", $"{w1} м: дорога не уже тропы, {w0} м"));
        if (w2 < w1) bad.Add(("width_max", $"{w2} м: во всю клетку — не уже дороги, {w1} м"));
        foreach (var (name, text) in bad) errors.Add(new("map.json", "map.tracks." + name, null, text));
    }

    /// <summary>
    /// Метры закладки — поля раздела construction с пометкой [Whole(100)], их ядро берёт через Cm(): не меньше нуля и меньше
    /// стороны самой малой карты. Отрицательная полоса молча пускала бы стены внахлёст, полоса шире карты не давала бы
    /// поставить ничего, а огромное число роняло бы игру на сантиметрах (проверка core/door 30.11). Новое поле метров
    /// с пометкой проверка берёт сама; целые сантиметры — общая проверка пометок (<see cref="Whole(BalanceData, List{LoadError})"/>).
    /// </summary>
    public static void Construction(BalanceData data, List<LoadError> errors)
    {
        Metres(data, data.Buildings.Construction, "buildings.json", "buildings.construction.", errors);
        if (data.Map.Trees is { } trees) Metres(data, trees, "map.json", "map.trees.", errors);
    }

    /// <summary>Поля раздела в метрах (пометка [Whole(100)]): от нуля и меньше стороны самой малой карты.</summary>
    static void Metres(BalanceData data, object section, string file, string prefix, List<LoadError> errors)
    {
        var size = data.Map.Size;
        Fx? side = size.Small.V is { } cells && size.CellM.V is { } cell ? cells * cell : null;
        foreach (var (name, value, whole) in Fields(section))
        {
            if (whole is not { Scale: 100 } || value is not P { V: { } v }) continue;
            if (v.Raw < 0)
                errors.Add(new(file, prefix + name, null, $"{v} м — меньше нуля: метры у построек (14.5, 14.9) — от нуля"));
            else if (side is { } s && v >= s)
                errors.Add(new(file, prefix + name, null, $"{v} м — не меньше стороны самой малой карты, {s} м: с таким числом закладка не встанет нигде"));
        }
    }

    /// <summary>Шаг и его множители — больше нуля; шаг вне сети при выборе пути — не дешевле шага по сети (×1 и больше).</summary>
    static void Walk(WalkSection w, List<LoadError> errors)
    {
        foreach (var (name, p) in new (string, P?)[] { ("speed", w.Speed), ("road_mult", w.RoadMult), ("forest_mult", w.ForestMult), ("path_mult", w.PathMult) })
            if (p is { V: { } v } && v.Raw <= 0) errors.Add(new("time.json", $"time.walk.{name}", null, $"{v}: шаг и множители шага — больше нуля"));
        if (w.OffnetCost is { V: { } off } && off.Raw < Fx.Scale)
            errors.Add(new("time.json", "time.walk.offnet_cost", null, $"{off}: шаг вне сети при выборе пути не дешевле шага по сети — от 1"));
    }

    static void Whole(object node, string path, string file, List<LoadError> errors)
    {
        if (node is Array items)
        {
            for (int i = 0; i < items.Length; i++)
                if (items.GetValue(i) is { } item) Whole(item, $"{path}.{KeyOf(item) ?? i.ToString(System.Globalization.CultureInfo.InvariantCulture)}", file, errors);
            return;
        }
        if (!IsModel(node)) return;
        foreach (var (name, value, whole) in Fields(node))
        {
            string at = $"{path}.{name}";
            // постройки, товары, края — по ключу: «buildings.house.places», как в остальных ошибках загрузчика
            if (whole is null) Whole(value, value is Array { Length: > 0 } a && a.GetValue(0) is { } first && KeyOf(first) is not null ? path : at, file, errors);
            else if (value is not (Fx or P or PR or PS))
                errors.Add(new(file, at, null, $"пометка «целое» на поле типа {value.GetType().Name} — проверка его не умеет: пометка ничего бы не проверила"));
            else
                foreach (var (sub, x) in Numbers(value))
                {
                    if (x.Raw * whole.Scale % Fx.Scale != 0)
                        errors.Add(new(file, at + sub, null, whole.Scale == 1
                            ? $"нужно целое число, а не {x}: ядро берёт его целым"
                            : $"нужно целое число сантиметров, а не {x} м: ядро считает закладку в сантиметрах"));
                    else if (x.Raw / Fx.Scale * whole.Scale is < int.MinValue or > int.MaxValue)
                        errors.Add(new(file, at + sub, null, $"{x} — слишком большое число: ядро берёт его целым, в int"));
                }
        }
    }

    /// <summary>Числа поля: одно (P, Fx), по сезонам (PS) или промежуток (PR); пустых нет.</summary>
    static IEnumerable<(string Sub, Fx Value)> Numbers(object value)
    {
        switch (value)
        {
            case Fx x: yield return ("", x); break;
            case P { V: { } v }: yield return ("", v); break;
            case PR r:
                if (r.Lo is { } lo) yield return (".lo", lo);
                if (r.Hi is { } hi) yield return (".hi", hi);
                break;
            case PS s:
                foreach (var season in Seasons.All)
                    if (s.Get(season) is { } x) yield return ("." + season.Key(), x);
                break;
        }
    }

    /// <summary>Поля класса схемы, что пришли из файла: имя в snake_case, значение, пометка «целое».</summary>
    static IEnumerable<(string Name, object Value, WholeAttribute? Whole)> Fields(object node)
    {
        foreach (var p in node.GetType().GetProperties(BindingFlags.Public | BindingFlags.Instance))
        {
            if (p.GetIndexParameters().Length > 0 || p.IsDefined(typeof(JsonIgnoreAttribute)) || p.GetValue(node) is not { } value) continue;
            yield return (JsonNamingPolicy.SnakeCaseLower.ConvertName(p.Name), value, p.GetCustomAttribute<WholeAttribute>());
        }
    }

    static bool IsModel(object o) => o.GetType() is { IsClass: true } t && t.Namespace == typeof(BalanceData).Namespace && t.Assembly == typeof(BalanceData).Assembly;

    static bool IsMap(object o) => o.GetType() is { IsGenericType: true } t && t.GetGenericTypeDefinition() == typeof(Dictionary<,>);

    static string? KeyOf(object item) => item.GetType().GetProperty("Id")?.GetValue(item) as string;
}
