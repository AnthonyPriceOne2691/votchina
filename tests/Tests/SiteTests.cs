using System.Text.Json.Nodes;
using Votchina.Core;
using Votchina.Core.Balance;
using Votchina.Core.Maps;
using Votchina.Core.Sim;

namespace Votchina.Tests;

/// <summary>
/// Закладка по находкам проверки core/angles 30.11: край 3 м, перепад высот, вход под любым углом, чужой вход,
/// синусы, клетки и зазор, загрузка, путь без амбара и по льду. Карта — тестовая 32×32 (<see cref="TestWorld"/>);
/// таблицы — с прежней полосой gap 3 (<see cref="TestWorld.Gap3"/>): клетки и сантиметры тестов посчитаны под неё.
/// </summary>
public static class SiteTests
{
    const int Cell = 300;

    /// <summary>Пять точек клетки: середина и четыре на полпути к углам, ± четверть клетки (механика 14.5).</summary>
    static readonly (int Dx, int Dy)[] Points = [(0, 0), (-75, -75), (75, -75), (-75, 75), (75, 75)];

    static Game Fresh(MapData? map = null, Season season = Season.Summer) =>
        Game.New(TestWorld.Gap3, new Settings(1, 32, season), map ?? TestWorld.Map());

    [Probe("закладка: край карты")]
    [Test("14.9")]
    public static void Edge_is_3_m_from_the_wall_on_every_side()
    {
        // изба 2×2 (6 × 6 м): стена в 300 см от края — можно, в 299 — нельзя (заявка «пни и край карты», 30.11)
        int far = 32 * Cell;
        var m = TestWorld.Map();
        for (int y = 10; y <= 16; y++)
            for (int x = 26; x <= 31; x++)
            {
                m.LandLayer[m.Index(x, y)] = (byte)Land.Meadow;
                m.TreeLayer[m.Index(x, y)] = 0;
            }
        foreach (var (cmd, ok, what) in new[]
        {
            ("build house 600 3900", true, "запад, 300 см"), ("build house 599 3900", false, "запад, 299 см"),
            ($"build house {far - 600} 3900", true, "восток, 300 см"), ($"build house {far - 599} 3900", false, "восток, 299 см"),
            ("build house 4500 600", true, "север, 300 см"), ("build house 4500 599", false, "север, 299 см"),
            ($"build house 4500 {far - 600}", true, "юг, 300 см"), ($"build house 4500 {far - 599}", false, "юг, 299 см"),
            // амбар 3×4 под 90°: к западу торцом, до стены — половина длины, 6 м
            ("build barn 900 3900 90", true, "амбар под 90°: к западу торцом, 300 см"), ("build barn 899 3900 90", false, "амбар под 90°, 299 см"),
            // под 45°: раздутая на 1,5 м изба касается карты, ужатой на 1,5 м, при x = 787; раздутая на все 3 м — только с 849
            ("build house 787 4800 45", true, "изба под 45°, 787"), ("build house 786 4800 45", false, "изба под 45°, 786"),
        })
        {
            var g = Fresh(m);
            string before = g.Hash();
            var o = g.Submit(cmd);
            if (ok) Assert.True(o.Ok, what + ": " + o.Text);
            else
            {
                Assert.Equal("edge", o.Code, what + ": " + o.Text);
                Assert.Contains("3 м", o.Text, "текст отказа — те же 3 м");
                Assert.Equal(before, g.Hash(), "отказ ничего не меняет");
            }
        }
    }

