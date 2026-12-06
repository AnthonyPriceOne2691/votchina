using System.Text.Json.Nodes;
using Votchina.Core;
using Votchina.Tools.Stand;

namespace Votchina.Tests;

/// <summary>
/// Пороги проверок живут в stand/checks.json под судьёй (решение судьи 29.11: пороги в коде можно поменять без него,
/// отпечатки их не видят). Тесты держат, что стенд берёт их из файла: правка файла меняет вердикт,
/// а без файла или с ошибкой в нём стенд красный и строже, но не мягче.
/// </summary>
public static class ThresholdTests
{
    static string Stand(string name) => File.ReadAllText(Path.Combine(Repo.Root, "stand", name + ".json"));

    /// <summary>Слой 0 на настоящих таблицах; patches — правки файлов стенда по имени.</summary>
    static Layer0Result Run(Dictionary<string, Func<JsonNode, JsonNode>> patches, Func<string, string[]?>? readDoc = null) =>
        Layer0.Run(Repo.ReadBalance,
            n => patches.TryGetValue(n, out var p) ? p(JsonNode.Parse(Stand(n))!).ToJsonString() : Stand(n),
            readDoc);

    static Layer0Result Checks(Func<JsonNode, JsonNode> patch, Func<string, string[]?>? readDoc = null) =>
        Run(new() { ["checks"] = patch }, readDoc);

    /// <summary>По ключу; «А1:файл» — первая находка А1 этого файла: у А1 в ключе ещё путь или начало текста.</summary>
    static Finding? Get(Layer0Result r, string key) => r.Findings.FirstOrDefault(f => f.Key == key)
        ?? (key.StartsWith("А1:", StringComparison.Ordinal) ? r.Findings.FirstOrDefault(f => f.Key.StartsWith(key + ":", StringComparison.Ordinal)) : null);

    static JsonObject Band(double? lo, double? hi)
    {
        var o = new JsonObject();
        if (lo is { } l) o["lo"] = l;
        if (hi is { } h) o["hi"] = h;
        return o;
    }

    [Test("решение судьи 29.11: пороги из кода — в файлы")]
    public static void Stand_without_checks_file_is_red_not_soft()
    {
        var r = Layer0.Run(Repo.ReadBalance, n => n == "checks" ? throw new FileNotFoundException("нет файла", n + ".json") : Stand(n));
        Assert.Equal(Verdict.Miss, Get(r, "А1:stand/checks.json")?.Verdict, "нет файла порогов — ошибка схемы");
        Assert.True(r.DataBroken, "без порогов стенд красный");
        Assert.Equal(Stages.Order[^1], r.GateStage, "ворота — на всех этапах: сломанный файл делает стенд строже, а не мягче");
        var seasonal = r.Findings.Where(f => f.Key.StartsWith("Б4:season", StringComparison.Ordinal)).ToList();
        Assert.True(seasonal.Count > 0 && seasonal.All(f => f.Verdict == Verdict.NoNumber), "уровень не прочитан — «нет числа», а не «в норме»");
    }

    [Test]
    public static void Error_in_checks_file_is_a_schema_error()
    {
        Assert.Equal(Verdict.Miss, Get(Checks(root => { root["levels"]!.AsObject().Remove("К3"); return root; }), "А1:stand/checks.json")?.Verdict,
            "уровня нет — ошибка схемы, а не молчание");
        Assert.Equal(Verdict.Miss, Get(Checks(root => { root["levels"]!["К3"] = "в норме"; return root; }), "А1:stand/checks.json")?.Verdict,
            "уровень только «мимо», «на грани» или «справочно»");
        Assert.Equal(Verdict.Miss, Get(Checks(root => { root["stage_gate"]!["gate"] = "2a"; return root; }), "А1:stand/checks.json")?.Verdict,
            "этап латиницей — ошибка, а не ворота на неизвестном этапе");
        Assert.Equal(Verdict.Miss, Get(Checks(root => { root["chain_ratio"]!["norm"] = Band(4, 0.25); return root; }), "А1:stand/checks.json")?.Verdict,
            "полоса задом наперёд — ошибка");
        // проверка ведущего 29.11: порог без числа молча выключал проверку, а не делал стенд строже
        foreach (var (key, field) in new[] { ("one_building", "v"), ("claim_edge", "v"), ("build_hours_per_load", "hi"), ("build_hours_per_load", "lo") })
        {
            var r = Checks(root => { root[key]!.AsObject().Remove(field); return root; });
            Assert.Equal(Verdict.Miss, Get(r, "А1:stand/checks.json")?.Verdict, $"{key} без «{field}» — ошибка схемы");
            Assert.True(r.DataBroken, $"{key} без «{field}» — стенд красный, а не тише");
        }
    }

