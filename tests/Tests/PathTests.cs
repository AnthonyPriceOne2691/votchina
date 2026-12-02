using System.Text.Json.Nodes;
using Votchina.Core;
using Votchina.Core.Balance;
using Votchina.Core.Maps;
using Votchina.Core.Sim;

namespace Votchina.Tests;

/// <summary>
/// Пути и шаг (механика 13.4, 13.7; заявка геймдизайнера «путь по дорогам», 30.11). Карта — ровный луг, старт в углу,
/// чтобы постройки старта не мешали. Числа тропы (×1,2) и шага вне сети (×4) — из заявки: в таблицах их ещё нет,
/// поля завело ядро, числа внесёт геймдизайнер — поэтому таблицы здесь с патчем.
/// </summary>
public static class PathTests
{
    internal static readonly BalanceData T = Tables();

    /// <summary>Те же таблицы без троп (tracks, а с ним и meet): старт не кладёт троп к постройкам, луг остаётся ровным.</summary>
    static readonly BalanceData NoTracks = Tables(tracks: false);

    static BalanceData Tables(bool tracks = true)
    {
        static JsonObject Param(string name, double v) => new() { ["name"] = name, ["v"] = v, ["unit"] = "×", ["st"] = "прикидка" };
        var r = BalanceLoader.Load(n =>
        {
            string text = Repo.ReadBalance(n);
            if (n == "map" && !tracks)
            {
                var map = JsonNode.Parse(text)!;
                TestWorld.NoTracks(map);
                return map.ToJsonString();
            }
            if (n != "time") return text;
            var root = JsonNode.Parse(text)!;
            root["walk"]!["path_mult"] = Param("по тропе", 1.2);
            root["walk"]!["offnet_cost"] = Param("шаг вне сети троп при выборе пути", 4);
            return root.ToJsonString();
        });
        return r.Data ?? throw new InvalidOperationException("таблицы с тропой не загрузились: " + string.Join("; ", r.Errors.Select(e => e.Text)));
    }

    /// <summary>Луг size × size, ровный, без воды; старт у дальнего угла.</summary>
    internal static MapData Meadow(int size = 32)
    {
        var m = new MapData(size) { StartX = size - 8, StartY = size - 8 };
        Array.Fill(m.Height, (short)100);
        return m;
    }

    internal static Game New(MapData m, Season season = Season.Summer) => Game.New(T, new Settings(1, m.Size, season), m);

    static void Trail(MapData m, int x0, int y0, int x1, int y1)
    {
        for (int y = Math.Min(y0, y1); y <= Math.Max(y0, y1); y++)
            for (int x = Math.Min(x0, x1); x <= Math.Max(x0, x1); x++)
                m.SurfaceLayer[m.Index(x, y)] = (byte)Surface.Path;
    }

    /// <summary>Поставить первого жителя в клетку и послать к другой; вернуть его путь после первого тика.</summary>
    internal static List<(int X, int Y)> Walk(Game g, (int X, int Y) from, (int X, int Y) to, bool free = false)
    {
        var r = g.W.Residents[0];
        r.X = from.X;
        r.Y = from.Y;
        var o = g.Submit($"cheat walk {r.Id} {to.X} {to.Y}{(free ? " free" : "")}");
        Assert.True(o.Ok, o.Text);
        g.Tick();
        int n = g.W.Map.Size;
        return [.. r.Path.Select(c => (c % n, c / n))];
    }

    internal static string Show(List<(int X, int Y)> path) => string.Join(" ", path.Select(p => $"({p.X},{p.Y})"));

    [Probe("путь: по сети — порядок")]
    [Test("13.7")]
    public static void Walker_keeps_to_the_trail_and_leaves_it_opposite_the_target()
    {
        // подсадка «а»: прямая тропа, цель в 6 клетках сбоку — житель идёт по тропе и сходит не раньше чем за 2 клетки
        var m = Meadow();
        Trail(m, 1, 10, 14, 10);
        var path = Walk(New(m), (1, 10), (8, 16));
        Assert.Equal((8, 16), path[^1], "дошёл до цели: " + Show(path));
        int off = path.FindIndex(p => p.Y != 10);
        Assert.True(off > 0 && path[off - 1].X >= 6, "сошёл с тропы не раньше (6, 10): " + Show(path));
        Assert.True(path.Skip(off).All(p => p.Y != 10), "назад на тропу не возвращается: " + Show(path));
    }