    /// <summary>
    /// Насколько модели техарта выходят за свой участок из таблицы сбоку и сзади, м: готовая постройка (box_built_m из
    /// game/art/models/bld_*_stages.json, оси door_offset: x вбок, +z — перед) против половины размера участка. Спереди —
    /// крыльцо и вход, их держит полоса перед дверью. Строка на каждую модель, где вынос больше limit.
    /// </summary>
    static List<string> Overhangs(BalanceData b, double limit)
    {
        var over = new List<string>();
        foreach (string file in Directory.GetFiles(Path.Combine(Repo.Root, "game", "art", "models"), "bld_*_stages.json").Order(StringComparer.Ordinal))
        {
            string stem = Path.GetFileName(file)["bld_".Length..^"_stages.json".Length]; // barn_s1, izba_s2
            string name = stem[..stem.LastIndexOf("_s", StringComparison.Ordinal)];
            string id = name == "izba" ? "house" : name;
            var box = JsonNode.Parse(File.ReadAllText(file))!["footprint"]!["box_built_m"]!;
            var def = b.BuildingOrThrow(id);
            double halfX = def.Size[0] * 1.5, halfZ = def.Size[1] * 1.5; // клетка — 3 м
            foreach (var (side, v, half) in new[] { ("-x", (double)box["-x"]!, halfX), ("+x", (double)box["+x"]!, halfX), ("-z", (double)box["-z"]!, halfZ) })
                if (v - half > limit)
                    over.Add($"{Path.GetFileName(file)}: {id} {def.Size[0]}×{def.Size[1]}, {side} {v:0.00} м — за участком {v - half:0.00} м");
        }
        return over;
    }

    [Probe("постройки: модель в участке")]
    [Test("§12")]
    public static void Every_model_sits_in_its_plot_with_room_for_a_load_between_neighbours()
    {
        // заявка «размеры по физике» (п. 6, 30.11): сбоку и сзади модель выходит за участок не больше чем на (зазор между
        // участками − проход с ношей) / 2 = (2 × side_margin − 0,8 м) / 2 — 1,1 м при полосе 1,5 м. Бок к боку и спиной
        // к спине участки стоят через 2 × side_margin (Footprint), и стены соседей не должны сойтись ближе, чем проходит
        // человек с ношей: 0,8 м (механика §12, «Размеры по физике»). Подсадка — амбар прежнего 3×2 под нынешней моделью
        // 3×4: сзади навес за участком на 2,8 м
        double side = (double)TestWorld.B.Buildings.Construction.SideMargin!.Value.Raw / Fx.Scale;
        double limit = (2 * side - 0.8) / 2;
        var now = Overhangs(TestWorld.B, limit);
        Assert.Equal(0, now.Count, "все модели — в участке: " + string.Join("; ", now));
        var old = TestWorld.Patched("buildings", root => root["buildings"]!.AsArray().First(x => (string?)x!["id"] == "barn")!["size"] = new JsonArray(3, 2));
        var planted = Overhangs(old, limit);
        Assert.True(planted.Count == 1 && planted[0].Contains("barn 3×2, -z", StringComparison.Ordinal), "подсадка — амбар 3×2: " + string.Join("; ", planted));
    }

    [Probe("закладка: перепад высот")]
    [Test("14.9")]
    public static void Slope_of_1_m_is_fine_and_1_01_m_is_refused()
    {
        foreach (var (rise, ok) in new[] { (100, true), (101, false) })
        {
            var m = TestWorld.Map();
            m.Height[m.Index(10, 10)] += (short)rise; // одна из четырёх клеток избы (10–11, 10–11)
            var g = Fresh(m);
            string before = g.Hash();
            var o = g.Submit(TestWorld.Build("house", 10, 10));
            if (ok) Assert.True(o.Ok, "перепад 100 см: " + o.Text);
            else
            {
                Assert.Equal("slope", o.Code, "перепад 101 см: " + o.Text);
                Assert.Contains("1,01", o.Text, "в отказе — сам перепад");
                Assert.Equal(before, g.Hash(), "отказ ничего не меняет");
            }
        }
    }