    [Probe("Т2")]
    [Test]
    public static void T2_band_comes_from_checks_file()
    {
        var r = Checks(root => { root["chain_ratio"]!["norm"] = Band(1000, 2000); root["chain_ratio"]!["edge"] = Band(900, 3000); return root; });
        Assert.Equal(Verdict.Miss, Get(r, "Т2:woodcutters:carpentry")?.Verdict, "соотношение за полосой из файла — мимо");
    }

    [Probe("С3")]
    [Test]
    public static void C3_band_comes_from_checks_file()
    {
        var r = Checks(root => { root["start_food_margin"]!["norm"] = Band(1000, null); root["start_food_margin"]!["edge"] = Band(900, null); return root; });
        Assert.Equal(Verdict.Miss, Get(r, "С3:summer")?.Verdict, "запас меньше нижнего края из файла — мимо");
    }

    [Test]
    public static void Level_comes_from_checks_file()
    {
        static string[]? Doc(string name) => name == "план.md" ? ["- Довольство двора падает от голода."] : [];
        var soft = Layer0.Run(Repo.ReadBalance, Stand, Doc);
        Assert.True(soft.Findings.Any(f => f.Check == "К3" && f.Verdict == Verdict.Edge), "ушедшее слово — «на грани», как записано в файле");
        var hard = Checks(root => { root["levels"]!["К3"] = "мимо"; return root; }, Doc);
        Assert.True(hard.Findings.Any(f => f.Check == "К3" && f.Verdict == Verdict.Miss), "уровень подняли в файле — находка «мимо»");
    }

    [Test("совет судьи 29.11: «на грани» — только если весь промежуток в полосе «на грани»")]
    public static void Target_edge_rule_any_end_or_whole()
    {
        var norm = new Band { Lo = 3, Hi = 5 };
        var edge = new Band { Lo = 2, Hi = 7 };
        Assert.Equal(Verdict.Ok, BandChecks.Judge(3.5, 4.5, norm, edge, EdgeRule.Whole), "целиком в норме");
        Assert.Equal(Verdict.Edge, BandChecks.Judge(4, 6, norm, edge, EdgeRule.Whole), "целиком в полосе «на грани»");
        Assert.Equal(Verdict.Edge, BandChecks.Judge(4, 10, norm, edge, EdgeRule.AnyEnd), "краем: один край в норме — «на грани»");
        Assert.Equal(Verdict.Miss, BandChecks.Judge(4, 10, norm, edge, EdgeRule.Whole), "целиком: второй край за полосой — «мимо»");
        Assert.Equal(Verdict.Miss, BandChecks.Judge(1, 10, norm, edge, EdgeRule.AnyEnd), "оба края за полосой — «мимо» при любом правиле");
        Assert.Equal(BandChecks.Judge(6, 6, norm, edge, EdgeRule.AnyEnd), BandChecks.Judge(6, 6, norm, edge, EdgeRule.Whole), "у точки правила совпадают");
    }

    [Probe("О")]
    [Test]
    public static void Target_edge_rule_comes_from_checks_file()
    {
        // метрику берём из самого ориентира: 29.11 рост перешёл из часов игры в сутки, и тест с зашитой метрикой судил не то
        string paper = (string)JsonNode.Parse(Stand("targets"))!["targets"]!.AsArray().First(x => (string?)x!["id"] == "growth")!["paper"]!;
        var m = Layer0.Run(Repo.Root).Paper!.Metrics[paper];
        Assert.True(m.Hi - m.Lo > 0.1, "рост посчитан промежутком: " + m.Show());
        double mid = (m.Lo + m.Hi) / 2;
        // нижний край расчёта в норме, верхний — за полосой «на грани»
        JsonNode Growth(JsonNode root)
        {
            var g = root["targets"]!.AsArray().First(x => (string?)x!["id"] == "growth")!;
            g["norm"] = Band(m.Lo - 1, mid);
            g["edge"] = Band(m.Lo - 2, mid + (m.Hi - mid) / 2);
            return root;
        }
        JsonNode Rule(JsonNode root, string rule)
        {
            root["target_edge"]!["rule"] = rule;
            return root;
        }
        var anyEnd = Run(new() { ["targets"] = Growth, ["checks"] = root => Rule(root, "краем") });
        var whole = Run(new() { ["targets"] = Growth, ["checks"] = root => Rule(root, "целиком") });
        Assert.Equal(Verdict.Edge, Get(anyEnd, "О:growth")?.Verdict, "«краем»: один край в норме");
        Assert.Equal(Verdict.Miss, Get(whole, "О:growth")?.Verdict, "«целиком»: второй край за полосой");
    }

