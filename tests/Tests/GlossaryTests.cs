using System.Text.Json.Nodes;
using Votchina.Tools.Stand;

namespace Votchina.Tests;

/// <summary>
/// К3 — ушедшие слова и слова «вместо» (use_instead_of) в живых документах, по шапке словаря. Подсадки — свои термины
/// и слова в памяти, а не живые статусы в файле судьи (проверка 30.11: судья ставит «решён» — тест не должен краснеть).
/// </summary>
public static class GlossaryTests
{
    static string Stand(string name) => File.ReadAllText(Path.Combine(Repo.Root, "stand", name + ".json"));

    /// <summary>
    /// Слой 0 на документе-пробе: шапка словаря живая, а термины и ушедшие слова — только свои, на пустых списках
    /// (проверка 30.11: «стоит» у «куны» в живом словаре ронял два теста).
    /// </summary>
    static Layer0Result Docs(string[] plan, Action<JsonNode>? glossary = null, Action<JsonNode>? checks = null) => Layer0.Run(Repo.ReadBalance,
        n =>
        {
            if (n == "checks" && checks is not null)
            {
                var c = JsonNode.Parse(Stand(n))!;
                checks(c);
                return c.ToJsonString();
            }
            if (n != "glossary") return Stand(n);
            var root = JsonNode.Parse(Stand(n))!;
            root["terms"] = new JsonArray();
            root["obsolete"] = new JsonArray();
            root["anachronisms"] = new JsonArray();
            glossary?.Invoke(root);
            return root.ToJsonString();
        },
        name => name == "план.md" ? plan : []);

    static List<Finding> Instead(Layer0Result r) => r.Findings.Where(f => f.Key.StartsWith("К3:вместо:", StringComparison.Ordinal)).ToList();

    static Finding? Get(Layer0Result r, string key) => r.Findings.FirstOrDefault(f => f.Key == key);

    /// <summary>Свой термин в словаре: слово, статус, слова «вместо», законные обороты.</summary>
    static Action<JsonNode> Term(string id, string word, JsonNode? status, string[] avoid, string[]? ok = null) => root =>
    {
        var t = new JsonObject { ["id"] = id, ["word"] = word, ["kind"] = "проба", ["meaning"] = "подсадка", ["status"] = status?.DeepClone(), ["use_instead_of"] = new JsonArray([.. avoid.Select(a => (JsonNode?)a)]) };
        if (ok is not null) t["ok_phrases"] = new JsonArray([.. ok.Select(a => (JsonNode?)a)]);
        root["terms"]!.AsArray().Add(t);
    };

    static Action<JsonNode> Gone(string word, string[]? ok = null, string[]? also = null) => root =>
    {
        var o = new JsonObject { ["word"] = word, ["replaced_by"] = "новое слово-проба", ["since"] = "30.11.2026" };
        if (ok is not null) o["ok_phrases"] = new JsonArray([.. ok.Select(a => (JsonNode?)a)]);
        if (also is not null) o["also"] = new JsonArray([.. also.Select(a => (JsonNode?)a)]);
        root["obsolete"]!.AsArray().Add(o);
    };

    static JsonObject LastTerm(JsonNode root) => root["terms"]!.AsArray().OfType<JsonObject>().Last();

    static Action<JsonNode> All(params Action<JsonNode>[] acts) => root => { foreach (var a in acts) a(root); };