    [Probe("закладка: вход")]
    [Test("14.5")]
    public static void Entry_cell_is_never_the_buildings_own_at_any_angle()
    {
        var m = TestWorld.Map();
        var c = TestWorld.Gap3.Buildings.Construction;
        int ahead = (c.DoorAhead.Value * 100L).Whole32, step = (c.DoorStep.Value * 100L).Whole32;
        var sizes = TestWorld.Gap3.Buildings.Buildings.Select(b => (W: b.Size[0], H: b.Size[1])).Distinct().ToList();
        int places = 0, farther = 0;
        foreach (var (w, h) in sizes)
            for (int angle = 0; angle < 360; angle++)
                foreach (int off in new[] { 0, 70, 150, 230 })
                {
                    var f = new Footprint(4800 + off, 4800 + off / 2, angle, w, h);
                    var cells = f.Cells(m, Cell);
                    var e = f.Entry(Cell, 0, ahead, step, cells, 32);
                    places++;
                    Assert.True(m.In(e.X, e.Y), $"{w}×{h} под {angle}°, сдвиг {off}: вход ({e.X}, {e.Y}) на карте");
                    Assert.False(cells.Contains(m.Index(e.X, e.Y)), $"{w}×{h} под {angle}°, сдвиг {off}: вход ({e.X}, {e.Y}) — своя клетка");
                    // шаг в километр сразу уводит за предел: (−1, −1) значит, что точка в 2 м перед дверью была своей
                    if (f.Entry(Cell, 0, ahead, 100_000, cells, 32) == (-1, -1)) farther++;
                }
        Assert.True(farther * 20 > places, $"точку дальше 2 м уводили на {farther} местах из {places} — перебор ловит углы 29–61°");
        Assert.True(Fresh().Submit("build house 3290 3070 28").Ok, "пример проверяющего: изба под 28° на пустом лугу");
        // под 26° точка в 2 м — в своей клетке; шаг 1 м уводит её в (9, 12), а шаг в 2 м увёл бы в (8, 12)
        var g26 = Fresh();
        var o26 = g26.Submit("build house 3000 3150 26");
        Assert.True(o26.Ok, o26.Text);
        Assert.Equal((9, 12), g26.FindBuilding(o26.Id)!.Entry, "шаг двери — door_step, 1 м");
    }

    [Probe("закладка: вход")]
    [Test("14.5")]
    public static void Building_may_not_cover_another_ones_entry()
    {
        var g = Fresh();
        var a = g.Submit("build house 2100 3200"); // клетки x 6–7, y 9–11; точка входа (2100, 3700) — клетка (7, 12)
        Assert.True(a.Ok, a.Text);
        Assert.Equal((7, 12), g.FindBuilding(a.Id)!.Entry, "вход первой избы");
        string before = g.Hash();
        // стены в 3 м — зазор соблюдён, но четвертная точка (7, 12) — (2175, 3825) — внутри второй избы
        var b = g.Submit("build house 2100 4100");
        Assert.Equal("blocks_entry", b.Code, b.Text);
        Assert.Equal(before, g.Hash(), "отказ ничего не меняет");
        Assert.True(g.Submit("build house 2100 4200").Ok, "на 1 м дальше клетка входа свободна");
    }

    [Probe("закладка: вход")]
    [Test("14.5")]
    public static void Entry_may_not_fall_on_a_cell_of_another_building()
    {
        var g = Fresh();
        Assert.True(g.Submit("build house 2100 4100").Ok, "изба ниже: клетки x 6–7, y 12–14");
        string before = g.Hash();
        var o = g.Submit("build house 2100 3200"); // стены в 3 м, а точка входа (2100, 3700) — в клетке (7, 12) нижней избы
        Assert.Equal("entry_blocked", o.Code, o.Text);
        Assert.Contains("(7, 12)", o.Text, "отказ называет клетку входа");
        Assert.Equal(before, g.Hash(), "отказ ничего не меняет");
    }

    [Test("14.5")]
    public static void Sine_table_matches_the_real_sine_on_every_degree()
    {
        for (int deg = -720; deg <= 720; deg++)
        {
            double rad = deg * Math.PI / 180;
            int sin = (int)Math.Round(Trig.One * Math.Sin(rad)), cos = (int)Math.Round(Trig.One * Math.Cos(rad));
            Assert.True(Math.Abs(Trig.Sin(deg) - sin) <= 1, $"sin {deg}° = {Trig.Sin(deg)}, а надо {sin}");
            Assert.True(Math.Abs(Trig.Cos(deg) - cos) <= 1, $"cos {deg}° = {Trig.Cos(deg)}, а надо {cos}");
        }
        foreach (int deg in new[] { int.MaxValue, int.MinValue, int.MaxValue - 89 })
        {
            Assert.Equal(Trig.Sin(deg % 360), Trig.Sin(deg), $"sin {deg}: по модулю 360, без переполнения");
            Assert.Equal(Trig.Cos(deg % 360), Trig.Cos(deg), $"cos {deg}: по модулю 360, без переполнения");
        }
    }

