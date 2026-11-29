using System.IO.Enumeration;
using System.Text.Json;
using System.Text.Json.Nodes;
using System.Text.RegularExpressions;
using System.Xml;
using System.Xml.Linq;

namespace Votchina.Tests;

/// <summary>
/// Правило пакетов сборки — CLAUDE.md, «Безопасность» (слово владельца 29.11: «и далее пусть без моего слова используют пакеты»).
/// Пакет, SDK или инструмент dotnet — только из docs/пакеты.md, той же закреплённой версии; у ядра — ни одного; источники —
/// только официальные. Два слоя:
/// - исходники сборки: любой файл MSBuild (корень &lt;Project&gt; — с любым расширением, пространством имён и регистром имён),
///   nuget.config в любой папке, global.json, инструменты dotnet, lock-файлы, Directory.Build.rsp;
/// - итог restore: project.assets.json каждого собранного проекта — что MSBuild на деле взял, откуда и закреплено ли.
/// Исходники ловят до сборки, итог — то, что MSBuild умеет сверх разбора: свойства, цели, импорты извне.
/// </summary>
public static partial class PackageRules
{
    /// <summary>Закреплённая стабильная версия: 1.2, 1.2.3, 1.2.3.4 — без диапазонов, звёздочек и предварительных выпусков.</summary>
    [GeneratedRegex(@"^\d+(\.\d+){1,3}$")]
    private static partial Regex Pinned();

    public const string NugetOrg = "https://api.nuget.org/v3/index.json";
    public const string GodotApp = "/Applications/Godot_mono.app/";

    /// <summary>
    /// Официальный источник: nuget.org или папка внутри приложения Godot (журнал решений 29.11). Путь — после раскрытия «..»;
    /// относительный — от папки файла, где он записан (dir), без неё — не официальный.
    /// </summary>
    public static bool Official(string source, string? dir)
    {
        string s = source.Trim();
        if (Uri.TryCreate(s, UriKind.Absolute, out var uri) && !uri.IsFile)
            return string.Equals(s.TrimEnd('/'), NugetOrg, StringComparison.OrdinalIgnoreCase);
        string path = uri is { IsFile: true } ? uri.LocalPath : s;
        if (!Path.IsPathRooted(path))
        {
            if (dir is null) return false;
            path = Path.Combine(dir, path);
        }
        return Path.GetFullPath(path).StartsWith(GodotApp, StringComparison.Ordinal);
    }

    /// <summary>docs/пакеты.md: имя → версия. Вычеркнутая строка (~~…~~) — пакет убран.</summary>
    public static Dictionary<string, string> List(IEnumerable<string> lines)
    {
        var list = new Dictionary<string, string>(StringComparer.OrdinalIgnoreCase);
        foreach (string line in lines)
        {
            if (!line.StartsWith('|') || line.StartsWith("|---", StringComparison.Ordinal)) continue;
            var cells = line.Trim().Trim('|').Split('|').Select(c => c.Trim()).ToList();
            if (cells.Count < 2 || cells[0] == "Пакет" || cells[0].StartsWith("~~", StringComparison.Ordinal)) continue;
            list[cells[0]] = cells[1];
        }
        return list;
    }

    /// <summary>Пакет из списка той же закреплённой версии; version null — версия в другом месте (центральный файл).</summary>
    static void Package(List<string> bad, Dictionary<string, string> list, string where, string what, string id, string? version, bool core)
    {
        if (core) { bad.Add($"{where}: ядро только на System, а тут {what} {id}"); return; }
        if (!list.TryGetValue(id, out var listed)) { bad.Add($"{where}: {what} {id} нет в docs/пакеты.md"); return; }
        if (version is null) return;
        if (!Pinned().IsMatch(version.Trim())) bad.Add($"{where}: {what} {id} «{version}» — не закреплённая версия (диапазон, звёздочка или предварительный выпуск)");
        else if (listed != version.Trim()) bad.Add($"{where}: {what} {id} {version}, а в docs/пакеты.md — {listed}");
    }

    // Имена в MSBuild — без учёта регистра (тип элемента PackageReference и packagereference — один), пространство имён
    // (xmlns msbuild/2003) MSBuild не мешает — значит, и проверке тоже.
    static bool Is(XName n, string name) => string.Equals(n.LocalName, name, StringComparison.OrdinalIgnoreCase);

