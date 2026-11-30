using System.Text.Json.Nodes;
using Votchina.Core;
using Votchina.Core.Balance;
using Votchina.Core.Maps;
using Votchina.Core.Sim;

namespace Votchina.Tests;

/// <summary>
/// Сдвиг двери и полосы зазора (заявка геймдизайнера «сдвиг двери», 30.11; механика 14.5, 14.9). Таблицы — явные, с патчем:
/// front_margin 3 м, side_margin 1,5 м, без gap, у избы door_offset −0,9 м, у остальных дверь посередине. Числа в
/// balance/ — прикидка геймдизайнера и будут двигаться, а тесты держат правила. Изба 2×2 — 6 × 6 м; карта — тестовая
/// 32×32 (<see cref="TestWorld"/>).
/// </summary>
public static class DoorTests
{
    const int Cell = 300;

    static readonly BalanceData T = Tables(c =>
    {
        c.Remove("gap");
        c["front_margin"] = Metres("полоса перед дверью", 3);
        c["side_margin"] = Metres("полоса с боков и сзади", 1.5);
    }, door: -0.9);

    static JsonObject Metres(string name, double v) => new() { ["name"] = name, ["v"] = v, ["unit"] = "м", ["st"] = "прикидка" };

    /// <summary>
    /// Таблицы с правкой раздела construction и сдвигом двери постройки who (у избы по умолчанию). Сдвиги из balance/ сняты
    /// у всех: дверь сдвинута только там, где её сдвинул тест; door null — у всех посередине.
    /// </summary>
    static LoadResult Load(Action<JsonObject> construction, double? door, string who = "house") => BalanceLoader.Load(n =>
    {
        string text = Repo.ReadBalance(n);
        if (n != "buildings") return text;
        var root = JsonNode.Parse(text)!;
        construction(root["construction"]!.AsObject());
        TestWorld.Plain(root); // сдвиг двери — только где его сдвинул тест; обводов нет, амбар 3×2
        if (door is { } d) root["buildings"]!.AsArray().First(x => (string?)x!["id"] == who)!["door_offset"] = d;
        return root.ToJsonString();
    });

    static BalanceData Tables(Action<JsonObject> construction, double? door = null)
    {
        var r = Load(construction, door);
        return r.Data ?? throw new InvalidOperationException("таблицы с полосами не загрузились: " + string.Join("; ", r.Errors.Select(e => $"{e.Path}: {e.Text}")));
    }

    /// <summary>Партия на тестовой карте без построек старта: пары ставим на чистый луг.</summary>
    static Game Empty(BalanceData b, MapData? map = null)
    {
        var g = Game.New(b, new Settings(1, 32, Season.Summer), map ?? TestWorld.Map());
        g.W.Buildings.Clear();
        return g;
    }

    /// <summary>
    /// Вторая изба у первой (середина (3000, 3000), угол a), стены в wall см друг от друга: «дверь к двери» — вторая развёрнута
    /// на 180°; «бок к боку»; «дверью к боку» — вторая на 90°, боком к двери первой; «дверью к спине» — вторая так же, спиной к двери.
    /// </summary>
    static string Second(string how, int a, int wall)
    {
        double th = a * Math.PI / 180, d = 600 + wall;
        var (dx, dy, turn) = how switch
        {
            "бок к боку" => (Math.Cos(th), Math.Sin(th), 0),
            "дверь к двери" => (-Math.Sin(th), Math.Cos(th), 180),
            "дверью к боку" => (-Math.Sin(th), Math.Cos(th), 90),
            _ => (-Math.Sin(th), Math.Cos(th), 0),
        };
        return $"build house {3000 + (int)Math.Round(d * dx)} {3000 + (int)Math.Round(d * dy)} {(a + turn) % 360}";
    }