    [Probe("К3")]
    [Test("судья 30.11: шапка словаря — use_instead_of строго у «решён» и «в документах»")]
    public static void Use_instead_of_is_checked()
    {
        var r = Docs(["- Управление: клик строит, кривое-слово, мягкая отмена.", "- Стоящая Второе-Кривое опаснее.", "- Ежик-пробник идёт.", "- Ёлка-пробник стоит."],
            All(Term("p1", "верное-слово", "решён", ["кривое-слово"]), Term("p2", "второе-верное", "в документах", ["второе-кривое"]),
                Term("p3", "ёж-верный", "решён", ["ёжик-пробник"]), Term("p4", "ель-верная", "решён", ["елка-пробник"])));
        var hits = Instead(r);
        Assert.Equal(Verdict.Edge, Get(r, "К3:вместо:план.md:1:кривое-слово")?.Verdict, "«решён» — находка уровня К3; «мягкая отмена» рядом — не отрицание слова");
        Assert.Contains("верное-слово (решён)", Get(r, "К3:вместо:план.md:1:кривое-слово")!.Title, "названо, как надо");
        Assert.Equal(Verdict.Edge, Get(r, "К3:вместо:план.md:2:второе-кривое")?.Verdict, "«в документах» — тоже строго, без учёта регистра");
        Assert.Equal(Verdict.Edge, Get(r, "К3:вместо:план.md:3:ёжик-пробник")?.Verdict, "без учёта ё/е: в документе «е», в словаре «ё»");
        Assert.Contains("«Ежик-пробник»", Get(r, "К3:вместо:план.md:3:ёжик-пробник")!.Title, "в находке — слово как в документе");
        Assert.Equal(Verdict.Edge, Get(r, "К3:вместо:план.md:4:елка-пробник")?.Verdict, "и наоборот: в документе «ё», в словаре «е»");
        Assert.Equal(4, hits.Count, "четыре места: " + string.Join(", ", hits.Select(f => f.Key)));
        Assert.Contains("«вместо» — слов ", r.Findings.First(f => f.Key == "К3").Text, "счёт — в «проверено»");
    }

    [Test("судья 30.11: «предложен» — подсказка, «открыт» — не проверяется, чужой статус — находка, а не тишина")]
    public static void Use_instead_of_follows_status()
    {
        string[] line = ["- Пробный-стенд крутит движение."];
        Assert.Equal(Verdict.Info, Get(Docs(line, Term("q", "пробный-смотр", "предложен", ["пробный-стенд"])), "К3:вместо:план.md:1:пробный-стенд")?.Verdict, "«предложен» — подсказка, справочно");
        Assert.True(Instead(Docs(line, Term("q", "пробный-смотр", "открыт", ["пробный-стенд"]))).Count == 0, "«открыт» — не проверяется");
        foreach (var (status, what) in new (JsonNode?, string)[] { ("решен", "«решен» без ё"), ("Решён", "с большой буквы"), ("решён ", "лишний пробел"), (null, "нет статуса"), (5, "числом") })
        {
            var r = Docs(line, Term("q", "пробный-смотр", status, ["пробный-стенд"]));
            Assert.Equal(Verdict.Miss, Get(r, "К0:glossary:q:status")?.Verdict, what + ": находка К0, а не тихий выход термина из проверки");
            Assert.False(Get(r, "К0:glossary:q:status")!.Title.Contains("«»", StringComparison.Ordinal), what + ": в находке — что записано, а не пустые «»");
        }
        Assert.Contains("статус 5 не из списка", Get(Docs(line, Term("q", "пробный-смотр", 5, ["пробный-стенд"])), "К0:glossary:q:status")!.Title, "статус числом — сырой JSON");
        var str = Docs(line, root =>
        {
            Term("q", "пробный-смотр", "решён", [])(root);
            root["terms"]!.AsArray().OfType<JsonObject>().Last()["use_instead_of"] = "пробный-стенд";
        });
        Assert.Equal(Verdict.Miss, Get(str, "К0:glossary:q:use_instead_of")?.Verdict, "use_instead_of строкой — находка К0");
    }

