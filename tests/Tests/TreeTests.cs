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

    /// <summary>Постройка другого размера: сдвиг двери, обвод и конёк — числа её модели, на другой размер они не ложатся — снять.</summary>
    static void Resize(JsonArray all, string id, JsonArray size)
    {
        var b = Bld(all, id).AsObject();
        b["size"] = size;
        b.Remove("door_offset");
        b.Remove("outline");
        b.Remove("ridge");
    }

    static string Errors(LoadResult r) => string.Join(" ", r.Errors.Select(e => e.Text));

    static string Paths(LoadResult r) => string.Join(" ", r.Errors.Select(e => e.Path));

    /// <summary>Ошибка таблиц — это отказ целиком: данных нет вовсе, а не полу-данные, которые взял бы тот, кто смотрит только .Data.</summary>
    static void Refused(LoadResult r, string what)
    {
        Assert.False(r.Ok, what);
        Assert.True(r.Data is null, $"{what}: при ошибке загрузки данных нет вовсе, а не полу-данные");
    }

    [Probe("таблицы: дерево построек")]
    [Test("дерево построек")]
    public static void Tree_parent_exists_and_has_no_circles()
    {
        var ok = Patched(a => { Bld(a, "mill")["unlocked_by"] = "gumno"; Bld(a, "bakery")["unlocked_by"] = "mill"; });
        Assert.True(ok.Ok, "цепочка гумно → мукомольня → хлебня грузится: " + Errors(ok));
        Assert.Equal("gumno", ok.Data!.BuildingOrThrow("mill").UnlockedBy, "родитель прочитан");
        var missing = Patched(a => Bld(a, "mill")["unlocked_by"] = "watermill");
        Assert.Contains("watermill", Errors(missing), "родителя нет в таблице");
        Refused(missing, "родителя нет");
        var self = Patched(a => Bld(a, "mill")["unlocked_by"] = "mill");
        Assert.Contains(": mill → mill — ", Errors(self), "постройка открывает сама себя — круг из одной");
        Refused(self, "постройка открывает сама себя");
        var circle = Patched(a => { Bld(a, "mill")["unlocked_by"] = "bakery"; Bld(a, "bakery")["unlocked_by"] = "mill"; });
        Assert.Contains("mill → bakery → mill", Errors(circle), "круг из двух — ничто не откроется");
        Assert.Equal(1, circle.Errors.Count, "круг из двух назван один раз, а не каждым членом: " + Errors(circle));
        Refused(circle, "круг из двух");
    }

    [Probe("таблицы: дерево построек")]
    [Test("дерево построек")]
    public static void Circle_of_three_with_a_tail_is_named_once()
    {
        // гумно → мукомольня → хлебня → гумно; плотницкая открывается от мукомольни — ведёт в круг, но сама не в нём
        var r = Patched(a =>
        {
            Bld(a, "gumno")["unlocked_by"] = "mill";
            Bld(a, "mill")["unlocked_by"] = "bakery";
            Bld(a, "bakery")["unlocked_by"] = "gumno";
            Bld(a, "carpentry")["unlocked_by"] = "mill";
        });
        Assert.Equal(1, r.Errors.Count, "круг из трёх — одна ошибка, хвост молчит: " + Errors(r));
        Assert.Contains("gumno → mill → bakery → gumno", Errors(r), "круг назван от первой в файле постройки — гумна");
        Assert.Equal("buildings.gumno.unlocked_by", r.Errors[0].Path, "ошибка — у первой в файле постройки круга");
        Refused(r, "круг из трёх");
        // круг через этапы (мукомольня 2 ↔ собор 8): у мукомольни и круг, и родитель позже — названа одна ошибка, главная
        var cross = Patched(a => { Bld(a, "mill")["unlocked_by"] = "cathedral"; Bld(a, "cathedral")["unlocked_by"] = "mill"; });
        Assert.Equal(1, cross.Errors.Count, "на поле одна ошибка: " + Errors(cross));
        Assert.Contains("mill → cathedral → mill", Errors(cross), "главная — круг");
    }

    [Probe("таблицы: дерево построек")]
    [Test("дерево построек")]
    public static void Parent_is_not_from_a_later_stage()
    {
        var late = Patched(a => Bld(a, "mill")["unlocked_by"] = "cathedral");
        Assert.Contains("этапа 8", Errors(late), "мукомольня этапа 2 от собора этапа 8 — до этапа 8 её не открыть");
        Assert.Contains("buildings.mill.unlocked_by", Paths(late), "ошибка у той, что открывается");
        Refused(late, "родитель позже этапом");
        var next = Patched(a => { Bld(a, "bakery")["stage"] = "2а"; Bld(a, "mill")["unlocked_by"] = "bakery"; });
        Refused(next, "родитель этапа 2а для постройки этапа 2 — тоже позже, на один шаг");
        var same = Patched(a => Bld(a, "bakery")["unlocked_by"] = "mill");
        Assert.True(same.Ok, "родитель того же этапа — можно: " + Errors(same));
        var earlier = Patched(a => Bld(a, "church")["unlocked_by"] = "carpentry");
        Assert.True(earlier.Ok, "родитель раньше этапом — можно: " + Errors(earlier));
        // незнакомый этап (латинская «a») загрузка не сравнивает и не падает: его называет стенд, А5
        var oddParent = Patched(a => { Bld(a, "bakery")["stage"] = "2a"; Bld(a, "mill")["unlocked_by"] = "bakery"; });
        Assert.False(Errors(oddParent).Contains("её открывает", StringComparison.Ordinal), "незнакомый этап родителя не сравнивают: " + Errors(oddParent));
        var oddChild = Patched(a => { Bld(a, "mill")["stage"] = "2b"; Bld(a, "mill")["unlocked_by"] = "gumno"; });
        Assert.False(Errors(oddChild).Contains("её открывает", StringComparison.Ordinal), "незнакомый этап постройки не сравнивают: " + Errors(oddChild));
    }

    [Test("дерево построек")]
    public static void Unknown_place_lists_the_known_ones()
    {
        var r = Patched(a => Bld(a, "carpentry")["place"] = "у реки");
        Assert.False(r.Ok, "«у реки» — такого места нет");
        foreach (string p in Building.KnownPlaces) Assert.Contains($"«{p}»", Errors(r), "в ошибке названы места, что знает ядро");
    }

    [Probe("таблицы: место постройки")]
    [Test("дерево построек: места")]
    public static void Place_by_radius_needs_a_whole_radius()
    {
        Assert.Equal(MapGen.MaxSize, Building.RadiusMax, "предел радиуса — сторона самой большой карты");
        string[] byRadius = [Building.PlaceForest, Building.PlaceStone, Building.PlaceClay];
        Assert.Equal(string.Join(" ", byRadius), string.Join(" ", Building.RadiusPlaces), "в радиусе ищут лес, камень и глину");
        foreach (string place in byRadius)
        {
            var none = Patched(a => Bld(a, "carpentry")["place"] = place);
            Assert.Contains("buildings.carpentry.radius", Paths(none), $"«{place}» без радиуса: искать не в чем");
            Refused(none, $"«{place}» без радиуса");
            foreach (decimal bad in new[] { 0m, -1m, 0.5m, Building.RadiusMax + 1 })
                Refused(Patched(a => { Bld(a, "carpentry")["place"] = place; Bld(a, "carpentry")["radius"] = bad; }), $"«{place}», радиус {bad}");
            foreach (decimal good in new[] { 1m, Building.RadiusMax })
            {
                var r = Patched(a => { Bld(a, "carpentry")["place"] = place; Bld(a, "carpentry")["radius"] = good; });
                Assert.True(r.Ok, $"«{place}», радиус {good} — можно: " + Errors(r));
            }
        }
        // радиус берут целым и у других построек (лесорубы, лечец, церковь — по перепроверке 30.11): дробный — ошибка у любой
        var water = Patched(a => { Bld(a, "carpentry")["place"] = Building.PlaceWater; Bld(a, "carpentry")["radius"] = 2.5m; });
        Refused(water, "«у воды» с радиусом 2,5");
        Assert.Contains("buildings.carpentry.radius", Paths(water), "одна ошибка, на поле радиуса");
        Assert.Equal(1, water.Errors.Count, "на поле — одна ошибка: " + Errors(water));
        Assert.True(Patched(a => { Bld(a, "carpentry")["place"] = Building.PlaceWater; Bld(a, "carpentry")["radius"] = 3; }).Ok, "целый радиус у воды — можно");
    }

    [Probe("таблицы: кусок линии")]
    [Test("дерево построек: тын")]
    public static void Line_is_one_cell_and_not_built_yet()
    {
        Refused(Patched(a => Bld(a, "garden")["line"] = true), "кусок линии 3×3");
        foreach (var size in new[] { new JsonArray(1, 2), new JsonArray(2, 1) })
        {
            string s = size.ToJsonString();
            var r = Patched(a => { Bld(a, "carpentry")["line"] = true; Resize(a, "carpentry", size); });
            Assert.Contains("buildings.carpentry.size", Paths(r), $"кусок линии {s} — не 1×1");
            Refused(r, $"кусок линии {s}");
        }
        var piece = Patched(a => { Bld(a, "carpentry")["line"] = true; Resize(a, "carpentry", new JsonArray(1, 1)); });
        Assert.True(piece.Ok, "кусок линии 1×1 грузится: " + Errors(piece));
        var plain = Patched(a => Resize(a, "carpentry", new JsonArray(1, 1)));
        string cmd = $"build carpentry {12 * 300 + 150} {4 * 300 + 150}";
        Assert.True(New(plain).Submit(cmd).Ok, "то же место без линии годится");
        Assert.Equal("line_not_ready", New(piece).Submit(cmd).Code, "тын ставят ломаной — правило этапа 5, пока честный отказ");
    }

    static Game New(LoadResult r, MapData? map = null)
    {
        Assert.True(r.Ok, Errors(r));
        return Game.New(r.Data!, new Settings(1, 32, Season.Summer), map ?? TestWorld.Map());
    }

    static Game WithPlace(string place, MapData? map = null, decimal radius = 10) =>
        New(Patched(a => { Bld(a, "carpentry")["place"] = place; Bld(a, "carpentry")["radius"] = radius; }), map);

    /// <summary>Плотницкий двор, левый верхний угол — клетка (x, y); размер — из таблиц (3×3), угол — в градусах.</summary>
    static string Carpentry(int x, int y, int angle = 0) => TestWorld.Build("carpentry", x, y, angle);

    [Test("дерево построек: места")]
    public static void New_places_bog_stone_clay_and_not_ready()
    {
        var bog = WithPlace(Building.PlaceBog);
        // под 180°: куча брёвен — слева от входа, на востоке; на болото её не кладут (14.9)
        Assert.True(bog.Submit(Carpentry(4, 26, 180)).Ok, "у болота: клетка (4, 26) граничит с болотом (3, 26)");
        Assert.Equal("not_near_bog", bog.Submit(Carpentry(12, 4)).Code, "в чистом поле — не у болота");

        var stone = WithPlace(Building.PlaceStone);
        Assert.True(stone.Submit(Carpentry(12, 25)).Ok, "у камня: каменистая земля (8–10, 28–31) в радиусе 10");
        Assert.Equal("not_near_stone", stone.Submit(Carpentry(12, 4)).Code, "камня в радиусе нет");

        var m = TestWorld.Map();
        m.ItemLayer[m.Index(15, 4)] = (byte)Item.Clay;
        var clay = WithPlace(Building.PlaceClay, m);
        Assert.True(clay.Submit(Carpentry(12, 4)).Ok, "у глины: глина в (15, 4), за восточной стеной");
        Assert.Equal("not_near_clay", clay.Submit(Carpentry(12, 25)).Code, "глины в радиусе нет");

        Assert.Equal("place_not_ready", WithPlace(Building.PlaceShore).Submit(Carpentry(12, 4)).Code, "пристань — правило этапа 4, пока честный отказ");
        Assert.Equal("place_not_ready", WithPlace(Building.PlaceWall).Submit(Carpentry(12, 4)).Code, "на тыне — правило этапа 6");
    }

    [Test("дерево построек: места")]
    public static void Bog_counts_only_a_shared_side()
    {
        // плотницкая на (12–14, 4–5); одна клетка болота рядом — радиус 10 ей не помогает: правило «граничит стороной»
        foreach (var (x, y, ok, why) in new[] { (15, 4, true, "стороной"), (15, 3, false, "только углом"), (16, 4, false, "через клетку") })
        {
            var m = TestWorld.Map();
            m.LandLayer[m.Index(x, y)] = (byte)Land.Bog;
            var r = WithPlace(Building.PlaceBog, m).Submit(Carpentry(12, 4));
            if (ok) Assert.True(r.Ok, $"болото в ({x}, {y}) — {why}: можно; {r.Text}");
            else Assert.Equal("not_near_bog", r.Code, $"болото в ({x}, {y}) — {why}: не у болота");
        }
    }

    [Test("дерево построек: места")]
    public static void Clay_and_stone_count_within_the_work_radius()
    {
        // плотницкая 3×2 на (12–14, 4–5), середина — (4050, 1500) см; середина клетки (17, 4) — (5250, 1350): до неё 1209 см,
        // чуть больше 4 клеток
        foreach (var (place, item, code) in new[] { (Building.PlaceClay, Item.Clay, "not_near_clay"), (Building.PlaceStone, Item.StoneDeposit, "not_near_stone") })
        {
            foreach (var (radius, ok) in new[] { (10, true), (5, true), (4, false), (3, false) })
            {
                var m = TestWorld.Map();
                m.ItemLayer[m.Index(17, 4)] = (byte)item; // на лугу: генератор кладёт «камень для ломки» и на склоны холмов
                var r = WithPlace(place, m, radius).Submit(Carpentry(12, 4));
                if (ok) Assert.True(r.Ok, $"«{place}», радиус {radius}: {item} в 4 клетках с лишком — можно; {r.Text}");
                else Assert.Equal(code, r.Code, $"«{place}», радиус {radius}: {item} в 4 клетках с лишком — далеко");
            }
        }
    }

    [Test("дерево построек: места")]
    public static void Near_water_needs_fish()
    {
        // под 180°: дверь на север, куча брёвен — на восток, на луг. Под 0° и 270° куча ложится в озеро (она длиннее участка), под
        // 90° вход — в воду (14.5, 14.9; у воды постройку поворачивают, выбор 06.12)
        Assert.True(TestWorld.New().Submit(TestWorld.Build("fishery", 6, 2, 180)).Ok, "рыбаки у озера с рыбой — можно");
        var m = TestWorld.Map();
        m.Waters[0].Fish = Fx.Zero;
        var g = Game.New(TestWorld.B, new Settings(1, 32, Season.Summer), m);
        Assert.Equal("not_near_water", g.Submit(TestWorld.Build("fishery", 6, 2, 180)).Code, "то же место, а в озере рыбы нет — не «у воды»");
        var odd = Patched(a => { Bld(a, "carpentry")["place"] = Building.PlaceWater; Bld(a, "carpentry")["radius"] = 3; });
        Assert.True(New(odd).Submit(Carpentry(6, 2, 180)).Ok, "«у воды» с радиусом: радиус «у воды» не нужен — стройка идёт");
    }

    [Probe("таблицы: дерево построек")]
    [Test("дерево построек")]
    public static void Circle_through_the_whole_table_is_found()
    {
        // круг из всех N построек находится на шаге N − 1 — последнем, что делает обход: шагов на один меньше — и круг
        // не замечен (перепроверка 30.11; порча на шаг меньше ловится этим тестом)
        var r = Patched(a =>
        {
            for (int i = 0; i < a.Count; i++) a[i]!["unlocked_by"] = (string?)a[(i + 1) % a.Count]!["id"];
        });
        Assert.False(r.Ok, "круг через всю таблицу — ошибка");
        Assert.Equal(1, r.Errors.Count(e => e.Text.Contains("круг", StringComparison.Ordinal)), "круг назван один раз: " + Errors(r));
    }

    [Probe("закладка: места")]
    [Test("дерево построек: места")]
    public static void Work_radius_counts_a_cell_exactly_r_away()
    {
        // постройка 3×3 серединой в середине клетки (12, 6); глина ровно в 4 клетках — в радиусе 4, в 5 — уже нет
        foreach (var (x, ok) in new[] { (16, true), (17, false) })
        {
            var t = Patched(a => { var c = Bld(a, "carpentry"); c["place"] = Building.PlaceClay; c["radius"] = 4; c["size"] = new JsonArray(3, 3); });
            Assert.True(t.Ok, Errors(t));
            var m = TestWorld.Map();
            m.ItemLayer[m.Index(x, 6)] = (byte)Item.Clay;
            var g = Game.New(t.Data!, new Settings(1, 32, Season.Summer), m);
            var o = g.Submit("build carpentry 3750 1950");
            if (ok) Assert.True(o.Ok, $"глина в ({x}, 6) — ровно в 4 клетках: " + o.Text);
            else Assert.Equal("not_near_clay", o.Code, $"глина в ({x}, 6) — в 5 клетках: " + o.Text);
        }
    }

    [Test("дерево построек: места")]
    public static void Refusal_says_cells_in_good_russian()
    {
        foreach (var (radius, words) in new[] { (1, "(1 клетка)"), (3, "(3 клетки)"), (4, "(4 клетки)"), (10, "(10 клеток)"), (21, "(21 клетка)") })
        {
            var t = Patched(a => { var c = Bld(a, "carpentry"); c["place"] = Building.PlaceClay; c["radius"] = radius; });
            var o = Game.New(t.Data!, new Settings(1, 32, Season.Summer), TestWorld.Map()).Submit(Carpentry(12, 4));
            Assert.Equal("not_near_clay", o.Code, o.Text);
            Assert.Contains(words, o.Text, $"радиус {radius}");
        }
        Assert.Equal("клеток клетки клетка клеток клеток клетка", string.Join(" ", new long[] { 0, 2, 1, 11, 112, 101 }.Select(n => Ru.Plural(n, "клетка", "клетки", "клеток"))), "склонение");
    }
}
