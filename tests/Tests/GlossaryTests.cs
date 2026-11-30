using System.Text.Json.Nodes;
using Votchina.Tools.Stand;

namespace Votchina.Tests;

/// <summary>
/// К3, слова «вместо» (use_instead_of): шапка словаря обещала строгую проверку, а код смотрел только ушедшие слова
/// (судья 30.11, «словарь — тропы и флажки»). Подсадки — строки живого документа и правки словаря в памяти.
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

    static JsonObject Term(JsonNode root, string id) => root["terms"]!.AsArray().OfType<JsonObject>().First(t => (string?)t["id"] == id);

    [Probe("К3")]
    [Test("судья 30.11: шапка словаря — use_instead_of строго у «решён» и «в документах»")]
    public static void Use_instead_of_is_checked()
    {
        var r = Docs(["- Управление: клик строит, дорога клик–клик, мягкая отмена.", "- Стоящая Мельница опаснее стоящей стройки.", "- Шахтер идёт в забой."]);
        var hits = Instead(r);
        Assert.Equal(Verdict.Edge, hits.FirstOrDefault(f => f.Key == "К3:вместо:план.md:1:дорога клик–клик")?.Verdict,
            "«дорога клик–клик» у «решён» — находка уровня К3; «мягкая отмена» рядом — не отрицание слова");
        Assert.Contains("земляная дорога (решён)", hits.First(f => f.Key.EndsWith(":дорога клик–клик", StringComparison.Ordinal)).Title, "названо, как надо");
        Assert.Equal(Verdict.Edge, hits.FirstOrDefault(f => f.Key == "К3:вместо:план.md:2:мельница")?.Verdict, "«в документах» — тоже строго, без учёта регистра");
        Assert.Equal(Verdict.Edge, hits.FirstOrDefault(f => f.Key == "К3:вместо:план.md:3:шахтёр")?.Verdict, "без учёта ё/е: «шахтер» — это «шахтёр»");
        Assert.Contains("«Шахтер»", hits.First(f => f.Key == "К3:вместо:план.md:3:шахтёр").Title, "в находке — слово как в документе");
        var back = Instead(Docs(["- Ёлка у избы."], root => Term(root, "b_house")["use_instead_of"]!.AsArray().Add("елка")));
        Assert.Equal(Verdict.Edge, back.FirstOrDefault(f => f.Key == "К3:вместо:план.md:1:елка")?.Verdict, "и наоборот: в словаре «е», в документе «ё»");
        Assert.Contains("«вместо» — слов ", r.Findings.First(f => f.Key == "К3").Text, "счёт — в «проверено»");
    }

    [Test("судья 30.11: «вместо» у «предложен» — подсказка, у «открыт» — не проверяется")]
    public static void Use_instead_of_follows_status()
    {
        var hint = Instead(Docs(["- Стенд анимаций крутит любое движение."]));
        Assert.Equal(Verdict.Info, hint.FirstOrDefault(f => f.Key == "К3:вместо:план.md:1:стенд анимаций")?.Verdict, "«предложен» — подсказка, справочно");
        var open = Instead(Docs(["- Стенд анимаций крутит любое движение."], root => Term(root, "smotr_animatsiy")["status"] = "открыт"));
        Assert.True(open.Count == 0, "«открыт» — не проверяется: " + string.Join("; ", open.Select(f => f.Key)));
        var strict = Instead(Docs(["- Стенд анимаций крутит любое движение."], root => Term(root, "smotr_animatsiy")["status"] = "в документах"));
        Assert.Equal(Verdict.Edge, strict.FirstOrDefault()?.Verdict, "тот же термин «в документах» — уже строго");
    }

    [Test("судья 30.11: части названий не запрещаются; законный оборот — ok_phrases")]
    public static void Use_instead_of_spares_names_and_ok_phrases()
    {
        var law = Instead(Docs(["- Законы отделены от ориентиров: закон нарушен — тест красный."]));
        Assert.True(law.Count == 0, "«закон» — сам термин словаря, его «вместо» у ориентира — про смысл: " + string.Join("; ", law.Select(f => f.Key)));

        // «двор» под запретом у одного термина — законен внутри названия другого: «скотный двор»
        var yard = Instead(Docs(["- Скотный двор стоит у реки.", "- Двор пуст."], root => Term(root, "b_house")["use_instead_of"]!.AsArray().Add("двор")));
        Assert.True(yard.All(f => !f.Key.Contains(":1:", StringComparison.Ordinal)), "«двор» внутри «скотный двор» — не находка");
        Assert.Equal(Verdict.Edge, yard.FirstOrDefault(f => f.Key == "К3:вместо:план.md:2:двор")?.Verdict, "«двор» сам по себе — находка");

        var farmer = Instead(Docs(["- Носят сами, как фермер в «ВиМ» носит урожай."]));
        Assert.Equal(Verdict.Edge, farmer.FirstOrDefault(f => f.Key.EndsWith(":фермер", StringComparison.Ordinal))?.Verdict, "строго — и ссылка на «ВиМ» без законного оборота");
        var ok = Instead(Docs(["- Носят сами, как фермер в «ВиМ» носит урожай."], root => Term(root, "r_plowman")["ok_phrases"] = new JsonArray("фермер в «ВиМ»")));
        Assert.True(ok.Count == 0, "законный оборот у термина — не находка: " + string.Join("; ", ok.Select(f => f.Key)));

        var twice = Instead(Docs(["- Монетный двор чеканит."]));
        Assert.Equal(1, twice.Count(f => f.Key.EndsWith(":монетный двор", StringComparison.Ordinal)), "у двух терминов одно слово — одна находка на место");
        Assert.Contains(" или ", twice.First(f => f.Key.EndsWith(":монетный двор", StringComparison.Ordinal)).Title, "названы оба термина");
    }

    [Test("судья 30.11: ушедшие слова — тоже без учёта ё/е, как велит шапка")]
    public static void Obsolete_words_fold_yo()
    {
        var r = Docs(["- Елка у избы."], root => root["obsolete"]!.AsArray().Add(JsonNode.Parse("""{ "word": "ёлка", "replaced_by": "ель", "since": "30.11.2026" }""")));
        Assert.Equal(Verdict.Edge, r.Findings.FirstOrDefault(f => f.Key == "К3:план.md:1:ёлка")?.Verdict, "«елка» — это ушедшая «ёлка»");
        var back = Docs(["- Ёлка у избы."], root => root["obsolete"]!.AsArray().Add(JsonNode.Parse("""{ "word": "елка", "replaced_by": "ель", "since": "30.11.2026" }""")));
        Assert.Equal(Verdict.Edge, back.Findings.FirstOrDefault(f => f.Key == "К3:план.md:1:елка")?.Verdict, "и наоборот: в словаре «е», в документе «ё»");
        Assert.Contains("«Ёлка»", back.Findings.First(f => f.Key == "К3:план.md:1:елка").Title, "в находке — слово как в документе");
    }
}
