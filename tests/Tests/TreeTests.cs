using System.Text.Json.Nodes;
using Votchina.Core;
using Votchina.Core.Balance;
using Votchina.Core.Maps;
using Votchina.Core.Sim;

namespace Votchina.Tests;

/// <summary>Дерево построек и новые места (заявка геймдизайнера «дерево построек», 30.11).</summary>
public static class TreeTests
{
    /// <summary>Таблицы с правкой построек: patch получает массив построек buildings.json.</summary>
    static LoadResult Patched(Action<JsonArray> patch) => BalanceLoader.Load(n =>
    {
        string text = Repo.ReadBalance(n);
        if (n != "buildings") return text;
        var root = JsonNode.Parse(text)!;
        patch(root["buildings"]!.AsArray());
        return root.ToJsonString();
    });

    static JsonNode Bld(JsonArray all, string id) => all.First(x => (string?)x!["id"] == id)!;

    static string Errors(LoadResult r) => string.Join(" ", r.Errors.Select(e => e.Text));

    [Probe("таблицы: дерево построек")]
    [Test("дерево построек")]
    public static void Tree_parent_exists_and_has_no_circles()
    {
        var ok = Patched(a => { Bld(a, "mill")["unlocked_by"] = "gumno"; Bld(a, "bakery")["unlocked_by"] = "mill"; });
        Assert.True(ok.Ok, "цепочка гумно → мукомольня → хлебня грузится: " + Errors(ok));
        Assert.Equal("gumno", ok.Data!.BuildingOrThrow("mill").UnlockedBy, "родитель прочитан");
        var missing = Patched(a => Bld(a, "mill")["unlocked_by"] = "watermill");
        Assert.Contains("watermill", Errors(missing), "родителя нет в таблице");
        var self = Patched(a => Bld(a, "mill")["unlocked_by"] = "mill");
        Assert.Contains("круг", Errors(self), "постройка открывает сама себя");
        var circle = Patched(a => { Bld(a, "mill")["unlocked_by"] = "bakery"; Bld(a, "bakery")["unlocked_by"] = "mill"; });
        Assert.Contains("mill → bakery → mill", Errors(circle), "круг из двух — ничто не откроется");
    }

    [Test("дерево построек")]
    public static void Unknown_place_lists_the_known_ones()
    {
        var r = Patched(a => Bld(a, "carpentry")["place"] = "у реки");
        Assert.False(r.Ok, "«у реки» — такого места нет");
        foreach (string p in Building.KnownPlaces) Assert.Contains($"«{p}»", Errors(r), "в ошибке названы места, что знает ядро");
    }

    static Game WithPlace(string place, MapData? map = null)
    {
        var r = Patched(a => { Bld(a, "carpentry")["place"] = place; Bld(a, "carpentry")["radius"] = 10; });
        Assert.True(r.Ok, Errors(r));
        return Game.New(r.Data!, new Settings(1, 32, Season.Summer), map ?? TestWorld.Map());
    }

    static string Carpentry(int x, int y) => $"build carpentry {x * 300 + 300} {y * 300 + 300}";

    [Test("дерево построек: места")]
    public static void New_places_bog_stone_clay_and_not_ready()
    {
        var bog = WithPlace(Building.PlaceBog);
        Assert.True(bog.Submit(Carpentry(4, 26)).Ok, "у болота: клетка (4, 26) граничит с болотом (3, 26)");
        Assert.Equal("not_near_bog", bog.Submit(Carpentry(12, 4)).Code, "в чистом поле — не у болота");

        var stone = WithPlace(Building.PlaceStone);
        Assert.True(stone.Submit(Carpentry(12, 25)).Ok, "у камня: каменистая земля (8–10, 28–31) в радиусе 10");
        Assert.Equal("not_near_stone", stone.Submit(Carpentry(12, 4)).Code, "камня в радиусе нет");

        var m = TestWorld.Map();
        m.ItemLayer[m.Index(14, 4)] = (byte)Item.Clay;
        var clay = WithPlace(Building.PlaceClay, m);
        Assert.True(clay.Submit(Carpentry(12, 4)).Ok, "у глины: глина в (14, 4)");
        Assert.Equal("not_near_clay", clay.Submit(Carpentry(12, 25)).Code, "глины в радиусе нет");

        Assert.Equal("place_not_ready", WithPlace(Building.PlaceShore).Submit(Carpentry(12, 4)).Code, "пристань — правило этапа 4, пока честный отказ");
        Assert.Equal("place_not_ready", WithPlace(Building.PlaceWall).Submit(Carpentry(12, 4)).Code, "на тыне — правило этапа 6");
    }
}
