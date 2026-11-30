using Votchina.Core.Maps;
using Votchina.Core.Sim;

namespace Votchina.Tests;

/// <summary>
/// Пути (механика 13.7): порчи проверки core/tracks 30.11, которые прежние тесты пропускали, — оценка остатка без версии
/// покрытия, ×offnet у «свободного», выход из постройки через воду, снос без версии списка, путь по полю из постройки.
/// Карта, таблицы и помощники — как в <see cref="PathTests"/>: луг 32 × 32, старт у дальнего угла, тропа ×1,2, вне сети ×4.
/// </summary>
public static class PathGuardTests
{
    /// <summary>
    /// Тропа-подкова под рядом 7: (6, 8–9), (7–16, 9), (16, 8). Из (6, 7) в (16, 7) прямо — 10 шагов по траве; подковой — 11,8
    /// шага по тропе (×1,2 быстрее) и шаг по траве: обычному жителю (вне сети ×4) подкова втрое дешевле, «свободному» — дольше.
    /// </summary>
    static (int X, int Y)[] Horseshoe() =>
        [(6, 8), (6, 9), .. Enumerable.Range(7, 10).Select(x => (x, 9)), (16, 8)];

    static MapData MeadowWithHorseshoe()
    {
        var m = PathTests.Meadow();
        foreach (var (x, y) in Horseshoe()) m.SurfaceLayer[m.Index(x, y)] = (byte)Surface.Path;
        return m;
    }

    static long Cost(Game g, List<(int X, int Y)> path, (int X, int Y) from, bool free = false) =>
        g.PathChoiceCost(from.X, from.Y, [.. path.Select(p => g.W.Map.Index(p.X, p.Y))], free);

    [Probe("путь: лучший путь")]
    [Test("13.7")]
    public static void Estimate_is_recounted_when_a_trail_appears()
    {
        // порча «кэш оценки без версии»: на лугу без троп оценка остатка — шаг по траве ×4, и она точная. Встала тропа —
        // по ней шаг в 4,8 раза дешевле, и старая оценка уже не нижняя граница: поиск отдал бы прямую по траве втрое дороже
        var g = PathTests.New(PathTests.Meadow());
        Assert.True(PathTests.Walk(g, (6, 7), (16, 7)).All(p => p.Y == 7), "без троп — прямо: оценка посчитана по лугу без сети");
        foreach (var (x, y) in Horseshoe()) g.W.Map.SetSurface(g.W.Map.Index(x, y), Surface.Path);
        var path = PathTests.Walk(g, (6, 7), (16, 7));
        var fresh = PathTests.New(MeadowWithHorseshoe());
        var best = PathTests.Walk(fresh, (6, 7), (16, 7));
        Assert.Equal(Cost(fresh, best, (6, 7)), Cost(g, path, (6, 7)), "путь после новой тропы — той же цены, что в свежей партии: " + PathTests.Show(path));
        Assert.True(path.Count(p => p.Y == 9) >= 8, "и он подковой по тропе: " + PathTests.Show(path));
    }

    [Probe("путь: по сети — порядок")]
    [Test("13.7")]
    public static void Free_walker_takes_the_fastest_way_and_not_the_trail()
    {
        // порча «свободному ×4»: воин сети не держится (13.7, слово владельца), тропа даёт ему только скорость
        var m = MeadowWithHorseshoe();
        var free = PathTests.Walk(PathTests.New(m), (6, 7), (16, 7), free: true);
        Assert.True(free.All(p => p.Y == 7), "свободный — прямо по траве, так быстрее: " + PathTests.Show(free));
        var kept = PathTests.Walk(PathTests.New(m), (6, 7), (16, 7));
        Assert.True(kept.Count(p => p.Y == 9) >= 8, "обычный житель — подковой по тропе: " + PathTests.Show(kept));
    }