    [Probe("закладка: клетки и зазор")]
    [Test("14.9")]
    public static void Strips_door_to_door_6_m_side_to_side_3_m_door_to_side_4_5_m()
    {
        foreach (var (how, need) in new[] { ("дверь к двери", 600), ("бок к боку", 300), ("дверью к боку", 450), ("дверью к спине", 450) })
            foreach (int a in new[] { 0, 90, 180, 270, 30, 135 })
            {
                // под прямым углом — до сантиметра (5,99 и 6,0 м); под косым середина второй округлена до сантиметра — ±5 см
                var walls = a % 90 == 0 ? new[] { (need - 1, false), (need, true) } : new[] { (need - 5, false), (need + 5, true) };
                foreach (var (wall, ok) in walls)
                {
                    var g = Empty(T);
                    Assert.True(g.Submit($"build house 3000 3000 {a}").Ok, "первая изба");
                    string before = g.Hash();
                    var o = g.Submit(Second(how, a, wall));
                    string what = $"{how} под {a}°, стены в {wall} см";
                    if (ok) Assert.True(o.Ok, what + ": " + o.Text);
                    else
                    {
                        Assert.Equal("too_close", o.Code, what + ": " + o.Text);
                        Assert.Equal(before, g.Hash(), "отказ ничего не меняет");
                    }
                }
            }
        var t = Empty(T);
        t.Submit("build house 3000 3000 0");
        Assert.Contains("3 м перед дверью и 1,5 м с боков", t.Submit(Second("дверь к двери", 0, 590)).Text, "отказ называет обе полосы");
    }

