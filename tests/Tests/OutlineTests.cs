using System.Text.Json.Nodes;
using Votchina.Core;
using Votchina.Core.Balance;
using Votchina.Core.Maps;
using Votchina.Core.Sim;

namespace Votchina.Tests;

/// <summary>
/// Обвод основания (физика, производство §16; механика §12, 14.9; решение геймдизайнера 02.12). Опора — участок; перед ним,
/// под передней полосой обвода, — суша; концам брёвен сбоку, сзади и на передних углах опора не нужна. Клетка занята, если её
/// середина ближе 0,3 м к обводу; ход между соседними клетками закрыт, если отрезок между серединами проходит ближе 0,3 м;
/// перепад — по кольцу вокруг обвода. Таблицы — настоящие, обвод избы тест задаёт сам: тесты держат правила, а не числа
/// техарта. Карта — луг 32×32 на высоте 1 м, старт у (24, 24); изба — в клетках 8–9 × 8–9, середина (2700, 2700) см,
/// дверь на юг в 0,9 м западнее середины: клетка входа — (8, 10).
/// </summary>
public static class OutlineTests
{
    static MapData Meadow()
    {
        var m = new MapData(32) { StartX = 24, StartY = 24 };
        Array.Fill(m.Height, (short)100);
        return m;
    }

    static void Set(MapData m, int x, int y, Land land)
    {
        int i = m.Index(x, y);
        m.LandLayer[i] = (byte)land;
        if (land == Land.Water) m.Height[i] = -150;
    }

    /// <summary>Настоящие таблицы, у избы — свой обвод: куски [x0, x1, z0, z1] в метрах, оси как в buildings.json.</summary>
    static BalanceData House(params double[][] parts) => TestWorld.Patched("buildings", root =>
    {
        var house = root["buildings"]!.AsArray().First(x => (string?)x!["id"] == "house")!.AsObject();
        house["outline"] = new JsonArray([.. parts.Select(p => (JsonNode)new JsonObject { ["x"] = new JsonArray(p[0], p[1]), ["z"] = new JsonArray(p[2], p[3]) })]);
    });

    /// <summary>Стены ±3,40 м — на 0,40 за участком 6 × 6 со всех сторон, как у сруба с концами брёвен.</summary>
    static readonly BalanceData Walls = House([-3.40, 3.40, -3.40, 3.40]);

    static Game Fresh(BalanceData b, MapData m) => Game.New(b, new Settings(1, 32, Season.Summer), m);

    [Probe("закладка: опора")]
    [Test("14.9")]
    public static void Front_of_the_plot_needs_ground_and_log_ends_aside_do_not()
    {
        // под 0° перед — юг: полоса обвода 0,40 м перед участком, в его ширину, — клетки (8, 10) и (9, 10). Под 90° перед —
        // запад: полоса — клетки (7, 8) и (7, 9), вход — (7, 8)
        foreach (var (angle, x, y, land, code, what) in new (int, int, int, Land, string, string)[]
        {
            (0, 9, 10, Land.Water, "water", "вода перед участком"),
            (0, 9, 10, Land.Bog, "bog", "болото перед участком"),
            (0, 9, 10, Land.Stone, "ok", "каменистая земля перед участком — суша"),
            (0, 10, 10, Land.Water, "ok", "вода у переднего угла, за шириной участка, — там только концы брёвен"),
            (0, 10, 9, Land.Water, "ok", "вода сбоку под концами брёвен"),
            (0, 9, 7, Land.Water, "ok", "вода сзади под концами брёвен"),
            (0, 9, 9, Land.Water, "water", "вода в участке"),
            (90, 7, 9, Land.Water, "water", "под 90°: вода перед участком"),
            (90, 7, 10, Land.Water, "ok", "под 90°: вода у переднего угла"),
            (90, 10, 9, Land.Water, "ok", "под 90°: вода сзади"),
        })
        {
            var m = Meadow();
            Set(m, x, y, land);
            var o = Fresh(Walls, m).Submit(angle == 0 ? "build house 2700 2700" : $"build house 2700 2700 {angle}");
            Assert.Equal(code, o.Code, $"{what}, клетка ({x}, {y}): {o.Text}");
            if (code != "ok" && (x, y) != (9, 9)) Assert.Contains("перед постройкой", o.Text, "отказ называет место перед постройкой");
        }
    }

