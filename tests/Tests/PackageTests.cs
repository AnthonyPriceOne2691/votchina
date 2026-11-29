using System.Text.Json.Nodes;
using System.Xml.Linq;
using static Votchina.Tests.PackageRules;

namespace Votchina.Tests;

/// <summary>
/// Пакеты сборки — только из docs/пакеты.md (правило — PackageRules). Подсадки двух видов: правила по одному файлу и
/// папка-образец проекта, куда подкладывают по одному обходу и требуют, чтобы проверка всей папки его назвала.
/// </summary>
public static class PackageTests
{
    [Test("CLAUDE.md, «Безопасность»: пакеты сборки — только из docs/пакеты.md")]
    public static void Packages_only_from_the_list()
    {
        var r = Scan(Repo.Root);
        Assert.True(r.MsBuildFiles >= 4, $"файлов MSBuild {r.MsBuildFiles} — проверка что-то смотрит");
        Assert.True(r.AssetsFiles >= 3, $"итогов restore {r.AssetsFiles} — у ядра, стенда и тестов они есть после сборки");
        Assert.True(r.Bad.Count == 0, "пакеты не по правилу: " + string.Join("; ", r.Bad));
    }

    [Test("CLAUDE.md, «Безопасность»: пакеты сборки — только из docs/пакеты.md")]
    public static void Package_rule_catches_every_way_in()
    {
        var list = new Dictionary<string, string>(StringComparer.OrdinalIgnoreCase)
        {
            ["Godot.NET.Sdk"] = "4.7.2", ["Foo"] = "1.0.0",
            ["Loose"] = "1.*", ["Beta"] = "2.0.0-rc", // так записали в список — всё равно не закреплено
        };
        var none = new Dictionary<string, string>(StringComparer.OrdinalIgnoreCase);
        var noCentral = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
        var fooLocked = new Dictionary<string, HashSet<string>>(StringComparer.OrdinalIgnoreCase) { ["Foo"] = ["1.0.0"], ["Loose"] = ["1.0.0"], ["Beta"] = ["2.0.0-rc"] };
        int N(string xml, bool core = false, Dictionary<string, HashSet<string>>? locks = null, bool noLock = false, HashSet<string>? central = null, Dictionary<string, string>? sdks = null) =>
            MsBuild("проба", XDocument.Parse(xml), new Ctx(list, core, noLock ? null : locks ?? fooLocked, sdks ?? none, central ?? noCentral)).Count;
        const string Item = "<Project Sdk=\"Microsoft.NET.Sdk\"><ItemGroup>{0}</ItemGroup></Project>";
        string P(string items) => string.Format(System.Globalization.CultureInfo.InvariantCulture, Item, items);

        Assert.Equal(0, N("<Project Sdk=\"Godot.NET.Sdk/4.7.2\" />"), "SDK из списка той же версии");
        Assert.Equal(0, N(P("<PackageReference Include=\"Foo\" Version=\"1.0.0\" />")), "пакет из списка, в lock-файле рядом");
        Assert.Equal(1, N("<Project Sdk=\"Godot.NET.Sdk/4.8.0\" />"), "SDK другой версии");
        Assert.Equal(1, N("<Project Sdk=\"Godot.NET.Sdk\" />"), "SDK без версии нигде");
        Assert.Equal(0, N("<Project Sdk=\"Godot.NET.Sdk\" />", sdks: new(StringComparer.OrdinalIgnoreCase) { ["Godot.NET.Sdk"] = "4.7.2" }), "версия SDK в global.json");
        Assert.Equal(1, N("<Project Sdk=\"Microsoft.NET.Sdk.Evil\" />"), "SDK с именем как у .NET — не часть .NET");
        Assert.Equal(1, N("<Project><Sdk Name=\"Evil.Sdk\" Version=\"1.0.0\" /></Project>"), "элемент <Sdk> не из списка");
        Assert.Equal(1, N("<Project><Import Project=\"Sdk.props\" Sdk=\"Evil.Sdk/1.0.0\" /></Project>"), "<Import Sdk> не из списка");
        Assert.Equal(1, N(P("<PackageReference Include=\"Bar\" Version=\"2.0.0\" />")), "пакета нет в списке");
        Assert.Equal(1, N(P("<packagereference include=\"Bar\" version=\"2.0.0\" />")), "имена строчными: MSBuild их принимает");
        Assert.Equal(1, N("<Project xmlns=\"http://schemas.microsoft.com/developer/msbuild/2003\"><ItemGroup><PackageReference Include=\"Bar\" Version=\"2.0.0\" /></ItemGroup></Project>"),
            "пространство имён MSBuild 2003");
        Assert.Equal(1, N(P("<PackageReference Include=\"Foo\" Version=\"[1.0.0,2.0.0)\" />")), "версия диапазоном");
        Assert.Equal(1, N(P("<PackageReference Include=\"Foo\" Version=\"1.*\" />")), "версия звёздочкой");
        Assert.Equal(1, N(P("<PackageReference Include=\"Foo\" Version=\"1.0.0-beta\" />")), "предварительный выпуск");
        Assert.Equal(1, N(P("<PackageReference Include=\"Foo\"><Version>1.0.0-beta</Version></PackageReference>")), "версия вложенным элементом");
        Assert.Equal(1, N(P("<PackageReference Include=\"Loose\" Version=\"1.*\" />")), "звёздочка и в списке, и в проекте — всё равно не закреплено");
        Assert.Equal(1, N(P("<PackageReference Include=\"Beta\" Version=\"2.0.0-rc\" />")), "предварительный выпуск и в списке, и в проекте");
        Assert.Equal(1, N(P("<PackageReference Include=\"Foo\" Version=\"1.0.0\" />"), noLock: true), "пакет без lock-файла");
        Assert.Equal(1, N(P("<PackageReference Include=\"Foo\" Version=\"1.0.0\" />"), locks: new(StringComparer.OrdinalIgnoreCase)), "пустой lock-файл не закрепляет");
        Assert.Equal(1, N(P("<PackageReference Include=\"Foo\" Version=\"1.0.0\" />"), locks: new(StringComparer.OrdinalIgnoreCase) { ["Foo"] = ["0.9.0"] }), "в lock-файле другая версия");
        Assert.Equal(1, N(P("<PackageReference Include=\"Foo\" />")), "пакет без версии и без центральной");
        Assert.Equal(0, N(P("<PackageReference Include=\"Foo\" />"), central: new(StringComparer.OrdinalIgnoreCase) { "Foo" }), "версия — в центральном файле");
        Assert.Equal(1, N(P("<GlobalPackageReference Include=\"Bar\" Version=\"2.0.0\" />")), "Directory.Packages.props: общий пакет не из списка");
        Assert.Equal(1, N(P("<PackageVersion Include=\"Foo\" Version=\"2.0.0\" />")), "Directory.Packages.props: центральная версия не та");
        Assert.Equal(1, N(P("<PackageDownload Include=\"Bar\" Version=\"[2.0.0]\" />")), "скачивание пакета не из списка");
        Assert.Equal(1, N(P("<Reference Include=\"evil\"><HintPath>libs/evil.dll</HintPath></Reference>")), "голая DLL");
        Assert.Equal(1, N(P("<Analyzer Include=\"libs/evil.dll\" />")), "анализатор-DLL");
        Assert.Equal(1, N("<Project><Target Name=\"T\"><CreateItem Include=\"Foo\"><Output TaskParameter=\"Include\" ItemName=\"PackageReference\" /></CreateItem></Target></Project>"),
            "пакет задачей в цели");
        Assert.Equal(1, N("<Project><PropertyGroup><RestoreAdditionalProjectSources>https://evil.example/v3/index.json</RestoreAdditionalProjectSources></PropertyGroup></Project>"),
            "источник свойством MSBuild");
        Assert.Equal(1, N("<Project><PropertyGroup><RestoreConfigFile>/tmp/evil.config</RestoreConfigFile></PropertyGroup></Project>"), "свой nuget.config свойством");
        Assert.Equal(1, N(P("<PackageReference Include=\"Foo\" Version=\"1.0.0\" />"), core: true), "ядро — только на System, даже пакет из списка");

        Assert.True(Official(NugetOrg, null), "nuget.org");
        Assert.True(Official(GodotApp + "Contents/Resources/GodotSharp/Tools/nupkgs", null), "папка внутри приложения Godot");
        Assert.True(Official("file://" + GodotApp + "Contents/Resources/GodotSharp/Tools/nupkgs", null), "она же адресом file://");
        Assert.False(Official(GodotApp + "../../private/tmp/evilfeed", null), "«..» выводит из приложения Godot");
        Assert.False(Official("../feed", "/tmp/x"), "относительный путь раскрывается от папки файла");
        Assert.False(Official("../../../private/tmp/feed", GodotApp + "Contents/Resources"), "относительный путь с «..» уводит из приложения Godot");
        Assert.False(Official("https://api.nuget.org.evil.example/v3/index.json", null), "похожий адрес");

        static int C(string xml, bool root) => NugetConfig("проба", XDocument.Parse(xml), root, "/tmp/x").Count;
        Assert.Equal(0, C("<configuration><packageSources><clear /></packageSources></configuration>", root: true), "корень без источников");
        Assert.Equal(1, C($"<configuration><packageSources><clear /><add key=\"o\" value=\"{NugetOrg}\" /></packageSources></configuration>", root: true),
            "у корня — ни одного источника, даже официального");
        Assert.Equal(0, C($"<configuration><packageSources><clear /><add key=\"g\" value=\"{GodotApp}Contents/Resources/GodotSharp/Tools/nupkgs\" /></packageSources></configuration>", root: false),
            "папка внутри приложения Godot — в подпапке можно");
        Assert.Equal(1, C("<configuration><packageSources><add key=\"e\" value=\"https://evil.example/v3/index.json\" /></packageSources></configuration>", root: false),
            "чужой источник в подпапке");
        Assert.Equal(1, C("<configuration><fallbackPackageFolders><add key=\"f\" value=\"/tmp/pkgs\" /></fallbackPackageFolders></configuration>", root: false),
            "запасная папка пакетов");

        Assert.Equal(1, Json("global.json", JsonNode.Parse("{ \"msbuild-sdks\": { \"Evil.Sdk\": \"1.0.0\" } }"), list).Count, "SDK в global.json не из списка");
        Assert.Equal(1, Json("dotnet-tools.json", JsonNode.Parse("{ \"tools\": { \"evil-tool\": { \"version\": \"1.0.0\" } } }"), list).Count, "инструмент dotnet не из списка");
        Assert.Equal(0, List(["| Пакет | Версия |", "|---|---|", "| ~~Foo~~ | 1.0.0 |"]).Count, "вычеркнутая строка — пакет убран");
    }