    [Test("судья 30.11: части названий не запрещаются; граница слова — с обеих сторон")]
    public static void Use_instead_of_spares_names_and_word_parts()
    {
        var law = Instead(Docs(["- Законище-проба нарушено — тест красный."],
            All(Term("z", "законище-проба", "решён", []), Term("o", "ориентир-проба", "решён", ["законище-проба"]))));
        Assert.True(law.Count == 0, "слово — само термин словаря, его «вместо» у другого термина — про смысл: " + string.Join("; ", law.Select(f => f.Key)));

        var yard = Docs(["- Скотный двор-проба стоит у реки.", "- Двор-проба пуст."],
            All(Term("y", "скотный двор-проба", "решён", []), Term("h", "изба-проба", "решён", ["двор-проба"])));
        Assert.True(Instead(yard).All(f => !f.Key.Contains(":1:", StringComparison.Ordinal)), "«двор-проба» внутри «скотный двор-проба» — не находка");
        Assert.Equal(Verdict.Edge, Get(yard, "К3:вместо:план.md:2:двор-проба")?.Verdict, "«двор-проба» сам по себе — находка");

        var parts = Docs(["- Ветропробница крутится.", "- Пробскладчина собрана.", "- Пробница стоит."],
            All(Term("m", "мукомольня-проба", "решён", ["пробница"]), Term("s", "амбар-проба", "решён", ["пробсклад"])));
        Assert.Equal("К3:вместо:план.md:3:пробница", string.Join(", ", Instead(parts).Select(f => f.Key)),
            "внутри «Ветропробница» (граница слева) и «Пробскладчина» (граница справа) — не находка; само слово — находка");

        var twice = Docs(["- Пробный-монетный чеканит."],
            All(Term("a", "плавильня-проба", "решён", ["пробный-монетный"]), Term("b", "серебряник-проба", "в документах", ["пробный-монетный"])));
        Assert.Equal(1, Instead(twice).Count, "у двух терминов одно слово — одна находка на место");
        Assert.Contains(" или ", Instead(twice)[0].Title, "названы оба термина");
    }

    [Test("проверка 30.11: законный оборот у «вместо» прощает только своё место, и без учёта ё/е")]
    public static void Ok_phrases_spare_only_their_place()
    {
        var r = Docs(["- Как кривец-проба в «ВиМ», а кривец-проба у нас — нет.", "- Пробный еж в «ВиМ» бегает."],
            All(Term("f", "пахарище-проба", "решён", ["кривец-проба"], ["кривец-проба в «ВиМ»"]), Term("e", "ёж-проба", "решён", ["пробный ёж"], ["пробный ёж в «ВиМ»"])));
        var hits = Instead(r);
        Assert.Equal("К3:вместо:план.md:1:кривец-проба", string.Join(", ", hits.Select(f => f.Key)), "первое место внутри оборота прощено, второе — нет; оборот с «ё» прощает «е»");
    }

    [Test("проверка 30.11: ушедшие слова — отрицание со «ё» и оборот со «ё» по-прежнему спасают")]
    public static void Obsolete_words_fold_yo_everywhere()
    {
        var neg = Docs(["- Старьё-пробник ушёл из игры."], Gone("старьё-пробник"));
        Assert.True(Get(neg, "К3:план.md:1:старьё-пробник") is null, "«ушёл» рядом — объяснение, и после сведения ё/е тоже");
        var ok = Docs(["- Чадушко-пробёныш в «ВиМ» играет."], Gone("чадушко-пробеныш", ["чадушко-пробеныш в «ВиМ»"]));
        Assert.True(Get(ok, "К3:план.md:1:чадушко-пробеныш") is null, "законный оборот спасает строку и при «ё» в документе");
        var ok2 = Docs(["- Чадушко-пробеныш в «ВиМ» играет."], Gone("чадушко-пробёныш", ["чадушко-пробёныш в «ВиМ»"]));
        Assert.True(Get(ok2, "К3:план.md:1:чадушко-пробёныш") is null, "оборот со «ё» в словаре спасает строку с «е»");
        var plain = Docs(["- Елка-старая у избы."], Gone("ёлка-старая"));
        Assert.Equal(Verdict.Edge, Get(plain, "К3:план.md:1:ёлка-старая")?.Verdict, "«елка» — это ушедшая «ёлка»");
        var back = Docs(["- Ёлка-старица у избы."], Gone("елка-старица"));
        Assert.Contains("«Ёлка-старица»", Get(back, "К3:план.md:1:елка-старица")?.Title ?? "", "и наоборот; в находке — слово как в документе");
    }