    /// <summary>Две точки (3, 26) и (8, 26) в 5 клетках по траве; тропа-петля между ними поднимается на up клеток.</summary>
    static Game Loop(int up)
    {
        var m = Meadow();
        Trail(m, 3, 26 - up, 3, 26);
        Trail(m, 3, 26 - up, 8, 26 - up);
        Trail(m, 8, 26 - up, 8, 26);
        return New(m);
    }

    [Probe("путь: по сети — порядок")]
    [Test("13.7")]
    public static void Detour_four_times_longer_goes_straight_and_shorter_one_keeps_to_the_trail()
    {
        // подсадка «б»: по сети 50 клеток тропы против 5 по траве — крюк больше чем вчетверо, напрямую
        var b = Walk(Loop(up: 22), (3, 26), (8, 26));
        Assert.True(b.All(p => p.Y == 26), "по сети 50 клеток — идут напрямую: " + Show(b));
        // подсадка «в»: по сети 15 клеток — по сети
        var c = Walk(Loop(up: 5), (3, 26), (8, 26));
        Assert.True(c.Any(p => p.Y <= 22), "по сети 15 клеток — по тропе: " + Show(c));
        // подсадка «г»: воин (без ×4) в случае «в» — напрямую
        var d = Walk(Loop(up: 5), (3, 26), (8, 26), free: true);
        Assert.True(d.All(p => p.Y == 26), "воин сети не держится — напрямую: " + Show(d));
    }

    [Test("13.7")]
    public static void Corners_of_water_and_buildings_are_not_cut()
    {
        var m = Meadow();
        m.LandLayer[m.Index(6, 5)] = (byte)Land.Water;
        var path = Walk(New(m), (5, 5), (6, 6));
        Assert.Equal("(5,6) (6,6)", Show(path), "по диагонали мимо угла воды нельзя — в обход через соседнюю клетку");
    }

    [Test("13.4")]
    public static void Ten_cells_of_grass_take_10_x_23_81_ticks()
    {
        var g = New(Meadow());
        var r = g.W.Residents[0];
        var path = Walk(g, (2, 5), (12, 5));
        Assert.Equal(10, path.Count, "по прямой 10 клеток: " + Show(path));
        // шаг 0,42 клетки в секунду, тик 0,1 с: клетка травы — 23,81 тика; 10 клеток — 238,1, то есть на 239-м тике
        g.Advance(237); // вместе с первым тиком — 238
        Assert.Equal((11, 5), (r.X, r.Y), "за 238 тиков — 9 клеток");
        g.Tick();
        Assert.Equal((12, 5), (r.X, r.Y), "на 239-м тике — на месте");
        Assert.Equal(0, r.Path.Count, "дошёл — путь пуст");
    }

    [Probe("путь: бюджет тика")]
    [Test("закон 5")]
    public static void Path_queue_spends_the_budget_in_order_and_survives_a_save()
    {
        // стена воды через всю карту с проходом только у нижнего края: каждый путь — в обход, поиск дорог
        var m = Meadow(64);
        for (int y = 0; y < 62; y++) m.LandLayer[m.Index(30, y)] = (byte)Land.Water;
        var g = New(m);
        int n = g.W.Residents.Count;
        foreach (var r in g.W.Residents)
        {
            r.X = 2;
            r.Y = 2 + r.Id % 5;
            Assert.True(g.Submit($"cheat walk {r.Id} 60 {10 + r.Id}").Ok, "житель через всю карту");
        }
        g.Tick();
        int planned = g.W.Residents.Count(r => r.Path.Count > 0);
        Assert.True(planned >= 1 && planned < n, $"за первый тик посчитано путей {planned} из {n}: первый целиком, остальные ждут бюджета");
        Assert.Equal(n - planned, g.W.PathRequests.Count, "остальные — в очереди по порядку");
        var b = Game.Load(T, g.Save());
        Assert.Equal(g.Hash(), b.Hash(), "очередь и пути — в сохранении");
        g.Advance(2000);
        b.Advance(2000);
        Assert.Equal(g.Hash(), b.Hash(), "после загрузки те же пути в те же тики");
        Assert.True(g.W.Residents.All(r => r.Path.Count > 0 || (r.X, r.Y) == (60, 10 + r.Id)), "все пошли");
    }