    [Probe("закладка: клетки и зазор")]
    [Test("14.9")]
    public static void Overlap_uses_the_sides_of_both_and_does_not_overflow()
    {
        var square = new Footprint(0, 0, 0, 2, 2); // 6 × 6 м, угол в (300, 300)
        Assert.False(Footprint.Overlap(square, new Footprint(520, 520, 45, 2, 2), Cell, default),
            "ромб у угла квадрата: по сторонам квадрата тени перекрыты, разделяет только сторона ромба");
        Assert.True(Footprint.Overlap(square, new Footprint(480, 480, 45, 2, 2), Cell, default), "на 40 см ближе — пересекаются");
        // в int разность середин переполнилась бы и вышла 201 см — «рядом»
        Assert.False(Footprint.Overlap(new Footprint(int.MaxValue - 100, 0, 0, 2, 2), new Footprint(int.MinValue + 100, 0, 0, 2, 2), Cell, default),
            "на разных краях int — 43 тыс. км друг от друга, а не рядом");
    }

    [Probe("закладка: клетки и зазор")]
    [Test("14.5")]
    public static void Each_point_of_a_cell_counts_and_a_point_on_the_wall_does_not()
    {
        var m = TestWorld.Map();
        // клетка (10, 10) — x и y от 3000 до 3300; постройка 1×1 (3 × 3 м) накрывает ровно одну из четвертных точек
        foreach (var (cx, cy, what) in new[] { (2950, 2950, "(−, −)"), (3350, 2950, "(+, −)"), (2950, 3350, "(−, +)"), (3350, 3350, "(+, +)") })
            Assert.True(new Footprint(cx, cy, 0, 1, 1).Cells(m, Cell).Contains(m.Index(10, 10)), $"точка {what} одна занимает клетку (10, 10)");
        Assert.Equal(4, new Footprint(3075, 3000, 0, 2, 2).Cells(m, Cell).Length,
            "стена ровно по точкам x = 3375: «строго внутри» — клетки (11, 9) и (11, 10) свободны");
    }

    [Test("14.5")]
    public static void Cells_are_every_cell_with_a_point_inside_in_index_order()
    {
        var m = TestWorld.Map();
        int checkedN = 0;
        foreach (var (w, h) in new[] { (3, 2), (2, 2), (4, 3), (1, 5) })
            for (int angle = 0; angle < 360; angle += 7)
            {
                var f = new Footprint(4810, 4730, angle, w, h);
                var want = new List<int>();
                for (int i = 0; i < m.Cells; i++)
                {
                    long mx = i % m.Size * Cell + Cell / 2, my = i / m.Size * Cell + Cell / 2;
                    foreach (var (dx, dy) in Points)
                        if (f.Inside(mx + dx, my + dy, Cell)) { want.Add(i); break; }
                }
                var got = f.Cells(m, Cell);
                Assert.True(got.SequenceEqual(want), $"{w}×{h} под {angle}°: клетки — {string.Join(" ", got)}, по всей карте — {string.Join(" ", want)}");
                checkedN++;
            }
        Assert.Equal(4 * 52, checkedN, "мест проверено");
    }

    [Test("14.5")]
    public static void Floor_division_rounds_down_for_negatives()
    {
        Assert.Equal(-1, Footprint.FloorDiv(-1, 300), "−1 / 300");
        Assert.Equal(-1, Footprint.FloorDiv(-300, 300), "−300 / 300");
        Assert.Equal(-2, Footprint.FloorDiv(-301, 300), "−301 / 300");
        Assert.Equal(0, Footprint.FloorDiv(299, 300), "299 / 300");
        Assert.Equal(1, Footprint.FloorDiv(300, 300), "300 / 300");
        Assert.Equal(-1, Footprint.FloorDiv(1, -300), "1 / −300");
    }