    [Test("проверка 30.11: слово и в ушедших, и в «вместо» — одна находка, отметка ушедших действует")]
    public static void Obsolete_and_instead_of_do_not_double()
    {
        var both = All(Gone("доволище-проба"), Term("u", "условия-проба", "решён", ["доволище-проба"]));
        var r = Docs(["- Доволище-проба падает от голода."], both);
        Assert.Equal(Verdict.Edge, Get(r, "К3:план.md:1:доволище-проба")?.Verdict, "ушедшее слово — находка");
        Assert.True(Instead(r).Count == 0, "второй находки «вместо» нет");
        var explained = Docs(["- Доволище-проба убрано из игры."], both);
        Assert.False(explained.Findings.Any(f => f.Check == "К3" && f.Verdict == Verdict.Edge), "законная отметка ушедших («убрано») действует — и «вместо» молчит");
    }

    [Test("проверка 30.11: подсадки не зависят от живого словаря")]
    public static void Probes_do_not_see_the_living_lists() =>
        Assert.True(Instead(Docs(["- Монета звенит, монеты звенят."])).Count == 0, "«монета» — в живом «вместо» у куны, но у подсадок свои списки");

    [Probe("К0")]
    [Test("проверка 30.11: статус в шапке, которого не знает код, — К0, а не тихий выход термина")]
    public static void Status_unknown_to_the_code_is_K0()
    {
        var r = Docs(["- Пробный-стенд крутит движение."], root =>
        {
            root["meta"]!["statuses"]!["отложен"] = "проба: статус, которого код не знает";
            Term("q", "пробный-смотр", "отложен", ["пробный-стенд"])(root);
        });
        Assert.Equal(Verdict.Miss, Get(r, "К0:glossary:meta:statuses:отложен")?.Verdict, "шапка знает статус, код — нет");
        Assert.Equal(Verdict.Miss, Get(r, "К0:glossary:q:status")?.Verdict, "термин с ним — К0, хотя статус и есть в шапке");
        Assert.True(Instead(r).Count == 0, "«вместо» у него не проверяется — и это видно по К0");
        var less = Docs([], root => root["meta"]!["statuses"]!.AsObject().Remove("предложен"));
        Assert.Equal(Verdict.Miss, Get(less, "К0:glossary:meta:statuses:предложен")?.Verdict, "в шапке нет статуса, который знает код, — тоже К0");
        Assert.False(Docs([]).Findings.Any(f => f.Key.StartsWith("К0:glossary", StringComparison.Ordinal)), "живая шапка — ровно статусы кода");
    }

    [Probe("К0")]
    [Test("проверка 30.11: use_instead_of = null, элемент не строка, запись не объект — К0, а не тихий выход")]
    public static void Unreadable_glossary_records_are_K0()
    {
        var r = Docs(["- Проба-кривая стоит."], root =>
        {
            Term("n", "проба-нуль", "решён", [])(root);
            LastTerm(root)["use_instead_of"] = null;
            Term("e", "проба-элемент", "решён", ["проба-кривая"])(root);
            LastTerm(root)["use_instead_of"]!.AsArray().Add(5);
            root["terms"]!.AsArray().Add("строка вместо записи");
            root["obsolete"]!.AsArray().Add(7);
            Gone("старьё-проба")(root);
            root["obsolete"]!.AsArray().OfType<JsonObject>().Last()["also"] = new JsonArray(1);
        });
        Assert.Equal(Verdict.Miss, Get(r, "К0:glossary:n:use_instead_of")?.Verdict, "use_instead_of: null");
        Assert.Equal(Verdict.Miss, Get(r, "К0:glossary:e:use_instead_of")?.Verdict, "элемент не строка");
        Assert.Equal(Verdict.Miss, Get(r, "К0:glossary:terms:3")?.Verdict, "запись terms — не объект");
        Assert.Equal(Verdict.Miss, Get(r, "К0:glossary:obsolete:1")?.Verdict, "запись obsolete — не объект");
        Assert.Equal(Verdict.Miss, Get(r, "К0:glossary:старьё-проба:also")?.Verdict, "also ушедшего — не строки");
        Assert.Equal(Verdict.Edge, Get(r, "К3:вместо:план.md:1:проба-кривая")?.Verdict, "строки из испорченного списка всё равно проверяются");
    }