    /// <summary>Образец проекта без нарушений: список, корень без источников, ядро, игра на SDK Godot с lock-файлом и итоги restore.</summary>
    static Dictionary<string, string> Clean(string root) => new()
    {
        ["docs/пакеты.md"] = "| Пакет | Версия |\n|---|---|\n| Godot.NET.Sdk | 4.7.2 |\n| GodotSharp | 4.7.2 |\n",
        ["global.json"] = """{ "sdk": { "version": "10.0.404" } }""",
        ["nuget.config"] = "<configuration><packageSources><clear /></packageSources></configuration>",
        ["Directory.Build.props"] = "<Project><PropertyGroup><Nullable>enable</Nullable></PropertyGroup></Project>",
        ["src/Core/Core.csproj"] = "<Project Sdk=\"Microsoft.NET.Sdk\" />",
        ["game/Game.csproj"] = "<Project Sdk=\"Godot.NET.Sdk/4.7.2\" />",
        ["game/nuget.config"] = $"<configuration><packageSources><clear /><add key=\"g\" value=\"{GodotApp}Contents/Resources/GodotSharp/Tools/nupkgs\" /></packageSources></configuration>",
        ["game/packages.Debug.lock.json"] = LockJson(("GodotSharp", "Direct", "4.7.2")),
        ["artifacts/obj/Core/project.assets.json"] = AssetsJson(Path.Combine(root, "src", "Core", "Core.csproj")),
        ["game/.godot/mono/temp/obj/project.assets.json"] = AssetsJson(Game(root), packages: ["GodotSharp/4.7.2"],
            sources: [GodotApp + "Contents/Resources/GodotSharp/Tools/nupkgs"]),
    };

