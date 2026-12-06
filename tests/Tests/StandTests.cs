using System.Diagnostics;
using System.Text.Json.Nodes;
using Votchina.Core.Balance;
using Votchina.Tools.Stand;

namespace Votchina.Tests;

/// <summary>
/// Стенд проверяют подсаженные ошибки (план, «Правила стенда»): каждой проверке подсовываем нарушение
/// её класса и требуем «мимо». Проверка, которая не краснеет на своей ошибке, ничего не проверяет.
/// </summary>
public static class StandTests
{
    static string Stand(string name) => File.ReadAllText(Path.Combine(Repo.Root, "stand", name + ".json"));

    static Layer0Result Run(string? file = null, Func<JsonNode, JsonNode>? patch = null, string? standFile = null, Func<JsonNode, JsonNode>? standPatch = null)
    {
        static string Apply(string text, Func<JsonNode, JsonNode> p) => p(JsonNode.Parse(text)!).ToJsonString();
        return Layer0.Run(
            n => n == file && patch is not null ? Apply(Repo.ReadBalance(n), patch) : Repo.ReadBalance(n),
            n => n == standFile && standPatch is not null ? Apply(Stand(n), standPatch) : Stand(n));
    }

    static Layer0Result RunText(string file, Func<string, string> patch) =>
        Layer0.Run(n => n == file ? patch(Repo.ReadBalance(n)) : Repo.ReadBalance(n), Stand);

    static Finding? Get(Layer0Result r, string key) => r.Findings.FirstOrDefault(f => f.Key == key);

    /// <summary>Находка А1 по файлу: ключ — файл и путь в нём («А1:people.json:$.…»).</summary>
    static string A1(Layer0Result r, string file) =>
        r.Findings.FirstOrDefault(f => f.Check == "А1" && f.Key.StartsWith($"А1:{file}:", StringComparison.Ordinal))?.Key ?? $"А1:{file}: — нет";

    static void Red(Layer0Result r, string key, string what)
    {
        var f = Get(r, key);
        Assert.True(f is not null, $"{what}: нет находки {key}. Есть: {string.Join(", ", r.Findings.Where(x => x.Verdict == Verdict.Miss).Select(x => x.Key))}");
        Assert.Equal(Verdict.Miss, f!.Verdict, what);
    }

    static JsonNode Building(JsonNode root, string id) =>
        root["buildings"]!.AsArray().First(b => (string?)b!["id"] == id)!;

    // ---------- настоящие таблицы ----------

    [Test]
    public static void Real_tables_run_fast_and_owner_decisions_hold()
    {
        // Время процессора, а не настенные часы: под нагрузкой студии (сборки других сессий) часы гейта плавали,
        // а предел — про счёт слоя 0, а не про очередь к процессору.
        var cpu = Process.GetCurrentProcess().TotalProcessorTime;
        var r = Run();
        double spent = (Process.GetCurrentProcess().TotalProcessorTime - cpu).TotalSeconds;
        Assert.True(spent < 1, $"слой 0 быстрее секунды процессора (вышло {spent:0.00} с)");
        Assert.False(r.DataBroken, "таблицы целы: " + string.Join("; ", r.Findings.Where(x => x.Check is "А1" or "А2" or "А3" or "А4" && x.Verdict == Verdict.Miss).Select(x => x.Text)));
        // Решения владельца 29.11 по находкам слоя 0 не откатываются молча.
        Assert.True(Get(r, "Б2:log") is null, "лесорубы: правило «как в „Войне и мире“ + подсказка» на месте");
        Assert.True(Get(r, "Б2:grain") is null, "семена у поля есть всегда");
        Assert.True(Get(r, "Б3:nosource:famine") is null, "голодную еду в голод набирают собиратели");
        Assert.Equal(Verdict.Accepted, Get(r, "Б3:piles:hides")?.Verdict, "шкуры копятся к торгу — принято владельцем");
        Assert.Equal(Verdict.Ok, Get(r, "В:11-plots-bread-only")?.Verdict, "механика §11 поправлена: 9–10 клиньев");
        Assert.True(r.Paper is not null && r.Paper.Metrics.Count > 50, "бумажная модель посчитала метрики");
    }

