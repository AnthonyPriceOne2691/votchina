using System.Text.Json.Nodes;
using Votchina.Tools.Stand;

namespace Votchina.Tests;

/// <summary>
/// Слова действий построек (DataChecks.Effects, проверка А2): постройка без товара держится на действии (Б4),
/// а незнакомое слово — ошибка таблицы. Заявка геймдизайнера 30.11 — шесть слов для построек без товара.
/// </summary>
public static class EffectsTests
{
    static string Stand(string name) => File.ReadAllText(Path.Combine(Repo.Root, "stand", name + ".json"));

    static Layer0Result WithEffect(string word) => Layer0.Run(n =>
    {
        if (n != "buildings") return Repo.ReadBalance(n);
        var root = JsonNode.Parse(Repo.ReadBalance(n))!;
        var bl = root["buildings"]!.AsArray().OfType<JsonObject>().First(x => (string?)x["id"] == "bath");
        bl["effects"] = new JsonArray(((JsonArray?)bl["effects"] ?? []).Select(e => (JsonNode?)(string?)e).Append(word).ToArray());
        return root.ToJsonString();
    }, Stand);

    [Probe("А2")]
    [Test("заявка геймдизайнера 30.11: слова действий новых построек; незнакомое слово — «мимо»")]
    public static void Effect_words_are_checked()
    {
        foreach (string word in new[] { "ладьи", "порядок", "тушение", "оборона", "снаряжение", "дружина" })
        {
            var r = WithEffect(word);
            var bad = r.Findings.Where(f => f.Key.StartsWith("А2:effect:", StringComparison.Ordinal)).Select(f => f.Key).ToList();
            Assert.True(bad.Count == 0, $"«{word}» — слово из заявки, не ошибка: {string.Join(", ", bad)}");
        }
        var unknown = WithEffect("дозор");
        Assert.Equal(Verdict.Miss, unknown.Findings.FirstOrDefault(f => f.Key == "А2:effect:bath:дозор")?.Verdict, "незнакомое слово действия — ошибка таблицы");
        Assert.True(unknown.DataBroken, "незнакомое слово красит стенд, как любая сломанная ссылка");
    }
}