    [Probe("закладка: край карты")]
    [Test("14.9")]
    public static void Edge_is_3_m_from_a_wall_and_4_5_m_from_the_door()
    {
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
            ("build house 600 3900 0", true, "запад, бок в 300 см"), ("build house 599 3900 0", false, "запад, бок в 299 см"),
            ($"build house {far - 600} 3900 0", true, "восток, бок в 300 см"), ($"build house {far - 599} 3900 0", false, "восток, бок в 299 см"),
            ("build house 4500 600 0", true, "север, спина в 300 см"), ("build house 4500 599 0", false, "север, спина в 299 см"),
            ($"build house 4500 {far - 750} 0", true, "юг, дверь в 450 см"), ($"build house 4500 {far - 749} 0", false, "юг, дверь в 449 см"),
            ("build house 4500 750 180", true, "север, дверь в 450 см"), ("build house 4500 749 180", false, "север, дверь в 449 см"),
            ("build house 750 3900 90", true, "запад, дверь в 450 см"), ("build house 749 3900 90", false, "запад, дверь в 449 см"),
            ($"build house {far - 750} 3900 270", true, "восток, дверь в 450 см"), ($"build house {far - 749} 3900 270", false, "восток, дверь в 449 см"),
            // под 45°: угол полосы перед дверью — западнее всех, касается карты, ужатой на 1,5 м, при x = 893
            ("build house 893 4800 45", true, "изба под 45°, 893"), ("build house 892 4800 45", false, "изба под 45°, 892"),
        })
        {
            var g = Empty(T, m);
            string before = g.Hash();
            var o = g.Submit(cmd);
            if (ok) Assert.True(o.Ok, what + ": " + o.Text);
            else
            {
                Assert.Equal("edge", o.Code, what + ": " + o.Text);
                Assert.Contains("3 м от стены или 4,5 м от двери", o.Text, "текст отказа — обе полосы");
                Assert.Equal(before, g.Hash(), "отказ ничего не меняет");
            }
        }
    }

    [Probe("закладка: вход")]
    [Test("14.5")]
    public static void Entry_cell_is_opposite_the_door_not_the_middle_of_the_wall()
    {
        // у избы дверь в 0,9 м левее середины, если смотреть снаружи: под 0° (дверь на юг) — западнее, под 90° (на запад) — севернее
        foreach (var (cmd, want, what) in new[]
        {
            ("build house 3150 3150 0", (10, 12), "под 0° с середины клетки: дверь (3060, 3450) — в столбце 10"),
            ("build house 3000 3000 0", (9, 11), "под 0° с угла клеток: середина стены — на границе столбцов 9 и 10, дверь (2910, 3300) — в 9"),
            ("build house 3000 3000 90", (8, 9), "под 90° с угла клеток: дверь (2700, 2910) — в строке 9"),
            // сдвиг — ровно 90 см: середина в 3089 — дверь в 2999, столбец 9; в 3090 — дверь в 3000, уже столбец 10
            ("build house 3089 3000 0", (9, 11), "середина в 3089: дверь в 2999"), ("build house 3090 3000 0", (10, 11), "середина в 3090: дверь в 3000"),
        })
        {
            var g = Empty(T);
            var o = g.Submit(cmd);
            Assert.True(o.Ok, what + ": " + o.Text);
            Assert.Equal(want, g.FindBuilding(o.Id)!.Entry, what);
        }
        // дверь посередине (прежние таблицы): с угла клеток вход — (10, 11), на 1,5 м восточнее оси, мимо двери избы
        var mid = Empty(TestWorld.Gap3);
        Assert.Equal((10, 11), mid.FindBuilding(mid.Submit("build house 3000 3000 0").Id)!.Entry, "без сдвига — от середины стены");
    }

    /// <summary>
    /// «Вход касается двери» (находка проверяющего окна, 30.11): луч от двери по нормали наружу проходит через клетку входа
    /// и входит в неё не дальше диагонали клетки. Луч, а не «соседняя клетка»: клетка у середины стены — тоже соседняя
    /// с клеткой двери, по диагонали, и прежний вход эту проверку прошёл бы.
    /// </summary>
    [Probe("закладка: вход")]
    [Test("14.5")]
    public static void Door_line_enters_the_entry_cell_within_a_cell_diagonal_at_any_angle()
    {
        var m = TestWorld.Map();
        var c = T.Buildings.Construction;
        int ahead = (int)(c.DoorAhead.Value.Raw / 10), step = (int)(c.DoorStep.Value.Raw / 10);
        var sizes = T.Buildings.Buildings.Select(b => (W: b.Size[0], H: b.Size[1])).Distinct().ToList();
        int places = 0;
        foreach (var (w, h) in sizes)
            foreach (int door in new[] { -90, 0, 90, w * Cell / 2 - 1 })
                for (int angle = 0; angle < 360; angle++)
                    foreach (int off in new[] { 0, 70, 150, 230 })
                    {
                        var f = new Footprint(4800 + off, 4800 + off / 2, angle, w, h);
                        var cells = f.Cells(m, Cell);
                        var e = f.Entry(Cell, door, ahead, step, cells, 32);
                        string at = $"{w}×{h} под {angle}°, дверь {door} см, сдвиг {off}: вход ({e.X}, {e.Y})";
                        Assert.True(m.In(e.X, e.Y) && !cells.Contains(m.Index(e.X, e.Y)), at + " — на карте и не своя клетка");
                        var (tin, tout) = DoorLine(f, door, e);
                        Assert.True(tin <= tout && tout > 0, at + " — луч от двери не проходит через клетку входа");
                        Assert.True(tin <= Cell * Math.Sqrt(2), $"{at} — луч от двери входит в клетку только в {tin:0} см");
                        places++;
                    }
        Assert.True(places >= 4 * 4 * 360 * 4, $"мест проверено {places}");
    }

    /// <summary>Где луч от двери по нормали наружу идёт по клетке e: (вход, выход), см от двери; клетка шире на 2 см — ядро округляет до сантиметра.</summary>
    static (double In, double Out) DoorLine(Footprint f, int door, (int X, int Y) e)
    {
        double th = f.Angle * Math.PI / 180, ux = Math.Cos(th), uy = Math.Sin(th), nx = -Math.Sin(th), ny = Math.Cos(th);
        double px = f.Cx + door * ux + f.H * Cell / 2.0 * nx, py = f.Cy + door * uy + f.H * Cell / 2.0 * ny;
        double tin = double.NegativeInfinity, tout = double.PositiveInfinity;
        Slab(px, nx, e.X * Cell - 2, e.X * Cell + Cell + 2);
        Slab(py, ny, e.Y * Cell - 2, e.Y * Cell + Cell + 2);
        return (tin, tout);

        void Slab(double p, double d, double lo, double hi)
        {
            if (Math.Abs(d) < 1e-9)
            {
                if (p < lo || p > hi) tin = double.PositiveInfinity;
                return;
            }
            double a = (lo - p) / d, b = (hi - p) / d;
            tin = Math.Max(tin, Math.Min(a, b));
            tout = Math.Min(tout, Math.Max(a, b));
        }
    }

    [Test("14.9")]
    public static void Strips_come_from_side_and_front_margins_or_from_half_the_old_gap()
    {
        foreach (var (b, front, side, what) in new[]
        {
            (TestWorld.Gap3, 150, 150, "прежние таблицы: только gap 3 — по 1,5 м со всех сторон, как было"),
            (Tables(c => { c.Remove("gap"); c.Remove("front_margin"); c["side_margin"] = Metres("с боков", 1.25); }), 125, 125, "только side_margin 1,25 — спереди как с боков"),
            (Tables(c => { c.Remove("side_margin"); c["gap"] = Metres("прежний зазор", 3); c["front_margin"] = Metres("перед дверью", 3); }), 300, 150, "gap 3 и front_margin 3 — с боков половина gap"),
        })
            foreach (var (how, need) in new[] { ("дверь к двери", 2 * front), ("бок к боку", 2 * side) })
                foreach (var (wall, ok) in new[] { (need - 1, false), (need, true) })
                {
                    var g = Empty(b);
                    Assert.True(g.Submit("build house 3000 3000 0").Ok, "первая изба");
                    var o = g.Submit(Second(how, 0, wall));
                    Assert.Equal(ok ? "ok" : "too_close", o.Code, $"{what}: {how}, стены в {wall} см — {o.Text}");
                }
    }

    /// <summary>
    /// Полосы под любым углом — сверка с простой геометрией в дробях: углы раздутых прямоугольников, тени на четыре оси.
    /// Пары и места — по своему счётчику (без Random). Спорные в 0,05 см от касания пропускаем: ядро считает в целых
    /// сантиметрах и синусах × 65 536, худшее расхождение с дробями на 300 000 пар — 0,006 см. Пар и мест у самого касания
    /// (до 0,5 см) — не меньше десятка: полоса, суженная хоть на полсантиметра, на них и попадается.
    /// </summary>
    [Probe("закладка: клетки и зазор")]
    [Test("14.9")]
    public static void Strips_at_any_angle_match_plain_geometry()
    {
        var m = new Margins(300, 150);
        ulong r = 12345;
        int Next(int n) { r = r * 6364136223846793005UL + 1442695040888963407UL; return (int)((r >> 33) % (ulong)n); }
        const double Near = 0.05, Tight = 0.5;
        int pairs = 0, near = 0, close = 0, tight = 0, edges = 0, inside = 0, tightEdges = 0;
        for (int k = 0; k < 60000; k++)
        {
            var a = new Footprint(6000 + Next(400), 6000 + Next(400), Next(360), 1 + Next(4), 1 + Next(4));
            var b = new Footprint(6000 + Next(2400) - 800, 6000 + Next(2400) - 800, Next(360), 1 + Next(4), 1 + Next(4));
            double gap = Gap(Corners(a, m), Corners(b, m));
            if (Math.Abs(gap) < Near) { near++; continue; }
            Assert.Equal(gap < 0, Footprint.Overlap(a, b, Cell, m), $"{a} и {b}: просвет между полосами {gap:0.000} см");
            Assert.Equal(gap < 0, Footprint.Overlap(b, a, Cell, m), $"{b} и {a}: проверка не зависит от порядка");
            pairs++;
            if (gap < 0) close++;
            if (Math.Abs(gap) < Tight) tight++;
        }
        // край: постройка у любого края карты 12 000 см; раздутая — внутри карты, ужатой на полосу с боков
        for (int k = 0; k < 60000; k++)
        {
            int along = Next(12000), depth = Next(1500);
            var (cx, cy) = Next(4) switch { 0 => (depth, along), 1 => (12000 - depth, along), 2 => (along, depth), _ => (along, 12000 - depth) };
            var f = new Footprint(cx, cy, Next(360), 1 + Next(4), 1 + Next(4));
            double edge = Corners(f, m).Min(p => Math.Min(Math.Min(p.X, 12000 - p.X), Math.Min(p.Y, 12000 - p.Y))) - m.Side;
            if (Math.Abs(edge) < Near) continue;
            Assert.Equal(edge >= 0, f.InsideMap(Cell, 12000, m, m.Side), $"{f} у края: запас {edge:0.000} см");
            edges++;
            if (edge >= 0) inside++;
            if (Math.Abs(edge) < Tight) tightEdges++;
        }
        Assert.True(pairs > 45000 && close > 6000 && pairs - close > 6000 && tight >= 10, $"пар {pairs}, тесных {close}, у касания {tight}, спорных {near}");
        Assert.True(inside > 9000 && edges - inside > 9000 && tightEdges >= 10, $"у края {edges}, из них внутри {inside}, у касания {tightEdges}");
    }

    /// <summary>Углы прямоугольника, раздутого на полосы: с боков и сзади Side, спереди (по n) Front, см.</summary>
    static (double X, double Y)[] Corners(Footprint f, Margins m)
    {
        double th = f.Angle * Math.PI / 180, ux = Math.Cos(th), uy = Math.Sin(th), nx = -Math.Sin(th), ny = Math.Cos(th);
        double hu = f.W * Cell / 2.0 + m.Side;
        var list = new List<(double, double)>();
        foreach (double a in new[] { -hu, hu })
            foreach (double b in new[] { -(f.H * Cell / 2.0 + m.Side), f.H * Cell / 2.0 + m.Front })
                list.Add((f.Cx + a * ux + b * nx, f.Cy + a * uy + b * ny));
        return [.. list];
    }

    /// <summary>Просвет между выпуклыми четырёхугольниками по разделяющим осям (их сторонам), см: меньше нуля — пересеклись.</summary>
    static double Gap((double X, double Y)[] p, (double X, double Y)[] q)
    {
        double best = double.NegativeInfinity;
        foreach (var poly in new[] { p, q })
            for (int i = 0; i < 2; i++)
            {
                double ex = poly[i == 0 ? 1 : 2].X - poly[0].X, ey = poly[i == 0 ? 1 : 2].Y - poly[0].Y, len = Math.Sqrt(ex * ex + ey * ey);
                double lx = ex / len, ly = ey / len;
                double pMin = p.Min(c => c.X * lx + c.Y * ly), pMax = p.Max(c => c.X * lx + c.Y * ly);
                double qMin = q.Min(c => c.X * lx + c.Y * ly), qMax = q.Max(c => c.X * lx + c.Y * ly);
                best = Math.Max(best, Math.Max(qMin - pMax, pMin - qMax));
            }
        return best;
    }

    [Test("14.9")]
    public static void No_strip_and_no_gap_or_a_door_off_the_wall_is_a_load_error()
    {
        foreach (var (patch, what) in new (Action<JsonObject>, string)[]
        {
            (c => { c.Remove("gap"); c.Remove("side_margin"); c.Remove("front_margin"); }, "ни gap, ни side_margin"),
            (c => { c.Remove("gap"); c.Remove("side_margin"); c["front_margin"] = Metres("перед дверью", 3); }, "только front_margin: с боков полосы нет"),
        })
        {
            var none = Load(patch, null);
            Assert.False(none.Ok, what + " — таблицы не грузятся");
            Assert.True(none.Errors.Any(e => e.Path == "buildings.construction.side_margin"), $"{what}: ошибка называет поле: " + string.Join("; ", none.Errors.Select(e => e.Path)));
        }
        var both = Load(c => { c["gap"] = Metres("прежний зазор", 3); c["side_margin"] = Metres("с боков", 1.25); }, null);
        Assert.False(both.Ok, "и gap, и side_margin — таблицы не грузятся: gap молча не в счёт был бы тихим выходом");
        Assert.True(both.Errors.Any(e => e.Path == "buildings.construction.gap" && e.Text.Contains("убери", StringComparison.Ordinal)), "ошибка на gap: " + string.Join("; ", both.Errors.Select(e => e.Text)));
        foreach (var (door, says) in new[] { (3.0, "на стене"), (-3.0, "на стене"), (0.905, "сантиметров") })
        {
            var r = Load(_ => { }, door);
            var err = r.Errors.FirstOrDefault(e => e.Path == "buildings.house.door_offset");
            Assert.True(err is not null && err.Text.Contains(says, StringComparison.Ordinal), $"сдвиг двери {door} м: " + string.Join("; ", r.Errors.Select(e => e.Text)));
        }
        Assert.True(Load(_ => { }, 2.99).Ok, "2,99 м — ещё на передней стене избы в 6 м");
        // амбар 3×2: передняя стена — ширина, 9 м; 4 м от середины — на ней, хоть боковая стена и 6 м
        Assert.True(Load(_ => { }, 4.0, "barn").Ok, "амбар: дверь в 4 м от середины — на передней стене в 9 м");
        Assert.True(Load(_ => { }, 4.5, "barn").Errors.Any(e => e.Path == "buildings.barn.door_offset"), "амбар: 4,5 м — уже угол");
    }

    /// <summary>
    /// Находка клиента (30.11): на зерне 1 старт ставил вход амбара в спину избы в 3 м. Старт проходит ту же проверку, что
    /// и закладка (Start.FindSpot → CheckSite), — здесь полосы считаем сами, прямоугольниками под 0°, без кода ядра.
    /// </summary>
    [Test("14.9")]
    public static void Start_buildings_keep_their_strips_on_20_seeds_of_every_size()
    {
        int maps = 0, pairs = 0;
        foreach (int size in new[] { 64, 96, 128 })
            for (ulong seed = 1; seed <= 20; seed++) // в гейте — 20 зёрен; 300 карт разом прогоняет проверяющий (решение ведущего 30.11)
            {
                var g = Game.New(T, new Settings(seed, size, (Season)(int)(seed % 4)));
                var bs = g.W.Buildings;
                long far = (long)size * Cell;
                string at = $"зерно {seed}, карта {size}";
                foreach (var x in bs)
                {
                    Assert.Equal(0, x.Angle, at + ": старт ставит прямо");
                    var r = Strip(x);
                    Assert.True(r.X0 >= 150 && r.Y0 >= 150 && r.X1 <= far - 150 && r.Y1 <= far - 150, $"{at}: «{x.Type}» №{x.Id} с полосой — за краем, ужатым на 1,5 м");
                }
                for (int i = 0; i < bs.Count; i++)
                    for (int j = i + 1; j < bs.Count; j++)
                    {
                        var (p, q) = (Strip(bs[i]), Strip(bs[j]));
                        Assert.True(p.X1 <= q.X0 || q.X1 <= p.X0 || p.Y1 <= q.Y0 || q.Y1 <= p.Y0,
                            $"{at}: полосы «{bs[i].Type}» №{bs[i].Id} ({bs[i].Cx}, {bs[i].Cy}) и «{bs[j].Type}» №{bs[j].Id} ({bs[j].Cx}, {bs[j].Cy}) заходят друг на друга");
                        pairs++;
                    }
                maps++;
            }
        Assert.True(maps == 60 && pairs >= 60, $"карт {maps}, пар {pairs}");
    }

    /// <summary>Постройка под 0° с полосой, см: 1,5 м с боков и сзади (на север), 3 м перед дверью (на юг).</summary>
    static (long X0, long Y0, long X1, long Y1) Strip(MapBuilding x)
    {
        var def = T.BuildingOrThrow(x.Type);
        long hw = def.Size[0] * Cell / 2, hh = def.Size[1] * Cell / 2;
        return (x.Cx - hw - 150, x.Cy - hh - 150, x.Cx + hw + 150, x.Cy + hh + 300);
    }
}