    [Test("закон 14")]
    public static void Real_start_builds_woodcutters_and_carpentry() =>
        Assert.Equal(Verdict.Ok, Get(Run(), "С7")?.Verdict, "из стартового запаса ставятся лесорубы и плотницкий двор");

    // ---------- подсадки: А ----------

    [Probe("А1")]
    [Test]
    public static void A1_unknown_field()
    {
        var r = RunText("people", t => t.Replace("\"loss_awake\":", "\"loss_awak\":", StringComparison.Ordinal));
        Red(r, A1(r, "people.json"), "опечатка в поле");
        Assert.True(A1(r, "people.json").StartsWith("А1:people.json:$.", StringComparison.Ordinal) && A1(r, "people.json").EndsWith("loss_awak", StringComparison.Ordinal),
            "в ключе — путь до поля: " + A1(r, "people.json"));
    }

    [Probe("А2")]
    [Test]
    public static void A2_unknown_good_in_cost()
    {
        var r = Run("buildings", root => { Building(root, "house")["cost"]!["clay"] = 3; return root; });
        Red(r, "А2:buildings.house.cost:clay", "цена из товара, которого нет");
        Assert.True(r.DataBroken, "сломанная ссылка красит весь стенд");
    }

    [Probe("А3")]
    [Test]
    public static void A3_unknown_unit()
    {
        var r = Run("people", root => { root["hunger"]!["loss_awake"]!["unit"] = "сыт/час"; return root; });
        Red(r, "А3:unit:people.hunger.loss_awake", "единица не из списка");
    }

    [Probe("А4")]
    [Test]
    public static void A4_workday_longer_than_day()
    {
        var r = Run("time", root => { root["day"]!["work_hours"]!["summer"] = 20; return root; });
        Red(r, "А4:workday.summer", "сон 8 + работа 20 > 24");
    }

    [Probe("А5")]
    [Test]
    public static void A5_building_before_its_worker()
    {
        var r = Run("buildings", root =>
        {
            // без родителя: в дереве построек у хлебни родитель этапа 2, и правило этапов отказало бы раньше А5 (А1)
            var bk = Building(root, "bakery");
            bk["stage"] = "1";
            bk.AsObject().Remove("unlocked_by");
            return root;
        });
        Red(r, "А5:role:bakery:baker", "хлебня на этапе 1, а хлебник — на 2");
    }

    [Probe("А7")]
    [Test]
    public static void A7_missing_number_without_open_mark()
    {
        var r = Run("people", root => { root["hunger"]!["loss_awake"]!.AsObject().Remove("v"); return root; });
        Red(r, "А7:nomark:people.hunger.loss_awake", "числа нет, а пометка «прикидка»");
    }

    // ---------- подсадки: Б ----------

    [Probe("Б1")]
    [Test]
    public static void B1_unbuildable_house()
    {
        var r = Run("buildings", root => { Building(root, "house")["cost"]!["stone"] = 2; return root; });
        Red(r, "Б1:house", "изба из камня, которого нет");
    }

    [Probe("Б2")]
    [Test]
    public static void B2_chain_that_needs_itself()
    {
        var r = Run("buildings", root => { Building(root, "carpentry")["cost"]!["plank"] = 2; return root; });
        Red(r, "Б2:plank", "плотницкий двор стоит тёса, который сам и делает");
    }

    [Test]
    public static void B2_bootstrap_rule_closes_the_hole()
    {
        var bare = Run("start", root => { root["bootstrap"] = new JsonArray(); return root; });
        Assert.Equal(Verdict.Miss, Get(bare, "Б2:log")?.Verdict, "без правила лесорубы — тупик");
        Assert.Equal(Verdict.Miss, Get(bare, "Б2:grain")?.Verdict, "без правила первый сев — тупик");
        var real = Run();
        Assert.True(Get(real, "Б2:log") is null && Get(real, "Б2:grain") is null, "правила выхода из нуля снимают находки");
    }