    static IEnumerable<XElement> All(XContainer x, params string[] names) => x.Descendants().Where(e => names.Any(n => Is(e.Name, n)));

    static string? Attr(XElement e, string name) => e.Attributes().FirstOrDefault(a => Is(a.Name, name))?.Value;

    /// <summary>Метаданные элемента — атрибутом или вложенным элементом.</summary>
    static string? Meta(XElement e, string name) => Attr(e, name) ?? e.Elements().FirstOrDefault(c => Is(c.Name, name))?.Value;

    /// <summary>
    /// Что проверка знает о файле MSBuild. Core — файл действует на ядро. Locks — пакеты в lock-файлах рядом (имя → версии),
    /// null — lock-файла рядом нет. Sdks — версии SDK из global.json. Central — пакеты с версией в центральном файле.
    /// Dir и Root — папка файла и корень проекта: от них раскрываются пути источников и импортов.
    /// </summary>
    public sealed record Ctx(Dictionary<string, string> List, bool Core, Dictionary<string, HashSet<string>>? Locks,
        Dictionary<string, string> Sdks, HashSet<string> Central, string? Dir = null, string? Root = null);

    static readonly string[] PackageItems = ["PackageReference", "PackageVersion", "GlobalPackageReference", "PackageDownload"];
    static readonly string[] RawItems = ["Reference", "Analyzer"];

    /// <summary>Нарушения одного файла MSBuild.</summary>
    public static List<string> MsBuild(string where, XDocument doc, Ctx c)
    {
        var bad = new List<string>();
        Sdks(bad, where, doc, c);
        Items(bad, where, doc, c);
        Dynamic(bad, where, doc);
        Raw(bad, where, doc);
        Sources(bad, where, doc, c);
        Imports(bad, where, doc, c);
        return bad;
    }

    /// <summary>SDK: атрибут проекта «Имя/версия», элемент &lt;Sdk&gt;, &lt;Import Sdk&gt;; без версии — версия из global.json.</summary>
    static void Sdks(List<string> bad, string where, XDocument doc, Ctx c)
    {
        var names = (doc.Root is { } r && Attr(r, "Sdk") is { } s ? s.Split(';', StringSplitOptions.RemoveEmptyEntries | StringSplitOptions.TrimEntries) : [])
            .Concat(All(doc, "Sdk").Select(e => Attr(e, "Name") + (Attr(e, "Version") is { } v ? "/" + v : "")))
            .Concat(All(doc, "Import").Select(e => Attr(e, "Sdk")).OfType<string>());
        foreach (string sdk in names)
        {
            var parts = sdk.Split('/', 2, StringSplitOptions.TrimEntries);
            if (parts.Length == 1 && string.Equals(parts[0], "Microsoft.NET.Sdk", StringComparison.OrdinalIgnoreCase)) continue; // часть самого .NET SDK
            string? version = parts.Length > 1 ? parts[1] : c.Sdks.GetValueOrDefault(parts[0]);
            if (version is null && !c.Core) bad.Add($"{where}: SDK {parts[0]} без закреплённой версии (ни в проекте, ни в global.json)");
            else Package(bad, c.List, where, "SDK", parts[0], version, c.Core);
        }
    }

    /// <summary>Пакеты: ссылка, центральная версия (Directory.Packages.props), общий пакет, скачивание.</summary>
    static void Items(List<string> bad, string where, XDocument doc, Ctx c)
    {
        foreach (var e in All(doc, PackageItems))
        {
            string id = Attr(e, "Include") ?? Attr(e, "Update") ?? "?";
            string? version = Meta(e, "Version") ?? Meta(e, "VersionOverride");
            bool reference = Is(e.Name, "PackageReference");
            int before = bad.Count;
            if (version is null && reference && !c.Central.Contains(id) && !c.Core)
                bad.Add($"{where}: пакет {id} без версии и без центральной версии (PackageVersion)");
            else Package(bad, c.List, where, reference ? "пакет" : e.Name.LocalName, id, version, c.Core);
            if (reference && bad.Count == before && !c.Core && c.List.TryGetValue(id, out var listed))
                Locked(bad, where, id, listed, c.Locks); // сама ссылка по правилу — тогда спрашиваем lock-файл
        }
    }