    [Probe("путь: житель в постройке")]
    [Test("13.7")]
    public static void Walker_inside_a_building_never_steps_out_into_water()
    {
        // порча «выход через воду»: житель в восточной клетке избы, к востоку от неё — вода. Обход выхода идёт «восток, запад,
        // юг, север», и без проверки суши первая «открытая» клетка — река: шаг в воду, сквозь берег (производство §16)
        var g = PathTests.New(PathTests.Meadow());
        var r = g.W.Residents[0];
        (r.X, r.Y) = (11, 10);
        var o = g.Submit(TestWorld.Build("house", 10, 10));
        Assert.True(o.Ok, o.Text);
        var house = g.FindBuilding(o.Id)!;
        var map = g.W.Map;
        Assert.True(house.Covers(map.Index(11, 10)) && !house.Covers(map.Index(12, 10)), "житель — в восточной клетке избы");
        Assert.True(house.Entry != (12, 10), "вода — не на входе");
        map.LandLayer[map.Index(12, 10)] = (byte)Land.Water;
        Assert.True(g.Submit($"cheat walk {r.Id} 20 10").Ok, "дойти можно — выйдя из избы по суше");
        for (int t = 0; t < 2000 && (r.X, r.Y) != (20, 10); t++)
        {
            g.Tick();
            Assert.False(map.LandAt(r.X, r.Y) == Land.Water, $"житель в воде — ({r.X}, {r.Y})");
        }
        Assert.Equal((20, 10), (r.X, r.Y), "вышел и дошёл");
    }

    [Probe("путь: житель в постройке")]
    [Test("13.7")]
    public static void Walker_inside_a_building_goes_to_another_one_by_the_search()
    {
        // порча «путь по полю из постройки»: поле в клетки построек не заходит, от клетки под постройкой его нет — житель стоял бы
        var g = PathTests.New(PathTests.Meadow());
        var r = g.W.Residents[0];
        (r.X, r.Y) = (6, 6);
        var o = g.Submit(TestWorld.Build("garden", 5, 5));
        Assert.True(o.Ok, o.Text);
        Assert.True(g.FindBuilding(o.Id)!.Covers(g.W.Map.Index(6, 6)), "житель — под огородом");
        var barn = PathTests.Barn(g);
        Assert.True(g.Submit($"cheat go {r.Id} {barn.Id}").Ok, "к амбару по полю");
        g.Tick();
        Assert.True(r.Path.Count > 0, "путь есть: из постройки — поиском, а не по полю");
        for (int t = 0; t < 3000 && (r.X, r.Y) != barn.Entry; t++) g.Tick();
        Assert.Equal(barn.Entry, (r.X, r.Y), "вышел из огорода и дошёл до амбара");
    }

    [Test("13.7")]
    public static void Every_change_of_the_building_list_raises_its_version()
    {
        // порча «Remove без версии»: кэши путей (занятые клетки, области, поля) снос не видели бы — клетки снесённой постройки
        // оставались бы закрыты
        var g = PathTests.New(PathTests.Meadow());
        var list = g.W.Buildings;
        var barn = PathTests.Barn(g);
        int through = barn.Cells[0], n = g.W.Map.Size;
        PathTests.Walk(g, barn.Entry, (2, 2)); // кэш поиска прогрет, пока амбар стоит
        int v = list.Version;
        Assert.True(list.Remove(barn), "амбар снесли");
        Assert.True(list.Version > v, "Remove поднимает версию");
        Assert.Equal((through % n, through / n), PathTests.Walk(g, (2, 2), (through % n, through / n))[^1], "и поиск идёт на клетку, где стоял амбар");
        v = list.Version;
        list.Add(barn);
        Assert.True(list.Version > v, "Add поднимает версию");
        v = list.Version;
        Assert.Equal(0, list.RemoveAll(b => b.Id < 0), "убрать нечего");
        Assert.Equal(v, list.Version, "ничего не убрали — версия та же");
        list.Clear();
        Assert.True(list.Version > v, "Clear поднимает версию");
    }
}