    [Probe("Б3")]
    [Test]
    public static void B3_good_without_source_and_sink()
    {
        var r = Run("goods", root =>
        {
            root["goods"]!.AsArray().Add(JsonNode.Parse("""{ "id": "amber", "name": "янтарь", "kind": "товар", "unit": "мера", "carry": 1, "stage": "2", "st": "прикидка" }"""));
            return root;
        });
        Red(r, "Б3:nosource:amber", "товар ниоткуда и никуда");
    }

    [Probe("Б3")]
    [Test]
    public static void B3_good_piles_up()
    {
        var r = Run("buildings", root =>
        {
            Building(root, "fishery")["recipes"]![0]!["out"]!["wax"] = 1;
            return root;
        });
        Red(r, "Б3:piles:wax", "воск с этапа 2, а продать — с этапа 4");
    }

    [Probe("Б4")]
    [Test]
    public static void B4_useless_building()
    {
        var r = Run("buildings", root =>
        {
            root["buildings"]!.AsArray().Add(JsonNode.Parse("""{ "id": "shed", "name": "сарай", "size": [2, 2], "cost": { "log": 2 }, "build_hours": 2, "stage": "2", "st": "прикидка" }"""));
            return root;
        });
        Red(r, "Б4:shed", "постройка без дела");
    }

    // ---------- подсадки: С ----------

    [Probe("С7")]
    [Test("закон 14")]
    public static void C7_start_without_logs()
    {
        var r = Run("start", root => { root["stock"]!["goods"]!["log"]!["summer"] = 5; return root; });
        Red(r, "С7:summer", "пять брёвен на старте — тупик");
    }

    [Probe("С1")]
    [Test]
    public static void C1_no_room_at_start()
    {
        var r = Run("start", root => { root["people"]![1]!["n"] = 10; return root; });
        Red(r, "С1", "12 человек в двух избах на 8 мест");
    }

    // ---------- подсадки: ориентиры, выводы, принятое ----------

    [Probe("В")]
    [Test]
    public static void Claim_catches_changed_number()
    {
        var r = Run("people", root => { root["hunger"]!["loss_awake"]!["v"] = 5; return root; });
        Red(r, "В:7.3-summer", "вывод 7.3 разошёлся с новой убылью");
    }

    [Probe("О")]
    [Test]
    public static void Target_catches_slow_growth()
    {
        var r = Run("people", root =>
        {
            root["arrival"]!["interval_hours"]!["lo"] = 48;
            root["arrival"]!["interval_hours"]!["hi"] = 96;
            return root;
        });
        // Пояснение без итоговых чисел: «19–37 часов игры» устарело молча, когда ориентир роста перешёл в сутки (судья, 29.11).
        Red(r, "О:growth", "приход раз в 48–96 ч — сотня жителей далеко за полосой роста");
    }

    [Test]
    public static void Accepted_by_owner_changes_verdict()
    {
        // Подсаженное «мимо» (12 человек в избах на 8 мест), а не настоящая находка: настоящая может сама уйти в норму
        // (29.11: вывод «пахарь ведёт 4–5 клиньев» стал «в норме», когда в расчёт пришла ходьба, и тест потерял опору).
        var r = Run("start", root => { root["people"]![1]!["n"] = 10; return root; }, "accepted", root =>
        {
            root["accepted"]!.AsArray().Add(JsonNode.Parse("""{ "key": "С1", "date": "29.11.2026", "why": "проба" }"""));
            root["accepted"]!.AsArray().Add(JsonNode.Parse("""{ "key": "С1", "date": "29.11.2026", "why": "проба, повтор" }"""));
            return root;
        });
        Assert.Equal(Verdict.Accepted, Get(r, "С1")?.Verdict, "принятое владельцем");
        Assert.Equal(Verdict.Edge, Get(r, "А2:accepted-dup:С1")?.Verdict, "повтор ключа — находка, а не падение (уровень из stand/checks.json)");
    }

    // ---------- подсадки остальных проверок ----------

    [Probe("С6")]
    [Test("закон 12")]
    public static void C6_defeat_on_start()
    {
        var r = Run("people", root => { root["defeat"]!["below"]!["v"] = 10; return root; });
        Red(r, "С6", "поражение при меньше 10 жителях, а на старте семеро");
    }

