namespace Votchina.Tests;

/// <summary>Корень проекта: ищем вверх от сборки папку с Votchina.slnx.</summary>
public static class Repo
{
    public static string Root { get; } = Find();

    static string Find()
    {
        var dir = new DirectoryInfo(AppContext.BaseDirectory);
        while (dir is not null && !File.Exists(Path.Combine(dir.FullName, "Votchina.slnx")))
            dir = dir.Parent;
        return dir?.FullName ?? throw new InvalidOperationException("не нашёл Votchina.slnx выше " + AppContext.BaseDirectory);
    }

    public static string Balance => Path.Combine(Root, "balance");

    public static string ReadBalance(string name) => File.ReadAllText(Path.Combine(Balance, name + ".json"));

    static readonly string[] Generated = ["artifacts", ".godot", "bin", "obj"];

    /// <summary>
    /// Файлы проекта по маске — имя без учёта регистра (NuGet.Config и nuget.config — один файл для NuGet), кроме того,
    /// что пишет сборка: artifacts, .godot, bin, obj.
    /// </summary>
    public static IEnumerable<string> Files(string mask) =>
        Directory.EnumerateFiles(Root, mask, new EnumerationOptions { RecurseSubdirectories = true, MatchCasing = MatchCasing.CaseInsensitive })
            .Where(f => !Path.GetRelativePath(Root, f).Split(Path.DirectorySeparatorChar).SkipLast(1).Any(Generated.Contains))
            .Order(StringComparer.Ordinal);
}