    [Test("закон 6")]
    public static void Walk_command_refuses_without_changing_anything()
    {
        var m = Meadow();
        for (int y = 2; y <= 8; y++)
            for (int x = 2; x <= 8; x++)
                if (x is 2 or 8 || y is 2 or 8) m.LandLayer[m.Index(x, y)] = (byte)Land.Water;
        var g = New(m);
        string before = g.Hash();
        int id = g.W.Residents[0].Id;
        Assert.Equal("unknown_id", g.Submit("cheat walk 999 4 4").Code, "нет такого жителя");
        Assert.Equal("edge", g.Submit($"cheat walk {id} 40 4").Code, "клетка за картой");
        Assert.Equal("blocked", g.Submit($"cheat walk {id} 2 4").Code, "в воду не встать");
        Assert.Equal("unreachable", g.Submit($"cheat walk {id} 5 5").Code, "карман за водой — не дойти, и искать не надо");
        Assert.Equal("bad_command", g.Submit($"cheat walk {id} 5").Code, "нет клетки");
        Assert.Equal(before, g.Hash(), "отказы ничего не меняют");
        var w = Game.New(T, new Settings(1, 32, Season.Winter), m);
        Assert.True(w.Submit($"cheat walk {w.W.Residents[0].Id} 5 5").Ok, "зимой кольцо — лёд, дойти можно");
    }

    [Test("13.7")]
    public static void New_building_across_the_way_makes_the_walker_go_round()
    {
        var g = New(Meadow());
        var r = g.W.Residents[0];
        Walk(g, (2, 12), (14, 12));
        g.Advance(40); // прошёл пару клеток
        Assert.True(r.X is > 2 and < 8, $"идёт: ({r.X}, {r.Y})");
        var house = g.Submit(TestWorld.Build("house", 8, 11));
        Assert.True(house.Ok, "изба поперёк пути: клетки (8–9, 11–12)");
        var cells = g.FindBuilding(house.Id)!;
        for (int t = 0; t < 1000; t++)
        {
            g.Tick();
            Assert.False(cells.Covers(g.W.Map.Index(r.X, r.Y)), $"тик {t}: житель в избе ({r.X}, {r.Y}) — прошёл сквозь стену");
        }
        Assert.Equal((14, 12), (r.X, r.Y), "обошёл избу и дошёл");
    }

    [Test("13.4")]
    public static void Diagonal_step_is_1_414_of_a_straight_one()
    {
        var g = New(Meadow());
        var r = g.W.Residents[0];
        Assert.Equal(10, Walk(g, (2, 2), (12, 12)).Count, "по диагонали 10 клеток");
        // 10 × 23 810 × 1,414 = 336 673 тысячных тика: на 337-м тике
        g.Advance(335);
        Assert.Equal((11, 11), (r.X, r.Y), "за 336 тиков — 9 клеток");
        g.Tick();
        Assert.Equal((12, 12), (r.X, r.Y), "на 337-м — на месте");
    }

    static int TicksToWalk(Game g, (int X, int Y) from, (int X, int Y) to)
    {
        var r = g.W.Residents[0];
        Walk(g, from, to);
        for (int t = 1; t < 100_000; t++)
        {
            if ((r.X, r.Y) == to) return t;
            g.Tick();
        }
        throw new InvalidOperationException("не дошёл");
    }

    [Test("13.4")]
    public static void Trail_is_never_slower_than_grass_and_forest_does_not_slow_it()
    {
        var m = Meadow();
        Trail(m, 2, 5, 12, 5);
        for (int x = 2; x <= 12; x++) m.LandLayer[m.Index(x, 7)] = (byte)Land.Forest;
        Trail(m, 2, 7, 12, 7);
        // лето: тропа ×1,2 — 10 клеток по 19 841 тысячной тика, 199 тиков; тропа через лес — так же
        Assert.Equal(199, TicksToWalk(New(m), (2, 5), (12, 5)), "летом по тропе");
        Assert.Equal(199, TicksToWalk(New(m), (2, 7), (12, 7)), "тропа через лес — лес на сети не замедляет");
        // весна: распутица ×0,7, тропа 1,2 × 0,7 = 0,84 — медленнее травы, поэтому идут обочиной: как по траве, 239 тиков
        Assert.Equal(239, TicksToWalk(New(m, Season.Spring), (2, 5), (12, 5)), "весной тропа не медленнее травы");
    }

