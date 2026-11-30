using System.Text.Json.Nodes;
using Votchina.Core;
using Votchina.Core.Maps;
using Votchina.Core.Sim;

namespace Votchina.Tests;

/// <summary>
/// Опора (физика, производство §16: всё стоит на опоре; механика 14.9). Под постройкой — каждая клетка, которой след касается,
/// а не только занятые по пяти точкам: раньше стена заходила на воду до 0,75 м даже под 0°, а под углом — углом (разведка 9 — 01).
/// Перепад — по тем же клеткам; основание — середина высшей и низшей земли под следом (геймдизайнер, 14.9), в сохранении;
/// срезать и подсыпать — не больше level_max, если поле есть. Таблицы — с прежней полосой
/// gap 3 (<see cref="TestWorld.Gap3"/>), карта — тестовая 32×32: озеро в клетках 0–5 × 0–5.
/// </summary>
public static class SupportTests
{
    const int Cell = 300;

    static Game Fresh(MapData? map = null) => Game.New(TestWorld.Gap3, new Settings(1, 32, Season.Summer), map ?? TestWorld.Map());

    [Probe("закладка: опора")]
    [Test("14.9")]
    public static void Wall_may_not_stand_over_water_even_where_no_five_point_falls()
    {
        // изба 6 × 6 м под 0°, озеро до x = 1800 см. Западная стена в 1750 — на 50 см над водой: ни середина, ни четвертные точки
        // клетки (5, 2) в след не попадают (1650, 1575, 1725 < 1750), но стена стоит над водой. В 1800 — ровно по берегу: можно
        foreach (var (cx, code) in new[] { (2050, "water"), (2075, "water"), (2100, "ok") })
        {
            var g = Fresh();
            var o = g.Submit($"build house {cx} 900");
            Assert.Equal(code, o.Code, $"западная стена в {cx - 300} см: {o.Text}");
        }
    }

    [Probe("закладка: опора")]
    [Test("14.9")]
    public static void Corner_may_not_hang_over_water_at_an_angle()
    {
        // изба под 45° у восточного берега озера: угол на запад — в (cx − 424, 1050)
        int cx = 1800 + 424;
        var g = Fresh();
        var near = g.Submit($"build house {cx - 30} 1050 45");
        Assert.Equal("water", near.Code, "угол на 30 см над водой: " + near.Text);
        var far = Fresh().Submit($"build house {cx + 1} 1050 45");
        Assert.Equal("ok", far.Code, "угол в 1 см от воды: " + far.Text);
    }

    [Probe("закладка: опора")]
    [Test("14.9")]
    public static void Slope_counts_the_cell_under_the_edge()
    {
        // изба (2700–3300, 2700–3300) — клетки 9–10 по пяти точкам; клетка (8, 9) — только под краем стены в 2690…2700? нет:
        // сдвиг на 50 см западнее — стена в 2650, клетка 8 под краем. Опустим её на 1,5 м — перепад по опоре больше slope_max
        var m = TestWorld.Map();
        for (int y = 8; y <= 11; y++) m.Height[m.Index(8, y)] = (short)(100 - 150);
        var low = Fresh(m).Submit("build house 2950 3000");
        Assert.Equal("slope", low.Code, "клетка под краем стены на 1,5 м ниже: " + low.Text);
        for (int y = 8; y <= 11; y++) m.Height[m.Index(8, y)] = (short)(100 - 100);
        Assert.Equal("ok", Fresh(m).Submit("build house 2950 3000").Code, "на 1 м ниже — ровно slope_max: можно");
        for (int y = 8; y <= 11; y++) m.Height[m.Index(8, y)] = (short)(100 - 150);
        Assert.Equal("ok", Fresh(m).Submit("build house 3000 3000").Code, "стена по границе клетки 8 — её не касается");
    }

    [Probe("закладка: опора")]
    [Test("14.9")]
    public static void Tree_under_the_edge_of_a_wall_stops_the_site()
    {
        var m = TestWorld.Map();
        m.TreeLayer[m.Index(8, 10)] = (byte)TreeKind.Pine;
        m.Growth[m.Index(8, 10)] = 100;
        Assert.Equal("tree", Fresh(m).Submit("build house 2950 3000").Code, "ствол в клетке под краем стены");
        Assert.Equal("ok", Fresh(m).Submit("build house 3000 3000").Code, "стена по границе — дерево рядом не мешает (полоса зазора — проход, геймдизайнер 30.11)");
    }

