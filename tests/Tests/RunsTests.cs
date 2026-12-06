using System.Reflection;
using System.Runtime.InteropServices;
using System.Security.Cryptography;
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

    const string Head = "честность карт · 30.11.2026 21:00 · таблицы aaaaaaaa · код cccccccc · 2 зерна на размер, край north\n  small 64×64: честных 2 из 2\n";

    static string Line(string dir, string tables = "aaaaaaaa", string code = "cccccccc") => Runs.Line(Runs.Read(dir, Runs.Maps), tables, code);

    [Test("проверка 30.11: строка прогона — те же таблицы и код, другие, прогона не было, итога нет")]
    public static void Line_says_stale_unless_the_tables_and_code_are_the_same() => InDir(dir =>
    {
        Assert.Equal("честность карт: устарело — прогона не было (./stand.sh maps)", Line(dir), "прогона не было");
        string maps = Path.Combine(dir, Runs.Maps.File);
        File.WriteAllText(maps, Head + "итог: карт 6, нечестных 0 — в норме\n");
        Assert.Equal("честность карт: прогон 30.11.2026 21:00, таблицы и код те же; итог: карт 6, нечестных 0 — в норме", Line(dir), "те же таблицы и код");
        Assert.Equal("честность карт: устарело — прогон 30.11.2026 21:00 на других таблицах (aaaaaaaa, сейчас bbbbbbbb); тогда итог: карт 6, нечестных 0 — в норме",
            Line(dir, tables: "bbbbbbbb"), "таблицы другие — устарело, итог — тогдашний");
        Assert.Equal("честность карт: устарело — прогон 30.11.2026 21:00 на другом коде (cccccccc, сейчас dddddddd); тогда итог: карт 6, нечестных 0 — в норме",
            Line(dir, code: "dddddddd"), "код другой при тех же таблицах — тоже устарело (проверка 30.11: правка генератора или суда)");
        File.WriteAllText(maps, Head + "итог: карт 6, нечестных 1 — мимо\n");
        Assert.Contains("таблицы и код те же; итог: карт 6, нечестных 1 — мимо", Line(dir), "«мимо» прогона — в строке");
        File.WriteAllText(maps, Head);
        Assert.Equal("честность карт: устарело — у прогона 30.11.2026 21:00 нет итога (./stand.sh maps)", Line(dir), "итога нет");
        File.WriteAllText(maps, "что-то другое\nитог: карт 6, нечестных 0 — в норме\n");
        Assert.Contains("устарело — reports/latest/maps.txt не разобрать", Line(dir), "шапка не разбирается");
        File.WriteAllText(maps, Head.Replace("честность карт", "скорость ядра", StringComparison.Ordinal) + "итог: проба\n");
        Assert.Contains("не разобрать", Line(dir), "в maps.txt — чужой прогон: не он");
        File.WriteAllText(maps, Head.Replace(" · код cccccccc", "", StringComparison.Ordinal) + "итог: карт 6, нечестных 0 — в норме\n");
        Assert.Contains("не разобрать", Line(dir), "файл без отпечатка кода — прежний: устарело");
        File.WriteAllText(maps, "");
        Assert.Contains("не разобрать", Line(dir), "пустой файл");
        if (OperatingSystem.IsWindows()) return;
        File.WriteAllText(maps, Head + "итог: карт 6, нечестных 0 — в норме\n");
        File.SetUnixFileMode(maps, UnixFileMode.None);
        try { Assert.Contains("устарело — reports/latest/maps.txt не прочесть: ", Line(dir), "нечитаемый файл — «устарело», а не падение check (проверка 30.11: код 134)"); }
        finally { File.SetUnixFileMode(maps, UnixFileMode.UserRead | UnixFileMode.UserWrite); }
    });

    [Test("проверка 30.11: файл прогона — подменой: кто читает прежний, дочитает прежний; хвост .tmp умершего убирается")]
    public static void Write_replaces_the_file_whole() => InDir(dir =>
    {
        string maps = Path.Combine(dir, Runs.Maps.File);
        string old = "прежний прогон\n" + new string('я', 100_000) + "\n";
        Runs.Write(dir, Runs.Maps, old);
        using (var reader = new StreamReader(maps))
        {
            Assert.Equal('п', (char)reader.Read(), "читатель начал прежний файл");
            Runs.Write(dir, Runs.Maps, "новый прогон\n");
            Assert.Equal(old[1..], reader.ReadToEnd(), "читатель дочитал прежний текст целиком: файл подменён, а не переписан поверх");
        }
        Assert.Equal("новый прогон\n", File.ReadAllText(maps), "новый — на месте");
        string dead = Path.Combine(dir, ".maps.txt.999999.tmp"), alive = Path.Combine(dir, $".maps.txt.1.tmp");
        File.WriteAllText(dead, "хвост");
        File.WriteAllText(alive, "чужая запись идёт");
        Runs.Write(dir, Runs.Maps, "ещё прогон\n");
        Assert.False(File.Exists(dead), "хвост умершего процесса убран");
        Assert.True(File.Exists(alive), "временный файл живого процесса не тронут");
        Assert.Equal(1, Directory.GetFiles(dir).Count(f => f.EndsWith(".tmp", StringComparison.Ordinal)), "своего хвоста нет");
        File.Delete(alive);
        File.Delete(maps);
        Directory.CreateDirectory(maps); // подмена не удастся: на месте файла — папка
        Assert.True(Throws(() => Runs.Write(dir, Runs.Maps, "прогон\n")), "подмена не удалась — ошибка, а не тишина");
        Assert.Equal(0, Directory.GetFiles(dir).Count(f => f.EndsWith(".tmp", StringComparison.Ordinal)), "и временного файла не осталось");
    });

    static bool Throws(Action act)
    {
        try { act(); }
        catch (Exception e) when (e is IOException or UnauthorizedAccessException) { return true; }
        return false;
    }

    [Test("проверка 30.11: файл прогона не прочесть — в owner.md так и сказано, а не падение")]
    public static void Owner_report_says_when_a_run_file_cannot_be_read() => InDir(root =>
    {
        Report.Write(root, Layer0.Run(Repo.Root) with { RunFiles = [new Runs.RunFile(Runs.Maps, null, "нет доступа"), new Runs.RunFile(Runs.Speed, null, null)] });
        string owner = File.ReadAllText(Path.Combine(root, "reports", "latest", "owner.md"));
        Assert.Contains("- reports/latest/maps.txt не прочесть: нет доступа", owner, "раздел честности карт — с причиной");
        Assert.False(owner.Contains("## Скорость ядра", StringComparison.Ordinal), "прогона speed не было — раздела нет");
    });

    [Test("проверка 30.11: отпечаток таблиц у слоя 0 и у команд — один и тот же")]
    public static void Layer0_and_commands_share_the_tables_fingerprint() =>
        Assert.Equal(Layer0.Hash(Repo.ReadBalance), BalanceLoader.Load(Repo.ReadBalance).Data!.Fingerprint, "иначе «таблицы те же» не сойдётся никогда");

    [Test("проверка 30.11: отпечаток кода — SHA-256 по байтам ядра и стенда, что сейчас работают, а не по именам файлов")]
    public static void Code_print_is_the_bytes_of_the_core_and_the_stand()
    {
        // сборки — по своим типам, а не через Runs.CodeFiles: тест не повторяет код, а считает сам
        string core = typeof(BalanceData).Assembly.Location, stand = typeof(Runs).Assembly.Location;
        byte[] both = [.. File.ReadAllBytes(core), .. File.ReadAllBytes(stand)];
        Assert.Equal(Convert.ToHexStringLower(SHA256.HashData(both))[..8], Runs.Code(),
            "первые 8 знаков SHA-256 по байтам ядра, затем стенда: правка суда или генератора — другой отпечаток, прогон «устарел»");
    }

    [Test("проверка 06.12: в байтах сборок отпечатка — только код: ни номера коммита git, ни папки, где собирали")]
    public static void Code_print_has_no_commit_and_no_build_folder()
    {
        // ложное «устарело» 06.12: после коммитов одних документов отпечаток сменился — SDK вшивал номер коммита в версию
        // («1.0.0+<коммит>») и через SourceLink в pdb, чья сумма лежит в dll; путь папки сборки давал копиям, гейту и главной
        // папке разные байты. Настройки — в Directory.Build.props; что там тот же код — те же байты, держит этот тест
        byte[] root = System.Text.Encoding.UTF8.GetBytes(Repo.Root.TrimEnd('/') + "/");
        foreach (var a in new[] { typeof(BalanceData).Assembly, typeof(Runs).Assembly })
        {
            string name = Path.GetFileName(a.Location), version = a.GetCustomAttribute<AssemblyInformationalVersionAttribute>()?.InformationalVersion ?? "";
            Assert.False(version.Contains('+', StringComparison.Ordinal), $"{name}: в версии номер коммита ({version}) — коммит одних документов сменит отпечаток кода");
            Assert.False(File.ReadAllBytes(a.Location).AsSpan().IndexOf(root) >= 0, $"{name}: в байтах папка сборки {Repo.Root} — у копии и гейта отпечаток другой");
            string pdb = Path.ChangeExtension(a.Location, ".pdb");
            Assert.True(File.Exists(pdb), $"{name}: рядом pdb — его сумма лежит в dll, и он тоже без папки и без git");
            byte[] p = File.ReadAllBytes(pdb);
            Assert.False(p.AsSpan().IndexOf(root) >= 0, $"{Path.GetFileName(pdb)}: в нём папка сборки {Repo.Root}");
            Assert.False(p.AsSpan().IndexOf("githubusercontent"u8) >= 0, $"{Path.GetFileName(pdb)}: в нём ссылка SourceLink с номером коммита");
        }
    }

    [Test("проверка 30.11: в отпечатке кода — всё, что стенд берёт не из .NET: ядро, сам стенд и пакеты, если появятся")]
    public static void Code_print_covers_every_assembly_of_the_stand()
    {
        string runtime = RuntimeEnvironment.GetRuntimeDirectory();
        var mine = new List<string>();
        var seen = new HashSet<string>(StringComparer.Ordinal);
        for (var queue = new Queue<Assembly>([typeof(Runs).Assembly]); queue.TryDequeue(out var a);)
        {
            if (a.Location.StartsWith(runtime, StringComparison.Ordinal) || !seen.Add(a.FullName ?? a.Location)) continue;
            mine.Add(a.Location);
            foreach (var r in a.GetReferencedAssemblies()) queue.Enqueue(Assembly.Load(r));
        }
        Assert.True(mine.Count >= 2 && mine.Contains(typeof(BalanceData).Assembly.Location), "стенд и ядро — не из .NET: " + string.Join(", ", mine));
        foreach (string f in mine)
            Assert.True(Runs.CodeFiles.Contains(f), $"{Path.GetFileName(f)} — код, по которому идут maps и speed, а в отпечатке его нет: правка в нём не сделает прогон «устаревшим»");
    }

    [Test("проверка 30.11: файлы maps и speed — те, что читает строка прогона")]
    public static void Commands_write_what_the_line_reads() => InDir(dir =>
    {
        string tables = Layer0.Hash(Repo.ReadBalance);
        Assert.Equal(0, MapsCommand.Run(Repo.Root, ["1"], TextWriter.Null, TextWriter.Null, dir, MapsCommandTests.Recording([])), "maps");
        Assert.Contains("честность карт: прогон ", Runs.Line(Runs.Read(dir, Runs.Maps), tables, Runs.Code()), "maps: шапка разобрана");
        Assert.Contains($"таблицы и код те же; итог: карт {CoreArgs.Sizes(TestWorld.B).Count}, нечестных 0, не с первой 0 — в норме (проба", Runs.Line(Runs.Read(dir, Runs.Maps), tables, Runs.Code()), "maps: итог");
        Assert.Equal(0, SpeedCommand.Run(Repo.Root, ["1", "1", "1"], TextWriter.Null, TextWriter.Null, dir,
            (b, cells, maps, days, _) => new SpeedCommand.Sample(TimeSpan.FromSeconds(1), TimeSpan.FromSeconds(1), 10)), "speed");
        string speed = Runs.Line(Runs.Read(dir, Runs.Speed), tables, Runs.Code());
        Assert.Contains("скорость ядра: прогон ", speed, "speed: шапка разобрана");
        Assert.Contains("таблицы и код те же; итог: " + string.Join(", ", CoreArgs.Sizes(TestWorld.B).Select(s => $"{s.Name} 2 с")) + "; 1 карта × 1 сутки, лучшее из 1 — проба, не 50 × 30 × 3; карты честные", speed, "speed: итог");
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
            Assert.Contains("таблицы и код те же; итог: карт", digest, "с таблицами, кодом и итогом");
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
