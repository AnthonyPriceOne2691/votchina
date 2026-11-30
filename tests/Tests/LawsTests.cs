using System.Text.Json.Nodes;
using Votchina.Core.Balance;
using Votchina.Tools.Stand;

namespace Votchina.Tests;

/// <summary>stand/laws.json — законы «всегда верно» (механика §22): файл судьи под отпечатками, схема ловит ошибки записи.</summary>
public static class LawsTests
{
    static string Stand(string name) => File.ReadAllText(Path.Combine(Repo.Root, "stand", name + ".json"));

    const string Decision = "stand/judge/decisions/2026-11-30-вход-достижим-по-суше.md";

    const string Ok = """{"id":"entrances-reachable","n":15,"name":"вход достижим по суше","text":"все входы в одной области суши","when":"на каждом снимке прогона","stage":"1","decisions":["stand/judge/decisions/2026-11-30-вход-достижим-по-суше.md"],"probes":["кольцо вокруг избы"]}""";

    static string LawsJson(params string[] laws) => "{\"laws\":[" + string.Join(",", laws) + "]}";

    static Layer0Result WithLaws(string json, RepoView? repo = null) =>
        Layer0.Run(Repo.ReadBalance, n => n == "laws" ? json : Stand(n), null, repo);

    /// <summary>Взгляд на репозиторий в памяти: есть ли файл и тесты-подсадки — по имени проверки, сколько раз названо.</summary>
    static RepoView Repo_(Func<string, bool>? exists = null, params string[] probes) =>
        new(exists ?? (_ => true), () => probes.GroupBy(p => p, StringComparer.Ordinal).ToDictionary(g => g.Key, g => g.Count(), StringComparer.Ordinal));

    [Test("решения судьи 30.11: законы 15 и 16 — в stand/laws.json, файл судьи")]
    public static void Laws_file_is_the_judges_and_reads()
    {
        Assert.True(Thresholds.Files.Contains("stand/laws.json"), "файл законов — под отпечатками судьи");
        var (data, _, errors) = StandDataLoader.Load(Stand, p => File.Exists(Path.Combine(Repo.Root, p)));
        Assert.True(errors.Count == 0, "stand/laws.json по схеме, решения судьи на месте: " + string.Join("; ", errors.Select(e => e.ToString())));
        Assert.True(data is not null, "данные стенда читаются");
    }