    [Probe("В")]
    [Test]
    public static void Claim_edge_comes_from_checks_file()
    {
        // шаг по полю — 10,5 клетки в час; подсаженный вывод «12» расходится на 12,5 % при допуске 10 %
        JsonNode Claim(JsonNode root)
        {
            root["claims"]!.AsArray().Add(JsonNode.Parse("""{ "id": "probe-walk", "ref": "проба", "text": "12 клеток в час", "metric": "walk.cells_per_hour", "stage": "1", "lo": 12, "hi": 12, "tol_pct": 10 }"""));
            return root;
        }
        JsonNode Mult(JsonNode root, double v)
        {
            root["claim_edge"]!["v"] = v;
            return root;
        }
        Assert.Equal(Verdict.Edge, Get(Run(new() { ["claims"] = Claim, ["checks"] = root => Mult(root, 2) }), "В:probe-walk")?.Verdict, "до двух допусков — «на грани»");
        Assert.Equal(Verdict.Miss, Get(Run(new() { ["claims"] = Claim, ["checks"] = root => Mult(root, 1) }), "В:probe-walk")?.Verdict, "множитель 1 — дальше допуска сразу «мимо»");
    }

    [Probe("К2")]
    [Test]
    public static void Stage_gate_comes_from_checks_file()
    {
        var gate1 = Checks(root => { root["stage_gate"]!["gate"] = "1"; return root; });
        Assert.Equal("1", gate1.GateStage, "ворота из файла");
        Assert.False(gate1.InGate.Any(f => f.Stage == "2"), "находки этапа 2 за воротами этапа 1");

        JsonNode Question(JsonNode root)
        {
            root["questions"]!.AsArray().Add(JsonNode.Parse("""{ "id": "q-probe", "number": 99, "title": "проба", "text": "проба.", "options": [], "advice": "нет", "decide_by": "0б", "status": "открыт", "ref": "тест" }"""));
            return root;
        }
        JsonNode Current(JsonNode root, string stage)
        {
            root["stage_gate"]!["current"] = stage;
            return root;
        }
        Assert.True(Get(Run(new() { ["questions"] = Question, ["checks"] = root => Current(root, "0а") }), "К2:due:q-probe") is null, "на этапе 0а вопрос «до 0б» ещё не срочный");
        Assert.Equal(Verdict.Miss, Get(Run(new() { ["questions"] = Question, ["checks"] = root => Current(root, "0б") }), "К2:due:q-probe")?.Verdict,
            "проект перешёл на 0б — вопрос «до 0б» держит этап");
        // сводка К2 — целиком, со сверкой сроков и без неё (досмотр forgiven 06.12: формулировку не держал ни один тест)
        var registry = JsonNode.Parse(Stand("questions"))!["questions"]!.AsArray();
        int all = registry.Count + 1, open = registry.Count(x => (string?)x!["status"] != "решён") + 1;
        Assert.Equal($"вопросов {all}, открыто {open}, сроки сверены с этапом 0б",
            Get(Run(new() { ["questions"] = Question, ["checks"] = root => Current(root, "0б") }), "К2")?.Text, "сводка К2: сроки сверены с этапом проекта");
        Assert.Equal($"вопросов {all}, открыто {open}, сроки не сверены — этап проекта не прочитан (stand/checks.json)",
            Get(Run(new() { ["questions"] = Question, ["checks"] = root => { root["stage_gate"]!.AsObject().Remove("current"); return root; } }), "К2")?.Text,
            "сводка К2: этапа проекта нет — сроки не сверены, и сказано почему");
    }