    /// <summary>Ссылка на пакет — с lock-файлом рядом, где пакет записан той версией, что в списке: пустой lock-файл не закрепляет.</summary>
    static void Locked(List<string> bad, string where, string id, string listed, Dictionary<string, HashSet<string>>? locks)
    {
        if (locks is null) bad.Add($"{where}: пакет {id} без lock-файла рядом (packages.lock.json или packages.*.lock.json)");
        else if (!locks.TryGetValue(id, out var versions) || !versions.Contains(listed))
            bad.Add($"{where}: пакета {id} {listed} нет в lock-файле рядом — версия не закреплена");
    }

    /// <summary>Пакет или сборка, созданные задачей в цели (CreateItem … ItemName="PackageReference"), — мимо разбора: нельзя.</summary>
    static void Dynamic(List<string> bad, string where, XDocument doc)
    {
        foreach (var e in doc.Descendants())
            if (Attr(e, "ItemName") is { } item && PackageItems.Concat(RawItems).Any(p => string.Equals(p, item.Trim(), StringComparison.OrdinalIgnoreCase)))
                bad.Add($"{where}: {e.Name.LocalName} создаёт {item.Trim()} в цели — пакет мимо разбора");
    }

    /// <summary>Голые сборки и анализаторы-DLL — чужой код мимо пакетов.</summary>
    static void Raw(List<string> bad, string where, XDocument doc)
    {
        foreach (var e in All(doc, "Reference").Where(e => Meta(e, "HintPath") is not null
                     || (Attr(e, "Include") ?? "").EndsWith(".dll", StringComparison.OrdinalIgnoreCase)))
            bad.Add($"{where}: голая сборка {Attr(e, "Include")} — чужой код не через пакеты");
        foreach (var e in All(doc, "Analyzer"))
            bad.Add($"{where}: анализатор-DLL {Attr(e, "Include")} — чужой код не через пакеты");
    }

    /// <summary>Источники свойствами MSBuild и свой nuget.config — мимо проверки nuget.config.</summary>
    static void Sources(List<string> bad, string where, XDocument doc, Ctx c)
    {
        foreach (var e in All(doc, "RestoreSources", "RestoreAdditionalProjectSources", "RestoreFallbackFolders"))
            foreach (string src in e.Value.Split(';', StringSplitOptions.RemoveEmptyEntries | StringSplitOptions.TrimEntries).Where(s => !Official(s, c.Dir)))
                bad.Add($"{where}: {e.Name.LocalName} — источник не из официальных: {src}");
        foreach (var e in All(doc, "RestoreConfigFile"))
            bad.Add($"{where}: RestoreConfigFile {e.Value.Trim()} — свой nuget.config мимо проверки");
    }

    /// <summary>Импорт — только файла внутри проекта: такой файл этот же тест разбирает. Извне или вычисленный путь — не проверить.</summary>
    static void Imports(List<string> bad, string where, XDocument doc, Ctx c)
    {
        if (c.Dir is null || c.Root is null) return;
        foreach (var e in All(doc, "Import").Where(e => Attr(e, "Sdk") is null))
        {
            string raw = Attr(e, "Project") ?? "";
            string p = raw.Replace("$(MSBuildThisFileDirectory)", c.Dir + Path.DirectorySeparatorChar, StringComparison.OrdinalIgnoreCase);
            bool computed = p.Contains("$(", StringComparison.Ordinal) || p.Contains("@(", StringComparison.Ordinal) || p.Contains("%(", StringComparison.Ordinal);
            if (computed || !Inside(c.Root, Path.GetFullPath(Path.Combine(c.Dir, p))))
                bad.Add($"{where}: импорт «{raw}» — не файл внутри проекта, тест его не разберёт");
        }
    }

    /// <summary>nuget.config: источники и запасные папки — только официальные; у корня (ядро, стенд, тесты) — ни одного.</summary>
    public static List<string> NugetConfig(string where, XDocument doc, bool root, string? dir)
    {
        var bad = new List<string>();
        var sources = All(doc, "packageSources").ToList();
        var adds = sources.Concat(All(doc, "fallbackPackageFolders")).SelectMany(s => s.Elements().Where(e => Is(e.Name, "add"))).ToList();
        if (root && (adds.Count > 0 || !sources.SelectMany(s => s.Elements()).Any(e => Is(e.Name, "clear"))))
            bad.Add($"{where}: у ядра, стенда и тестов источников нет — сборка не ходит в сеть (<clear />, без <add>)");
        foreach (var add in adds)
            if (Attr(add, "value") is not { } v || !Official(v, dir))
                bad.Add($"{where}: источник не из официальных — {Attr(add, "value")}");
        return bad;
    }

