using System.Text.Json.Nodes;

namespace Votchina.Tests;

/// <summary>
/// Модели построек техарта — game/art/models/bld_*_stages.json: контур основания (footprint.parts — выпуклый многоугольник
/// у каждой части, walk — по ней ходят, kind «куча…» — куча стройки), кровля, дверь и вход. Оси Godot, как у обвода в
/// buildings.json: x — вбок, +z — перед, метры.
/// </summary>
internal static class ArtModels
{
    /// <summary>Все модели по порядку файлов: постройка в таблицах (izba — house), имя файла, разобранный json.</summary>
    public static IEnumerable<(string Id, string File, JsonNode Model)> All()
    {
        foreach (string file in Directory.GetFiles(Path.Combine(Repo.Root, "game", "art", "models"), "bld_*_stages.json").Order(StringComparer.Ordinal))
        {
            string stem = Path.GetFileName(file)["bld_".Length..^"_stages.json".Length]; // barn_s1, izba_s2
            string name = stem[..stem.LastIndexOf("_s", StringComparison.Ordinal)];
            yield return (name == "izba" ? "house" : name, Path.GetFileName(file), JsonNode.Parse(File.ReadAllText(file))!);
        }
    }

    /// <summary>Прямоугольник части: [x0, x1, z0, z1] по точкам её многоугольника.</summary>
    public static decimal[] Bounds(JsonNode part)
    {
        var pts = part["poly"]!.AsArray().Select(p => (X: p![0]!.GetValue<decimal>(), Z: p[1]!.GetValue<decimal>())).ToList();
        return [pts.Min(p => p.X), pts.Max(p => p.X), pts.Min(p => p.Z), pts.Max(p => p.Z)];
    }

    /// <summary>Общий прямоугольник двух; первого нет — второй.</summary>
    public static decimal[] Union(decimal[]? a, decimal[] b) =>
        a is null ? b : [Math.Min(a[0], b[0]), Math.Max(a[1], b[1]), Math.Min(a[2], b[2]), Math.Max(a[3], b[3])];

    public static bool IsPile(JsonNode part) => ((string)part["kind"]!).StartsWith("куча", StringComparison.Ordinal);

    public static bool IsWalk(JsonNode part) => (bool)part["walk"]!;

    public static IEnumerable<JsonNode> Parts(JsonNode model) => model["footprint"]!["parts"]!.AsArray().Select(p => p!);

    /// <summary>Рамка частей, по которым не ходят, без куч, — то, что держит обвод готовой постройки.</summary>
    public static decimal[] Frame(JsonNode model) =>
        Parts(model).Where(p => !IsWalk(p) && !IsPile(p)).Select(Bounds).Aggregate((decimal[]?)null, Union)!;
}
