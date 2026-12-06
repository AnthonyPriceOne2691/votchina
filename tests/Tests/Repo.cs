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

    /// <summary>Папки, которые пишет не автор: сборка (artifacts, bin, obj), Godot (.godot), выход окна и анимации (out), git (.git).</summary>
    static readonly string[] Written = ["artifacts", ".godot", "bin", "obj", "out", ".git"];

    /// <summary>Путь от корня лежит в папке, которую пишет не автор (<see cref="Written"/>): сборка, Godot, out, git.</summary>
    public static bool Generated(string relative) => relative.Split('/', '\\').SkipLast(1).Any(Written.Contains);

    /// <summary>
    /// Файлы проекта по маске — имя без учёта регистра (NuGet.Config и nuget.config — один файл для NuGet), кроме того,
    /// что пишет не автор (<see cref="Generated(string)"/>; досмотр 06.12: тест скриптов читал game/out и art/out).
    /// </summary>
    public static IEnumerable<string> Files(string mask) =>
        Directory.EnumerateFiles(Root, mask, new EnumerationOptions { RecurseSubdirectories = true, MatchCasing = MatchCasing.CaseInsensitive })
            .Where(f => !Generated(Path.GetRelativePath(Root, f)))
            .Order(StringComparer.Ordinal);
}