    [Test("13.7")]
    public static void On_a_winter_map_ice_is_network_too()
    {
        // две ровные дороги от (2, 10) к (12, 10): по льду озера (ряд 10) и по тропе в обход (ряды 8–12);
        // лёд — сеть и быстрее тропы (×1,3 против ×1,2), поэтому зимой идут по льду, а не по тропе
        var m = Meadow();
        for (int x = 3; x <= 11; x++) m.LandLayer[m.Index(x, 10)] = (byte)Land.Water;
        m.Waters.Add(new WaterBody { Id = 1, River = false, Cells = 9, Fish = Fx.Zero });
        for (int x = 3; x <= 11; x++) m.WaterLayer[m.Index(x, 10)] = 1;
        Trail(m, 2, 9, 2, 9);
        Trail(m, 2, 8, 12, 8);
        var path = Walk(Game.New(T, new Settings(1, 32, Season.Winter), m), (2, 10), (12, 10));
        Assert.True(path.All(p => p.Y == 10), "зимой — по льду, он сам дорога: " + Show(path));
    }

    [Probe("путь: бюджет тика")]
    [Test("13.7")]
    public static void Resident_sent_again_keeps_one_place_in_the_queue()
    {
        var g = New(Meadow(128));
        var a = g.W.Residents[0];
        var b = g.W.Residents[1];
        (a.X, a.Y) = (2, 2);
        (b.X, b.Y) = (2, 4);
        Assert.True(g.Submit($"cheat walk {a.Id} 110 10").Ok, "первый через всю карту");
        Assert.True(g.Submit($"cheat walk {b.Id} 110 30").Ok, "второй через всю карту");
        Assert.True(g.Submit($"cheat walk {a.Id} 3 2").Ok, "первого передумали: в соседнюю клетку");
        Assert.Equal(2, g.W.PathRequests.Count, "у жителя в очереди один запрос: новый встал на место прежнего, очередь не растёт");
        Assert.True(g.W.PathRequests[0].Seq < g.W.PathRequests[1].Seq, "номера в очереди по-прежнему по возрастанию: новый запрос — с номером прежнего");
        // переслали ждущего — сохранение грузится и игра идёт так же (проверка core/tracks 30.11: падало «не по порядку»)
        var loaded = Game.Load(T, g.Save());
        Assert.Equal(g.Hash(), loaded.Hash(), "после загрузки — тот же хэш");
        loaded.Tick();
        g.Tick();
        Assert.Equal(g.Hash(), loaded.Hash(), "и тик спустя");
        Assert.Equal($"{2 * 128 + 3}", string.Join(" ", a.Path), "первый — первым и к новой цели: место в очереди за ним");
        Assert.True(b.Path.Count > 0, "дальний путь первого не считали — бюджет хватил и второму");
        Assert.Equal(0, g.W.PathRequests.Count, "очередь пуста");
    }

    [Test("вопрос 9")]
    public static void Broken_path_in_a_save_is_named()
    {
        var g = New(Meadow());
        Walk(g, (2, 2), (20, 2));
        var root = JsonNode.Parse(g.Save())!;
        var res = root["state"]!["residents"]![0]!;
        string Load(Action<JsonNode> edit)
        {
            var r = JsonNode.Parse(root.ToJsonString())!;
            edit(r);
            return Assert.Throws<SaveException>(() => Game.Load(T, r.ToJsonString()), "порча пути").Message;
        }
        Assert.Contains("путь рвётся", Load(r => r["state"]!["residents"]![0]!["path"]![3] = 5 * 32 + 9), "клетка пути не рядом с прошлой");
        Assert.Contains("путь рвётся", Load(r => r["state"]!["residents"]![0]!["path"]![0] = -1), "клетка вне карты");
        Assert.Contains("шаг", Load(r => r["state"]!["residents"]![0]!["path_at"] = 99), "шаг за концом пути");
        Assert.Contains("цель", Load(r => r["state"]!["residents"]![0]!["target"] = 5000), "цель вне карты");
        Assert.Contains("а путь есть", Load(r => r["state"]!["residents"]![0]!["target"] = -1), "путь есть, а цели нет");
        Assert.True(res["path"]!.AsArray().Count > 10, "путь в файле");
    }

