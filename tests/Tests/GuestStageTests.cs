using System.Text.Json.Nodes;
using Votchina.Tools.Stand;

namespace Votchina.Tests;

/// <summary>
/// Б3, торг с гостями: товар у гостей — с позднейшего из этапов ступени и самого товара (заявка геймдизайнера 30.11).
/// Подсадки — этап товара в памяти: так тесты не зависят от того, какой этап у железа сейчас в данных.
/// </summary>
public static class GuestStageTests
{
    static string Stand(string name) => File.ReadAllText(Path.Combine(Repo.Root, "stand", name + ".json"));

    static Layer0Result GoodStage(string good, string stage) => Layer0.Run(n =>
    {
        if (n != "goods") return Repo.ReadBalance(n);
        var root = JsonNode.Parse(Repo.ReadBalance(n))!;
        root["goods"]!.AsArray().OfType<JsonObject>().First(x => (string?)x["id"] == good)["stage"] = stage;
        return root.ToJsonString();
    }, Stand);

    static Finding? Get(Layer0Result r, string key) => r.Findings.FirstOrDefault(f => f.Key == key);

    [Probe("Б3")]
    [Test("заявка геймдизайнера 30.11: товар этапа 4 у гостей, а дело ему с этапа 6 — по-прежнему «копится»")]
    public static void Early_guest_good_still_piles() =>
        Assert.Equal(Verdict.Miss, Get(GoodStage("iron", "4"), "Б3:piles:iron")?.Verdict, "железо этапа 4: гости везут с 4, кузня берёт с 6");

    [Test("заявка геймдизайнера 30.11: товар позже ступени приходит у гостей со своего этапа — не «копится»")]
    public static void Late_guest_good_comes_with_its_stage()
    {
        var real = Layer0.Run(Repo.ReadBalance, Stand);
        foreach (string g in new[] { "weapon", "armor" })
            Assert.True(Get(real, $"Б3:piles:{g}") is null, $"«{g}» этапа 6 у гостиного двора этапа 4 — приходит с 6, к воинам");
        var iron6 = GoodStage("iron", "6");
        Assert.True(iron6.Findings.Any(f => f.Check == "Б3") && !iron6.Findings.Any(f => f.Key.StartsWith("Т0:", StringComparison.Ordinal)),
            "Б3 досчитан: тишина — не от того, что проверка не шла");
        Assert.True(Get(iron6, "Б3:piles:iron") is null, "железо этапа 6 — у гостей с 6: и со ступеней, и «всегда»");
    }
}