    [Test("решение судьи 29.11: носильщики при занятости 50–80 %, а не 100 %")]
    public static void Carriers_count_with_busy_share()
    {
        Metric Carriers(double lo, double hi) =>
            Run(new() { ["assumptions"] = root => { root["carrier_busy"]!["lo"] = lo; root["carrier_busy"]!["hi"] = hi; return root; } })
                .Paper!.Metrics["haul.carriers_share.city100.summer"];
        double full = Carriers(1, 1).Lo;
        Assert.Near(2 * full, Carriers(0.5, 0.5).Lo, 1e-9, "занят ношами полдня — носильщиков вдвое больше");
        var real = Carriers(0.5, 0.8);
        Assert.Near(full / 0.8, real.Lo, 1e-9, "нижний край — при занятости 80 %");
        Assert.Near(full / 0.5, real.Hi, 1e-9, "верхний край — при занятости 50 %");
    }

    /// <summary>Слой 0 с открытым восстановлением рыбы: Б5 просыпается (рыбаки кормят не хуже хлеба, а предела нет).</summary>
    static Layer0Result FishOpen(Func<JsonNode, JsonNode> checks) => Layer0.Run(
        n => n == "map" ? PatchBalance(n, root =>
        {
            var regen = root["nature"]!["fish_regen"]!.AsObject();
            regen.Remove("v");
            regen["st"] = "открыто";
        }) : Repo.ReadBalance(n),
        n => n == "checks" ? checks(JsonNode.Parse(Stand(n))!).ToJsonString() : Stand(n));

    static string PatchBalance(string name, Action<JsonNode> act)
    {
        var root = JsonNode.Parse(Repo.ReadBalance(name))!;
        act(root);
        return root.ToJsonString();
    }

    [Probe("Б5")]
    [Test("проверка ведущего 29.11: перенос Б5 не держал ни один тест")]
    public static void B5_threshold_and_level_come_from_checks_file()
    {
        var awake = FishOpen(root => root);
        Assert.Equal(Verdict.Edge, Get(awake, "Б5:fishery")?.Verdict, "предел рыбы открыт — рыбаки «решают всё», уровень из файла");
        var high = FishOpen(root => { root["one_building"]!["v"] = 100; return root; });
        Assert.True(Get(high, "Б5:fishery") is null, "порог из файла: кормить в сто раз больше хлеба рыбаки не могут — находки нет");
        var hard = FishOpen(root => { root["levels"]!["Б5"] = "мимо"; return root; });
        Assert.Equal(Verdict.Miss, Get(hard, "Б5:fishery")?.Verdict, "уровень подняли в файле — «мимо»");
    }

    [Probe("Т14")]
    [Test("проверка ведущего 29.11: перенос Т14 не держал ни один тест")]
    public static void T14_band_and_level_come_from_checks_file()
    {
        static List<Finding> T14(Layer0Result r) => r.Findings.Where(f => f.Check == "Т14").ToList();
        var narrow = Checks(root => { root["build_hours_per_load"]!["lo"] = 1000; root["build_hours_per_load"]!["hi"] = 2000; return root; });
        Assert.True(T14(narrow).Count > 0 && T14(narrow).All(f => f.Verdict == Verdict.Info), "полоса из файла, мимо которой все постройки, — находки, уровень «справочно» из файла");
        var wide = Checks(root => { root["build_hours_per_load"]!["lo"] = 0; root["build_hours_per_load"]!["hi"] = 1000; return root; });
        Assert.Equal(0, T14(wide).Count, "полоса из файла, в которую попадают все, — находок нет");
        var hard = Checks(root =>
        {
            root["build_hours_per_load"]!["lo"] = 1000;
            root["build_hours_per_load"]!["hi"] = 2000;
            root["levels"]!["Т14"] = "мимо";
            return root;
        });
        Assert.True(T14(hard).Count > 0 && T14(hard).All(f => f.Verdict == Verdict.Miss), "уровень подняли в файле — «мимо»");
    }

    // ---------- раздел window: пороги самопроверки окна (заявки клиента 30.11) ----------

    /// <summary>Ключи раздела — уговор с окном: оно читает их по имени, и переименование в стенде сломало бы его самопроверку.</summary>
    static readonly string[] WindowKeys = ["p95_m", "max_m", "near_water_max_m", "smoke_inside_m", "pad_m", "gap_slack_m"];