    [Test("решения судьи 30.11: схема законов ловит ошибки записи")]
    public static void Law_schema_catches_mistakes()
    {
        Assert.Equal(0, Problems(LawsJson(Ok)), "образец без ошибок");
        Assert.Equal(0, Problems(LawsJson()), "пустой список — можно: законы вносит судья");
        string full = Ok.Replace("\"probes\":", "\"words\":{\"вход\":\"клетка, куда носят\"},\"quiet\":[\"мост на ремонте — обычный тест\"],\"exceptions\":[\"мостки\"],\"probes\":", StringComparison.Ordinal)
            .Replace("\"decisions\":[\"" + Decision + "\"]", "\"decisions\":[\"" + Decision + "\",\"stand/judge/decisions/2026-12-01-поправка.md\"]", StringComparison.Ordinal);
        Assert.Equal(0, Problems(LawsJson(full)), "слова, где молчит, исключения и второе решение — по схеме");
        var bad = new (string What, string From, string To)[]
        {
            ("id не латиницей", "entrances-reachable", "вход"),
            ("id с двумя дефисами подряд", "entrances-reachable", "entrances--reachable"),
            ("id с дефисом в начале", "\"entrances-reachable\"", "\"-entrances\""),
            ("id с дефисом в конце", "\"entrances-reachable\"", "\"entrances-\""),
            ("id с переводом строки в конце", "\"entrances-reachable\"", "\"entrances\\n\""),
            ("номер ноль", "\"n\":15", "\"n\":0"),
            ("этап латиницей", "\"stage\":\"1\"", "\"stage\":\"1a\""),
            ("пустое имя", "вход достижим по суше", " "),
            ("пустой текст", "все входы в одной области суши", " "),
            ("пустое «когда»", "на каждом снимке прогона", ""),
            ("решение не из папки судьи", "stand/judge/decisions/", "docs/"),
            ("решение не .md", "суше.md", "суше.txt"),
            ("решение вон из папки через ..", "decisions/2026-11-30", "decisions/../../docs/2026-11-30"),
            ("решение в подпапке", "decisions/2026-11-30", "decisions/старые/2026-11-30"),
            ("две точки в имени решения", "decisions/2026-11-30", "decisions/..2026-11-30"),
            ("обратная косая в имени решения", "decisions/2026-11-30", "decisions/старые\\\\2026-11-30"),
            ("решений нет", "[\"" + Decision + "\"]", "[]"),
            ("закон без подсадки", "[\"кольцо вокруг избы\"]", "[]"),
            ("подсадка из пробелов", "[\"кольцо вокруг избы\"]", "[\"   \"]"),
            ("нет поля probes", ",\"probes\":[\"кольцо вокруг избы\"]", ""),
            ("старое поле decision", "\"decisions\":[\"" + Decision + "\"]", "\"decision\":\"" + Decision + "\""),
            ("пустой смысл слова", "\"probes\":", "\"words\":{\"вход\":\" \"},\"probes\":"),
            ("пустое место в quiet", "\"probes\":", "\"quiet\":[\"\"],\"probes\":"),
            ("лишнее поле", "\"probes\":", "\"note\":\"x\",\"probes\":"),
            ("пустое исключение", "\"probes\":", "\"exceptions\":[\" \"],\"probes\":"),
            ("пустое слово-ключ в words", "\"probes\":", "\"words\":{\" \":\"смысл\"},\"probes\":"),
            ("пробел в начале имени решения", "decisions/2026-11-30", "decisions/ 2026-11-30"),
            ("пробел в конце имени решения", "суше.md", "суше.md "),
        };
        foreach (var (what, from, to) in bad)
        {
            string json = Ok.Replace(from, to, StringComparison.Ordinal);
            Assert.False(json == Ok, what + ": подмена не сработала");
            Assert.True(Problems(LawsJson(json)) > 0, what);
        }
        Assert.True(Problems(LawsJson(Ok, Ok.Replace("\"n\":15", "\"n\":16", StringComparison.Ordinal))) > 0, "id дважды");
        Assert.True(Problems(LawsJson(Ok, Ok.Replace("entrances-reachable", "order-importance", StringComparison.Ordinal))) > 0, "номер дважды");
        Assert.True(Problems("{\"laws\":[null]}") > 0, "пустой закон — ошибка схемы, а не падение");
    }

    static int Problems(string json)
    {
        var errors = new List<LoadError>();
        var f = BalanceLoader.ReadFile<LawsFile>("laws", _ => json, errors);
        return errors.Count + (f?.Problems().Count() ?? 0);
    }

    [Probe("А1")]
    [Test("проверка 30.11: ошибка в stand/laws.json доходит до сводки — «мимо» А1 и красный стенд")]
    public static void Laws_errors_reach_the_stand()
    {
        var cases = new (string What, Func<Layer0Result> Run)[]
        {
            ("номер дважды", () => WithLaws(LawsJson(Ok, Ok.Replace("entrances-reachable", "order-importance", StringComparison.Ordinal)))),
            ("лишнее поле", () => WithLaws(LawsJson(Ok.Replace("\"probes\":", "\"note\":\"x\",\"probes\":", StringComparison.Ordinal)))),
            ("закон без подсадки", () => WithLaws(LawsJson(Ok.Replace("[\"кольцо вокруг избы\"]", "[]", StringComparison.Ordinal)))),
            ("пустой закон", () => WithLaws("{\"laws\":[null]}")),
            ("нет файла решения", () => WithLaws(LawsJson(Ok), Repo_(_ => false))),
            ("нет файла законов", () => Layer0.Run(Repo.ReadBalance, n => n == "laws" ? throw new FileNotFoundException("нет stand/laws.json") : Stand(n))),
        };
        foreach (var (what, run) in cases)
        {
            var r = run();
            Assert.True(r.Findings.Any(f => f.Check == "А1" && f.Verdict == Verdict.Miss && f.Key.StartsWith("А1:stand/laws.json", StringComparison.Ordinal)),
                $"{what}: «мимо» А1 у stand/laws.json. Есть: {string.Join(", ", r.Findings.Where(f => f.Verdict == Verdict.Miss).Select(f => f.Key))}");
            Assert.True(r.DataBroken, what + ": стенд красный, код выхода не 0");
        }
        var missing = WithLaws(LawsJson(Ok), Repo_(_ => false));
        Assert.Contains("$.laws[0].decisions[0]", string.Join(" | ", missing.Findings.Where(f => f.Check == "А1").Select(f => f.Text)), "нет файла решения — с путём до него");
        Assert.False(WithLaws(LawsJson(Ok), Repo_()).DataBroken, "решение на месте — стенд не красный");
    }