    static long Allocated(Action act)
    {
        long before = GC.GetAllocatedBytesForCurrentThread();
        act();
        return GC.GetAllocatedBytesForCurrentThread() - before;
    }

    [Test("разведка 03: ноль выделений в тике")]
    public static void Walking_allocates_nothing()
    {
        var g = New(Meadow(64));
        var r = g.W.Residents[0];
        Walk(g, (2, 2), (60, 60));
        g.Advance(50); // прогрев
        long bytes = Allocated(() => g.Advance(500));
        Assert.True(r.Path.Count > 0, "ещё идёт");
        Assert.Equal(0L, bytes, "шаг по пути ничего не выделяет");
    }

    [Test("разведка 03: ноль выделений в тике")]
    public static void Sending_again_while_waiting_allocates_nothing()
    {
        // перезапрос в тике — команда игрока или путь перегородили (StepWalkers зовёт SendTo); прежде лямбда поиска места — 88 Б
        var g = New(Meadow(64));
        var (a, b) = (g.W.Residents[0], g.W.Residents[1]);
        // Send — внутренний: зовём тем же делегатом, что и тик, без разбора команды (он выделяет сам по себе)
        var send = typeof(Game).GetMethod("Send", System.Reflection.BindingFlags.NonPublic | System.Reflection.BindingFlags.Instance)!
            .CreateDelegate<Action<Resident, int, bool>>(g);
        send(b, g.W.Map.Index(50, 50), false);
        send(a, g.W.Map.Index(40, 40), false);
        send(a, g.W.Map.Index(41, 40), false); // прогрев
        long bytes = Allocated(() =>
        {
            for (int i = 0; i < 100; i++) send(a, g.W.Map.Index(30 + i % 20, 40), false);
        });
        Assert.Equal(2, g.W.PathRequests.Count, "у каждого по запросу");
        Assert.Equal(0L, bytes, "перезапрос ждущего ничего не выделяет");
    }

    // ---------- поле к входу постройки ----------

    internal static MapBuilding Barn(Game g) => g.W.Buildings.First(b => b.Stock is not null);

    /// <summary>Тиков до входа постройки: по полю (cheat go) или поиском к той же клетке (cheat walk).</summary>
    static int TicksTo(Game g, (int X, int Y) from, MapBuilding b, bool field)
    {
        var r = g.W.Residents[0];
        r.X = from.X;
        r.Y = from.Y;
        var o = g.Submit(field ? $"cheat go {r.Id} {b.Id}" : $"cheat walk {r.Id} {b.Entry.X} {b.Entry.Y}");
        Assert.True(o.Ok, o.Text);
        for (int t = 1; t < 100_000; t++)
        {
            g.Tick();
            if ((r.X, r.Y) == b.Entry) return t;
        }
        throw new InvalidOperationException("не дошёл");
    }

    [Probe("путь: поле к входу")]
    [Test("13.7")]
    public static void Field_to_the_barn_is_as_fast_as_the_search()
    {
        var m = Meadow();
        Trail(m, 1, 10, 22, 10);
        Trail(m, 22, 10, 22, 30);
        foreach (var from in new[] { (2, 2), (1, 10), (5, 28), (12, 15), (30, 2) })
        {
            var a = New(m);
            var b = New(m);
            int byField = TicksTo(a, from, Barn(a), field: true), bySearch = TicksTo(b, from, Barn(b), field: false);
            Assert.Equal(bySearch, byField, $"от {from} до амбара: по полю {byField} тиков, поиском {bySearch}");
        }
    }