    [Probe("С3")]
    [Test]
    public static void C3_start_food_runs_out_before_own_food()
    {
        var r = Run("start", root => { root["stock"]!["goods"]!["bread"]!["summer"] = 1; return root; });
        Red(r, "С3:summer", "меры хлеба не хватит до своей еды");
    }

    [Probe("Т0")]
    [Test]
    public static void T0_paper_is_not_computed_on_broken_tables()
    {
        var r = Run("buildings", root => { Building(root, "bakery")["recipes"]![0]!["in"]!["dough"] = 1; return root; });
        Red(r, "Т0:skipped", "бумага по сломанным таблицам");
    }

    [Probe("Т2")]
    [Test]
    public static void T2_chain_ratio_out_of_band()
    {
        var r = Run("buildings", root => { Building(root, "carpentry")["recipes"]![0]!["in"]!["log"] = 30; return root; });
        Red(r, "Т2:woodcutters:carpentry", "плотнику нужно 30 брёвен на две доски");
    }

    [Probe("Т3")]
    [Test]
    public static void T3_food_mix_does_not_sum_to_one()
    {
        var r = Run(standFile: "assumptions", standPatch: root => { root["food_mix_summer"]!["bakery"]!["v"] = 0.9; return root; });
        Red(r, "Т3:mix", "доли еды дают 1,3");
    }

    [Probe("Д1")]
    [Test]
    public static void D1_buying_not_dearer_than_selling()
    {
        var r = Run("trade", root => { root["prices"]!["markup_trusted"]!["v"] = 0; return root; });
        Red(r, "Д1", "покупка не дороже продажи — круг с прибылью");
    }

    // ---------- подсадки: согласованность (К) ----------

    static Layer0Result RunStand(string standFile, Func<JsonNode, JsonNode> patch) => Run(standFile: standFile, standPatch: patch);

    [Probe("К0")]
    [Test]
    public static void K0_registry_that_does_not_parse() =>
        Red(Layer0.Run(Repo.ReadBalance, n => n == "features" ? "{ не json" : Stand(n)), "К0:features", "реестр возможностей испорчен");

    [Probe("К1")]
    [Test]
    public static void K1_building_missing_from_registry()
    {
        var r = Run("buildings", root =>
        {
            root["buildings"]!.AsArray().Add(JsonNode.Parse("""{ "id": "kvasnya", "name": "квасоварня", "size": [2, 2], "cost": { "log": 4 }, "build_hours": 6, "effects": ["условия"], "stage": "3", "st": "прикидка" }"""));
            return root;
        });
        Red(r, "К1:missing:kvasnya", "постройка есть в таблицах, а в реестре возможностей — нет");
    }

    [Probe("К1")]
    [Test]
    public static void K1_stage_differs_from_tables()
    {
        var r = RunStand("features", root =>
        {
            var bakery = root["features"]!.AsArray().First(x => (string?)x!["id"] == "bakery")!;
            bakery["stage"] = "3";
            return root;
        });
        Red(r, "К1:stage:bakery", "этап хлебни в реестре разошёлся с таблицами");
    }

    [Probe("К2")]
    [Test]
    public static void K2_question_due_now_is_open()
    {
        var r = RunStand("questions", root =>
        {
            root["questions"]!.AsArray().Add(JsonNode.Parse("""{ "id": "q-probe", "number": 99, "title": "проба", "text": "проба.", "options": [], "advice": "нет", "decide_by": "0а", "status": "открыт", "ref": "тест" }"""));
            return root;
        });
        Red(r, "К2:due:q-probe", "открытый вопрос со сроком «до этапа 0а»");
    }