    [Test("проверка 30.11: «вместо» с ушедшей формой внутри — одна находка, и отметка ушедших действует")]
    public static void Instead_of_phrase_over_an_obsolete_form_does_not_double()
    {
        var both = All(Gone("доволище", also: ["доволища"]), Term("u", "условия-проба", "решён", ["шкала доволища"]));
        var grows = Docs(["- Шкала доволища растёт."], both);
        Assert.Equal("К3:план.md:1:доволище", string.Join(", ", grows.Findings.Where(f => f.Check == "К3" && f.Verdict != Verdict.Info).Select(f => f.Key)),
            "одна находка — ушедшего слова; «вместо» место не судит");
        Assert.False(Docs(["- Шкала доволища убрана."], both).Findings.Any(f => f.Check == "К3" && f.Verdict != Verdict.Info),
            "«убрана» — отметка ушедших: место законно, и «вместо» не обходит её");
    }

    [Test("проверка 30.11: у ушедших слов оборот прощает только своё место; замена рядом — не отметка (шапка)")]
    public static void Obsolete_ok_phrases_spare_only_their_place()
    {
        var r = Docs(["- Чадушко в «ВиМ» играет, а чадушко у нас бегает.", "- Чадушко бегает, и новое слово-проба тоже."], Gone("чадушко", ["чадушко в «ВиМ»"]));
        Assert.Equal("К3:план.md:1:чадушко, К3:план.md:2:чадушко", string.Join(", ", r.Findings.Where(f => f.Key.StartsWith("К3:план", StringComparison.Ordinal)).Select(f => f.Key)),
            "строка 1: место в обороте прощено, второе — нет; строка 2: замена «новое слово-проба» в строке не прощает");
    }

    [Test("проверка 30.11: вложенные слова одного термина — одна находка, длинное слово берёт место")]
    public static void Nested_words_take_one_place()
    {
        var r = Docs(["- Водяная мельница-проба стоит."], Term("w", "мукомольня-проба", "решён", ["мельница-проба", "водяная мельница-проба"]));
        Assert.Equal("К3:вместо:план.md:1:водяная мельница-проба", string.Join(", ", Instead(r).Select(f => f.Key)), "одно место — одна находка, у длинного слова");
        var two = Docs(["- Водяная мельница-проба и мельница-проба."], Term("w", "мукомольня-проба", "решён", ["мельница-проба", "водяная мельница-проба"]));
        Assert.Equal(2, Instead(two).Count, "другое место короткого слова — своя находка");
    }

    [Test("проверка 30.11: граница слова — буква или цифра; неразрывный пробел и стык строк — как пробел")]
    public static void Word_boundaries_underscore_nbsp_and_line_joins()
    {
        var r = Docs(["- В разметке _деньга-проба_ курсивом.", "- Деньги\u00A0на-проба счёт.", "- Шкала", "довольства-проба растёт.", "- Деньга-проба2 — не слово.", "- _Старина-проба_ вернулась."],
            All(Term("k", "куна-проба", "решён", ["деньга-проба", "деньги на-проба", "шкала довольства-проба"]), Gone("старина-проба")));
        Assert.Equal("К3:вместо:план.md:1:деньга-проба, К3:вместо:план.md:2:деньги на-проба, К3:вместо:план.md:3:шкала довольства-проба",
            string.Join(", ", Instead(r).Select(f => f.Key)), "подчёркивание — граница; неразрывный пробел — пробел; оборот на стыке — на первой строке; цифра — часть слова");
        Assert.Contains("«Шкала довольства-проба»", Get(r, "К3:вместо:план.md:3:шкала довольства-проба")!.Title, "в находке — оборот, как в документе, через пробел");
        Assert.Equal(Verdict.Edge, Get(r, "К3:план.md:6:старина-проба")?.Verdict, "ушедшее слово курсивом — находка");
        var nbsp = Docs(["- Шкала уровня-проба растёт."], Term("n", "мера-проба", "решён", ["шкала\u00A0уровня-проба"]));
        Assert.Equal(Verdict.Edge, Get(nbsp, "К3:вместо:план.md:1:шкала\u00A0уровня-проба")?.Verdict, "неразрывный пробел в самом словаре — тоже пробел");
    }

