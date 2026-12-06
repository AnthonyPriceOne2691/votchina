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

    /// <summary>Кусок обвода [x0, x1] × [z0, z1] в метрах; flag — «walk» (ходовой) или «pile» (куча стройки).</summary>
    static JsonObject Part(double x0, double x1, double z0, double z1, params string[] flags)
    {
        var o = new JsonObject { ["x"] = new JsonArray(x0, x1), ["z"] = new JsonArray(z0, z1) };
        foreach (string f in flags) o[f] = true;
        return o;
    }

    static void PatchHouse(JsonNode root, JsonObject[] parts) =>
        root["buildings"]!.AsArray().First(x => (string?)x!["id"] == "house")!["outline"] = new JsonArray([.. parts.Select(p => p.DeepClone())]);

    /// <summary>Настоящие таблицы, у избы — свой обвод из кусков <see cref="Part"/>.</summary>
    static BalanceData HouseOf(params JsonObject[] parts) => TestWorld.Patched("buildings", root => PatchHouse(root, parts));

    /// <summary>Стены ровно по участку 6 × 6: край клетки — не заход, за участок обвод не выходит.</summary>
    static readonly JsonObject Flush = Part(-3.00, 3.00, -3.00, 3.00);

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
    public static void Pile_lies_on_ground_and_takes_no_cell()
    {
        // стены ровно по участку (клетки 8–9 × 8–9), куча брёвен слева в 0,1–1,5 м от стены: клетки (7, 8) и (7, 9). Под кучей —
        // суша (14.9, выбор 02.12): вода, болото, скала — отказ «под кучей стройки»; каменистая земля — суша; за кучей и у её
        // концов — можно. Под 90° куча ложится на север — клетки (8, 7) и (9, 7). Куча клеток не занимает и ходов не закрывает
        var pile = Part(-4.50, -3.10, -2.00, 2.00, "pile");
        var b = HouseOf(Flush, pile);
        foreach (var (angle, x, y, put, code, what) in new (int, int, int, Action<MapData, int>, string, string)[]
        {
            (0, 7, 8, (m, i) => m.LandLayer[i] = (byte)Land.Water, "water", "вода под кучей"),
            (0, 7, 9, (m, i) => m.LandLayer[i] = (byte)Land.Bog, "bog", "болото под кучей"),
            (0, 7, 8, (m, i) => m.ItemLayer[i] = (byte)Item.StoneDeposit, "rock", "скала под кучей"),
            (0, 7, 8, (m, i) => m.LandLayer[i] = (byte)Land.Stone, "ok", "каменистая земля под кучей — суша"),
            (0, 6, 8, (m, i) => m.LandLayer[i] = (byte)Land.Water, "ok", "вода за кучей"),
            (0, 7, 10, (m, i) => m.LandLayer[i] = (byte)Land.Water, "ok", "вода у переднего конца кучи"),
            (0, 8, 7, (m, i) => m.LandLayer[i] = (byte)Land.Water, "ok", "вода сзади"),
            (90, 8, 7, (m, i) => m.LandLayer[i] = (byte)Land.Water, "water", "под 90°: вода под кучей на севере"),
            (90, 7, 9, (m, i) => m.LandLayer[i] = (byte)Land.Bog, "ok", "под 90°: болото слева, где куча лежала под 0°"),
        })
        {
            var m = Meadow();
            put(m, m.Index(x, y));
            var o = Fresh(b, m).Submit(angle == 0 ? "build house 2700 2700" : $"build house 2700 2700 {angle}");
            Assert.Equal(code, o.Code, $"{what}, клетка ({x}, {y}): {o.Text}");
            if (code != "ok") Assert.Contains("под кучей стройки", o.Text, "отказ называет кучу");
        }
        // куча перед участком, в его ширину (клетка (9, 10), рядом со входом (8, 10)), — тоже куча, а не крыльцо: суша под ней по
        // правилу куч, и отказ называет кучу
        var wet = Meadow();
        wet.LandLayer[wet.Index(9, 10)] = (byte)Land.Water;
        var ahead = Fresh(HouseOf(Flush, Part(0.30, 1.50, 3.10, 4.00, "pile")), wet).Submit("build house 2700 2700");
        Assert.Equal("water", ahead.Code, "вода под кучей перед участком: " + ahead.Text);
        Assert.Contains("под кучей стройки", ahead.Text, "куча перед участком — отказ называет кучу, а не крыльцо");
        var with = Fresh(b, Meadow());
        var w = with.FindBuilding(with.Submit("build house 2700 2700").Id)!;
        var bare = Fresh(HouseOf(Flush), Meadow());
        var n = bare.FindBuilding(bare.Submit("build house 2700 2700").Id)!;
        var map = with.W.Map;
        Assert.False(w.Covers(map.Index(7, 8)) || w.Covers(map.Index(7, 9)), "клетки под кучей не заняты");
        Assert.True(w.Cells.SequenceEqual(n.Cells) && w.Shut.SequenceEqual(n.Shut), "с кучей и без — те же занятые клетки и закрытые ходы");
    }

    [Probe("закладка: опора")]
    [Test("14.9")]
    public static void Walk_piece_takes_no_cell_and_stands_on_ground_without_rock()
    {
        // стены ровно по участку; крыльцо — ходовой кусок перед дверью [−1,50; 1,50] × [3,00; 4,40]: клетки (8, 10) и (9, 10), край
        // крыльца — в 0,1 м от середины ряда 10. Стеной оно заняло бы обе клетки (ближе 0,3 м); ходовое — свободны, вход — (8, 10)
        // (поправка геймдизайнера 02.12). Под крыльцом — суша без скалы (перед участком); сбоку — ходовой выступ [3,00; 4,20] ×
        // [−0,50; 0,50] на клетках (10, 8) и (10, 9): скала там — «rock» (06.12: на клетку скалы не заходит ничто)
        var porch = Part(-1.50, 1.50, 3.00, 4.40, "walk");
        var side = Part(3.00, 4.20, -0.50, 0.50, "walk");
        var b = HouseOf(Flush, porch, side);
        foreach (var (x, y, put, code, what) in new (int, int, Action<MapData, int>, string, string)[]
        {
            (8, 10, (m, i) => m.LandLayer[i] = (byte)Land.Water, "water", "вода под крыльцом"),
            (9, 10, (m, i) => m.ItemLayer[i] = (byte)Item.StoneDeposit, "rock", "скала под крыльцом"),
            (10, 8, (m, i) => m.ItemLayer[i] = (byte)Item.StoneDeposit, "rock", "скала под ходовым выступом сбоку"),
            (11, 8, (m, i) => m.ItemLayer[i] = (byte)Item.StoneDeposit, "ok", "скала за выступом"),
            (10, 10, (m, i) => m.ItemLayer[i] = (byte)Item.StoneDeposit, "ok", "скала у переднего угла"),
        })
        {
            var m = Meadow();
            put(m, m.Index(x, y));
            var o = Fresh(b, m).Submit("build house 2700 2700");
            Assert.Equal(code, o.Code, $"{what}, клетка ({x}, {y}): {o.Text}");
        }
        var g = Fresh(b, Meadow());
        var h = g.FindBuilding(g.Submit("build house 2700 2700").Id)!;
        var map = g.W.Map;
        Assert.False(h.Covers(map.Index(8, 10)) || h.Covers(map.Index(9, 10)) || h.Covers(map.Index(10, 8)), "под ходовыми кусками клетки свободны");
        Assert.Equal((8, 10), h.Entry, "вход — под крыльцом, перед дверью");
        var wall = Fresh(HouseOf(Flush, Part(-1.50, 1.50, 3.00, 4.40)), Meadow());
        var hw = wall.FindBuilding(wall.Submit("build house 2700 2700").Id)!;
        Assert.True(hw.Covers(map.Index(8, 10)) && hw.Covers(map.Index(9, 10)), "тот же кусок стеной занимает обе клетки");
    }

    [Probe("закладка: опора")]
    [Test("14.9")]
    public static void Outline_flush_with_a_cell_edge_stays_out_and_one_cm_more_goes_in()
    {
        // скала во всю клетку слева от участка. Стена ровно по краю участка, x = −3,00 м, — стык по краю клетки (7, 8): можно; на
        // 1 см дальше — заход на 1 см, глубже 1 мм: «rock» (решение геймдизайнера 06.12). Так же куча в клетке 7 у края клетки (6, 8)
        foreach (var (rock, parts, code, what) in new (int, JsonObject[], string, string)[]
        {
            (7, [Flush], "ok", "стена по краю"),
            (7, [Part(-3.01, 3.00, -3.00, 3.00)], "rock", "стена на 1 см за край"),
            (6, [Flush, Part(-6.00, -3.10, -1.00, 1.00, "pile")], "ok", "куча до края клетки скалы"),
            (6, [Flush, Part(-6.01, -3.10, -1.00, 1.00, "pile")], "rock", "куча на 1 см в клетку скалы"),
        })
        {
            var m = Meadow();
            m.ItemLayer[m.Index(rock, 8)] = (byte)Item.StoneDeposit;
            var o = Fresh(HouseOf(parts), m).Submit("build house 2700 2700");
            Assert.Equal(code, o.Code, $"{what}, скала в ({rock}, 8): {o.Text}");
        }
    }

    [Probe("закладка: опора")]
    [Test("14.9")]
    public static void Touch_under_a_millimetre_from_rounding_at_45_degrees_is_no_touch()
    {
        // под 45° угол рамки [−3,46; 3,47] × [−3,46; 3,46] выходит на восток на (3,47 + 3,46) · √½ = 4,90025 м от середины избы
        // (2510, 2700): в клетку (10, 9) — на четверть миллиметра. Это доля от синусов, а не заход: «глубже 1 мм» (решение
        // геймдизайнера 06.12) её не берёт — скала в (10, 9) не мешает. Рамка на 1 см шире заходит на 7 мм — «rock»
        foreach (var (x1, code) in new[] { (3.47, "ok"), (3.48, "rock") })
        {
            var m = Meadow();
            m.ItemLayer[m.Index(10, 9)] = (byte)Item.StoneDeposit;
            var o = Fresh(HouseOf(Part(-3.46, x1, -3.46, 3.46)), m).Submit("build house 2510 2700 45");
            Assert.Equal(code, o.Code, $"рамка до {x1} м под 45°: {o.Text}");
        }
    }

    [Probe("таблицы: обвод")]
    [Test("§12")]
    public static void Outline_needs_walls_and_a_piece_is_either_a_walk_or_a_pile()
    {
        // без стен постройка не тело — только крыльцо и кучи таблицы не пускают; кусок и ходовой, и куча — тоже: по куче не ходят
        foreach (var (what, parts, path, text) in new (string, JsonObject[], string, string)[]
        {
            ("только крыльцо и куча", [Part(-1.0, 1.0, 3.0, 4.0, "walk"), Part(-4.5, -3.1, -2.0, 2.0, "pile")], "buildings.house.outline", "только ходовые куски и кучи"),
            ("кусок и ходовой, и куча", [Flush, Part(-4.5, -3.1, -2.0, 2.0, "walk", "pile")], "buildings.house.outline[1]", "и ходовой, и куча"),
        })
        {
            var r = BalanceLoader.Load(n =>
            {
                string t = Repo.ReadBalance(n);
                if (n != "buildings") return t;
                var root = JsonNode.Parse(t)!;
                PatchHouse(root, parts);
                return root.ToJsonString();
            });
            Assert.False(r.Ok, what + ": таблицы не грузятся");
            Assert.True(r.Errors.Any(e => e.Path == path && e.Text.Contains(text, StringComparison.Ordinal)),
                $"{what}: {string.Join("; ", r.Errors.Select(e => e.Path + " — " + e.Text))}");
        }
    }

    [Probe("путь: закрытый ход")]
    [Test("§12")]
    public static void Fence_set_across_the_way_of_one_already_walking_turns_him_aside()
    {
        // досмотр f7efbd2, M8b: житель уже идёт по столбцу 10 с севера на юг, из (10, 6) в (10, 11), путь посчитан по пустому лугу.
        // Когда он в (10, 7), встаёт изба с изгородью от восточной стены до 4,21 м — ход (10, 8) → (10, 9) закрыт: сквозь
        // изгородь он не шагает и доходит в обход. С изгородью до 4,20 ход открыт — идёт прямо
        foreach (var (end, shut) in new[] { (4.20, false), (4.21, true) })
        {
            var g = Fresh(House([-3.40, 3.40, -3.40, 3.40], [3.40, end, -0.10, 0.10]), Meadow());
            var r = g.W.Residents[0];
            (r.X, r.Y) = (10, 6);
            var w = g.Submit($"cheat walk {r.Id} 10 11");
            Assert.True(w.Ok, w.Text);
            for (int t = 0; t < 5000 && (r.X, r.Y) != (10, 7); t++) g.Tick();
            Assert.Equal((10, 7), (r.X, r.Y), "дошёл до (10, 7) по пустому лугу");
            var o = g.Submit("build house 2700 2700");
            Assert.True(o.Ok, o.Text);
            var steps = new List<(int X, int Y)> { (r.X, r.Y) };
            for (int t = 0; t < 20000 && (r.X, r.Y) != (10, 11); t++)
            {
                g.Tick();
                if ((r.X, r.Y) != steps[^1]) steps.Add((r.X, r.Y));
            }
            string at = $"изгородь до {end} м: шаги {string.Join(" ", steps)}";
            Assert.Equal((10, 11), (r.X, r.Y), at + " — дошёл");
            Assert.Equal(!shut, steps.Zip(steps.Skip(1)).Any(p => p.First == (10, 8) && p.Second == (10, 9)), at);
        }
    }

    const decimal Tol = 0.005m;

    static decimal Cm(decimal m) => Math.Round(m, 2, MidpointRounding.AwayFromZero);

    static decimal M(Fx v) => (decimal)v.Raw / Fx.Scale;

    static string Piece(string kind, decimal[] b) => FormattableString.Invariant($"{kind} x [{b[0]:0.00}; {b[1]:0.00}] z [{b[2]:0.00}; {b[3]:0.00}]");

    static decimal[] Rounded(decimal[] b) => [Cm(b[0]), Cm(b[1]), Cm(b[2]), Cm(b[3])];

    /// <summary>Дверь модели по оси x: вход (entry.at), а без него середина двери, если та глядит вперёд; иначе — нет.</summary>
    static decimal? DoorOf(JsonNode model)
    {
        if (model["entry"]?["at"] is { } at) return Cm(at[0]!.GetValue<decimal>());
        var door = model["door"]!;
        return door["normal"] is not { } n || n[2]!.GetValue<decimal>() == 1 ? Cm(door["center"]![0]!.GetValue<decimal>()) : null;
    }

    /// <summary>Ходовые части и кучи модели — в общие прямоугольники по виду и номеру части: одна часть в разных вариантах.</summary>
    static void Collect(JsonNode model, Dictionary<(string, int), decimal[]> walks, Dictionary<(string, int), decimal[]> piles)
    {
        var count = new Dictionary<string, int>();
        foreach (var part in ArtModels.Parts(model))
        {
            string kind = (string)part["kind"]!;
            count[kind] = count.GetValueOrDefault(kind) + 1;
            var to = ArtModels.IsPile(part) ? piles : ArtModels.IsWalk(part) ? walks : null;
            if (to is not null) to[(kind, count[kind])] = ArtModels.Union(to.GetValueOrDefault((kind, count[kind])), ArtModels.Bounds(part));
        }
    }

    /// <summary>
    /// Обвод постройки по её моделям (<see cref="ArtModels"/>; правило — Building.Outline): одна рамка частей, по которым не
    /// ходят, без куч, по всем вариантам; ходовой кусок — часть, по которой ходят, если она выходит за участок и за рамку;
    /// каждая куча стройки — свой кусок. Числа — до сантиметра, половина — от нуля (±0,5 см от модели). Ещё конёк — верх
    /// постройки по вариантам — и двери (<see cref="DoorOf"/>); модель без понятной двери — строка в misses.
    /// </summary>
    static (List<string> Pieces, decimal Ridge, SortedSet<decimal> Doors) FromModels(IEnumerable<(string Id, string File, JsonNode Model)> models,
        decimal hx, decimal hz, List<string> misses)
    {
        decimal[]? frame = null;
        var walks = new Dictionary<(string, int), decimal[]>();
        var piles = new Dictionary<(string, int), decimal[]>();
        decimal ridge = 0;
        var doors = new SortedSet<decimal>();
        foreach (var (_, file, model) in models)
        {
            frame = ArtModels.Union(frame, ArtModels.Frame(model));
            Collect(model, walks, piles);
            ridge = Math.Max(ridge, model["roof"]!["ridge_top_m"]!.GetValue<decimal>());
            if (DoorOf(model) is { } d) doors.Add(d);
            else misses.Add($"{file}: дверь смотрит не вперёд, а входа (entry) нет — откуда брать door_offset");
        }
        var f = frame!;
        var pieces = new List<string> { Piece("рамка", Rounded(f)) };
        foreach (var w in walks.Values)
        {
            bool beyond = w[0] < -hx - Tol || w[1] > hx + Tol || w[2] < -hz - Tol || w[3] > hz + Tol;
            bool inFrame = w[0] >= f[0] - Tol && w[1] <= f[1] + Tol && w[2] >= f[2] - Tol && w[3] <= f[3] + Tol;
            if (beyond && !inFrame) pieces.Add(Piece("ход", Rounded(w)));
        }
        pieces.AddRange(piles.Values.Select(p => Piece("куча", Rounded(p))));
        pieces.Sort(StringComparer.Ordinal);
        return (pieces, Cm(ridge), doors);
    }

    /// <summary>Расхождения таблиц с моделями (<see cref="FromModels"/>): строка на обвод, конёк и дверь каждой постройки.</summary>
    static List<string> OutlineMisses(BalanceData b)
    {
        var misses = new List<string>();
        foreach (var group in ArtModels.All().GroupBy(m => m.Id))
        {
            var def = b.BuildingOrThrow(group.Key);
            var (want, ridge, doors) = FromModels(group, def.Size[0] * 1.5m, def.Size[1] * 1.5m, misses);
            var have = (def.Outline ?? []).Select(p => Piece(p.Pile ? "куча" : p.Walk ? "ход" : "рамка", [M(p.X[0]), M(p.X[1]), M(p.Z[0]), M(p.Z[1])])).ToList();
            have.Sort(StringComparer.Ordinal);
            if (!want.SequenceEqual(have))
                misses.Add($"{def.Id}: обвод по моделям — {string.Join(", ", want)}; в таблице — {(have.Count == 0 ? "нет" : string.Join(", ", have))}");
            decimal? r = def.Ridge is { } x ? M(x) : null;
            if (r != ridge) misses.Add(FormattableString.Invariant($"{def.Id}: конёк по моделям {ridge:0.00}, в таблице {r?.ToString("0.00", System.Globalization.CultureInfo.InvariantCulture) ?? "нет"}"));
            decimal offset = def.DoorOffset is { } o ? M(o) : 0;
            if (doors.Count != 1 || doors.Min != offset)
                misses.Add(FormattableString.Invariant($"{def.Id}: дверь по моделям {string.Join(", ", doors)}, door_offset в таблице {offset:0.00}"));
        }
        return misses;
    }

    [Probe("постройки: обвод = модель")]
    [Test("§12")]
    public static void Outline_ridge_and_door_of_every_building_come_from_its_models()
    {
        // числа обвода, конька и двери в buildings.json сняты с моделей техарта одним правилом (выбор 06.12; механика §12, 14.5,
        // 14.9): модель сменилась — тест краснеет, пока числа не сняты заново. Подсадки — правки чисел на сантиметр: рамка
        // избы, куча избы, конёк амбара, дверь лесорубов; и обвод, где кучи слиты с рамкой
        var now = OutlineMisses(TestWorld.B);
        Assert.Equal(0, now.Count, "числа — по моделям: " + string.Join("; ", now));
        Assert.True(ArtModels.All().Select(m => m.Id).Distinct().Count() >= 12, "моделей построек — не меньше двенадцати");
        foreach (var (what, id, patch) in new (string, string, Action<JsonObject>)[]
        {
            ("рамка избы на 1 см уже", "house", h => h["outline"]![0]!["x"]![1] = 3.40),
            ("куча избы на 1 см дальше", "house", h => h["outline"]!.AsArray().First(q => q!["pile"] is not null)!["x"]![0] = -4.47),
            ("конёк амбара на 1 см ниже", "barn", h => h["ridge"] = 4.11),
            ("дверь лесорубов на 1 см левее", "woodcutters", h => h["door_offset"] = -1.56),
            ("кучи избы — не кучи, а стены", "house", h => { foreach (var q in h["outline"]!.AsArray()) q!.AsObject().Remove("pile"); }),
        })
        {
            var b = TestWorld.Patched("buildings", root => patch(root["buildings"]!.AsArray().First(x => (string?)x!["id"] == id)!.AsObject()));
            var miss = OutlineMisses(b);
            Assert.True(miss.Count == 1 && miss[0].StartsWith(id + ":", StringComparison.Ordinal), $"подсадка «{what}»: {string.Join("; ", miss)}");
        }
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
