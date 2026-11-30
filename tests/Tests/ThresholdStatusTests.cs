using Votchina.Tools.Stand;

namespace Votchina.Tests;

/// <summary>
/// Строка отпечатков порогов в шапке сводки (Thresholds.Status): механизм вместо обещания «пороги меняет судья».
/// Проверка 30.11: у строки не было ни одного теста. Подсадка — временная папка с файлами из Thresholds.Files.
/// </summary>
public static class ThresholdStatusTests
{
    [Test("проверка 30.11: строка отпечатков видит правку, пропуск в lock и не видит одних концов строк")]
    public static void Status_sees_every_change()
    {
        string root = Path.Combine(Path.GetTempPath(), "votchina пороги " + Guid.NewGuid().ToString("N"));
        try
        {
            foreach (string f in Thresholds.Files)
            {
                Directory.CreateDirectory(Path.GetDirectoryName(Path.Combine(root, f))!);
                File.WriteAllText(Path.Combine(root, f), $"{{ \"file\": \"{f}\",\n  \"v\": 1 }}\n");
            }
            Assert.Contains("первая запись сборщика", Thresholds.Status(root), "до первого lock — так и сказано");
            string lockFile = Thresholds.Lock(root, "stand/judge/decisions/проба.md");
            Assert.Contains("пороги не менялись с решения судьи", Thresholds.Status(root), "сразу после lock");

            string checks = Path.Combine(root, "stand", "checks.json");
            string was = File.ReadAllText(checks);
            File.WriteAllText(checks, was.Replace("\"v\": 1", "\"v\": 2", StringComparison.Ordinal));
            Assert.Contains("ПОРОГИ МЕНЯЛИСЬ без решения судьи", Thresholds.Status(root), "правка порога");
            Assert.Contains("stand/checks.json", Thresholds.Status(root), "в строке — имя правленого файла");
            Assert.False(Thresholds.Status(root).Contains("stand/targets.json", StringComparison.Ordinal), "и только его");

            File.WriteAllText(checks, was.Replace("\n", "\r\n", StringComparison.Ordinal));
            Assert.Contains("пороги не менялись", Thresholds.Status(root), "одни концы строк CRLF — не правка");

            File.Delete(Path.Combine(root, ".editorconfig"));
            Assert.Contains(".editorconfig", Thresholds.Status(root), "файла не стало — его имя в строке");
            Thresholds.Lock(root, "stand/judge/decisions/проба.md");

            string text = File.ReadAllText(lockFile);
            File.WriteAllText(lockFile, text.Replace("\"stand/laws.json\"", "\"stand/laws-нет.json\"", StringComparison.Ordinal));
            Assert.Contains("stand/laws.json", Thresholds.Status(root), "файла нет в lock — его имя в строке");

            foreach (string f in Thresholds.Files)
                Assert.True(text.Contains($"\"{f}\"", StringComparison.Ordinal), $"lock пишет каждый файл порогов: {f}");
        }
        finally
        {
            if (Directory.Exists(root)) Directory.Delete(root, recursive: true);
        }
    }
}