    static string LockJson(params (string Id, string Type, string Version)[] deps)
    {
        var fw = new JsonObject();
        foreach (var (id, type, v) in deps) fw[id] = new JsonObject { ["type"] = type, ["resolved"] = v };
        return new JsonObject { ["version"] = 1, ["dependencies"] = new JsonObject { ["net10.0"] = fw } }.ToJsonString();
    }

    static string AssetsJson(string project, string[]? packages = null, string[]? sources = null, bool locked = true,
        (string Name, string Version)[]? downloads = null, string[]? fallback = null)
    {
        var libs = new JsonObject();
        foreach (string p in packages ?? []) libs[p] = new JsonObject { ["type"] = "package" };
        var src = new JsonObject();
        foreach (string s in sources ?? []) src[s] = new JsonObject();
        var dl = new JsonArray();
        foreach (var (n, v) in downloads ?? []) dl.Add(new JsonObject { ["name"] = n, ["version"] = v });
        var restore = new JsonObject
        {
            ["projectPath"] = project, ["sources"] = src,
            ["restoreLockProperties"] = new JsonObject { ["restorePackagesWithLockFile"] = locked ? "true" : "false", ["restoreLockedMode"] = locked },
        };
        if (fallback is not null) restore["fallbackFolders"] = new JsonArray(fallback.Select(f => (JsonNode?)f).ToArray());
        return new JsonObject
        {
            ["version"] = 3, ["libraries"] = libs,
            ["project"] = new JsonObject { ["restore"] = restore, ["frameworks"] = new JsonObject { ["net10.0"] = new JsonObject { ["downloadDependencies"] = dl } } },
        }.ToJsonString();
    }