    [Test("14.9")]
    public static void Base_is_the_middle_of_the_ground_under_the_footprint_and_survives_a_save()
    {
        var m = TestWorld.Map();
        m.Height[m.Index(8, 10)] = 161; // под краем стены — на 61 см выше остальных (там 100)
        var g = Fresh(m);
        var o = g.Submit("build house 2950 3000");
        Assert.True(o.Ok, o.Text);
        var b = g.FindBuilding(o.Id)!;
        Assert.True(b.Support.Contains(m.Index(8, 10)) && !b.Cells.Contains(m.Index(8, 10)), "клетка под краем — в опоре, но не в занятых");
        Assert.Equal(130, b.BaseCm, "основание — середина 100 и 161, вниз до сантиметра: по клеткам опоры, а не по занятым (там 100)");
        var loaded = Game.Load(TestWorld.Gap3, g.Save());
        Assert.Equal(130, loaded.FindBuilding(o.Id)!.BaseCm, "основание — в сохранении");
        Assert.Equal(g.Hash(), loaded.Hash(), "та же игра");
        var root = JsonNode.Parse(g.Save())!;
        root["state"]!["buildings"]!.AsArray().First(x => (int)x!["id"]! == o.Id)!["base"] = 150;
        var e = Assert.Throws<SaveException>(() => Game.Load(TestWorld.Gap3, root.ToJsonString()), "основание не по земле");
        Assert.Contains("основание", e.Message, "отказ называет основание");
    }

    [Probe("закладка: опора")]
    [Test("14.9")]
    public static void Cut_and_fill_under_the_footprint_stay_within_level_max()
    {
        // slope_max 2 м, level_max 0,5 м: основание — середина, срезать и подсыпать по половине перепада. 1 м — по 0,5: можно;
        // 1,01 м — по 0,505, в целых сантиметрах срезать 0,51: нельзя. Без level_max правило одно — slope_max
        var withLevel = TestWorld.Patched("buildings", r =>
        {
            var c = r["construction"]!.AsObject();
            c.Remove("front_margin");
            c.Remove("side_margin");
            c["gap"] = new JsonObject { ["name"] = "прежний зазор", ["v"] = 3, ["unit"] = "м", ["st"] = "прикидка" };
            c["slope_max"]!["v"] = 2;
            c["level_max"] = new JsonObject { ["name"] = "срезать и подсыпать под контуром не больше", ["v"] = 0.5, ["unit"] = "м", ["st"] = "прикидка" };
            foreach (var b in r["buildings"]!.AsArray()) b!.AsObject().Remove("door_offset");
        });
        foreach (var (drop, code) in new[] { (99, "ok"), (100, "ok"), (101, "level"), (140, "level") })
        {
            var m = TestWorld.Map();
            for (int y = 8; y <= 11; y++) m.Height[m.Index(8, y)] = (short)(100 - drop);
            var o = Game.New(withLevel, new Settings(1, 32, Season.Summer), m).Submit("build house 2950 3000");
            Assert.Equal(code, o.Code, $"перепад {drop} см: {o.Text}");
        }
        var plain = TestWorld.Map();
        for (int y = 8; y <= 11; y++) plain.Height[plain.Index(8, y)] = 100 - 102;
        Assert.Equal("slope", Fresh(plain).Submit("build house 2950 3000").Code, "без level_max — только slope_max 1 м");
    }

    [Probe("закладка: опора")]
    [Test("14.9")]
    public static void Support_cells_match_plain_geometry_at_any_angle()
    {
        // клетка в опоре — если её квадрат и прямоугольник перекрываются площадью; сверка в дробях, спорные в 0,05 см пропускаем
        var map = new MapData(64);
        ulong r = 777;
        int Next(int n) { r = r * 6364136223846793005UL + 1442695040888963407UL; return (int)((r >> 33) % (ulong)n); }
        int places = 0, edgeOnly = 0, unsure = 0;
        for (int k = 0; k < 4000; k++)
        {
            var f = new Footprint(3000 + Next(13200), 3000 + Next(13200), Next(360), 1 + Next(4), 1 + Next(4));
            var touched = f.Touched(map, Cell).ToHashSet();
            var five = f.Cells(map, Cell);
            Assert.True(five.All(touched.Contains), $"{f}: занятые по пяти точкам — всегда в опоре");
            var poly = Corners(f);
            int x0 = (int)(poly.Min(p => p.X) / Cell) - 1, x1 = (int)(poly.Max(p => p.X) / Cell) + 1;
            int y0 = (int)(poly.Min(p => p.Y) / Cell) - 1, y1 = (int)(poly.Max(p => p.Y) / Cell) + 1;
            for (int y = Math.Max(0, y0); y <= Math.Min(63, y1); y++)
                for (int x = Math.Max(0, x0); x <= Math.Min(63, x1); x++)
                {
                    double depth = Depth(poly, x * Cell, y * Cell, (x + 1) * Cell, (y + 1) * Cell);
                    if (Math.Abs(depth) < 0.05) { unsure++; continue; }
                    Assert.Equal(depth > 0, touched.Contains(y * 64 + x), $"{f}, клетка ({x}, {y}): перекрытие {depth:0.000} см");
                    if (depth > 0 && !five.Contains(y * 64 + x)) edgeOnly++;
                }
            places++;
        }
        Assert.True(places == 4000 && edgeOnly > 2000, $"мест {places}, клеток только под краем {edgeOnly}, спорных {unsure}");
    }