    [Test]
    public static void K3_obsolete_word_in_living_doc()
    {
        var r = Layer0.Run(Repo.ReadBalance, Stand,
            name => name == "план.md" ? ["- Довольство двора падает от голода."] : []);
        Assert.True(r.Findings.Any(f => f.Check == "К3" && f.Verdict == Verdict.Edge), "ушедшее слово «довольство» найдено");
        var ok = Layer0.Run(Repo.ReadBalance, Stand,
            name => name == "план.md" ? ["- Вместо довольства — условия жизни избы."] : []);
        Assert.False(ok.Findings.Any(f => f.Check == "К3" && f.Verdict == Verdict.Edge), "объяснение замены — не находка");

        // «Нет», «без», «ушли» рядом со словом — объяснение; «без» при другом слове — не объяснение.
        var neg = Layer0.Run(Repo.ReadBalance, Stand, name => name == "план.md"
            ? ["- **Возраста нет** (29.11): детей, стариков, рождений и старости нет.", "Семей как правила нет.", "Возраст и смена сезонов ушли из оценки.", "Изба без семьи."]
            : []);
        Assert.False(neg.Findings.Any(f => f.Check == "К3" && f.Verdict == Verdict.Edge), "отрицание рядом со словом — не находка");
        var real = Layer0.Run(Repo.ReadBalance, Stand, name => name == "план.md" ? ["| сценарий «семья без лечца» |"] : []);
        Assert.True(real.Findings.Any(f => f.Key.StartsWith("К3:план.md:1:семья", StringComparison.Ordinal)), "«семья без лечца»: «без» относится к лечцу");
    }

    // ---------- свежая проверка стенда 29.11 ----------

    [Probe("А1")]
    [Test("свежая проверка 29.11: повтор поля")]
    public static void A1_duplicate_key_is_an_error()
    {
        var r = RunText("time", t =>
        {
            int at = t.IndexOf("\"summer\":", StringComparison.Ordinal);
            return t[..at] + "\"summer\": 1, " + t[at..];
        });
        Red(r, A1(r, "time.json"), "поле записано дважды — ошибка таблицы, а не тихая подмена");
    }

    [Probe("К0")]
    [Test("свежая проверка 29.11: повтор поля в реестре")]
    public static void K0_duplicate_key_in_registry()
    {
        string dup = "{ \"features\": [], " + Stand("features").TrimStart()[1..];
        Red(Layer0.Run(Repo.ReadBalance, n => n == "features" ? dup : Stand(n)), "К0:features", "повтор поля в реестре — находка, а не падение стенда");
    }

    [Probe("Т0")]
    [Test("свежая проверка 29.11: сбой шага")]
    public static void T0_failing_step_keeps_earlier_findings()
    {
        var f = new List<Finding> { new("А2", "А2:проба", Verdict.Miss, "0а", "найдено до сбоя", "") };
        Steps.Run(f, "А", "проба", () => throw new InvalidOperationException("подсаженный сбой"));
        Assert.Equal(2, f.Count, "найденное до сбоя осталось, сбой — находка");
        Assert.Equal(Verdict.Miss, f[1].Verdict, "сбой шага — «мимо»");
        Assert.True(f[1].Key == "Т0:А:проба", "ключ называет семейство и шаг: " + f[1].Key);
    }

    [Test("свежая проверка 29.11: неизвестный этап")]
    public static void Unknown_stage_is_reported_without_crash()
    {
        var r = Run("buildings", root => { root["buildings"]![0]!["stage"] = "2a"; return root; });
        Assert.True(r.Findings.Any(x => x.Key.StartsWith("А5:unknown", StringComparison.Ordinal) && x.Verdict == Verdict.Miss), "неизвестный этап «2a» (латиница) — находка А5");
        Assert.True(Get(r, "Т0:skipped") is not null, "по сломанным таблицам бумажная модель не считается");
    }

    [Test("проверка ведущего 29.11: число со словом — в нужном падеже")]
    public static void Count_word_agrees()
    {
        foreach (var (n, want) in new (long N, string Want)[]
                 {
                     (0, "0 товаров"), (1, "1 товар"), (2, "2 товара"), (4, "4 товара"), (5, "5 товаров"), (11, "11 товаров"),
                     (12, "12 товаров"), (14, "14 товаров"), (21, "21 товар"), (22, "22 товара"), (25, "25 товаров"), (101, "101 товар"), (111, "111 товаров"),
                 })
            Assert.Equal(want, RuWords.Count(n, "товар", "товара", "товаров"), $"{n}");
    }

