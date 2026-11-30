using System.Security.Cryptography;
using System.Text;
using System.Text.Json;
using System.Text.Json.Nodes;

namespace Votchina.Tools.Stand;

/// <summary>
/// Пороги стенда меняет не сборщик, а сессия-судья (CLAUDE.md). Механизм вместо обещания:
/// судья после решения пишет отпечатки файлов порогов (./stand.sh lock), а каждая сводка сверяет их.
/// Правка порога без решения судьи видна в первой строке отчёта.
/// </summary>
public static class Thresholds
{
    public static readonly string[] Files =
    [
        "stand/targets.json", "stand/claims.json", "stand/assumptions.json", "stand/accepted.json", "stand/checks.json",
        "stand/code_form.json", "stand/laws.json", "CodeMetricsConfig.txt", ".editorconfig",
    ];

    const string LockPath = "stand/judge/thresholds.lock.json";

    static string Print(string root, string file)
    {
        string path = Path.Combine(root, file);
        if (!File.Exists(path)) return "нет файла";
        string text = File.ReadAllText(path).Replace("\r\n", "\n", StringComparison.Ordinal);
        return Convert.ToHexStringLower(SHA256.HashData(Encoding.UTF8.GetBytes(text)))[..8];
    }

    /// <summary>Строка для шапки сводки.</summary>
    public static string Status(string root)
    {
        string lockFile = Path.Combine(root, LockPath);
        if (!File.Exists(lockFile))
            return "пороги: первая запись сборщика, решения судьи ещё нет";
        var node = JsonNode.Parse(File.ReadAllText(lockFile))!;
        var files = node["files"]!.AsObject();
        var changed = Files.Where(f => (string?)files[f] != Print(root, f)).ToList();
        string date = (string?)node["date"] ?? "?";
        return changed.Count == 0
            ? $"пороги не менялись с решения судьи {date}"
            : $"ПОРОГИ МЕНЯЛИСЬ без решения судьи (после {date}): {string.Join(", ", changed)}";
    }

    /// <summary>Записать отпечатки. Делает только сессия-судья после своего решения.</summary>
    public static string Lock(string root, string decision)
    {
        var files = new JsonObject();
        foreach (string f in Files) files[f] = Print(root, f);
        var node = new JsonObject
        {
            ["date"] = DateTime.Now.ToString("dd.MM.yyyy HH:mm", System.Globalization.CultureInfo.InvariantCulture),
            ["decision"] = decision,
            ["files"] = files,
        };
        string path = Path.Combine(root, LockPath);
        Directory.CreateDirectory(Path.GetDirectoryName(path)!);
        File.WriteAllText(path, node.ToJsonString(Indented) + "\n");
        return path;
    }

    static readonly JsonSerializerOptions Indented = new()
    {
        WriteIndented = true,
        Encoder = System.Text.Encodings.Web.JavaScriptEncoder.UnsafeRelaxedJsonEscaping,
    };
}