    [Test("13.7")]
    public static void Field_is_rebuilt_when_a_building_stands_in_the_way()
    {
        var g = New(Meadow());
        var barn = Barn(g);
        var r = g.W.Residents[0];
        (r.X, r.Y) = (2, 12);
        Assert.True(g.Submit($"cheat go {r.Id} {barn.Id}").Ok, "к амбару по полю");
        g.Tick();
        int n = g.W.Map.Size, mid = r.Path[r.Path.Count / 2];
        var house = g.Submit(TestWorld.Build("house", mid % n, mid / n));
        Assert.True(house.Ok, $"изба прямо на пути по полю, на клетке ({mid % n}, {mid / n}): " + house.Text);
        var cells = g.FindBuilding(house.Id)!;
        (r.X, r.Y) = (2, 12);
        Assert.True(g.Submit($"cheat go {r.Id} {barn.Id}").Ok, "снова к амбару");
        for (int t = 0; t < 3000 && (r.X, r.Y) != barn.Entry; t++)
        {
            g.Tick();
            Assert.False(cells.Covers(g.W.Map.Index(r.X, r.Y)), $"тик {t}: житель в избе ({r.X}, {r.Y})");
        }
        Assert.Equal(barn.Entry, (r.X, r.Y), "поле пересчитали — дошёл до амбара в обход");
    }

    [Probe("путь: поле к входу")]
    [Test("закон 5")]
    public static void Cold_field_after_load_spends_the_same_budget()
    {
        // в одной партии поле к амбару уже посчитано, в загруженной — нет: тик платит длиной пути, поэтому ход игры один
        var g = New(Meadow(64));
        var barn = Barn(g);
        TicksTo(g, (2, 2), barn, field: true);
        var b = Game.Load(T, g.Save());
        foreach (var game in new[] { g, b })
            foreach (var r in game.W.Residents)
            {
                r.X = 2 + r.Id;
                r.Y = 3;
                Assert.True(game.Submit($"cheat go {r.Id} {barn.Id}").Ok, "все к амбару");
            }
        for (int t = 0; t < 600; t++)
        {
            g.Tick();
            b.Tick();
            Assert.Equal(g.PathNodesLastTick, b.PathNodesLastTick, $"тик {t}: плата из бюджета от кэша не зависит");
        }
        Assert.Equal(g.Hash(), b.Hash(), "тёплое поле и холодное после загрузки — одна игра");
    }

    [Test("закон 6")]
    public static void Go_command_refuses_without_changing_anything()
    {
        var g = New(Meadow());
        string before = g.Hash();
        int id = g.W.Residents[0].Id, barn = Barn(g).Id;
        Assert.Equal("unknown_id", g.Submit($"cheat go 999 {barn}").Code, "нет жителя");
        Assert.Equal("unknown_id", g.Submit($"cheat go {id} 999").Code, "нет постройки");
        Assert.Equal("bad_command", g.Submit($"cheat go {id}").Code, "без постройки");
        Assert.Equal(before, g.Hash(), "отказы ничего не меняют");
    }

    [Probe("путь: лучший путь")]
    [Test("13.7")]
    public static void Search_finds_the_cheapest_way_from_everywhere()
    {
        // поле — Дейкстра без оценки остатка, оно точно лучшее; поиск с оценкой должен находить пути той же цены
        var m = Meadow();
        Trail(m, 1, 10, 22, 10);
        Trail(m, 22, 10, 22, 30);
        Trail(m, 5, 3, 5, 28);
        int compared = 0;
        for (int y = 1; y < 31; y += 3)
            for (int x = 1; x < 31; x += 3)
            {
                var g = New(m);
                var barn = Barn(g);
                var r = g.W.Residents[0];
                if (!g.W.Map.In(x, y) || g.W.Buildings.Any(b => b.Covers(g.W.Map.Index(x, y)))) continue;
                (r.X, r.Y) = (x, y);
                Assert.True(g.Submit($"cheat walk {r.Id} {barn.Entry.X} {barn.Entry.Y}").Ok, "поиском");
                g.Tick();
                long search = g.PathChoiceCost(x, y, r.Path, free: false);
                (r.X, r.Y) = (x, y);
                Assert.True(g.Submit($"cheat go {r.Id} {barn.Id}").Ok, "по полю");
                g.Tick();
                long field = g.PathChoiceCost(x, y, r.Path, free: false);
                Assert.Equal(field, search, $"от ({x}, {y}) до амбара: поиском цена {search}, по полю {field}");
                compared++;
            }
        Assert.True(compared > 80, $"сравнено мест {compared}");
    }

