using Votchina.Core.Balance;
using Votchina.Tools.Stand;

namespace Votchina.Tests;

/// <summary>
/// Последние прогоны maps и speed — строкой в шапке сводки и owner.md (проверка 30.11: «мимо» команды не доходило до
/// сводки, а раздел owner.md показывал прошлый прогон с другими таблицами): дата, те ли таблицы, итог; таблицы другие,
/// прогона не было, файл не разобрать или итога нет — «устарело».
/// </summary>
public static class RunsTests
{
    static void InDir(Action<string> act)
    {
        string dir = Path.Combine(Path.GetTempPath(), "votchina прогоны " + Guid.NewGuid().ToString("N"));
        try
        {
            Directory.CreateDirectory(dir);
            act(dir);
        }
        finally
        {
            if (Directory.Exists(dir)) Directory.Delete(dir, recursive: true);
        }
    }

    const string Head = "честность карт · 30.11.2026 21:00 · таблицы aaaaaaaa · 2 зерна на размер, край north\n  small 64×64: честных 2 из 2\n";

    [Test("проверка 30.11: строка прогона — те же таблицы, другие, прогона не было, итога нет")]
    public static void Line_says_stale_unless_the_tables_are_the_same() => InDir(dir =>
    {
        Assert.Equal("честность карт: устарело — прогона не было (./stand.sh maps)", Runs.Line(dir, Runs.Maps, "aaaaaaaa"), "прогона не было");
        string maps = Path.Combine(dir, Runs.Maps.File);
        File.WriteAllText(maps, Head + "итог: карт 6, нечестных 0 — в норме\n");
        Assert.Equal("честность карт: прогон 30.11.2026 21:00, таблицы те же; итог: карт 6, нечестных 0 — в норме", Runs.Line(dir, Runs.Maps, "aaaaaaaa"), "те же таблицы");
        Assert.Equal("честность карт: устарело — прогон 30.11.2026 21:00 на других таблицах (aaaaaaaa, сейчас bbbbbbbb); тогда итог: карт 6, нечестных 0 — в норме",
            Runs.Line(dir, Runs.Maps, "bbbbbbbb"), "таблицы другие — устарело, итог — тогдашний");
        File.WriteAllText(maps, Head + "итог: карт 6, нечестных 1 — мимо\n");
        Assert.Contains("таблицы те же; итог: карт 6, нечестных 1 — мимо", Runs.Line(dir, Runs.Maps, "aaaaaaaa"), "«мимо» прогона — в строке");
        File.WriteAllText(maps, Head);
        Assert.Equal("честность карт: устарело — у прогона 30.11.2026 21:00 нет итога (./stand.sh maps)", Runs.Line(dir, Runs.Maps, "aaaaaaaa"), "итога нет");
        File.WriteAllText(maps, "что-то другое\nитог: карт 6, нечестных 0 — в норме\n");
        Assert.Contains("устарело — reports/latest/maps.txt не разобрать", Runs.Line(dir, Runs.Maps, "aaaaaaaa"), "шапка не разбирается");
        File.WriteAllText(maps, Head.Replace("честность карт", "скорость ядра", StringComparison.Ordinal) + "итог: проба\n");
        Assert.Contains("не разобрать", Runs.Line(dir, Runs.Maps, "aaaaaaaa"), "в maps.txt — чужой прогон: не он");
        File.WriteAllText(maps, "");
        Assert.Contains("не разобрать", Runs.Line(dir, Runs.Maps, "aaaaaaaa"), "пустой файл");
    });

    [Test("проверка 30.11: отпечаток таблиц у слоя 0 и у команд — один и тот же")]
    public static void Layer0_and_commands_share_the_tables_fingerprint() =>
        Assert.Equal(Layer0.Hash(Repo.ReadBalance), BalanceLoader.Load(Repo.ReadBalance).Data!.Fingerprint, "иначе «таблицы те же» не сойдётся никогда");