    [Test("проверка 30.11: отметка ушедших — в своей строке; стык строк не приносит её из следующего пункта")]
    public static void Markers_do_not_leak_from_the_next_line() =>
        Assert.Equal(Verdict.Edge, Get(Docs(["- Старина-проба", "- нет, это другое."], Gone("старина-проба")), "К3:план.md:1:старина-проба")?.Verdict,
            "«нет» следующего пункта — не отметка слова в конце строки");

    [Test("проверка 30.11: строгое слово внутри длинной подсказки — строгая находка, а не только подсказка")]
    public static void Strict_word_is_not_hidden_inside_a_hint()
    {
        var r = Docs(["- Стенд-проба анимаций крутится."], All(Term("h", "смотр-проба", "предложен", ["стенд-проба анимаций"]), Term("s", "стан-проба", "решён", ["стенд-проба"])));
        Assert.Equal("К3:вместо:план.md:1:стенд-проба", string.Join(", ", Instead(r).Select(f => f.Key)), "место берёт строгое слово, подсказка с ним не дублируется");
        Assert.Equal(Verdict.Edge, Get(r, "К3:вместо:план.md:1:стенд-проба")?.Verdict, "и это находка уровня К3, а не «справочно»");
    }

    [Test("проверка 30.11: ушедшее слово целиком в следующей строке — находка там, а не на этой")]
    public static void Obsolete_word_on_the_next_line_belongs_there() =>
        Assert.Equal("К3:план.md:2:старина-проба", string.Join(", ", Docs(["- Обычная строка.", "- Старина-проба тут."], Gone("старина-проба")).Findings
            .Where(f => f.Key.StartsWith("К3:план", StringComparison.Ordinal)).Select(f => f.Key)), "стык строк ищет только обороты, начатые на этой строке");

    [Test("проверка 30.11: порчи, что выжили, — строгость у двух терминов, оборот дважды, места по сведённой строке")]
    public static void Strict_twice_and_folded_places()
    {
        var mixed = Docs(["- Пробный-счёт ведут."], All(Term("s1", "строгий-проба", "решён", ["пробный-счёт"]), Term("s2", "мягкий-проба", "предложен", ["пробный-счёт"])));
        Assert.Equal(Verdict.Edge, Get(mixed, "К3:вместо:план.md:1:пробный-счёт")?.Verdict, "строго хоть у одного термина — строго, и порядок терминов не важен");
        var twice = Docs(["- Кривец-проба в «ВиМ» и снова кривец-проба в «ВиМ»."], Term("f", "пахарище-проба", "решён", ["кривец-проба"], ["кривец-проба в «ВиМ»"]));
        Assert.True(Instead(twice).Count == 0, "оборот дважды — прощены оба места: " + string.Join(", ", Instead(twice).Select(f => f.Key)));
        var yo = Docs(["- Пробный ёж в «ВиМ» бегает."], Term("e", "ёж-проба", "решён", ["пробный ёж"], ["пробный еж в «ВиМ»"]));
        Assert.True(Instead(yo).Count == 0, "оборот с «е» прощает место с «ё»: места — по сведённой строке");
    }

    [Test("судья 30.11: отметки ушедших в шапке словаря — те же, что в коде, и каждая действует")]
    public static void Legit_markers_match_the_header()
    {
        var m = JsonNode.Parse(Stand("glossary"))!["meta"]!["matching"]!["legit_markers"]!;
        Assert.Equal(string.Join(" | ", GlossaryChecks.Before), string.Join(" | ", m["before"]!.AsArray().Select(x => (string?)x)), "перед словом — как в шапке");
        Assert.Equal(string.Join(" | ", GlossaryChecks.After), string.Join(" | ", m["after"]!.AsArray().Select(x => (string?)x)), "после слова — как в шапке");
        foreach (string b in GlossaryChecks.Before)
            Assert.False(Docs([$"- Ещё {b} старина-проба осталась."], Gone("старина-проба")).Findings.Any(f => f.Key.StartsWith("К3:план", StringComparison.Ordinal)), $"«{b}» перед словом — отметка");
        foreach (string a in GlossaryChecks.After)
        {
            string form = a.Replace("…", "о", StringComparison.Ordinal);
            Assert.False(Docs([$"- Старина-проба {form}."], Gone("старина-проба")).Findings.Any(f => f.Key.StartsWith("К3:план", StringComparison.Ordinal)), $"«{form}» после слова — отметка «{a}»");
        }
    }