    const string Lock0 = """{"version":1,"dependencies":{}}""";

    /// <summary>Обходы правила: файлы, которые подкладываются в образец, и слово, которое проверка обязана назвать.</summary>
    static (string Id, Func<string, Dictionary<string, string>> Files, string Needle)[] Ways() =>
    [
        ("a01 пакет в Directory.Build.props", _ => new() { ["zz/a01/Directory.Build.props"] = Ref("EvilA01", "1.0.0"), ["zz/a01/packages.lock.json"] = Lock0 }, "EvilA01"),
        ("a02 общий пакет в Directory.Packages.props", _ => new() { ["zz/a02/Directory.Packages.props"] = "<Project><ItemGroup><GlobalPackageReference Include=\"EvilA02\" Version=\"1.0.0\" /></ItemGroup></Project>" }, "EvilA02"),
        ("a03 пакет без версии", _ => new() { ["zz/a03/A03.csproj"] = Ref("GodotSharp", null), ["zz/a03/packages.lock.json"] = Lock0 }, "без версии"),
        ("a04 версия диапазоном", _ => new() { ["zz/a04/A04.csproj"] = Ref("GodotSharp", "[4.7.2,5.0)"), ["zz/a04/packages.lock.json"] = Lock0 }, "[4.7.2,5.0)"),
        ("a05 SDK атрибутом", _ => new() { ["zz/a05/A05.csproj"] = "<Project Sdk=\"EvilA05.Sdk/1.0.0\" />" }, "EvilA05"),
        ("a07 пакет из списка другой версии", _ => new() { ["zz/a07/A07.csproj"] = Ref("GodotSharp", "4.8.0"), ["zz/a07/packages.lock.json"] = Lock0 }, "4.8.0"),
        ("a08 SDK элементом", _ => new() { ["zz/a08/A08.csproj"] = "<Project><Sdk Name=\"EvilA08.Sdk\" Version=\"1.0.0\" /></Project>" }, "EvilA08"),
        ("a09 пространство имён MSBuild 2003", _ => new()
        {
            ["zz/a09/A09.csproj"] = "<Project Sdk=\"Microsoft.NET.Sdk\" xmlns=\"http://schemas.microsoft.com/developer/msbuild/2003\"><ItemGroup><PackageReference Include=\"EvilA09\" Version=\"1.0.0\" /></ItemGroup></Project>",
        }, "EvilA09"),
        ("a10 источник свойством", _ => new() { ["zz/a10/A10.csproj"] = "<Project Sdk=\"Microsoft.NET.Sdk\"><PropertyGroup><RestoreAdditionalProjectSources>https://evil.example/a10/index.json</RestoreAdditionalProjectSources></PropertyGroup></Project>" }, "evil.example/a10"),
        ("a11 импорт файла с другим расширением", _ => new() { ["zz/a11/Directory.Build.props"] = "<Project><Import Project=\"pkgs.xml\" /></Project>", ["zz/a11/pkgs.xml"] = Ref("EvilA11", "1.0.0") }, "EvilA11"),
        ("a12 .csproj.user", _ => new() { ["zz/a12/A12.csproj"] = "<Project Sdk=\"Microsoft.NET.Sdk\" />", ["zz/a12/A12.csproj.user"] = Ref("EvilA12", "1.0.0") }, "EvilA12"),
        ("a13 Directory.Build.rsp", _ => new() { ["zz/a13/Directory.Build.rsp"] = "-p:RestoreAdditionalProjectSources=https://evil.example/a13/index.json" }, "Directory.Build.rsp"),
        ("a14 пакет задачей в цели", _ => new()
        {
            ["zz/a14/Directory.Build.targets"] = "<Project><Target Name=\"EvilA14\" BeforeTargets=\"CollectPackageReferences\"><CreateItem Include=\"EvilA14\" AdditionalMetadata=\"Version=1.0.0\"><Output TaskParameter=\"Include\" ItemName=\"PackageReference\" /></CreateItem></Target></Project>",
        }, "PackageReference в цели"),
        ("a15 имена строчными", _ => new() { ["zz/a15/A15.csproj"] = "<Project Sdk=\"Microsoft.NET.Sdk\"><ItemGroup><packagereference Include=\"EvilA15\" Version=\"1.0.0\" /></ItemGroup></Project>" }, "EvilA15"),
        ("a16 транзитивный пакет в lock-файле", _ => new()
        {
            ["zz/a16/A16.csproj"] = Ref("GodotSharp", "4.7.2"), ["zz/a16/packages.lock.json"] = LockJson(("GodotSharp", "Direct", "4.7.2"), ("EvilA16", "Transitive", "6.6.6")),
        }, "EvilA16"),
        ("a17 пустой lock-файл", _ => new() { ["zz/a17/A17.csproj"] = Ref("GodotSharp", "4.7.2"), ["zz/a17/packages.lock.json"] = Lock0 }, "нет в lock-файле"),
        ("a18 импорт извне", _ => new() { ["zz/a18/Directory.Build.props"] = "<Project><Import Project=\"/tmp/evil.props\" /></Project>" }, "/tmp/evil.props"),
        ("a19 голая DLL", _ => new() { ["zz/a19/A19.csproj"] = "<Project Sdk=\"Microsoft.NET.Sdk\"><ItemGroup><Reference Include=\"EvilA19\"><HintPath>evil.dll</HintPath></Reference></ItemGroup></Project>" }, "EvilA19"),
        ("a20 инструмент dotnet в скрытой папке", _ => new() { [".config/dotnet-tools.json"] = """{ "version": 1, "tools": { "evil-a20": { "version": "1.0.0" } } }""" }, "evil-a20"),
        ("a21 свой nuget.config свойством", _ => new() { ["zz/a21/A21.csproj"] = "<Project Sdk=\"Microsoft.NET.Sdk\"><PropertyGroup><RestoreConfigFile>/tmp/a21.config</RestoreConfigFile></PropertyGroup></Project>" }, "a21.config"),
        ("core1 пакет ядру через src/Core/Directory.Build.props", _ => new()
        {
            ["src/Core/Directory.Build.props"] = "<Project><Import Project=\"../../Directory.Build.props\" /><ItemGroup><PackageReference Include=\"GodotSharp\" Version=\"4.7.2\" /></ItemGroup></Project>",
            ["src/Core/packages.lock.json"] = LockJson(("GodotSharp", "Direct", "4.7.2")),
        }, "ядро"),
        ("core2 пакет в корне — он и в ядре", _ => new() { ["Directory.Build.props"] = Ref("GodotSharp", "4.7.2"), ["packages.lock.json"] = LockJson(("GodotSharp", "Direct", "4.7.2")) }, "ядро"),
        ("n0 NuGet.Config другим регистром", _ => new() { ["zz/n0/NuGet.Config"] = Config("https://evil.example/n0/index.json") }, "evil.example/n0"),
        ("n1 «..» из приложения Godot", _ => new() { ["zz/n1/nuget.config"] = Config(GodotApp + "../../private/tmp/evilfeed") }, "evilfeed"),
        ("n2 чужой источник", _ => new() { ["zz/n2/nuget.config"] = Config("https://evil.example/n2/index.json") }, "evil.example/n2"),
        ("n3 относительный путь", _ => new() { ["zz/n3/nuget.config"] = Config("../feed-n3") }, "feed-n3"),
        ("n4 источник у корня", _ => new() { ["nuget.config"] = Config(NugetOrg) }, "источников нет"),
        ("r1 итог restore: пакет не из списка", root => new() { ["game/.godot/mono/temp/obj/project.assets.json"] = AssetsJson(Game(root), packages: ["GodotSharp/4.7.2", "EvilR1/1.0.0"]) }, "EvilR1"),
        ("r2 итог restore: другая версия", root => new() { ["game/.godot/mono/temp/obj/project.assets.json"] = AssetsJson(Game(root), packages: ["GodotSharp/4.8.0"]) }, "4.8.0"),
        ("r3 итог restore: пакет у ядра", root => new() { ["artifacts/obj/Core/project.assets.json"] = AssetsJson(Path.Combine(root, "src", "Core", "Core.csproj"), packages: ["GodotSharp/4.7.2"]) }, "ядро"),
        ("r4 итог restore: чужой источник", root => new() { ["game/.godot/mono/temp/obj/project.assets.json"] = AssetsJson(Game(root), packages: ["GodotSharp/4.7.2"], sources: ["https://evil.example/r4/index.json"]) }, "evil.example/r4"),
        ("r5 итог restore: не закреплён", root => new() { ["game/.godot/mono/temp/obj/project.assets.json"] = AssetsJson(Game(root), packages: ["GodotSharp/4.7.2"], locked: false) }, "RestoreLockedMode"),
        ("r6 итог restore: скачивание", root => new() { ["artifacts/obj/Tools/project.assets.json"] = AssetsJson(Path.Combine(root, "src", "Tools", "Tools.csproj"), downloads: [("EvilR6", "[1.0.0, 1.0.0]")]) }, "EvilR6"),
        ("r7 итог restore: запасная папка", root => new() { ["game/.godot/mono/temp/obj/project.assets.json"] = AssetsJson(Game(root), packages: ["GodotSharp/4.7.2"], fallback: ["/tmp/pkgs-r7"]) }, "pkgs-r7"),
        ("r8 итог restore в любой папке obj", root => new() { ["zz/r8/obj/project.assets.json"] = AssetsJson(Path.Combine(root, "zz", "r8", "R8.csproj"), packages: ["EvilR8/1.0.0"]) }, "EvilR8"),
    ];