    [Test("пожелание судьи 30.11: закон без кода и подсадки виден в сводке")]
    public static void Digest_shows_laws_without_probes()
    {
        string two = LawsJson(Ok, Ok.Replace("entrances-reachable", "delivery-order", StringComparison.Ordinal).Replace("\"n\":15", "\"n\":16", StringComparison.Ordinal));
        string Line(Layer0Result r) => r.Findings.First(f => f.Key == "З").Text;
        Assert.Equal("законов 2, со всеми подсадками в тестах 1 (без кода и подсадки: 16)", Line(WithLaws(two, Repo_(null, "закон 15", "А1"))), "у 15 подсадка есть, у 16 — нет");
        Assert.Equal("законов 2, со всеми подсадками в тестах 0 (без кода и подсадки: 15, 16)", Line(WithLaws(two, Repo_())), "подсадок нет ни у одного");
        Assert.Equal("законов 2; подсадки в тестах не сверялись — нет сборки тестов", Line(WithLaws(two)), "без взгляда на репозиторий — так и сказано");
        string three = LawsJson(Ok.Replace("[\"кольцо вокруг избы\"]", "[\"кольцо вокруг избы\",\"мост разобран\",\"лёд растаял\"]", StringComparison.Ordinal));
        Assert.Equal("законов 1, со всеми подсадками в тестах 0 (подсадок меньше записанных: 15 — 1 из 3)", Line(WithLaws(three, Repo_(null, "закон 15"))),
            "тест на каждую записанную подсадку, а не один на всех");
        Assert.Equal("законов 1, со всеми подсадками в тестах 1", Line(WithLaws(three, Repo_(null, "закон 15", "закон 15", "закон 15"))), "все три — есть");

        // настоящий прогон: RepoView настоящий — подсадки сверены, решения ищутся на диске (проверка 30.11)
        var real = Layer0.Run(Repo.Root);
        Assert.False(Line(real).Contains("не сверялись", StringComparison.Ordinal), "у настоящего прогона подсадки сверены: " + Line(real));
        Assert.Contains("законы: " + Line(real), real.Coverage, "строка — в «проверено»");
        var probes = RepoView.Of(Repo.Root).Probes()!;
        Assert.True(probes.ContainsKey("закон 5") && probes.ContainsKey("А1"), "подсадки читаются отражением из тестов: " + string.Join(", ", probes.Keys.Order(StringComparer.Ordinal).Take(8)));
    }

    // Подсадки — отражением, а не по тексту: [Probe("закон 98"), Test] в одних скобках засчитан, закомментированный — нет.
    [Probe("закон 98"), Test("проверка 30.11: подсадка в одних скобках с [Test] — засчитана отражением")]
    public static void Probes_are_read_from_attributes()
    {
        var probes = RepoView.ProbesIn(typeof(LawsTests).Assembly)!;
        Assert.Equal(1, probes.GetValueOrDefault("закон 98"), "[Probe(…), Test(…)] в одних скобках — найден");
        // [Probe("закон 99")] — закомментированная подсадка не считается
        Assert.Equal(0, probes.GetValueOrDefault("закон 99"), "закомментированная — нет");
        Assert.Equal(0, probes.GetValueOrDefault("закон 97"), "[Probe] без [Test] — не тест: прогонщик его не зовёт, в счёт не идёт");
        Assert.Equal(null, RepoView.ProbesIn(null), "нет сборки тестов — не сверялось");
    }

    /// <summary>Подсадка без [Test] — не тест: прогонщик её не зовёт, и в счёт подсадок закона она не идёт.</summary>
    [Probe("закон 97")]
    public static void Probe_without_test_is_not_counted() { }