    /// <summary>global.json (msbuild-sdks) и инструменты dotnet (dotnet-tools.json): пакеты из списка той же версии.</summary>
    public static List<string> Json(string where, JsonNode? root, Dictionary<string, string> list)
    {
        var bad = new List<string>();
        foreach (var (id, v) in root?["msbuild-sdks"]?.AsObject() ?? [])
            Package(bad, list, where, "SDK", id, (string?)v ?? "", false);
        foreach (var (id, tool) in root?["tools"]?.AsObject() ?? [])
            Package(bad, list, where, "инструмент", id, (string?)tool?["version"] ?? "", false);
        return bad;
    }

    /// <summary>lock-файл: каждый пакет в нём — прямой и транзитивный — из списка той же версии; у ядра — ни одного.</summary>
    public static List<string> Lock(string where, JsonNode? doc, Dictionary<string, string> list, bool core)
    {
        var bad = new List<string>();
        foreach (var (fw, deps) in doc?["dependencies"]?.AsObject() ?? [])
            foreach (var (id, d) in deps?.AsObject() ?? [])
                if (!string.Equals((string?)d?["type"], "Project", StringComparison.OrdinalIgnoreCase))
                    Package(bad, list, where, $"пакет в lock-файле ({fw})", id, (string?)d?["resolved"] ?? "", core);
        return bad;
    }

    /// <summary>Пакеты lock-файлов: имя → версии.</summary>
    public static Dictionary<string, HashSet<string>> Versions(IEnumerable<JsonNode?> locks)
    {
        var v = new Dictionary<string, HashSet<string>>(StringComparer.OrdinalIgnoreCase);
        foreach (var doc in locks)
            foreach (var (_, deps) in doc?["dependencies"]?.AsObject() ?? [])
                foreach (var (id, d) in deps?.AsObject() ?? [])
                    if ((string?)d?["resolved"] is { } r)
                    {
                        if (!v.TryGetValue(id, out var set)) v[id] = set = [];
                        set.Add(r);
                    }
        return v;
    }

    /// <summary>
    /// Итог restore (project.assets.json): каждая библиотека-пакет и каждое скачивание — из списка той же версии, у ядра —
    /// ни одного; источники и запасные папки — официальные; с пакетами — restore в закреплённом режиме по lock-файлу.
    /// </summary>
    public static List<string> Assets(string where, JsonNode? doc, Dictionary<string, string> list, bool core)
    {
        var bad = new List<string>();
        int packages = Libraries(bad, where, doc, list, core) + Downloads(bad, where, doc, list, core);
        var restore = doc?["project"]?["restore"];
        RestoreSources(bad, where, restore);
        var locked = restore?["restoreLockProperties"];
        if (packages > 0 && !core && !(True(locked?["restorePackagesWithLockFile"]) && True(locked?["restoreLockedMode"])))
            bad.Add($"{where}: пакеты без закреплённого restore — нужны RestorePackagesWithLockFile и RestoreLockedMode");
        return bad;
    }

    /// <summary>Библиотеки-пакеты итога restore (свои проекты — нет). Возвращает, сколько их.</summary>
    static int Libraries(List<string> bad, string where, JsonNode? doc, Dictionary<string, string> list, bool core)
    {
        int n = 0;
        foreach (var (key, lib) in doc?["libraries"]?.AsObject() ?? [])
        {
            if (string.Equals((string?)lib?["type"], "project", StringComparison.OrdinalIgnoreCase)) continue;
            n++;
            var parts = key.Split('/', 2);
            Package(bad, list, where, "пакет в итоге restore", parts[0], parts.Length > 1 ? parts[1] : "", core);
        }
        return n;
    }