    [Test("проверка 30.11: файлы maps и speed — те, что читает строка прогона")]
    public static void Commands_write_what_the_line_reads() => InDir(dir =>
    {
        string tables = Layer0.Hash(Repo.ReadBalance);
        Assert.Equal(0, MapsCommand.Run(Repo.Root, ["1"], TextWriter.Null, TextWriter.Null, dir, MapsCommandTests.Recording([])), "maps");
        Assert.Contains("честность карт: прогон ", Runs.Line(dir, Runs.Maps, tables), "maps: шапка разобрана");
        Assert.Contains($"таблицы те же; итог: карт {CoreArgs.Sizes(TestWorld.B).Count}, нечестных 0 — в норме (проба", Runs.Line(dir, Runs.Maps, tables), "maps: итог");
        Assert.Equal(0, SpeedCommand.Run(Repo.Root, ["1", "1", "1"], TextWriter.Null, TextWriter.Null, dir,
            (b, cells, maps, days, _) => new SpeedCommand.Sample(TimeSpan.FromSeconds(1), TimeSpan.FromSeconds(1), 10)), "speed");
        string speed = Runs.Line(dir, Runs.Speed, tables);
        Assert.Contains("скорость ядра: прогон ", speed, "speed: шапка разобрана");
        Assert.Contains("таблицы те же; итог: " + string.Join(", ", CoreArgs.Sizes(TestWorld.B).Select(s => $"{s.Name} 2 с")) + "; нечестных карт 0 — в норме", speed, "speed: итог");
        Assert.Equal(0, Directory.GetFiles(dir, "*.tmp").Length + Directory.GetFiles(dir, ".*").Length, "временных файлов записи не осталось");
    });

    [Test("проверка 30.11: строки прогонов — в сводке и в шапке owner.md; не посчитаны — так и сказано")]
    public static void Digest_and_owner_carry_the_run_lines()
    {
        string root = Path.Combine(Path.GetTempPath(), "votchina сводка прогонов " + Guid.NewGuid().ToString("N"));
        try
        {
            void Copy(string rel)
            {
                Directory.CreateDirectory(Path.GetDirectoryName(Path.Combine(root, rel))!);
                File.Copy(Path.Combine(Repo.Root, rel), Path.Combine(root, rel));
            }
            foreach (string dir in new[] { "balance", "stand" })
                foreach (string f in Directory.GetFiles(Path.Combine(Repo.Root, dir), "*.json")) Copy(Path.GetRelativePath(Repo.Root, f));
            foreach (string f in Directory.GetFiles(Path.Combine(Repo.Root, "stand", "judge", "decisions"), "*.md")) Copy(Path.GetRelativePath(Repo.Root, f));
            string latest = Path.Combine(root, "reports", "latest");
            Assert.Equal(1, MapsCommand.Run(root, ["1"], TextWriter.Null, TextWriter.Null, latest, MapsCommandTests.Recording([], _ => TestWorld.B.Map.Size.Small.Value.Whole32)), "подсадка: карты не того размера — «мимо»");
            using var o = new StringWriter();
            Layer0Command.Run(root, quiet: true, o);
            string digest = o.ToString();
            Assert.Contains("честность карт: прогон ", digest, "строка maps — в сводке");
            Assert.Contains("таблицы те же; итог: карт", digest, "с таблицами и итогом");
            Assert.Contains("— мимо", digest.Split('\n').First(l => l.StartsWith("честность карт", StringComparison.Ordinal)), "«мимо» прогона — в сводке");
            Assert.Contains("скорость ядра: устарело — прогона не было (./stand.sh speed)", digest, "speed не гоняли — так и сказано");
            string owner = File.ReadAllText(Path.Combine(latest, "owner.md"));
            Assert.Contains("- Честность карт: прогон ", owner, "строка maps — в шапке owner.md");
            Assert.True(owner.IndexOf("- Честность карт: прогон ", StringComparison.Ordinal) < owner.IndexOf("## ", StringComparison.Ordinal), "в шапке, до разделов");
            Assert.Contains("- Скорость ядра: устарело — прогона не было", owner, "и speed");
        }
        finally
        {
            if (Directory.Exists(root)) Directory.Delete(root, recursive: true);
        }
        Assert.Contains("прогоны команд: не сверялись", Report.Digest(Layer0.Run(Repo.Root)), "без строк прогонов — так и сказано, а не молчание");
    }
}
