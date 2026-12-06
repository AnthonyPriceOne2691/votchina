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
/// speed). Настройки — Directory.Build.props. Сверка — одна функция «путь к dll → замечания» (<see cref="Problems"/>): ею
/// сверяются настоящие сборки, и её же ловят подсадки — сборки, которые <see cref="BuildProbe"/> пишет во временную папку
/// (досмотр 06.12).
/// </summary>
public static class BuildBytesTests
{
    [Test("проверка 06.12: в байтах сборок отпечатка — только код: ни номера коммита git, ни папки, где собирали")]
    public static void Code_print_has_no_commit_and_no_build_folder()
    {
        // ложное «устарело» 06.12: после коммитов одних документов отпечаток сменился — SDK вшивал номер коммита в версию
        // («1.0.0+<коммит>») и через SourceLink в pdb, чья сумма лежит в dll; путь папки сборки давал копиям, гейту и главной
        // папке разные байты. Настройки — в Directory.Build.props; что там тот же код — те же байты, держит этот тест
        foreach (var a in new[] { typeof(BalanceData).Assembly, typeof(Runs).Assembly })
            Assert.Equal("", string.Join("; ", Problems(a.Location, Repo.Root)), $"{Path.GetFileName(a.Location)}: только код — без коммита и папки сборки, повторимо");
    }

    /// <summary>Начало путей сборки после PathMap (Directory.Build.props): где бы ни собирали — главная папка, копия, гейт.</summary>
    const string Mapped = "/votchina/";

    /// <summary>Вид записи pdb со ссылками SourceLink (в них номер коммита) — по спецификации Portable PDB, а не по адресу ссылки.</summary>
    internal static readonly Guid SourceLink = new("CC110556-A091-4D38-9FEC-25AB9A351A6A");

    /// <summary>Вид записи pdb «исходник внутри»: вывод генераторов кода (RegexGenerator.g.cs) лежит в pdb, а не на диске.</summary>
    internal static readonly Guid EmbeddedSource = new("0E8A571B-6926-466E-B4AD-8AB04611F5FE");

    /// <summary>
    /// Что в сборке (путь к dll) и в pdb рядом делает байты зависимыми от коммита, от папки сборки root или от раза сборки:
    /// номер коммита в версии; папка сборки в байтах dll или pdb; нет записи Reproducible (Deterministic выключен —
    /// пересборка того же дерева даёт другие байты, досмотр 06.12); нет пути к pdb или он не от <see cref="Mapped"/>; нет pdb;
    /// SourceLink; документы pdb — <see cref="Documents"/>. Метаданные читаются через System.Reflection.Metadata: пути в pdb
    /// лежат кусками, поиск строки их не видит (досмотр 06.12: PathMap только на artifacts/ проходил).
    /// </summary>
    internal static List<string> Problems(string dll, string root)
    {
        var bad = new List<string>();
        byte[] folder = System.Text.Encoding.UTF8.GetBytes(root.TrimEnd('/') + "/");
        byte[] bytes = File.ReadAllBytes(dll);
        if (bytes.AsSpan().IndexOf(folder) >= 0) bad.Add($"в байтах сборки папка сборки {root}");
        using (var pe = new PEReader(new MemoryStream(bytes)))
        {
            string version = Version(pe.GetMetadataReader());
            if (version.Contains('+', StringComparison.Ordinal)) bad.Add($"в версии номер коммита: {version}");
            var debug = pe.ReadDebugDirectory();
            if (!debug.Any(e => e.Type == DebugDirectoryEntryType.Reproducible)) bad.Add("нет записи Reproducible: сборка неповторима");
            var views = debug.Where(e => e.Type == DebugDirectoryEntryType.CodeView).Select(e => pe.ReadCodeViewDebugDirectoryData(e).Path).ToList();
            if (views.Count == 0) bad.Add("в сборке нет пути к pdb");
            bad.AddRange(views.Where(v => !v.StartsWith(Mapped, StringComparison.Ordinal)).Select(v => $"путь к pdb: {v}"));
        }
        string pdb = Path.ChangeExtension(dll, ".pdb");
        if (!File.Exists(pdb))
        {
            bad.Add("рядом нет pdb: его сумма лежит в dll, и он тоже должен быть без папки и без git");
            return bad;
        }
        byte[] symbols = File.ReadAllBytes(pdb);
        if (symbols.AsSpan().IndexOf(folder) >= 0) bad.Add($"в pdb папка сборки {root}");
        bad.AddRange(Documents(symbols, root));
        return bad;
    }

