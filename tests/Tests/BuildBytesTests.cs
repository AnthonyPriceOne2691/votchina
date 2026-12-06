using System.Collections.Immutable;
using System.Reflection;
using System.Reflection.Metadata;
using System.Reflection.Metadata.Ecma335;
using System.Reflection.PortableExecutable;
using Votchina.Core.Balance;
using Votchina.Tools.Stand;

namespace Votchina.Tests;

/// <summary>
/// Байты сборок отпечатка кода (Runs.Code: ядро и стенд) — только код: тот же код даёт те же байты при каждой пересборке,
/// в любой папке (главная, копия, гейт) и после коммитов одних документов (проверка 06.12: ложное «устарело» у maps и
/// speed). Настройки — Directory.Build.props.
/// </summary>
public static class BuildBytesTests
{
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
            // пути исходников в pdb лежат кусками — поиск строки их не видит (досмотр 06.12: PathMap только на artifacts/ проходил)
            using var dll = File.OpenRead(a.Location);
            using var sym = File.OpenRead(pdb);
            Assert.Equal("", string.Join("; ", Unstable(dll, sym)), $"{name}: сборка повторима и без папки, где собирали");
        }
    }

    /// <summary>Начало путей сборки после PathMap (Directory.Build.props): где бы ни собирали — главная папка, копия, гейт.</summary>
    const string Mapped = "/votchina/";

    /// <summary>
    /// Что в сборке и её pdb делает байты зависимыми от папки или от раза сборки: нет записи Reproducible (Deterministic
    /// выключен — пересборка того же дерева даёт другие байты, досмотр 06.12), путь к pdb в dll или документ pdb не от
    /// <see cref="Mapped"/>. Документы pdb читаются целиком через System.Reflection.Metadata, а не поиском строки.
    /// </summary>
    static List<string> Unstable(Stream dll, Stream pdb)
    {
        var bad = new List<string>();
        using (var pe = new PEReader(dll, PEStreamOptions.LeaveOpen))
        {
            var debug = pe.ReadDebugDirectory();
            if (!debug.Any(e => e.Type == DebugDirectoryEntryType.Reproducible)) bad.Add("нет записи Reproducible: сборка неповторима");
            var views = debug.Where(e => e.Type == DebugDirectoryEntryType.CodeView).Select(e => pe.ReadCodeViewDebugDirectoryData(e).Path).ToList();
            if (views.Count == 0) bad.Add("в сборке нет пути к pdb");
            bad.AddRange(views.Where(v => !v.StartsWith(Mapped, StringComparison.Ordinal)).Select(v => $"путь к pdb: {v}"));
        }
        using var provider = MetadataReaderProvider.FromPortablePdbStream(pdb, MetadataStreamOptions.LeaveOpen);
        var reader = provider.GetMetadataReader();
        var docs = reader.Documents.Select(h => reader.GetString(reader.GetDocument(h).Name)).ToList();
        if (docs.Count == 0) bad.Add("в pdb нет документов");
        bad.AddRange(docs.Where(d => !d.StartsWith(Mapped, StringComparison.Ordinal)).Select(d => $"документ pdb: {d}"));
        return bad;
    }

    /// <summary>Сборка и pdb в памяти: запись Reproducible есть или нет, путь к pdb в сборке, один документ в pdb.</summary>
    static string Probe(bool reproducible, string pdbPath, string doc)
    {
        var symbols = new MetadataBuilder();
        symbols.AddDocument(symbols.GetOrAddDocumentName(doc), default, default, default);
        var pdbBytes = new BlobBuilder();
        new PortablePdbBuilder(symbols, ImmutableArray.Create(new int[MetadataTokens.TableCount]), default).Serialize(pdbBytes);
        var meta = new MetadataBuilder();
        meta.AddModule(0, meta.GetOrAddString("probe.dll"), meta.GetOrAddGuid(Guid.Empty), default, default);
        meta.AddAssembly(meta.GetOrAddString("probe"), new Version(1, 0, 0, 0), default, default, default, AssemblyHashAlgorithm.None);
        var debug = new DebugDirectoryBuilder();
        debug.AddCodeViewEntry(pdbPath, new BlobContentId(Guid.Empty, 0), 0x0100);
        if (reproducible) debug.AddReproducibleEntry();
        var peBytes = new BlobBuilder();
        new ManagedPEBuilder(PEHeaderBuilder.CreateLibraryHeader(), new MetadataRootBuilder(meta), new BlobBuilder(), debugDirectoryBuilder: debug).Serialize(peBytes);
        using var dll = new MemoryStream(peBytes.ToArray());
        using var pdb = new MemoryStream(pdbBytes.ToArray());
        return string.Join("; ", Unstable(dll, pdb));
    }

    [Test("досмотр 06.12: подсадка — сборка без Reproducible, путь к pdb и документ pdb не от «/votchina/» находятся, каждое своим")]
    public static void Unstable_builds_are_caught()
    {
        const string Doc = "/votchina/src/Core/Probe.cs", Pdb = "/votchina/artifacts/obj/probe.pdb";
        Assert.Equal("", Probe(true, Pdb, Doc), "повторимая сборка от «/votchina/» — без замечаний");
        Assert.Equal("нет записи Reproducible: сборка неповторима", Probe(false, Pdb, Doc), "Deterministic выключен");
        Assert.Equal("путь к pdb: /home/sborka/votchina/artifacts/obj/probe.pdb", Probe(true, "/home/sborka/votchina/artifacts/obj/probe.pdb", Doc),
            "путь к pdb — от папки сборки");
        Assert.Equal("документ pdb: /home/sborka/votchina/src/Core/Probe.cs", Probe(true, Pdb, "/home/sborka/votchina/src/Core/Probe.cs"),
            "исходник — от папки сборки: в pdb имя лежит кусками, но читается целиком");
    }
}
