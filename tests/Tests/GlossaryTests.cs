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

    static Layer0Result Docs(string[] plan, Action<JsonNode>? glossary = null) => Layer0.Run(Repo.ReadBalance,
        n =>
        {
            if (n != "glossary" || glossary is null) return Stand(n);
            var root = JsonNode.Parse(Stand(n))!;
            glossary(root);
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

    static Action<JsonNode> Gone(string word, string[]? ok = null) => root =>
    {
        var o = new JsonObject { ["word"] = word, ["replaced_by"] = "новое слово-проба", ["since"] = "30.11.2026" };
        if (ok is not null) o["ok_phrases"] = new JsonArray([.. ok.Select(a => (JsonNode?)a)]);
        root["obsolete"]!.AsArray().Add(o);
    };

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
        foreach (var (status, what) in new (JsonNode?, string)[] { ("решен", "«решен» без ё"), ("Решён", "с большой буквы"), ("решён ", "лишний пробел"), (null, "нет статуса") })
        {
            var r = Docs(line, Term("q", "пробный-смотр", status, ["пробный-стенд"]));
            Assert.Equal(Verdict.Miss, Get(r, "К0:glossary:q:status")?.Verdict, what + ": находка К0, а не тихий выход термина из проверки");
        }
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
}
