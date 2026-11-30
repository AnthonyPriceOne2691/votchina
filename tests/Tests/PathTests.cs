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
    static readonly BalanceData T = Tables();

    static BalanceData Tables()
    {
        static JsonObject Param(string name, double v) => new() { ["name"] = name, ["v"] = v, ["unit"] = "×", ["st"] = "прикидка" };
        var r = BalanceLoader.Load(n =>
        {
            string text = Repo.ReadBalance(n);
            if (n != "time") return text;
            var root = JsonNode.Parse(text)!;
            root["walk"]!["path_mult"] = Param("по тропе", 1.2);
            root["walk"]!["offnet_cost"] = Param("шаг вне сети троп при выборе пути", 4);
            return root.ToJsonString();
        });
        return r.Data ?? throw new InvalidOperationException("таблицы с тропой не загрузились: " + string.Join("; ", r.Errors.Select(e => e.Text)));
    }

    /// <summary>Луг size × size, ровный, без воды; старт у дальнего угла.</summary>
    static MapData Meadow(int size = 32)
    {
        var m = new MapData(size) { StartX = size - 8, StartY = size - 8 };
        Array.Fill(m.Height, (short)100);
        return m;
    }

    static Game New(MapData m, Season season = Season.Summer) => Game.New(T, new Settings(1, m.Size, season), m);

    static void Trail(MapData m, int x0, int y0, int x1, int y1)
    {
        for (int y = Math.Min(y0, y1); y <= Math.Max(y0, y1); y++)
            for (int x = Math.Min(x0, x1); x <= Math.Max(x0, x1); x++)
                m.SurfaceLayer[m.Index(x, y)] = (byte)Surface.Path;
    }

    /// <summary>Поставить первого жителя в клетку и послать к другой; вернуть его путь после первого тика.</summary>
    static List<(int X, int Y)> Walk(Game g, (int X, int Y) from, (int X, int Y) to, bool free = false)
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

    static string Show(List<(int X, int Y)> path) => string.Join(" ", path.Select(p => $"({p.X},{p.Y})"));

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
        var g = New(Meadow(64));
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
        Assert.True(g.Submit(TestWorld.Build("house", 8, 11)).Ok, "изба поперёк пути: клетки (8–9, 11–12)");
        g.Advance(1000);
        Assert.Equal((14, 12), (r.X, r.Y), "обошёл избу и дошёл");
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
}