    static Action<JsonNode> Anachron(string word, string[]? also = null, string[]? ok = null, string level = "не было") => root =>
    {
        var o = new JsonObject { ["word"] = word, ["level"] = level, ["why"] = "в эпоху не было — проба", ["ref"] = "проба" };
        if (also is not null) o["also"] = new JsonArray([.. also.Select(a => (JsonNode?)a)]);
        if (ok is not null) o["ok_phrases"] = new JsonArray([.. ok.Select(a => (JsonNode?)a)]);
        root["anachronisms"]!.AsArray().Add(o);
    };

    [Probe("К5")]
    [Test("судья 30.11: анахронизм в живом документе — находка К5, уровень из stand/checks.json")]
    public static void Anachronism_in_a_living_doc_is_a_finding()
    {
        foreach (var (level, want) in new[] { ("мимо", Verdict.Miss), ("на грани", Verdict.Edge), ("справочно", Verdict.Info) })
        {
            var r = Docs(["- Картошка-проба на огороде."], Anachron("картофель-проба", also: ["картошка-проба"]), c => c["levels"]!["К5"] = level);
            var f = Get(r, "К5:план.md:1:картофель-проба");
            Assert.Equal(want, f?.Verdict, $"уровень «{level}» в файле — «{level}» в находке");
            Assert.Contains("«Картошка-проба»", f!.Title, "в находке — слово, как в документе");
            Assert.Contains("не было: в эпоху не было — проба", f.Text, "уровень записи и почему");
        }
        var info = Docs(["- Картошка-проба на огороде."], Anachron("картофель-проба", also: ["картошка-проба"]), c => c["levels"]!["К5"] = "на грани");
        Assert.Contains("слов 1, мест 1", info.Findings.First(f => f.Key == "К5").Text, "счёт — в «проверено»");
    }

    [Test("судья 30.11: анахронизм с отметкой рядом или в законном обороте — не находка, как у ушедших слов")]
    public static void Anachronism_explained_is_quiet()
    {
        var both = All(Anachron("полиция-проба", also: ["полиции-пробы"]), Anachron("томат-проба", ok: ["томат-проба в «ВиМ»"]));
        var r = Docs(["- Вместо полиции-пробы — сотские.", "- Полиции-пробы нет: порядок держат десятские.", "- Томат-проба в «ВиМ» растёт.", "- Полиция-проба пришла.", "- Томат-проба растёт."], both,
            c => c["levels"]!["К5"] = "мимо");
        Assert.Equal("К5:план.md:4:полиция-проба, К5:план.md:5:томат-проба", string.Join(", ", r.Findings.Where(f => f.Check == "К5" && f.Key != "К5").Select(f => f.Key)),
            "«вместо» перед и «нет» после — законно; оборот без отметки — законно только на своём месте; просто слово — находка");
    }

    [Test("судья 30.11: запись анахронизма без слова или не объект — К0, а не тихий выход")]
    public static void Unreadable_anachronism_is_K0()
    {
        var r = Docs([], root =>
        {
            root["anachronisms"]!.AsArray().Add(new JsonObject { ["level"] = "не было" });
            root["anachronisms"]!.AsArray().Add(3);
        }, c => c["levels"]!["К5"] = "мимо");
        Assert.Equal(Verdict.Miss, Get(r, "К0:glossary:anachronisms:1")?.Verdict, "без word");
        Assert.Equal(Verdict.Miss, Get(r, "К0:glossary:anachronisms:2")?.Verdict, "не объект");
    }
}