    /// <summary>
    /// Что в pdb: запись SourceLink; документов нет; документ не от <see cref="Mapped"/>; документ от <see cref="Mapped"/>,
    /// но не ведёт на файл в root (сверка не одной приставки, досмотр 06.12) — кроме исходников внутри pdb.
    /// </summary>
    static List<string> Documents(byte[] symbols, string root)
    {
        var bad = new List<string>();
        using var provider = MetadataReaderProvider.FromPortablePdbStream(new MemoryStream(symbols));
        var md = provider.GetMetadataReader();
        var infos = md.CustomDebugInformation.Select(md.GetCustomDebugInformation).ToList();
        if (infos.Any(i => md.GetGuid(i.Kind) == SourceLink)) bad.Add("в pdb SourceLink: ссылки с номером коммита");
        var inside = infos.Where(i => md.GetGuid(i.Kind) == EmbeddedSource).Select(i => i.Parent).ToHashSet();
        if (md.Documents.Count == 0) bad.Add("в pdb нет документов");
        foreach (var h in md.Documents)
        {
            string d = md.GetString(md.GetDocument(h).Name);
            if (!d.StartsWith(Mapped, StringComparison.Ordinal)) bad.Add($"документ pdb: {d}");
            else if (!inside.Contains(h) && !File.Exists(Path.Combine(root, d[Mapped.Length..]))) bad.Add($"документ pdb не ведёт на файл: {d}");
        }
        return bad;
    }

    /// <summary>Строка AssemblyInformationalVersion из метаданных сборки; атрибута нет — пусто.</summary>
    static string Version(MetadataReader md)
    {
        foreach (var h in md.GetAssemblyDefinition().GetCustomAttributes())
        {
            var a = md.GetCustomAttribute(h);
            if (a.Constructor.Kind != HandleKind.MemberReference) continue;
            var type = md.GetMemberReference((MemberReferenceHandle)a.Constructor).Parent;
            if (type.Kind != HandleKind.TypeReference
                || !md.StringComparer.Equals(md.GetTypeReference((TypeReferenceHandle)type).Name, nameof(AssemblyInformationalVersionAttribute)))
                continue;
            var value = md.GetBlobReader(a.Value);
            value.ReadUInt16(); // пролог 0x0001
            return value.ReadSerializedString() ?? "";
        }
        return "";
    }