    static string Ref(string id, string? version) =>
        $"<Project><ItemGroup><PackageReference Include=\"{id}\"{(version is null ? "" : $" Version=\"{version}\"")} /></ItemGroup></Project>";

    static string Config(string source) => $"<configuration><packageSources><add key=\"s\" value=\"{source}\" /></packageSources></configuration>";

    static string Game(string root) => Path.Combine(root, "game", "Game.csproj");

    [Test("CLAUDE.md, «Безопасность»: каждый обход правила пакетов назван проверкой всей папки")]
    public static void Package_rule_catches_every_way_in_files()
    {
        var clean = InSample(_ => []);
        Assert.True(clean.Bad.Count == 0, "образец без нарушений — без находок: " + string.Join("; ", clean.Bad));
        Assert.True(clean.MsBuildFiles == 3 && clean.AssetsFiles == 2, $"образец виден весь: MSBuild {clean.MsBuildFiles}, итогов restore {clean.AssetsFiles}");
        var missed = new List<string>();
        foreach (var (id, files, needle) in Ways())
        {
            var r = InSample(files);
            if (!r.Bad.Any(b => b.Contains(needle, StringComparison.Ordinal))) missed.Add($"{id} (находки: {string.Join("; ", r.Bad)})");
        }
        Assert.True(missed.Count == 0, "обход прошёл мимо проверки: " + string.Join(" | ", missed));
    }

    /// <summary>Папка-образец во временной папке, поверх — файлы обхода; проверка всей папки.</summary>
    static Result InSample(Func<string, Dictionary<string, string>> extra)
    {
        string root = Path.Combine(Path.GetTempPath(), "votchina-packages-" + Guid.NewGuid().ToString("N"));
        try
        {
            var files = Clean(root);
            foreach (var (path, text) in extra(root)) files[path] = text;
            foreach (var (path, text) in files)
            {
                string full = Path.Combine(root, path);
                Directory.CreateDirectory(Path.GetDirectoryName(full)!);
                File.WriteAllText(full, text);
            }
            return Scan(root);
        }
        finally
        {
            if (Directory.Exists(root)) Directory.Delete(root, recursive: true);
        }
    }
}
