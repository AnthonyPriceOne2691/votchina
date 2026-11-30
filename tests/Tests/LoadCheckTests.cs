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
            ("map", r => r["size"]!["cell_m"]!["v"] = 3.005, "map.size.cell_m", "сантиметров"),
            ("buildings", r => r["construction"]!["door_ahead"]!["v"] = 2.005, "buildings.construction.door_ahead", "сантиметров"),
            ("buildings", r => r["buildings"]!.AsArray().First(b => (string?)b!["id"] == "house")!["places"] = 2.5, "buildings.buildings.house.places", "целое число"),
        })
        {
            string e = Refused(Patched(file, patch), path);
            Assert.Contains(path, e, $"{path}: путь в ошибке");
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
}
