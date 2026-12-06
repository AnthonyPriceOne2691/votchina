using System.Text.Json.Nodes;
using Votchina.Core.Balance;

namespace Votchina.Tests;

/// <summary>
/// Проверки разобранных таблиц (вторая проверка ядра 30.11): null значением словаря и целые числа там, где ядро берёт
/// целое. Раньше то и другое проходило загрузку и роняло игру позже — NullReferenceException и исключение в Whole32.
/// </summary>
public static class LoadCheckTests
{
    static LoadResult Patched(string file, Action<JsonNode> patch) => BalanceLoader.Load(n =>
    {
        string text = Repo.ReadBalance(n);
        if (n != file) return text;
        var root = JsonNode.Parse(text)!;
        patch(root);
        return root.ToJsonString();
    });

    static string Refused(LoadResult r, string what)
    {
        Assert.False(r.Ok, what + ": таблицы не грузятся");
        Assert.True(r.Data is null, what + ": полу-данных нет");
        return string.Join(" · ", r.Errors.Select(e => $"{e.File} {e.Path}: {e.Text}"));
    }

    [Probe("таблицы: пустое значение")]
    [Test("§12")]
    public static void Null_value_in_a_dictionary_is_a_load_error()
    {
        var r = Patched("start", root => root["stock"]!["goods"]!["bread"] = null);
        string e = Refused(r, "«bread»: null в стартовом запасе");
        Assert.Contains("start.json", e, "называет файл");
        Assert.Contains("bread", e, "и строку");
        Assert.Contains("пустое значение", e, "и что не так");
    }

    [Probe("таблицы: целое число")]
    [Test("§12")]
    public static void Fraction_where_the_core_takes_a_whole_number_is_a_load_error()
    {
        foreach (var (file, patch, path, words) in new (string, Action<JsonNode>, string, string)[]
        {
            ("time", r => r["clock"]!["hour_ticks"]!["v"] = 250.5, "time.clock.hour_ticks", "целое число"),
            ("map", r => r["honest"]!["trees"]!["v"] = 150.5, "map.honest.trees", "целое число"),
            ("map", r => r["land"]!["ash_sites"]!["lo"] = 1.5, "map.land.ash_sites.lo", "целое число"),
            ("map", r => r["land"]!["ash_sites"]!["hi"] = 3.5, "map.land.ash_sites.hi", "целое число"),
            // уступку с ношей ядро пока не берёт (поиск мест ниже её не увидит), а аниматор берёт число строго — целым тиком
            ("map", r => r["meet"]!["yield_loaded_ticks"]!["v"] = 22.5, "map.meet.yield_loaded_ticks", "целое число"),
            ("time", r => r["clock"]!["hour_ticks"]!["v"] = 3e9, "time.clock.hour_ticks", "слишком большое"),
            ("map", r => r["size"]!["cell_m"]!["v"] = 3e7, "map.size.cell_m", "слишком большое"),
            ("map", r => r["size"]!["cell_m"]!["v"] = 3.005, "map.size.cell_m", "сантиметров"),
            ("buildings", r => r["construction"]!["door_ahead"]!["v"] = 2.005, "buildings.construction.door_ahead", "сантиметров"),
            // находка проверки core/door: side_margin 1,255 грузился, а Game.New падал на сантиметрах
            ("buildings", r => r["construction"]!["side_margin"]!["v"] = 1.255, "buildings.construction.side_margin", "сантиметров"),
            ("buildings", r => r["construction"]!["front_margin"]!["v"] = 3.005, "buildings.construction.front_margin", "сантиметров"),
            ("buildings", r => r["buildings"]!.AsArray().First(b => (string?)b!["id"] == "house")!["places"] = 2.5, "buildings.house.places", "целое число"),
        })
        {
            var r = Patched(file, patch);
            string e = Refused(r, path);
            Assert.Equal(1, r.Errors.Count, $"{path}: на одну дробь — одна ошибка: {e}");
            Assert.Equal(path, r.Errors[0].Path, $"{path}: путь в ошибке ровно такой");
            Assert.Contains(words, e, $"{path}: что не так");
        }
    }

    [Test("§12")]
    public static void Whole_metres_in_centimetres_and_whole_counts_load()
    {
        // 2,25 м — 225 см, целое: можно; 4 избы — целое: можно (проверка не придирается к дробям, где ядро их не берёт)
        Assert.True(Patched("buildings", r => r["construction"]!["door_ahead"]!["v"] = 2.25).Ok, "2,25 м — 225 см");
        Assert.True(Patched("map", r => r["honest"]!["farm_fertility"]!["v"] = 0.85).Ok, "плодородие — доля, ядро его целым не берёт");
        Assert.True(BalanceLoader.LoadDir(Repo.Balance).Ok, "настоящие таблицы грузятся");
    }