    [Probe("закладка: обвод занимает")]
    [Test("§12")]
    public static void Cell_is_taken_when_its_middle_is_within_a_body_of_the_outline()
    {
        // середины ряда 10 — в 4,50 м перед серединой избы. Стена до 4,20 — в 0,30 м от них: тело проходит, клетки свободны;
        // до 4,21 — в 0,29: заняты (производство §16: тело — около 0,3 м). По пяти точкам участка их не видно: он кончается в 3 м
        foreach (var (front, taken) in new[] { (4.20, false), (4.21, true) })
        {
            var g = Fresh(House([-3.40, 3.40, -3.40, front]), Meadow());
            var o = g.Submit("build house 2700 2700");
            Assert.True(o.Ok, o.Text);
            var b = g.FindBuilding(o.Id)!;
            var map = g.W.Map;
            Assert.Equal(taken, b.Covers(map.Index(8, 10)), $"стена до {front} м: клетка (8, 10)");
            Assert.Equal(taken, b.Covers(map.Index(9, 10)), $"стена до {front} м: клетка (9, 10)");
            Assert.False(b.Covers(map.Index(9, 11)), "ряд 11 — в 3 м от стены: свободен");
            Assert.Equal(taken ? (8, 11) : (8, 10), b.Entry, "вход — первая свободная клетка перед дверью");
        }
    }

    [Probe("путь: закрытый ход")]
    [Test("§12")]
    public static void Step_between_two_free_cells_is_shut_where_a_fence_runs_between_them()
    {
        // от восточной стены — изгородь 0,2 м шириной до x = 4,20 или 4,21 м. Шаг (10, 8) → (10, 9) идёт по x = 3150 см: до конца
        // изгороди в 3120 — 0,30 м, ход открыт; до 3121 — 0,29, закрыт. Обе клетки свободны — середины в 1,4 м от изгороди.
        // Прочие закрытые ходы — наискось через углы сруба — у обеих изгородей одни и те же
        var shuts = new Dictionary<bool, int[]>();
        int a = 0, c = 0;
        foreach (var (end, shut) in new[] { (4.20, false), (4.21, true) })
        {
            var g = Fresh(House([-3.40, 3.40, -3.40, 3.40], [3.40, end, -0.10, 0.10]), Meadow());
            var o = g.Submit("build house 2700 2700");
            Assert.True(o.Ok, o.Text);
            var b = g.FindBuilding(o.Id)!;
            var map = g.W.Map;
            (a, c) = (map.Index(10, 8), map.Index(10, 9));
            Assert.False(b.Covers(a) || b.Covers(c), "клетки по обе стороны изгороди свободны");
            shuts[shut] = b.Shut;
            // путь: житель с севера идёт на юг по столбцу 10 — сквозь изгородь не шагнёт
            var r = g.W.Residents[0];
            (r.X, r.Y) = (10, 6);
            var w = g.Submit($"cheat walk {r.Id} 10 11");
            Assert.True(w.Ok, w.Text);
            if (r.Path.Count == 0) g.Tick();
            bool through = r.Path.Zip(r.Path.Skip(1)).Any(p => (p.First, p.Second) == (a, c));
            Assert.Equal(!shut, through, $"изгородь до {end} м: путь {string.Join(" ", r.Path.Select(i => $"({i % map.Size}, {i / map.Size})"))}");
        }
        var added = shuts[true].Except(shuts[false]).ToList();
        Assert.True(shuts[false].All(shuts[true].Contains) && added.Count == 2 && added.Select(code => code >> 3).Order().SequenceEqual([a, c]),
            "изгородь до 4,21 м закрыла ровно ход (10, 8) ↔ (10, 9), в обе стороны: прибавилось "
            + string.Join(", ", added.Select(code => $"({(code >> 3) % 32}, {(code >> 3) / 32}) №{code & 7}")));
    }

    [Probe("закладка: опора")]
    [Test("14.9")]
    public static void Slope_ring_follows_the_outline_beyond_the_plot()
    {
        // перепад — по кольцу вокруг обвода, а не участка: клетки 7–10 ряда 11 (середины в 7,5 м перед серединой избы) на 1,5 м
        // ниже. Стена до 4,50 — ряд в 3 м от неё, в кольце: перепад 1,5 м; до 4,49 — в 3,01, вне кольца
        foreach (var (front, code) in new[] { (4.50, "slope"), (4.49, "ok") })
        {
            var m = Meadow();
            for (int x = 7; x <= 10; x++) m.Height[m.Index(x, 11)] = 100 - 150;
            var o = Fresh(House([-3.40, 3.40, -3.40, front]), m).Submit("build house 2700 2700");
            Assert.Equal(code, o.Code, $"стена до {front} м: {o.Text}");
        }
    }
}
