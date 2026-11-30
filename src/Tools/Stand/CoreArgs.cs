using Votchina.Core;
using Votchina.Core.Balance;

namespace Votchina.Tools.Stand;

/// <summary>Общее у команд ядра (speed, play): таблицы из balance/, размеры карт по именам map.size, сезон словом.</summary>
public static class CoreArgs
{
    /// <summary>Таблицы проекта. С ошибками — null и строка в error: что сломано и что делать.</summary>
    public static BalanceData? Tables(string root, TextWriter error)
    {
        LoadResult load;
        try { load = BalanceLoader.Load(n => File.ReadAllText(Path.Combine(root, "balance", n + ".json"))); }
        catch (IOException e)
        {
            error.WriteLine($"таблицы balance/ не прочитать: {e.Message}");
            return null;
        }
        if (load.Ok) return load.Data;
        string first = load.Errors.Count > 0 ? $": {load.Errors[0].File}: {load.Errors[0].Text}" : "";
        error.WriteLine($"таблицы balance/ с ошибками ({load.Errors.Count}) — сначала ./stand.sh check{first}");
        return null;
    }

    /// <summary>Размеры карты по именам из map.json: small, normal, war — в клетках.</summary>
    public static IReadOnlyList<(string Name, int Cells)> Sizes(BalanceData b) =>
        [("small", b.Map.Size.Small.Value.Whole32), ("normal", b.Map.Size.Normal.Value.Whole32), ("war", b.Map.Size.War.Value.Whole32)];

    /// <summary>Размер по имени; нет такого — 0.</summary>
    public static int Size(BalanceData b, string name) => Sizes(b).Where(s => s.Name == name).Select(s => s.Cells).FirstOrDefault();

    /// <summary>Сезон словом: spring, summer, autumn, winter или по-русски — весна, лето, осень, зима.</summary>
    public static Season? Season(string word) =>
        Seasons.All.Where(s => s.Key() == word || s.Ru() == word).Select(s => (Season?)s).FirstOrDefault();
}