    [Test("досмотр 06.12: подсадка — каждое замечание сверки сборки находится своим, на сборке во временной папке")]
    public static void Unstable_builds_are_caught()
    {
        Assert.Equal("", BuildProbe.Run(new BuildShape()), "чистая сборка — без замечаний");
        Assert.Equal("", BuildProbe.Run(new BuildShape { Inside = ["/votchina/artifacts/obj/Gen/RegexGenerator.g.cs"] }),
            "вывод генератора — внутри pdb, на диске его нет: не замечание");
        (BuildShape Shape, string Want, string Why)[] cases =
        [
            (new() { Reproducible = false }, "нет записи Reproducible: сборка неповторима", "Deterministic выключен"),
            (new() { PdbPath = "/home/sborka/votchina/artifacts/obj/probe.pdb" }, "путь к pdb: /home/sborka/votchina/artifacts/obj/probe.pdb", "путь к pdb — от папки сборки"),
            (new() { PdbPath = null }, "в сборке нет пути к pdb", "записи CodeView нет"),
            (new() { Docs = ["/home/sborka/votchina/src/Core/Probe.cs"] }, "документ pdb: /home/sborka/votchina/src/Core/Probe.cs", "исходник — от папки сборки"),
            (new() { Docs = [] }, "в pdb нет документов", "сверять нечего — это тоже замечание"),
            (new() { Docs = ["/votchina/src/Core/Probe.cs", "/votchina/src/Core/Нет.cs"] }, "документ pdb не ведёт на файл: /votchina/src/Core/Нет.cs",
                "приставка верна, а файла нет"),
            (new() { Inside = ["/votchina/src/Core/Нет.cs"], InsideKind = new("B5FEEC05-8CD0-4A83-96DA-466284BB4BD8") },
                "документ pdb не ведёт на файл: /votchina/src/Core/Нет.cs", "у документа запись другого вида — исходника внутри нет"),
            (new() { Inside = ["/home/sborka/votchina/obj/Gen.g.cs"] }, "документ pdb: /home/sborka/votchina/obj/Gen.g.cs", "исходник внутри pdb, но путь — от папки сборки"),
            (new() { Version = "1.0.0+abc" }, "в версии номер коммита: 1.0.0+abc", "SDK вшил коммит в версию"),
            (new() { Module = "<папка>/probe.dll" }, "в байтах сборки папка сборки <папка>", "папка сборки в байтах dll"),
            (new() { InfoKind = new("B5FEEC05-8CD0-4A83-96DA-466284BB4BD8"), InfoText = "<папка>/obj" }, "в pdb папка сборки <папка>", "папка сборки в байтах pdb"),
            (new() { InfoKind = SourceLink, InfoText = "{\"documents\":{\"/votchina/*\":\"https://example.invalid/abc/*\"}}" }, "в pdb SourceLink: ссылки с номером коммита",
                "SourceLink — по виду записи, какой бы ни был адрес"),
            (new() { Pdb = false }, "рядом нет pdb: его сумма лежит в dll, и он тоже должен быть без папки и без git", "pdb рядом нет"),
        ];
        foreach (var (shape, want, why) in cases) Assert.Equal(want, BuildProbe.Run(shape), why);
    }
}

/// <summary>
/// Сборка-подсадка для <see cref="BuildBytesTests"/>: по умолчанию чистая — запись Reproducible, путь к pdb и документ от
/// «/votchina/», версия без коммита, pdb рядом. «&lt;папка&gt;» в строках — временная папка подсадки (папка сборки).
/// </summary>
sealed record BuildShape
{
    public bool Reproducible { get; init; } = true;
    public string? PdbPath { get; init; } = "/votchina/artifacts/obj/probe.pdb";
    public string[] Docs { get; init; } = ["/votchina/src/Core/Probe.cs"];
    public string[] Inside { get; init; } = []; // документы с записью InsideKind, на диске их нет
    public Guid InsideKind { get; init; } = BuildBytesTests.EmbeddedSource;
    public string Version { get; init; } = "1.0.0";
    public string Module { get; init; } = "probe.dll";
    public Guid InfoKind { get; init; } // запись pdb на модуль: вид и текст
    public string InfoText { get; init; } = "";
    public bool Pdb { get; init; } = true;
}

/// <summary>Подсадки сверки сборок: dll и pdb по <see cref="BuildShape"/> во временной папке — и замечания по ним.</summary>
static class BuildProbe
{
    /// <summary>Подсадка во временной папке: src/Core/Probe.cs, probe.dll и probe.pdb; замечания сверки — с «&lt;папка&gt;».</summary>
    public static string Run(BuildShape shape)
    {
        string root = Path.Combine(Path.GetTempPath(), "votchina-сборка-" + Guid.NewGuid().ToString("N"));
        string Here(string text) => text.Replace("<папка>", root, StringComparison.Ordinal);
        try
        {
            Directory.CreateDirectory(Path.Combine(root, "src", "Core"));
            File.WriteAllText(Path.Combine(root, "src", "Core", "Probe.cs"), "// подсадка\n");
            string dll = Path.Combine(root, "probe.dll");
            File.WriteAllBytes(dll, DllBytes(shape, Here));
            if (shape.Pdb) File.WriteAllBytes(Path.ChangeExtension(dll, ".pdb"), PdbBytes(shape, Here));
            return string.Join("; ", BuildBytesTests.Problems(dll, root)).Replace(root, "<папка>", StringComparison.Ordinal);
        }
        finally
        {
            if (Directory.Exists(root)) Directory.Delete(root, recursive: true);
        }
    }