    [Test("проверка 30.11: решение судьи ищется на диске у каждого, а не у первого")]
    public static void Every_decision_file_is_checked()
    {
        string second = Ok.Replace("\"decisions\":[\"" + Decision + "\"]", "\"decisions\":[\"" + Decision + "\",\"stand/judge/decisions/2026-12-01-нет-такого.md\"]", StringComparison.Ordinal);
        var r = WithLaws(LawsJson(second), Repo_(p => !p.Contains("нет-такого", StringComparison.Ordinal)));
        Assert.True(r.DataBroken, "второго решения нет — стенд красный");
        Assert.Contains("$.laws[0].decisions[1]", string.Join(" | ", r.Findings.Where(f => f.Check == "А1").Select(f => f.Text)), "путь — до второго решения");
    }

    [Test("проверка 30.11: настоящий прогон ищет решения на диске — временная папка без файла решения")]
    public static void Real_run_checks_decisions_on_disk()
    {
        string root = Path.Combine(Path.GetTempPath(), "votchina законы " + Guid.NewGuid().ToString("N"));
        try
        {
            foreach (string dir in new[] { "balance", "stand" })
                foreach (string f in Directory.GetFiles(Path.Combine(Repo.Root, dir), "*.json"))
                {
                    Directory.CreateDirectory(Path.Combine(root, dir));
                    File.Copy(f, Path.Combine(root, dir, Path.GetFileName(f)));
                }
            var r = Layer0.Run(root); // stand/judge/decisions/ не скопирована — решений законов на диске нет
            Assert.True(r.Findings.Any(f => f.Verdict == Verdict.Miss && f.Key.StartsWith("А1:stand/laws.json:$.laws[", StringComparison.Ordinal)),
                "нет файла решения — «мимо» А1: " + string.Join(", ", r.Findings.Where(f => f.Verdict == Verdict.Miss).Select(f => f.Key)));
            Assert.False(Layer0.Run(Repo.Root).Findings.Any(f => f.Key.StartsWith("А1:stand/laws.json", StringComparison.Ordinal)), "в настоящем корне решения на месте");
        }
        finally
        {
            if (Directory.Exists(root)) Directory.Delete(root, recursive: true);
        }
    }

    [Test("проверка 30.11: null в списке любого файла — ошибка схемы, а не падение проверок")]
    public static void Null_in_any_list_is_a_schema_error()
    {
        var accepted = Layer0.Run(Repo.ReadBalance, n => n == "accepted" ? "{\"accepted\":[null]}" : Stand(n));
        Assert.Equal(Verdict.Miss, accepted.Findings.FirstOrDefault(f => f.Key.StartsWith("А1:stand/accepted.json", StringComparison.Ordinal))?.Verdict, "accepted.json с null");
        var goods = Layer0.Run(n =>
        {
            if (n != "goods") return Repo.ReadBalance(n);
            var root = JsonNode.Parse(Repo.ReadBalance(n))!;
            root["goods"]!.AsArray().Add(null);
            return root.ToJsonString();
        }, Stand);
        Assert.True(goods.DataBroken, "goods.json с null — стенд красный, а не Т0 с кодом 0");
        Assert.Contains("пустой элемент списка", string.Join(" | ", goods.Findings.Where(f => f.Check == "А1").Select(f => f.Text)), "сказано, что не так");
        var errors = new List<LoadError>();
        BalanceLoader.ReadFile<JsonObject>("x", _ => """{"a":[{"b":[1,{"c":[2,null]}]}]}""", errors);
        Assert.Equal("$.a[0].b[1].c[1]", errors.Single().Path, "путь — до пустого элемента, в глубину");
    }

    [Test("проверка 30.11: упавший шаг проверки (Т0) — стенд красный")]
    public static void Failed_step_breaks_the_stand()
    {
        var f = new List<Finding>();
        Steps.Run(f, "К", "проба", () => throw new InvalidOperationException("подсаженный сбой"));
        Assert.True(new Layer0Result(f, null, "", 0, "2", "0б").DataBroken, "сбой шага — код выхода не 0: стенд не досчитал");
    }
}