    /// <summary>Скачивания итога restore (PackageDownload и пакеты среды .NET). Возвращает, сколько их.</summary>
    static int Downloads(List<string> bad, string where, JsonNode? doc, Dictionary<string, string> list, bool core)
    {
        int n = 0;
        foreach (var (_, fw) in doc?["project"]?["frameworks"]?.AsObject() ?? [])
            foreach (var d in fw?["downloadDependencies"]?.AsArray() ?? [])
            {
                n++;
                Package(bad, list, where, "скачивание в итоге restore", (string?)d?["name"] ?? "?", Exact((string?)d?["version"] ?? ""), core);
            }
        return n;
    }

    /// <summary>Откуда restore брал пакеты: источники и запасные папки — только официальные.</summary>
    static void RestoreSources(List<string> bad, string where, JsonNode? restore)
    {
        foreach (var (src, _) in restore?["sources"]?.AsObject() ?? [])
            if (!Official(src, null)) bad.Add($"{where}: restore брал пакеты из {src} — источник не из официальных");
        foreach (var f in restore?["fallbackFolders"]?.AsArray() ?? [])
            if ((string?)f is not { } folder || !Official(folder, null)) bad.Add($"{where}: запасная папка пакетов {(string?)f} — не из официальных");
    }

    /// <summary>«[10.0.0, 10.0.0]» → «10.0.0»; промежуток с разными краями остаётся как есть — он не закреплён.</summary>
    static string Exact(string range)
    {
        var ends = range.Trim().TrimStart('[').TrimEnd(']').Split(',', StringSplitOptions.TrimEntries);
        return ends.Length == 2 && ends[0] == ends[1] && range.Trim().StartsWith('[') && range.Trim().EndsWith(']') ? ends[0] : range;
    }

    static bool True(JsonNode? n) => n?.GetValueKind() switch
    {
        JsonValueKind.True => true,
        JsonValueKind.String => string.Equals(n.GetValue<string>(), "true", StringComparison.OrdinalIgnoreCase),
        _ => false,
    };

    /// <summary>Файл b — это папка a или лежит в ней.</summary>
    public static bool Inside(string a, string b)
    {
        string rel = Path.GetRelativePath(a, b);
        return rel != ".." && !rel.StartsWith(".." + Path.DirectorySeparatorChar, StringComparison.Ordinal) && !Path.IsPathRooted(rel);
    }

    static readonly string[] Generated = ["artifacts", ".godot", "bin", "obj"];

    /// <summary>Что пишет сборка: artifacts, .godot, bin, obj. Исходники там не ищем, итог restore — ищем.</summary>
    static bool IsGenerated(string root, string f) =>
        Path.GetRelativePath(root, f).Split(Path.DirectorySeparatorChar).SkipLast(1).Any(p => Generated.Contains(p, StringComparer.OrdinalIgnoreCase));

    static bool Named(string f, string name) => string.Equals(Path.GetFileName(f), name, StringComparison.OrdinalIgnoreCase);

    static bool IsLock(string f) =>
        Path.GetFileName(f) is var n && n.StartsWith("packages", StringComparison.OrdinalIgnoreCase) && n.EndsWith(".lock.json", StringComparison.OrdinalIgnoreCase);

    /// <summary>Файл действует на ядро: лежит в папке ядра или над ней (src/, корень) — такие файлы MSBuild берёт и в ядро.</summary>
    static bool CoreScope(string root, string f)
    {
        string core = Path.Combine(root, "src", "Core");
        string dir = Path.GetDirectoryName(Path.GetFullPath(f))!;
        return Inside(core, dir) || Inside(dir, core);
    }

    /// <summary>Итог restore ядра: проект лежит в папке ядра.</summary>
    static bool CoreProject(string root, JsonNode? assets) =>
        (string?)assets?["project"]?["restore"]?["projectPath"] is { } p && Inside(Path.Combine(root, "src", "Core"), Path.GetDirectoryName(p) ?? p);

    /// <summary>
    /// Все файлы проекта, кроме .git: и скрытые (.config/dotnet-tools.json, .godot), и сгенерированные. Ссылки на папки не раскрываем.
    /// </summary>
    static List<string> Walk(string root)
    {
        var options = new EnumerationOptions { RecurseSubdirectories = true, IgnoreInaccessible = true, AttributesToSkip = 0 };
        var files = new FileSystemEnumerable<string>(root, (ref FileSystemEntry e) => e.ToFullPath(), options)
        {
            ShouldIncludePredicate = (ref FileSystemEntry e) => !e.IsDirectory,
            ShouldRecursePredicate = (ref FileSystemEntry e) => !e.FileName.SequenceEqual(".git") && (e.Attributes & FileAttributes.ReparsePoint) == 0,
        };
        return files.Order(StringComparer.Ordinal).ToList();
    }

