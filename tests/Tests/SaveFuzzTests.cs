using System.Text.Json.Nodes;
using Votchina.Core.Sim;

namespace Votchina.Tests;

/// <summary>
/// Перебор порчи сохранения (вторая проверка 30.11): каждое поле файла — по очереди ноль, −1, края int и long, пустая
/// строка, «zz», null и 1,5. Загрузка либо проходит, либо отказывает с <see cref="SaveException"/> — другой ошибки
/// наружу не выходит. Узкий catch в Load — страховка: сейчас до него не доходит ни одна порча, всё ловят проверки.
/// </summary>
public static class SaveFuzzTests
{
    static readonly JsonNode?[] Values = [0, -1, int.MaxValue, int.MinValue, long.MaxValue, "", "zz", null, 1.5];

    /// <summary>Пути ко всем листьям; у массивов — первые три элемента (слои карты — строки base64, это листья).</summary>
    static IEnumerable<string> Leaves(JsonNode n, string path)
    {
        switch (n)
        {
            case JsonObject o:
                foreach (var (key, value) in o)
                    if (value is not null)
                        foreach (string p in Leaves(value, path + "/" + key)) yield return p;
                break;
            case JsonArray a:
                for (int i = 0; i < Math.Min(a.Count, 3); i++)
                    if (a[i] is { } item)
                        foreach (string p in Leaves(item, path + "/" + i)) yield return p;
                break;
            default:
                yield return path;
                break;
        }
    }

    static void Set(JsonNode root, string path, JsonNode? value)
    {
        string[] parts = path.Trim('/').Split('/');
        JsonNode cur = root;
        foreach (string part in parts[..^1]) cur = cur is JsonArray arr ? arr[int.Parse(part, System.Globalization.CultureInfo.InvariantCulture)]! : cur[part]!;
        if (cur is JsonArray last) last[int.Parse(parts[^1], System.Globalization.CultureInfo.InvariantCulture)] = value;
        else cur[parts[^1]] = value;
    }

    [Probe("сохранение: порча файла")]
    [Test("вопрос 9")]
    public static void Any_single_spoiled_field_is_a_save_error_or_loads()
    {
        var g = TestWorld.New();
        g.Submit("cheat give log 3");
        Assert.True(g.Submit(TestWorld.Build("house", 10, 10, 30)).Ok, "стройка под углом — в файле");
        g.Advance(g.Clock.HourTicks * 2 + 7);
        string save = g.Save();
        var leaves = Leaves(JsonNode.Parse(save)!, "").Where(p => p != "/format" && !p.StartsWith("/head", StringComparison.Ordinal)).ToList();
        var escaped = new List<string>();
        int loads = 0;
        foreach (string leaf in leaves)
            foreach (var value in Values)
            {
                var root = JsonNode.Parse(save)!;
                Set(root, leaf, value?.DeepClone());
                loads++;
                try { Game.Load(TestWorld.B, root.ToJsonString()); }
                catch (SaveException) { }
#pragma warning disable CA1031 // здесь и проверяем, что других ошибок нет
                catch (Exception e) { escaped.Add($"{leaf} = {value?.ToJsonString() ?? "null"}: {e.GetType().Name} {e.Message}"); }
#pragma warning restore CA1031
            }
        Assert.True(leaves.Count > 80, $"полей перебрано {leaves.Count}");
        Assert.True(escaped.Count == 0, $"из {loads} загрузок мимо SaveException вышли:\n  " + string.Join("\n  ", escaped.Take(20)));
    }

    /// <summary>Узлы файла: объекты, массивы и их элементы (у массивов — первые три), с путями; корень и шапка — нет.</summary>
    static IEnumerable<(string Path, JsonNode Node)> Nodes(JsonNode n, string path)
    {
        if (path.Length > 0) yield return (path, n);
        switch (n)
        {
            case JsonObject o:
                foreach (var (key, value) in o)
                    if (value is not null && !(path.Length == 0 && key is "head" or "format"))
                        foreach (var x in Nodes(value, path + "/" + key)) yield return x;
                break;
            case JsonArray a:
                for (int i = 0; i < Math.Min(a.Count, 3); i++)
                    if (a[i] is { } item)
                        foreach (var x in Nodes(item, path + "/" + i)) yield return x;
                break;
        }
    }

    static JsonNode Parent(JsonNode root, string path, out string last)
    {
        string[] parts = path.Trim('/').Split('/');
        JsonNode cur = root;
        foreach (string part in parts[..^1]) cur = cur is JsonArray arr ? arr[int.Parse(part, System.Globalization.CultureInfo.InvariantCulture)]! : cur[part]!;
        last = parts[^1];
        return cur;
    }

    [Probe("сохранение: порча файла")]
    [Test("вопрос 9")]
    public static void Any_spoiled_object_or_array_is_a_save_error_or_loads()
    {
        // вторая проверка ядра 30.11: null на месте элемента массива падал NullReferenceException — теперь отказ с путём
        var g = TestWorld.New();
        g.Submit("cheat give log 3");
        Assert.True(g.Submit(TestWorld.Build("house", 10, 10, 30)).Ok, "стройка под углом — в файле");
        g.Advance(g.Clock.DayTicks + 7);
        string save = g.Save();
        var nodes = Nodes(JsonNode.Parse(save)!, "").Where(x => x.Node is JsonObject or JsonArray || Parent(JsonNode.Parse(save)!, x.Path, out _) is JsonArray).Select(x => x.Path).ToList();
        var escaped = new List<string>();
        int loads = 0;
        foreach (string path in nodes)
            foreach (string how in new[] { "null", "убрать", "дубль" })
            {
                var root = JsonNode.Parse(save)!;
                var parent = Parent(root, path, out string last);
                if (parent is JsonArray arr)
                {
                    int i = int.Parse(last, System.Globalization.CultureInfo.InvariantCulture);
                    if (how == "null") arr[i] = null;
                    else if (how == "убрать") arr.RemoveAt(i);
                    else arr.Insert(i, arr[i]!.DeepClone());
                }
                else if (parent is JsonObject obj)
                {
                    if (how == "null") obj[last] = null;
                    else if (how == "убрать") obj.Remove(last);
                    else continue;
                }
                loads++;
                try { Game.Load(TestWorld.B, root.ToJsonString()); }
                catch (SaveException) { }
#pragma warning disable CA1031 // здесь и проверяем, что других ошибок нет
                catch (Exception e) { escaped.Add($"{path} — {how}: {e.GetType().Name} {e.Message}"); }
#pragma warning restore CA1031
            }
        Assert.True(nodes.Count > 30, $"узлов перебрано {nodes.Count}, загрузок {loads}");
        Assert.True(escaped.Count == 0, $"из {loads} загрузок мимо SaveException вышли:\n  " + string.Join("\n  ", escaped.Take(20)));
        var spoiled = JsonNode.Parse(save)!;
        spoiled["state"]!["buildings"]!.AsArray()[1] = null;
        Assert.Contains("state.buildings[1] — пусто", Assert.Throws<SaveException>(() => Game.Load(TestWorld.B, spoiled.ToJsonString()), "null вместо постройки").Message);
    }
}
