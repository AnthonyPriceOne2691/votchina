using Votchina.Core;
using Votchina.Core.Maps;
using Votchina.Core.Sim;

namespace Votchina.Tests;

/// <summary>
/// Камень для ломки — скала во всю клетку: клетка закрыта, камнетёс бьёт её с соседней, как в «Войне и мире» (решение
/// геймдизайнера 02.12; механика 3.3, 13.5, 14.9). По ней не ходят, на ней не строят, перед дверью ей не место; для
/// достижимости по суше (3.5) она препятствие — это держат тесты честности. Карта — луг 32×32 на высоте 1 м, старт у (24, 24).
/// </summary>
public static class RockTests
{
    static MapData Meadow()
    {
        var m = new MapData(32) { StartX = 24, StartY = 24 };
        Array.Fill(m.Height, (short)100);
        return m;
    }

    static void Rock(MapData m, int x, int y) => m.ItemLayer[m.Index(x, y)] = (byte)Item.StoneDeposit;

    [Probe("путь: скала")]
    [Test("13.7")]
    public static void Walkers_go_round_a_rock_wall_through_its_gap_and_never_onto_a_rock()
    {
        // стена скал по столбцу 10, в ряду 20 — проём или нет. Житель из (5, 5) идёт в (15, 5): прямо — 10 шагов, сквозь
        // скалы не пройти; с проёмом — через (10, 20), без него — не дойти. На саму скалу не встать
        foreach (int gap in new[] { 20, -1 })
        {
            var m = Meadow();
            for (int y = 0; y < 32; y++)
                if (y != gap) Rock(m, 10, y);
            var g = Game.New(TestWorld.B, new Settings(1, 32, Season.Summer), m);
            var r = g.W.Residents[0];
            (r.X, r.Y) = (5, 5);
            Assert.Equal("blocked", g.Submit($"cheat walk {r.Id} 10 4").Code, "на скалу не встать");
            var o = g.Submit($"cheat walk {r.Id} 15 5");
            if (gap < 0)
            {
                Assert.Equal("unreachable", o.Code, "стена скал без проёма — не дойти: " + o.Text);
                continue;
            }
            Assert.True(o.Ok, o.Text);
            if (r.Path.Count == 0) g.Tick();
            Assert.True(r.Path.Contains(m.Index(10, gap)), "путь — через проём (10, 20)");
            Assert.False(r.Path.Any(i => g.W.Map.ItemLayer[i] == (byte)Item.StoneDeposit), "путь ни разу не встаёт на скалу");
        }
    }

    [Probe("путь: скала")]
    [Test("13.7")]
    public static void A_rock_on_ice_is_no_way_in_winter_either()
    {
        // столбец 12 — болото, в ряду 10 — вода: в сезон льда это единственный переход. Житель из (5, 10) идёт в (20, 10): по льду
        // дойдёт; скала на льду — не дойти (генератор её туда не кладёт, но ход решает клетка, а не генератор; так же и закон 15);
        // в сезон без льда вода — не дойти и без скалы
        var ice = Seasons.All.First(s => TestWorld.B.Seasons.Roads.RiverIce[s].Raw > 0);
        var open = Seasons.All.First(s => TestWorld.B.Seasons.Roads.RiverIce[s].Raw == 0);
        foreach (var (season, rock, code) in new[] { (ice, false, "ok"), (ice, true, "unreachable"), (open, false, "unreachable") })
        {
            var m = Meadow();
            for (int y = 0; y < 32; y++) m.LandLayer[m.Index(12, y)] = (byte)Land.Bog;
            m.LandLayer[m.Index(12, 10)] = (byte)Land.Water;
            if (rock) Rock(m, 12, 10);
            var g = Game.New(TestWorld.B, new Settings(1, 32, season), m);
            var r = g.W.Residents[0];
            (r.X, r.Y) = (5, 10);
            var o = g.Submit($"cheat walk {r.Id} 20 10");
            Assert.Equal(code, o.Code, $"{season}, скала на льду — {(rock ? "есть" : "нет")}: {o.Text}");
            if (!o.Ok) continue;
            if (r.Path.Count == 0) g.Tick();
            Assert.True(r.Path.Contains(m.Index(12, 10)), "путь — по льду через (12, 10)");
        }
    }

    [Probe("закладка: опора")]
    [Test("14.9")]
    public static void No_building_on_a_rock_nor_a_porch_and_a_rock_beside_the_walls_is_fine()
    {
        // изба в клетках 8–9 × 8–9 под 0°, дверь на юг, вход — (8, 10); обвод избы — настоящий: рамка стен на 0,41 м за участком
        // с боков и на 0,51 м спереди и сзади, крыльцо — в клетках 8–9 ряда 10, кучи брёвен — по бокам. Скала во всю клетку: от
        // постройки на неё не заходит ничто глубже 1 мм — ни участок, ни стены, ни крыльцо, ни куча (решение геймдизайнера 06.12),
        // а через клетку от рамки скала не мешает
        foreach (var (x, y, code, what) in new[]
        {
            (9, 9, "rock", "скала в участке"),
            (9, 10, "rock", "скала перед участком, под крыльцом"),
            (10, 9, "rock", "скала сбоку: на неё заходят стены и куча брёвен"),
            (9, 7, "rock", "скала сзади: на неё заходят стены"),
            (10, 7, "rock", "скала в углу: стены заходят и на неё"),
            (11, 9, "ok", "скала через клетку сбоку"),
            (9, 6, "ok", "скала через клетку сзади"),
        })
        {
            var m = Meadow();
            Rock(m, x, y);
            var o = Game.New(TestWorld.B, new Settings(1, 32, Season.Summer), m).Submit("build house 2700 2700");
            Assert.Equal(code, o.Code, $"{what}, клетка ({x}, {y}): {o.Text}");
            if (code == "rock") Assert.Contains("скала", o.Text, "отказ называет скалу");
        }
        // без обвода в таблицах передней полосы нет — скала на клетке входа ловится проверкой входа (дверь посередине: (9, 10))
        var plain = Meadow();
        Rock(plain, 9, 10);
        var e = Game.New(TestWorld.Gap3, new Settings(1, 32, Season.Summer), plain).Submit("build house 2700 2700");
        Assert.Equal("entry_blocked", e.Code, "скала на клетке входа: " + e.Text);
    }
}