    [Probe("путь: лесенка")]
    [Test("14.5")]
    public static void Staircase_of_blocked_cells_lets_nobody_through()
    {
        // тын лесенкой (заявка «размеры по физике»): клетки, что касаются только углом, — по диагонали между ними не пройти.
        // Тын ставить ещё нельзя (правило линии) — лесенка из воды по диагонали карты: (k, k), а для двух соседних клеток
        // лесенки шаг наискось между ними — как раз между двумя углами
        foreach (var (hole, code) in new[] { (-1, "unreachable"), (20, "ok") })
        {
            var m = new MapData(32) { StartX = 24, StartY = 6 };
            Array.Fill(m.Height, (short)100);
            for (int k = 0; k < 32; k++)
                if (k != hole) m.LandLayer[m.Index(k, k)] = (byte)Land.Water;
            if (hole >= 0) m.LandLayer[m.Index(hole, hole + 1)] = (byte)Land.Water; // дыра — сдвинутая ступенька: проход по стороне
            var g = Game.New(TestWorld.Gap3, new Settings(1, 32, Season.Summer), m);
            var r = g.W.Residents[0];
            Assert.True(r.Y < r.X, $"житель над лесенкой: ({r.X}, {r.Y})");
            var o = g.Submit($"cheat walk {r.Id} 2 29");
            Assert.Equal(code, o.Code, (hole < 0 ? "сплошная лесенка — пути нет: " : "с дырой по стороне — есть: ") + o.Text);
        }
    }

    /// <summary>Углы прямоугольника постройки в см (дроби).</summary>
    static (double X, double Y)[] Corners(Footprint f)
    {
        double th = f.Angle * Math.PI / 180, ux = Math.Cos(th), uy = Math.Sin(th), nx = -Math.Sin(th), ny = Math.Cos(th);
        double hu = f.W * Cell / 2.0, hn = f.H * Cell / 2.0;
        return [(f.Cx - hu * ux - hn * nx, f.Cy - hu * uy - hn * ny), (f.Cx + hu * ux - hn * nx, f.Cy + hu * uy - hn * ny),
                (f.Cx + hu * ux + hn * nx, f.Cy + hu * uy + hn * ny), (f.Cx - hu * ux + hn * nx, f.Cy - hu * uy + hn * ny)];
    }

    /// <summary>Наименьшая глубина перекрытия выпуклого четырёхугольника и квадрата по разделяющим осям, см: ≤ 0 — не перекрываются.</summary>
    static double Depth((double X, double Y)[] p, double x0, double y0, double x1, double y1)
    {
        (double X, double Y)[] q = [(x0, y0), (x1, y0), (x1, y1), (x0, y1)];
        double best = double.PositiveInfinity;
        foreach (var poly in new[] { p, q })
            for (int i = 0; i < 2; i++)
            {
                double ex = poly[i + 1].X - poly[i].X, ey = poly[i + 1].Y - poly[i].Y, len = Math.Sqrt(ex * ex + ey * ey);
                double lx = ex / len, ly = ey / len;
                double pMin = p.Min(c => c.X * lx + c.Y * ly), pMax = p.Max(c => c.X * lx + c.Y * ly);
                double qMin = q.Min(c => c.X * lx + c.Y * ly), qMax = q.Max(c => c.X * lx + c.Y * ly);
                best = Math.Min(best, Math.Min(pMax - qMin, qMax - pMin));
            }
        return best;
    }
}