    [Probe("путь: лучший путь")]
    [Test("производство §9")]
    public static void Search_spends_few_nodes_on_a_straight_way()
    {
        // оценка — по самому быстрому шагу на этой карте (на лугу без троп — трава, с ×4 у обычного жителя): точная, и при
        // равной цене впереди — узел с большей пройденной; так прямая в 20 клеток — 21 узел (было 201, без оценки — круг из тысяч).
        // Луг — без троп старта (таблицы без раздела tracks): с тропой где-то на карте оценка берёт её шаг и уже не точна
        // на траве — это мерит стенд скорости, а не этот тест
        static Game Bare() => Game.New(NoTracks, new Settings(1, 32, Season.Summer), Meadow());
        foreach (bool free in new[] { true, false })
        {
            var g = Bare();
            Assert.True(g.W.Map.SurfaceLayer.All(c => c == (byte)Surface.Grass), "луг без троп");
            Walk(g, (2, 5), (22, 5), free);
            Assert.True(g.PathNodesLastTick is >= 20 and <= 30, $"прямая в 20 клеток, free={free}: узлов {g.PathNodesLastTick}");
            // наискосок (20 по x, 7 по y) лучших путей много, все одной цены: без ничьи по пройденной — обход их всех
            var k = Bare();
            Walk(k, (2, 5), (22, 12), free);
            Assert.True(k.PathNodesLastTick is >= 20 and <= 40, $"наискосок, free={free}: узлов {k.PathNodesLastTick}");
        }
    }

    [Test("13.7")]
    public static void Diagonal_step_does_not_cut_the_corner_of_a_new_building()
    {
        var g = New(Meadow());
        var r = g.W.Residents[0];
        Walk(g, (2, 2), (12, 12), free: true);
        // изба (6–7, 4–5): её угол (6, 5) — боковая клетка шага (5, 5) → (6, 6) по диагонали
        var o = g.Submit(TestWorld.Build("house", 6, 4));
        Assert.True(o.Ok, o.Text);
        var house = g.FindBuilding(o.Id)!;
        var (px, py) = (r.X, r.Y);
        for (int t = 0; t < 1000 && (r.X, r.Y) != (12, 12); t++)
        {
            g.Tick();
            if (r.X != px && r.Y != py)
                Assert.False(house.Covers(g.W.Map.Index(px, r.Y)) || house.Covers(g.W.Map.Index(r.X, py)),
                    $"шаг ({px}, {py}) → ({r.X}, {r.Y}) срезал угол избы");
            (px, py) = (r.X, r.Y);
        }
        Assert.Equal((12, 12), (r.X, r.Y), "дошёл в обход угла");
    }

    [Test("13.7")]
    public static void Removing_buildings_in_bulk_opens_their_cells_for_the_search()
    {
        var g = New(Meadow());
        var r = g.W.Residents[0];
        var barn = Barn(g);
        int through = barn.Cells[0];
        (r.X, r.Y) = (barn.Entry.X, barn.Entry.Y);
        Assert.True(g.Submit($"cheat walk {r.Id} 2 2").Ok, "любой путь: кэш поиска прогрет, пока амбар стоит");
        g.Tick();
        g.W.Buildings.RemoveAll(b => b.Stock is not null); // амбар сгорел
        (r.X, r.Y) = (barn.Entry.X, barn.Entry.Y);
        Assert.True(g.Submit($"cheat walk {r.Id} {through % 32} {through / 32}").Ok, "на клетку, где стоял амбар, — теперь можно");
        g.Tick();
        Assert.Equal(through, r.Path[^1], "поиск видит, что клетки амбара свободны: кэш пересобран по версии списка");
    }

    // ---------- по проверке core/path 30.11 ----------