    [Test("§12")]
    public static void Walk_multipliers_are_checked_at_load_not_at_game_start()
    {
        static JsonObject P(double v) => new() { ["name"] = "x", ["v"] = v, ["unit"] = "×", ["st"] = "прикидка" };
        foreach (var (patch, path) in new (Action<JsonNode>, string)[]
        {
            (r => r["walk"]!["offnet_cost"] = P(0.5), "time.walk.offnet_cost"),
            (r => r["walk"]!["road_mult"]!["v"] = 0, "time.walk.road_mult"),
            (r => r["walk"]!["path_mult"] = P(-1), "time.walk.path_mult"),
        })
        {
            var r = Patched("time", patch);
            Refused(r, path);
            Assert.Equal(path, r.Errors[0].Path, path);
        }
        Assert.True(Patched("time", r => r["walk"]!["offnet_cost"] = P(1)).Ok, "×1 — можно: сеть просто не предпочитается");
    }

    /// <summary>Раздел tracks с числами механики 13.10 (прикидка) — и с полем name = v вместо своего.</summary>
    static Action<JsonNode> Tracks(string name, double v) => root =>
    {
        static JsonObject P(double v, string unit) => new() { ["name"] = "x", ["v"] = v, ["unit"] = unit, ["st"] = "прикидка" };
        var t = new JsonObject
        {
            ["stage"] = "1", ["ref"] = "механика 13.10",
            ["decay"] = P(0.992, "×"), ["cap"] = P(600, "проход"), ["path_from"] = P(30, "проход"), ["road_from"] = P(300, "проход"),
            ["keep"] = P(0.667, "×"), ["width_path"] = P(0.4, "м"), ["width_road"] = P(2, "м"), ["width_max"] = P(3, "м"),
            ["new_path"] = P(60, "проход"),
        };
        if (name != "") t[name]!["v"] = v;
        root["tracks"] = t;
    };

    [Probe("таблицы: тропы")]
    [Test("13.10")]
    public static void Track_numbers_are_checked_at_load()
    {
        // проверка core/tracks 30.11: числа троп грузились любые — распад больше 1 копил натоптанность без конца, дорога ниже
        // тропы, cap больше int в тысячных — переполнение натоптанности
        Assert.True(Patched("map", Tracks("", 0)).Ok, "числа механики 13.10 грузятся");
        foreach (var (name, v, says) in new (string, double, string)[]
        {
            ("decay", 0, "больше 0"), ("decay", 1.001, "не больше 1"), ("keep", -0.001, "от 0 до 1"), ("keep", 1.001, "от 0 до 1"),
            ("path_from", 0, "больше нуля"), ("road_from", 30, "выше порога тропы"), ("cap", 299.999, "не ниже порога дороги"),
            ("cap", 2_147_484, "в int"), ("new_path", 29.999, "от порога тропы"), ("new_path", 600.001, "до cap"),
            ("width_path", -0.01, "от нуля"), ("width_road", 0.39, "не уже тропы"), ("width_max", 1.99, "не уже дороги"),
        })
        {
            var r = Patched("map", Tracks(name, v));
            string e = Refused(r, $"{name} = {v}");
            Assert.True(r.Errors.Any(x => x.File == "map.json" && x.Path == "map.tracks." + name && x.Text.Contains(says, StringComparison.Ordinal)),
                $"{name} = {v}: ошибка на поле — «{says}»: {e}");
        }
        foreach (var (name, v) in new (string, double)[]
        {
            ("decay", 1), ("decay", 0.001), ("keep", 0), ("keep", 1), ("road_from", 30.001), ("cap", 300), ("cap", 2_147_483.647),
            ("new_path", 30), ("new_path", 600), ("width_path", 0), ("width_road", 0.4), ("width_max", 2),
        })
            Assert.True(Patched("map", Tracks(name, v)).Ok, $"{name} = {v} — можно, на границе");
    }

    /// <summary>Раздел meet с числами механики 13.5 (прикидка) — и с полем name = v вместо своего; tracks — раздел троп рядом.</summary>
    static Action<JsonNode> Meet(string name, double v, bool tracks = true) => root =>
    {
        static JsonObject P(double v, string unit) => new() { ["name"] = "x", ["v"] = v, ["unit"] = unit, ["st"] = "прикидка" };
        if (tracks) Tracks("", 0)(root);
        else root.AsObject().Remove("tracks"); // в таблицах раздел есть с 02.12 (числа геймдизайнера) — «без tracks» снимаем явно
        var m = new JsonObject
        {
            ["stage"] = "1", ["ref"] = "механика 13.5",
            ["abreast_from"] = P(1.2, "м"), ["yield_ticks"] = P(15, "тик"), ["yield_loaded_ticks"] = P(22, "тик"), ["yield_wear"] = P(1, "проход"),
        };
        if (name != "") m[name]!["v"] = v;
        root["meet"] = m;
    };