    /// <summary>Байты dll подсадки: метаданные (<see cref="Metadata"/>), записи CodeView и Reproducible.</summary>
    static byte[] DllBytes(BuildShape shape, Func<string, string> here)
    {
        var debug = new DebugDirectoryBuilder();
        if (shape.PdbPath is { } path) debug.AddCodeViewEntry(path, new BlobContentId(Guid.Empty, 0), 0x0100);
        if (shape.Reproducible) debug.AddReproducibleEntry();
        var bytes = new BlobBuilder();
        new ManagedPEBuilder(PEHeaderBuilder.CreateLibraryHeader(), new MetadataRootBuilder(Metadata(shape, here)), new BlobBuilder(), debugDirectoryBuilder: debug).Serialize(bytes);
        return bytes.ToArray();
    }

    /// <summary>Метаданные dll подсадки: модуль и сборка с AssemblyInformationalVersion.</summary>
    static MetadataBuilder Metadata(BuildShape shape, Func<string, string> here)
    {
        var meta = new MetadataBuilder();
        meta.AddModule(0, meta.GetOrAddString(here(shape.Module)), meta.GetOrAddGuid(Guid.Empty), default, default);
        var assembly = meta.AddAssembly(meta.GetOrAddString("probe"), new Version(1, 0, 0, 0), default, default, default, AssemblyHashAlgorithm.None);
        var runtime = meta.AddAssemblyReference(meta.GetOrAddString("System.Runtime"), new Version(10, 0, 0, 0), default, default, default, default);
        var type = meta.AddTypeReference(runtime, meta.GetOrAddString("System.Reflection"), meta.GetOrAddString(nameof(AssemblyInformationalVersionAttribute)));
        var signature = new BlobBuilder();
        new BlobEncoder(signature).MethodSignature(isInstanceMethod: true).Parameters(1, r => r.Void(), p => p.AddParameter().Type().String());
        var ctor = meta.AddMemberReference(type, meta.GetOrAddString(".ctor"), meta.GetOrAddBlob(signature));
        var value = new BlobBuilder();
        new BlobEncoder(value).CustomAttributeSignature(f => f.AddArgument().Scalar().Constant(shape.Version), n => n.Count(0));
        meta.AddCustomAttribute(assembly, ctor, meta.GetOrAddBlob(value));
        return meta;
    }

    /// <summary>Байты pdb подсадки: документы (у <see cref="BuildShape.Inside"/> — с записью InsideKind) и запись на модуль.</summary>
    static byte[] PdbBytes(BuildShape shape, Func<string, string> here)
    {
        var symbols = new MetadataBuilder();
        byte[] source = [0, 0, 0, 0, .. "// вывод генератора"u8]; // формат 0 — без сжатия
        foreach (string doc in shape.Docs.Concat(shape.Inside))
        {
            var h = symbols.AddDocument(symbols.GetOrAddDocumentName(here(doc)), default, default, default);
            if (shape.Inside.Contains(doc)) symbols.AddCustomDebugInformation(h, symbols.GetOrAddGuid(shape.InsideKind), symbols.GetOrAddBlob(source));
        }
        if (shape.InfoKind != Guid.Empty)
            symbols.AddCustomDebugInformation(EntityHandle.ModuleDefinition, symbols.GetOrAddGuid(shape.InfoKind), symbols.GetOrAddBlobUTF8(here(shape.InfoText)));
        var bytes = new BlobBuilder();
        new PortablePdbBuilder(symbols, ImmutableArray.Create(new int[MetadataTokens.TableCount]), default).Serialize(bytes);
        return bytes.ToArray();
    }
}