    /// <summary>Файл MSBuild — по корню &lt;Project&gt;, а не по расширению: импортировать можно файл с любым именем.</summary>
    static bool IsMsBuild(string f)
    {
        try
        {
            using var r = XmlReader.Create(f, new XmlReaderSettings { DtdProcessing = DtdProcessing.Ignore, XmlResolver = null });
            return r.MoveToContent() == XmlNodeType.Element && string.Equals(r.LocalName, "Project", StringComparison.OrdinalIgnoreCase);
        }
        catch (XmlException) { return false; }
        catch (IOException) { return false; }
        catch (UnauthorizedAccessException) { return false; }
        catch (System.Text.DecoderFallbackException) { return false; }
    }

    static JsonNode? ReadJson(string f) => File.Exists(f) ? JsonNode.Parse(File.ReadAllText(f), documentOptions: new() { CommentHandling = JsonCommentHandling.Skip, AllowTrailingCommas = true }) : null;

    /// <summary>Итог проверки папки: нарушения и сколько файлов MSBuild и итогов restore она видела.</summary>
    public sealed record Result(List<string> Bad, int MsBuildFiles, int AssetsFiles);

    /// <summary>Все нарушения правила в папке проекта root.</summary>
    public static Result Scan(string root)
    {
        var list = List(File.ReadLines(Path.Combine(root, "docs", "пакеты.md")));
        var files = Walk(root);
        var sources = files.Where(f => !IsGenerated(root, f)).ToList();
        string Rel(string f) => Path.GetRelativePath(root, f);
        var globalJson = ReadJson(Path.Combine(root, "global.json"));
        var sdks = globalJson?["msbuild-sdks"]?.AsObject().ToDictionary(kv => kv.Key, kv => (string?)kv.Value ?? "", StringComparer.OrdinalIgnoreCase)
                   ?? new Dictionary<string, string>(StringComparer.OrdinalIgnoreCase);
        var msbuild = sources.Where(IsMsBuild).Select(f => (File: f, Doc: XDocument.Load(f))).ToList();
        var central = msbuild.SelectMany(x => All(x.Doc, "PackageVersion").Select(e => Attr(e, "Include") ?? "")).ToHashSet(StringComparer.OrdinalIgnoreCase);
        var locks = sources.Where(IsLock).Select(f => (File: f, Doc: ReadJson(f))).ToList();
        var assets = files.Where(f => Named(f, "project.assets.json")).Select(f => (File: f, Doc: ReadJson(f))).ToList();

        var bad = new List<string>();
        foreach (var (f, doc) in msbuild)
        {
            string dir = Path.GetDirectoryName(f)!;
            var near = locks.Where(l => Path.GetDirectoryName(l.File) == dir).Select(l => l.Doc).ToList();
            bad.AddRange(MsBuild(Rel(f), doc, new Ctx(list, CoreScope(root, f), near.Count > 0 ? Versions(near) : null, sdks, central, dir, root)));
        }
        bad.AddRange(sources.Where(f => Named(f, "nuget.config"))
            .SelectMany(f => NugetConfig(Rel(f), XDocument.Load(f), Path.GetDirectoryName(f) == root, Path.GetDirectoryName(f))));
        bad.AddRange(Json("global.json", globalJson, list));
        bad.AddRange(sources.Where(f => Named(f, "dotnet-tools.json")).SelectMany(f => Json(Rel(f), ReadJson(f), list)));
        bad.AddRange(sources.Where(f => Named(f, "Directory.Build.rsp")).Select(f => $"{Rel(f)}: ключи MSBuild из Directory.Build.rsp — мимо проектов, нельзя"));
        bad.AddRange(locks.SelectMany(l => Lock(Rel(l.File), l.Doc, list, CoreScope(root, l.File))));
        bad.AddRange(assets.SelectMany(a => Assets(Rel(a.File), a.Doc, list, CoreProject(root, a.Doc))));
        return new(bad, msbuild.Count, assets.Count);
    }
}
