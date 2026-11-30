using System.Text.Json.Nodes;
using System.Text.RegularExpressions;
using Votchina.Tools.Stand;

namespace Votchina.Tests;

/// <summary>
/// Закон 17 «дерево построек» (решение судьи 2026-11-30-закон-дерево-построек): подсадки из решения — каждая ломает одно
/// правило, а два других молчат и загрузчик таблицы пускает; нынешнее дерево проходит все три; правила в коде — слово в
/// слово со словами закона в stand/laws.json (файл судьи под отпечатками).
/// </summary>
public static class TreeLawTests
{
    static string Stand(string name) => File.ReadAllText(Path.Combine(Repo.Root, "stand", name + ".json"));

    static Layer0Result With(Action<JsonArray> patch) => Layer0.Run(n =>
    {
        if (n != "buildings") return Repo.ReadBalance(n);
        var root = JsonNode.Parse(Repo.ReadBalance(n))!;
        patch(root["buildings"]!.AsArray());
        return root.ToJsonString();
    }, Stand);

    static JsonObject Building(JsonArray all, string id) => all.OfType<JsonObject>().First(x => (string?)x["id"] == id);

    /// <summary>Ровно одна находка закона — эта, «мимо»; загрузчик таблицы пустил (нет А1 у buildings.json).</summary>
    static void OnlyRule(Layer0Result r, string key, string what)
    {
        Assert.False(r.Findings.Any(f => f.Key.StartsWith("А1:buildings.json", StringComparison.Ordinal)),
            what + ": загрузчик пускает такое дерево — ловит закон, а не схема: " + string.Join(" | ", r.Findings.Where(f => f.Check == "А1").Select(f => f.Text)));
        var misses = r.Findings.Where(f => f.Check == TreeLaw.Check && f.Verdict == Verdict.Miss).Select(f => f.Key).ToList();
        Assert.Equal(key, string.Join(", ", misses), what + " — одна находка, два других правила молчат");
        Assert.Equal(TreeLaw.Stage, r.Findings.First(f => f.Key == key).Stage, "этап закона — 1: держит ворота этапов 0–2");
    }

    [Probe("закон 17")]
    [Test("закон 17 (а): у родителя не больше трёх детей")]
    public static void Law17_parent_with_four_children() =>
        OnlyRule(With(all => Building(all, "mill")["unlocked_by"] = "woodcutters"), "закон 17:а:woodcutters",
            "у мукомольни родитель — лесорубы: у них четыре ребёнка");

    [Probe("закон 17")]
    [Test("закон 17 (б): без родителя — ровно девять стартовых и торжок")]
    public static void Law17_extra_root() =>
        OnlyRule(With(all => Building(all, "mill").Remove("unlocked_by")), "закон 17:б:лишний:mill", "у мукомольни стёрт родитель — лишний корень");

    [Probe("закон 17")]
    [Test("закон 17 (в): по месту открывает только место, которое обещает честность карты")]
    public static void Law17_bog_opens_a_building() =>
        OnlyRule(With(all => Building(all, "smithy")["unlocked_by"] = "ore_diggers"), "закон 17:в:ore_diggers", "рудокопы «у болота» открывают кузню");

    [Probe("закон 17")]
    [Test("закон 17 (б), по желанию: у торга стёрт родитель — число изб его корнем не делает")]
    public static void Law17_torg_without_parent() =>
        OnlyRule(With(all => Building(all, "torg").Remove("unlocked_by")), "закон 17:б:лишний:torg", "у торга стёрт родитель");

    [Probe("закон 17")]
    [Test("закон 17 (б), по желанию: стартовая постройка получила родителя")]
    public static void Law17_start_building_with_parent() =>
        OnlyRule(With(all => Building(all, "garden")["unlocked_by"] = "foragers"), "закон 17:б:с родителем:garden", "огород под собирателями — корней девять");

    [Test("закон 17: нынешнее дерево проходит все три правила")]
    public static void Law17_real_tree_is_lawful()
    {
        var law = Layer0.Run(Repo.Root).Findings.Where(f => f.Check == TreeLaw.Check).ToList();
        Assert.Equal("закон 17", string.Join(", ", law.Select(f => f.Key)), "одна находка закона — «в норме»: " + string.Join(" | ", law.Select(f => f.Title)));
        Assert.Equal(Verdict.Ok, law[0].Verdict, law[0].Text);
    }

    static readonly Dictionary<int, string> Numerals = new() { [2] = "двух", [3] = "трёх", [4] = "четырёх", [5] = "пяти" };

    [Test("закон 17: правила в коде — слово в слово со словами закона в stand/laws.json")]
    public static void Law17_rules_match_the_judges_words()
    {
        var law = StandDataLoader.Load(Stand).Data!.Laws.Laws.Single(l => l.N == TreeLaw.N);
        Assert.Equal(TreeLaw.Stage, law.Stage, "этап закона");
        Assert.Contains($"не больше {Numerals[TreeLaw.MaxChildren]} построек-детей", law.Text, "(а) предел детей — как в законе");
        string start = law.Words!["стартовые"];
        var roots = Regex.Match(start, @"\(([a-z_]+(?:, [a-z_]+)*)\)").Groups[1].Value.Split(", ").Append(law.Words["торжок"].Split(' ')[0]);
        Assert.Equal(string.Join(" ", roots.Order(StringComparer.Ordinal)), string.Join(" ", TreeLaw.Roots.Order(StringComparer.Ordinal)), "(б) корни — как в законе");
        string place = law.Words["место"];
        int from = place.IndexOf("обещает только", StringComparison.Ordinal);
        Assert.True(from >= 0, "слова закона о месте: " + place);
        string promised = place[from..place.IndexOf(';', from)];
        Assert.Equal(string.Join(" ", TreeLaw.PromisedPlaces), string.Join(" ", Regex.Matches(promised, "«([^»]+)»").Select(m => m.Groups[1].Value)), "(в) обещанные места — как в законе");
        Assert.True(law.Probes.Length <= RepoView.ProbesIn(typeof(TreeLawTests).Assembly)!.GetValueOrDefault(TreeLaw.Check), "тест на каждую подсадку закона");
    }
}