    [Test("проверка ведущего 29.11: число со словом в местах вызова — А1 и оба А2")]
    public static void Count_words_at_call_sites()
    {
        string a1 = Get(Run(), "А1")?.Text ?? "";
        Assert.Equal(Layer0.TablesText(BalanceLoader.Files.Length, BalanceLoader.Load(Repo.ReadBalance).Data!.Entries.Count), a1, "А1 в сводке — этим текстом");
        foreach (var (n, want) in new[] { (1, "1 файл, чисел 7"), (2, "2 файла, чисел 7"), (5, "5 файлов, чисел 7"), (21, "21 файл, чисел 7") })
            Assert.Equal(want, Layer0.TablesText(n, 7), $"А1 на {n} файлах");
        foreach (var (n, want) in new[] { (2, "2 раза"), (5, "5 раз"), (21, "21 раз") })
        {
            var acc = Run(standFile: "accepted", standPatch: root =>
            {
                for (int i = 0; i < n; i++)
                    root["accepted"]!.AsArray().Add(JsonNode.Parse("""{ "key": "С1", "date": "29.11.2026", "why": "проба" }"""));
                return root;
            });
            Assert.Equal($"stand/accepted.json: ключ С1 записан {want}", Get(acc, "А2:accepted-dup:С1")?.Title, $"А2, ключ в accepted.json {n} раз");
            var dup = Run("goods", root =>
            {
                var goods = root["goods"]!.AsArray();
                for (int i = 1; i < n; i++) goods.Add(goods[0]!.DeepClone());
                return root;
            });
            Assert.Equal($"id «log» встречается {want}", Get(dup, "А2:dup:товара:log")?.Text, $"А2, id в таблице {n} раз");
        }
    }

    [Probe("А4")]
    [Test("просьба программиста ядра 29.11: нулевой выход рецепта")]
    public static void A4_zero_recipe_output()
    {
        var r = Run("buildings", root => { Building(root, "fishery")["recipes"]![0]!["out"]!["fish"] = 0; return root; });
        Red(r, "А4:amount.buildings.fishery.recipes.fish.out.fish", "рыбаки ловят ноль — ошибка таблицы, а не деление на ноль в бумажной модели");
        Assert.True(r.DataBroken, "нулевой выход красит стенд");
        var neg = Run("start", root => { root["stock"]!["goods"]!["bread"]!["summer"] = -5; return root; });
        Red(neg, "А4:amount.start.stock.goods.bread.summer", "стартовый запас меньше нуля");
    }

    [Probe("А4")]
    [Test("свежая проверка 29.11: каждая ветка А4 — цена, куны, расход, вход рецепта, куны рецепта")]
    public static void A4_every_amount_kind()
    {
        static JsonNode Recipe(JsonNode root, string building, string id) =>
            Building(root, building)["recipes"]!.AsArray().First(r => (string?)r!["id"] == id)!;
        var cases = new (string Key, Func<JsonNode, JsonNode> Patch)[]
        {
            ("А4:amount.buildings.barn.cost.log", root => { Building(root, "barn")["cost"]!["log"] = 0; return root; }),
            ("А4:amount.buildings.cathedral.kuna", root => { Building(root, "cathedral")["kuna"] = -1; return root; }),
            ("А4:amount.buildings.bath.upkeep.firewood", root => { Building(root, "bath")["upkeep"]!["firewood"] = 0; return root; }),
            ("А4:amount.buildings.mill.recipes.flour.in.grain", root => { Recipe(root, "mill", "flour")["in"]!["grain"] = 0; return root; }),
            ("А4:amount.buildings.silversmith.recipes.ingot.kuna", root => { Recipe(root, "silversmith", "ingot")["kuna"] = 0; return root; }),
        };
        foreach (var (key, patch) in cases) Red(Run("buildings", patch), key, "количество не больше нуля");
    }

    [Probe("А4")]
    [Test("свежая проверка 29.11: знак множителя")]
    public static void A4_negative_multiplier()
    {
        var r = Run("people", root => { root["hunger"]!["heavy_mult"]!["v"] = -1.25; return root; });
        Assert.True(r.Findings.Any(x => x.Check == "А4" && x.Verdict == Verdict.Miss && x.Key.Contains("heavy_mult", StringComparison.Ordinal)),
            "отрицательный множитель — ошибка таблицы");
    }