    [Test("вопрос 9")]
    public static void Bad_angle_or_centre_off_the_map_in_a_save_is_a_save_error()
    {
        var g = Fresh();
        var o = g.Submit(TestWorld.Build("house", 10, 10, 30));
        Assert.True(o.Ok, o.Text);
        foreach (var (field, value, says) in new[] { ("angle", 360, "угол 360"), ("angle", -1, "угол -1"), ("cx", -5000, "вне карты") })
        {
            var root = JsonNode.Parse(g.Save())!;
            var bld = root["state"]!["buildings"]!.AsArray().First(x => (int)x!["id"]! == o.Id)!;
            bld[field] = value;
            var e = Assert.Throws<SaveException>(() => Game.Load(TestWorld.Gap3, root.ToJsonString()), $"{field} = {value}");
            Assert.Contains(says, e.Message, $"{field} = {value}: отказ называет причину, а не только хэш");
        }
    }

    /// <summary>Тестовая карта с карманом луга x 4–7, y 12–16 в сплошном кольце воды или болота (x 3–8, y 11–17).</summary>
    static MapData Pocket(Land ringLand = Land.Water)
    {
        var m = TestWorld.Map();
        for (int y = 11; y <= 17; y++)
            for (int x = 3; x <= 8; x++)
            {
                bool ring = x == 3 || x == 8 || y == 11 || y == 17;
                int i = m.Index(x, y);
                bool wet = ring && ringLand == Land.Water;
                m.LandLayer[i] = (byte)(ring ? ringLand : Land.Meadow);
                m.WaterLayer[i] = (byte)(wet ? 1 : 0);
                m.Height[i] = (short)(wet ? -150 : 100);
            }
        return m;
    }

    [Probe("закладка: путь без амбара и по льду")]
    [Test("14.5")]
    public static void Without_a_barn_the_way_is_counted_from_the_oldest_building()
    {
        var g = Fresh(Pocket());
        g.W.Buildings.RemoveAll(b => b.Stock is not null); // амбар сгорел; самая старая готовая — изба старта №2
        var shut = g.Submit(TestWorld.Build("house", 5, 12));
        Assert.Equal("unreachable", shut.Code, "без амбара считают от входа самой старой постройки: до кармана за водой не дойти — " + shut.Text);
        Assert.Contains("№2", shut.Text, "отказ называет, от чего считали: от старейшей, а не от новейшей №3");
        Assert.True(g.Submit(TestWorld.Build("house", 10, 10)).Ok, "на лугу — можно");
        g.W.Buildings.Clear();
        Assert.True(g.Submit(TestWorld.Build("house", 10, 4)).Ok, "стройка на лугу");
        Assert.True(g.Submit(TestWorld.Build("house", 5, 12)).Ok, "готовых построек нет — проверять нечего, даже в кармане: стройка не в счёт");
    }

    [Probe("закладка: путь без амбара и по льду")]
    [Test("14.5")]
    public static void On_a_winter_map_the_way_goes_over_ice_but_nothing_stands_on_it()
    {
        Assert.Equal("unreachable", Fresh(Pocket()).Submit(TestWorld.Build("house", 5, 12)).Code, "летом кольцо — вода, до кармана не дойти");
        var w = Fresh(Pocket(), Season.Winter);
        var o = w.Submit(TestWorld.Build("house", 5, 12));
        Assert.True(o.Ok, "зимой кольцо — лёд, по нему ходят (13.7): " + o.Text);
        Assert.Equal("water", w.Submit(TestWorld.Build("house", 2, 12)).Code, "избу на лёд не ставят и зимой");
        Assert.Equal("entry_blocked", w.Submit(TestWorld.Build("house", 4, 15)).Code, "и клетку входа на лёд — тоже: вход (5, 17) в кольце");
        Assert.Equal("unreachable", Fresh(Pocket(Land.Bog), Season.Winter).Submit(TestWorld.Build("house", 5, 12)).Code,
            "болото зимой не замерзает (механика 3.11): за кольцом болота не дойти и по снегу");
    }
}