    [Probe("таблицы: встречные")]
    [Test("13.5")]
    public static void Meet_numbers_are_checked_at_load()
    {
        // проверка core/physics 30.11: yield_ticks −1 грузился, а свежее сохранение с ним потом не грузилось
        Assert.True(Patched("map", Meet("", 0)).Ok, "числа механики 13.5 грузятся");
        var lone = Patched("map", Meet("", 0, tracks: false));
        string le = Refused(lone, "meet без tracks");
        Assert.True(lone.Errors.Any(x => x.File == "map.json" && x.Path == "map.meet" && x.Text.Contains("tracks", StringComparison.Ordinal)),
            "без раздела tracks — ошибка на разделе meet: " + le);
        int hour = TestWorld.B.Time.Clock.HourTicks.Value.Whole32;
        foreach (var (name, v, says) in new (string, double, string)[]
        {
            ("abreast_from", 0, "больше нуля"), ("abreast_from", -1.2, "больше нуля"), ("yield_ticks", -1, "от 1 тика"),
            ("yield_ticks", 0, "от 1 тика"), ("yield_ticks", hour + 1, "не дольше игрового часа"), ("yield_wear", -0.001, "от нуля"),
            // уступка с ношей перед ношей (заявка геймдизайнера 06.12): так же от 1 тика и до часа, и не меньше простой — yield_ticks 15
            ("yield_loaded_ticks", 0, "от 1 тика"), ("yield_loaded_ticks", hour + 1, "не дольше игрового часа"), ("yield_loaded_ticks", 14, "не меньше простой"),
        })
        {
            var r = Patched("map", Meet(name, v));
            string e = Refused(r, $"{name} = {v}");
            Assert.True(r.Errors.Any(x => x.File == "map.json" && x.Path == "map.meet." + name && x.Text.Contains(says, StringComparison.Ordinal)),
                $"{name} = {v}: ошибка на поле — «{says}»: {e}");
        }
        foreach (var (name, v) in new (string, double)[] { ("abreast_from", 0.01), ("yield_ticks", 1), ("yield_ticks", 22), ("yield_loaded_ticks", 15), ("yield_loaded_ticks", hour), ("yield_wear", 0) })
            Assert.True(Patched("map", Meet(name, v)).Ok, $"{name} = {v} — можно, на границе");
        foreach (int both in new[] { 1, hour })
            Assert.True(Patched("map", root =>
            {
                Meet("yield_ticks", both)(root);
                root["meet"]!["yield_loaded_ticks"]!["v"] = both;
            }).Ok, $"уступка {both} и с ношей {both}: можно, на границе");
        // поле обязательное, как всё в разделе: без него таблицы не грузятся — число клипа аниматора не пропадёт молча
        var none = Patched("map", root =>
        {
            Meet("", 0)(root);
            root["meet"]!.AsObject().Remove("yield_loaded_ticks");
        });
        Assert.True(none.Errors.Any(x => x.File == "map.json" && x.Text.Contains("«yield_loaded_ticks»", StringComparison.Ordinal)),
            "без yield_loaded_ticks — ошибка на поле: " + Refused(none, "meet без yield_loaded_ticks"));
    }

    /// <summary>Поля метров закладки — с пометкой [Whole(100)] в разделе construction, имена как в таблице.</summary>
    static List<string> ConstructionMetres() => typeof(ConstructionSection).GetProperties()
        .Where(p => p.GetCustomAttributes(typeof(WholeAttribute), false) is [WholeAttribute { Scale: 100 }])
        .Select(p => System.Text.Json.JsonNamingPolicy.SnakeCaseLower.ConvertName(p.Name)).ToList();

    /// <summary>Раздел construction с полем name = v м; gap ставится вместо side_margin — оба сразу таблицы не пускают.</summary>
    static Action<JsonNode> Construction(string name, double v) => root =>
    {
        var c = root["construction"]!.AsObject();
        if (name == "gap") c.Remove("side_margin");
        c[name] = new JsonObject { ["name"] = name, ["v"] = v, ["unit"] = "м", ["st"] = "прикидка" };
    };