    [Test("свежая проверка 29.11: ориентир без полосы")]
    public static void Target_without_norm_is_no_number()
    {
        var r = RunStand("targets", root =>
        {
            root["targets"]!.AsArray().First(x => (string?)x!["id"] == "growth")!.AsObject().Remove("norm");
            return root;
        });
        Assert.Equal(Verdict.NoNumber, Get(r, "О:growth")?.Verdict, "нет полосы — «нет числа», а не «в норме»");
    }

    [Test("свежая проверка 29.11: наценка открыта")]
    public static void D1_open_markup_is_no_number()
    {
        var r = Run("trade", root =>
        {
            var mk = root["prices"]!["markup"]!.AsObject();
            mk.Remove("v");
            mk["st"] = "открыто";
            return root;
        });
        Assert.Equal(Verdict.NoNumber, Get(r, "Д1")?.Verdict, "открытая наценка — «нет числа», а не «в норме»");
    }

    [Test("решение 29.11: семена у поля есть всегда")]
    public static void First_bread_needs_no_barn_seeds()
    {
        var r = Run("start", root => { root["stock"]!["goods"]!["grain"]!["summer"] = 0; return root; });
        var m = r.Paper!.Metrics["start.first_bread_days.summer"];
        Assert.False(double.IsPositiveInfinity(m.Hi), "без зерна в амбаре первый хлеб всё равно будет: сев не берёт зерно из амбара");
    }

    [Test("свежая проверка 29.11: причина «нет числа»")]
    public static void Missing_number_reason_names_the_number()
    {
        var r = Run("people", root =>
        {
            var d = root["hunger"]!["death_after_hours"]!.AsObject();
            d.Remove("v");
            d["st"] = "открыто";
            return root;
        });
        var o = Get(r, "О:hunger");
        Assert.Equal(Verdict.NoNumber, o?.Verdict, "ориентир «Голод» без срока смерти не посчитать");
        Assert.True(o!.Text.Contains("death_after_hours", StringComparison.Ordinal), "причина называет число: " + o.Text);
    }

    [Test("проверка 02.12 (порча R3): каждая справочная сводка проверки — в строке «проверено», со своим словом")]
    public static void Every_summary_is_in_the_checked_line()
    {
        // слово сводки в строке «проверено»; новая сводка — сюда и в Layer0.Coverage, иначе её счёт не дойдёт до сводки
        var words = new Dictionary<string, string>
        {
            ["К1"] = "реестр возможностей", ["К2"] = "реестр вопросов", ["К3"] = "слова в документах", ["К5"] = "анахронизмы",
            ["К4"] = "таблицы в документах", ["З"] = "законы",
        };
        var r = Layer0.Run(Repo.Root);
        var summaries = r.Findings.Where(f => f.Verdict == Verdict.Info && f.Key == f.Check).ToList();
        Assert.Equal(string.Join(", ", words.Keys.Order(StringComparer.Ordinal)), string.Join(", ", summaries.Select(f => f.Key).Order(StringComparer.Ordinal)),
            "сводки проверок — ровно эти");
        // пункты строки делит «; »: сводка — ровно один пункт, её «; » внутри — «, » (досмотр 06.12: «; этап проекта 0а» у К2
        // читался отдельным пунктом, «; прощено оборотами» у К3 и К5 — не понять, чей)
        var items = r.Coverage.Split("; ");
        foreach (var s in summaries)
            Assert.Equal(1, items.Count(i => i == $"{words[s.Key]}: {s.Text.Replace("; ", ", ", StringComparison.Ordinal)}"),
                $"сводка {s.Key} — в «проверено» целиком и одним пунктом, после своего слова: {r.Coverage}");
        Assert.True(summaries.Any(s => s.Text.Contains("; ", StringComparison.Ordinal)), "на живых данных есть сводка с «; » внутри — проверке есть что ловить");
    }
}