    [Probe("путь: житель в постройке")]
    [Test("13.7")]
    public static void Resident_under_a_new_building_walks_out_of_it()
    {
        foreach (var (cmd, what) in new[] { (TestWorld.Build("garden", 5, 5), "огород 3×3 — житель в средней клетке"), ("build house 1950 1950 45", "изба под 45° на жителе") })
        {
            var g = New(Meadow());
            var r = g.W.Residents[0];
            (r.X, r.Y) = (6, 6);
            var o = g.Submit(cmd);
            Assert.True(o.Ok, what + ": " + o.Text);
            var b = g.FindBuilding(o.Id)!;
            Assert.True(b.Covers(g.W.Map.Index(6, 6)), what + ": клетка жителя под постройкой");
            Assert.True(g.Submit($"cheat walk {r.Id} 20 6").Ok, what + ": куда идти — дойти можно, выйдя из постройки");
            bool outside = false;
            for (int t = 0; t < 2000 && (r.X, r.Y) != (20, 6); t++)
            {
                g.Tick();
                bool inBuilding = b.Covers(g.W.Map.Index(r.X, r.Y));
                Assert.False(outside && inBuilding, $"{what}: вышел и зашёл обратно — ({r.X}, {r.Y})");
                outside |= !inBuilding;
            }
            Assert.Equal((20, 6), (r.X, r.Y), what + ": вышел и дошёл");
        }
    }

    [Probe("путь: недостижимое за узел")]
    [Test("производство §9")]
    public static void Request_to_a_cell_built_over_costs_one_node()
    {
        var g = New(Meadow());
        var r = g.W.Residents[0];
        (r.X, r.Y) = (2, 2);
        Assert.True(g.Submit($"cheat walk {r.Id} 11 11").Ok, "клетка свободна");
        Assert.True(g.Submit(TestWorld.Build("house", 10, 10)).Ok, "а до тика на неё поставили избу");
        g.Tick();
        Assert.Equal(1, g.PathNodesLastTick, "цель под постройкой — отказ за один узел, без поиска");
        Assert.Equal(0, r.Path.Count, "житель стоит");
    }

    [Test("13.7")]
    public static void Corner_of_water_is_not_cut_from_either_side()
    {
        var m = Meadow();
        m.LandLayer[m.Index(5, 6)] = (byte)Land.Water;
        Assert.Equal("(6,5) (6,6)", Show(Walk(New(m), (5, 5), (6, 6))), "вода снизу — в обход через клетку справа");
    }

    [Test("13.4")]
    public static void Hundred_diagonal_steps_take_1_414_not_1_415()
    {
        var g = New(Meadow(128));
        var r = g.W.Residents[0];
        Assert.Equal(100, Walk(g, (2, 2), (102, 102), free: true).Count, "100 шагов по диагонали");
        // шаг по диагонали — 23 810 × 1414 / 1000 = 33 667 тысячных тика; 100 шагов — на 3367-м тике (с ×1,415 — на 3370-м)
        int t = 1;
        while ((r.X, r.Y) != (102, 102)) { g.Tick(); t++; }
        Assert.Equal(3367, t, "100 диагоналей");
    }

    [Probe("путь: поле к входу")]
    [Test("13.7")]
    public static void Field_gives_the_cheapest_way_from_every_cell()
    {
        // поле — Дейкстра; поиск A* с честной оценкой — эталон цены. От каждой открытой клетки цены равны
        var m = Meadow();
        Trail(m, 1, 10, 22, 10);
        Trail(m, 22, 10, 22, 30);
        Trail(m, 5, 3, 5, 28);
        for (int x = 9; x <= 14; x++) m.LandLayer[m.Index(x, 18)] = (byte)Land.Water;
        var g = New(m);
        var barn = Barn(g);
        var r = g.W.Residents[0];
        int compared = 0;
        for (int i = 0; i < g.W.Map.Cells; i++)
        {
            int x = i % 32, y = i / 32;
            if (g.W.Map.LandAt(x, y) == Land.Water || g.W.Buildings.Any(b => b.Covers(i)) || (x, y) == barn.Entry) continue;
            (r.X, r.Y) = (x, y);
            Assert.True(g.Submit($"cheat go {r.Id} {barn.Id}").Ok, "по полю");
            g.Tick();
            long field = g.PathChoiceCost(x, y, r.Path, free: false);
            (r.X, r.Y) = (x, y);
            Assert.True(g.Submit($"cheat walk {r.Id} {barn.Entry.X} {barn.Entry.Y}").Ok, "поиском");
            g.Tick();
            Assert.Equal(g.PathChoiceCost(x, y, r.Path, free: false), field, $"от ({x}, {y})");
            compared++;
        }
        Assert.True(compared > 900, $"сравнено клеток {compared}");
    }
}