    [Test("заявки клиента 30.11: пороги окна — в stand/checks.json, раздел window; ключи — уговор с окном")]
    public static void Window_thresholds_live_in_the_checks_file()
    {
        var (_, checks, errors) = StandDataLoader.Load(Stand);
        Assert.Equal(0, errors.Count, "файлы стенда читаются: " + string.Join("; ", errors.Select(e => e.Text)));
        var all = checks!.Window.All().ToList();
        Assert.Equal(string.Join(", ", WindowKeys), string.Join(", ", all.Select(w => w.Key)), "ключи — те, что читает окно");
        foreach (var (key, p) in all)
        {
            Assert.Equal("stand.checks.window." + key, p.Path, "путь числа — по ключу файла, как его видит окно");
            Assert.Equal("м", p.Unit, key + ": метры");
            Assert.True(p.V is { } v && v >= Fx.Zero, key + ": число есть и не меньше нуля");
        }
    }

    [Probe("А1")]
    [Test("заявки клиента 30.11: раздел window читается строго — без раздела, ключа, числа или метров стенд красный")]
    public static void Window_section_is_read_strictly()
    {
        static JsonNode Window(JsonNode root, string key, Action<JsonObject> act)
        {
            act(root["window"]![key]!.AsObject());
            return root;
        }
        var cases = new (string What, string Says, Func<JsonNode, JsonNode> Patch)[]
        {
            ("нет раздела", "window", root => { root.AsObject().Remove("window"); return root; }),
            ("нет ключа", "pad_m", root => { root["window"]!.AsObject().Remove("pad_m"); return root; }),
            ("ключ с опечаткой", "лишнее поле «p95»", root => { root["window"]!["p95"] = root["window"]!["p95_m"]!.DeepClone(); return root; }),
            ("нет числа", "window.gap_slack_m", root => Window(root, "gap_slack_m", w => w.Remove("v"))),
            ("сантиметры", "window.p95_m: единица «см», а окно читает метры", root => Window(root, "p95_m", w => { w["unit"] = "см"; w["v"] = 2; })),
            ("миллиметры", "window.smoke_inside_m: единица «мм»", root => Window(root, "smoke_inside_m", w => w["unit"] = "мм")),
            ("меньше нуля", "window.max_m: −0,35 — допуск окна не бывает меньше нуля", root => Window(root, "max_m", w => w["v"] = -0.35)),
        };
        foreach (var (what, says, patch) in cases)
        {
            var r = Checks(patch);
            var a1 = r.Findings.Where(f => f.Key.StartsWith("А1:stand/checks.json", StringComparison.Ordinal)).ToList();
            Assert.True(a1.Count > 0 && a1.All(f => f.Verdict == Verdict.Miss), what + ": «мимо» А1 у stand/checks.json");
            Assert.True(a1.Any(f => f.Text.Contains(says, StringComparison.Ordinal)), $"{what}: сказано, что не так — «{says}»: {string.Join(" | ", a1.Select(f => f.Text))}");
            Assert.True(r.DataBroken, what + ": стенд красный, а не тише");
        }
        var zero = Checks(root => Window(root, "gap_slack_m", w => w["v"] = 0));
        Assert.True(Get(zero, "А1:stand/checks.json") is null, "допуск 0 — строже некуда, но не ошибка: решает судья");
        // обязателен каждый ключ и каждое число: окно ищет их по имени (порча 30.11: необязательный gap_slack_m прошёл бы)
        foreach (string key in WindowKeys)
            foreach (var (what, cut) in new (string, Action<JsonObject>)[] { ("нет ключа", w => w.Remove(key)), ("нет числа", w => w[key]!.AsObject().Remove("v")) })
            {
                var root = JsonNode.Parse(Stand("checks"))!;
                cut(root["window"]!.AsObject());
                var (_, _, errors) = StandDataLoader.Load(n => n == "checks" ? root.ToJsonString() : Stand(n));
                Assert.True(errors.Any(e => (e.Path + " " + e.Text).Contains(key, StringComparison.Ordinal)),
                    $"{key}: {what} — ошибка загрузки с именем ключа: {string.Join(" | ", errors.Select(e => e.Text))}");
            }
    }

    [Test("свежая проверка 29.11: порог 0,125 печатался как «0,12»")]
    public static void Band_shows_the_threshold_exactly()
    {
        Assert.Equal("0,125–8", new Band { Lo = 0.125, Hi = 8 }.Show(), "порог в отчёте — тот же, что в файле");
        Assert.Equal("от 3", new Band { Lo = 3 }.Show(), "целые — без нулей");
    }
}
