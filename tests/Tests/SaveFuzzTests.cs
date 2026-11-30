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
}