    [Probe("таблицы: метры закладки")]
    [Test("14.9")]
    public static void Construction_metres_are_from_zero_and_less_than_the_smallest_map()
    {
        var size = BalanceLoader.LoadDir(Repo.Balance).Data!.Map.Size;
        double side = (size.Small.Value * size.CellM.Value).Raw / 1000.0; // сторона малой карты, м: 64 × 3 = 192
        var names = ConstructionMetres();
        Assert.True(names.Count >= 6 && names.Contains("front_margin") && names.Contains("slope_max"), "поля метров: " + string.Join(", ", names));
        foreach (string name in names)
        {
            string path = "buildings.construction." + name;
            foreach (var (v, says) in new[] { (-0.01, "меньше нуля"), (side, "самой малой карты"), (side + 1000, "самой малой карты") })
            {
                var r = Patched("buildings", Construction(name, v));
                string e = Refused(r, $"{name} = {v}");
                Assert.True(r.Errors.Any(x => x.Path == path && x.Text.Contains(says, StringComparison.Ordinal)), $"{name} = {v}: ошибка на поле — «{says}»: {e}");
            }
            foreach (double v in new[] { 0, side - 0.01 })
                Assert.False(Patched("buildings", Construction(name, v)).Errors.Any(x => x.Path == path), $"{name} = {v} м — можно");
        }
    }

    /// <summary>Места в коде, где число таблиц берут целым или в сантиметрах: X.Value.Whole32, X?.Whole32, Cm(….X), X.Value * 100L).</summary>
    static readonly System.Text.RegularExpressions.Regex WholeUse = new(
        @"(\w+)\??\.(?:Value|LoValue|HiValue)\.Whole32?\b|(\w+)\?\.Whole32?\b|Cm\(\w+\.(\w+)\)|(\w+)\.Value \* 100L\)\.Whole32",
        System.Text.RegularExpressions.RegexOptions.CultureInvariant);

    [Probe("таблицы: целое число")]
    [Test("§12")]
    public static void Every_whole_number_the_code_takes_is_marked_in_the_schema()
    {
        // свойства схемы по имени: с пометкой «целое» (и масштабом) и без
        var props = typeof(BalanceData).Assembly.GetTypes().Where(t => t.Namespace == typeof(BalanceData).Namespace)
            .SelectMany(t => t.GetProperties()).ToList();
        var marked = props.Where(p => p.GetCustomAttributes(typeof(WholeAttribute), false).Length > 0).Select(p => p.Name).ToHashSet(StringComparer.Ordinal);
        var known = props.Select(p => p.Name).ToHashSet(StringComparer.Ordinal);
        // радиус постройки берут целым только через проверку мест (CheckPlace: целое от 1 до 256 у любой постройки)
        var reasoned = new HashSet<string>(StringComparer.Ordinal) { "Radius" };
        var misses = new List<string>();
        int uses = 0;
        foreach (string dir in new[] { "src/Core", "src/Tools", "game/code" })
            foreach (string file in Directory.EnumerateFiles(Path.Combine(Repo.Root, dir), "*.cs", SearchOption.AllDirectories))
            {
                if (file.Contains("/bin/", StringComparison.Ordinal) || file.Contains("/obj/", StringComparison.Ordinal)) continue;
                foreach (System.Text.RegularExpressions.Match m in WholeUse.Matches(File.ReadAllText(file)))
                {
                    string name = m.Groups.Cast<System.Text.RegularExpressions.Group>().Skip(1).First(g => g.Success).Value;
                    if (!known.Contains(name)) continue; // местная переменная — по имени не понять, чьё это поле
                    uses++;
                    if (!marked.Contains(name) && !reasoned.Contains(name)) misses.Add($"{Path.GetFileName(file)}: {m.Value}");
                }
            }
        Assert.True(uses > 10, $"мест найдено {uses}");
        Assert.True(misses.Count == 0, "число таблиц берут целым, а поле не помечено [Whole]:\n  " + string.Join("\n  ", misses));
    }

    /// <summary>Подсадка: пометка «целое» на строке — проверка её не умеет.</summary>
    public sealed class PlantedWhole
    {
        [Whole] public string Name { get; init; } = "";
        [Whole] public P? Fine { get; init; }
    }

    [Probe("таблицы: целое число")]
    [Test("§12")]
    public static void Whole_mark_stands_only_on_numbers()
    {
        var schema = typeof(BalanceData).Assembly.GetTypes().Where(t => t.Namespace == typeof(BalanceData).Namespace);
        Assert.Equal(0, WholeAttribute.Misplaced(schema).Count, "в схеме пометки — только на числах: " + string.Join("; ", WholeAttribute.Misplaced(schema)));
        Assert.Equal("PlantedWhole.Name: String", string.Join("; ", WholeAttribute.Misplaced([typeof(PlantedWhole)])), "пометка на строке — находка, на числе — нет");
    }
}
