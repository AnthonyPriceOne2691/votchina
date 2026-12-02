using System.Text.Json.Nodes;
using Votchina.Core;
using Votchina.Core.Balance;
using Votchina.Core.Maps;
using Votchina.Core.Sim;
using Votchina.Tools.Stand;

namespace Votchina.Tests;

/// <summary>
/// Тропы и встречные в бумажной модели (заявка геймдизайнера 02.12, хвост досмотра tracksnum). Как и PaperTests, — соотношениями,
/// а не сегодняшними числами: сутки сверяются с ходом натоптанности по часам в порядке ядра, ширина — с шириной у самого ядра.
/// </summary>
public static class PaperTracksTests
{
    static string Stand(string name) => File.ReadAllText(Path.Combine(Repo.Root, "stand", name + ".json"));

    static string Patch(string json, Action<JsonNode> act)
    {
        var root = JsonNode.Parse(json)!;
        act(root);
        return root.ToJsonString();
    }

    static Func<string, string> Map(Action<JsonNode> act) => n => n == "map" ? Patch(Repo.ReadBalance(n), act) : Repo.ReadBalance(n);

    static Layer0Result Run(Func<string, string>? read = null) => Layer0.Run(read ?? Repo.ReadBalance, Stand);

    static BalanceData Data(Func<string, string>? read = null) =>
        BalanceLoader.Load(read ?? Repo.ReadBalance).Data ?? throw new InvalidOperationException("таблицы не загрузились");

    static double M(Layer0Result r, string id) =>
        r.Paper!.Metrics.TryGetValue(id, out var m) ? m.Lo : throw new InvalidOperationException($"нет метрики {id}");

    [Test("заявка геймдизайнера 02.12: сутки троп — ход натоптанности по часам, как в ядре")]
    public static void Track_days_follow_the_hourly_wear()
    {
        var r = Run();
        var b = Data();
        var t = b.Map.Tracks!;
        double h = b.Time.Clock.DayHours.D, d = t.Decay.D, keep = t.Keep.D, path = t.PathFrom.D, road = t.RoadFrom.D, cap = t.Cap.D, fresh = t.NewPath.D;
        // без ходьбы: за столько суток натоптанность from падает до to
        void Falls(string id, double from, double to) =>
            Assert.Near(to, from * Math.Pow(d, M(r, id) * h), 1e-9 * from, $"{id}: {from} за {M(r, id)} суток — до {to}");
        Falls("tracks.half_days", 1, 0.5);
        Falls("tracks.road_drop_days", cap, keep * road);
        Falls("tracks.road_grass_days", keep * road, keep * path);
        Falls("tracks.path_grass_days", path, keep * path);
        Falls("tracks.new_path_grass_days", fresh, keep * path);
        // с ходьбой — как в ядре: за час perDay ÷ часов проходов, на бое часов × decay, ступень — после него
        double After(double perDay, int hours)
        {
            double n = 0;
            for (int i = 0; i < hours; i++) n = (n + perDay / h) * d;
            return n;
        }
        Assert.Near(path, After(M(r, "tracks.path_day_passes"), (int)h), 1e-9 * path, "с нуля на последнем бое часов суток — ровно порог тропы");
        Assert.True(After(M(r, "tracks.path_day_passes") * 0.99, (int)h) < path, "на процент реже — за сутки тропа не встаёт");
        Assert.Near(road, After(M(r, "tracks.road_rise_passes"), 200_000), 1e-9 * road, "предел после боя часов — порог дороги");
        Assert.Near(keep * road, After(M(r, "tracks.road_keep_passes"), 200_000), 1e-9 * road, "предел — порог, ниже которого дорога сходит");
    }

    /// <summary>Ширина у ядра, м: клетка луга без дерева, натоптанность wear проходов, ступень — какую по ней ставит ядро.</summary>
    static double CoreWidth(Game g, double wear)
    {
        var map = g.W.Map;
        var t = g.B.Map.Tracks!;
        int i = Enumerable.Range(0, map.Wear.Length)
            .First(c => (Land)map.LandLayer[c] == Land.Meadow && map.TreeLayer[c] == 0 && (Surface)map.SurfaceLayer[c] == Surface.Grass);
        map.Wear[i] = (int)Math.Round(wear * Fx.Scale);
        map.SetSurface(i, wear >= t.RoadFrom.D ? Surface.Road : wear >= t.PathFrom.D ? Surface.Path : Surface.Grass);
        double m = g.TrackWidthCm(i % map.Size, i / map.Size) / 100.0;
        map.Wear[i] = 0;
        map.SetSurface(i, Surface.Grass);
        return m;
    }

    [Test("заявка геймдизайнера 02.12: ширина тропы к новой постройке и «плечом» — как у ядра")]
    public static void Track_widths_match_the_core()
    {
        var b = Data();
        var g = Game.New(b, new Settings(1, b.Map.Size.Small.Value.Whole32, Season.Summer));
        var r = Run();
        // ядро считает в целых сантиметрах: сверка — до сантиметра
        Assert.Near(CoreWidth(g, b.Map.Tracks!.NewPath.D), M(r, "tracks.new_path_width_m"), 0.01, "тропа к новой постройке: ширина как у ядра при new_path проходов");
        double abreast = M(r, "meet.abreast_passes");
        Assert.Near(b.Map.Meet!.AbreastFrom.D, CoreWidth(g, abreast), 0.01, "с meet.abreast_passes проходов тропа у ядра шириной в abreast_from");
        Assert.True(CoreWidth(g, abreast - 10) < b.Map.Meet!.AbreastFrom.D, "на 10 проходов раньше — ещё уже: двое не проходят плечом");
        Assert.Near(b.Map.Tracks!.WidthMax.D / b.Map.Size.CellM.D, M(r, "tracks.width_max_cells"), 1e-9, "предел ширины — в клетках");
        Assert.Near(b.Map.Meet!.YieldTicks.D * b.Time.Clock.TickSeconds.D, M(r, "meet.yield_seconds"), 1e-9, "уступка — тики × длина тика");
        // порча из досмотра ведущего: тропа к новой постройке уже и зарастает быстрее
        var low = Run(Map(m => m["tracks"]!["new_path"]!["v"] = b.Map.Tracks!.NewPath.D * 0.75));
        Assert.True(M(low, "tracks.new_path_width_m") < M(r, "tracks.new_path_width_m"), "new_path на четверть меньше — тропа к постройке уже");
        Assert.True(M(low, "tracks.new_path_grass_days") < M(r, "tracks.new_path_grass_days"), "и зарастает быстрее");
    }

    [Test("заявка геймдизайнера 02.12: края — decay 1, «плечом» уже тропы и шире предела")]
    public static void Track_metrics_hold_at_the_edges()
    {
        var b = Data();
        var t = b.Map.Tracks!;
        var still = Run(Map(m => m["tracks"]!["decay"]!["v"] = 1));
        Assert.True(double.IsPositiveInfinity(M(still, "tracks.half_days")), "decay 1 — натоптанность не падает никогда");
        Assert.Near(t.PathFrom.D, M(still, "tracks.path_day_passes"), 1e-9, "decay 1 — за сутки ровно path_from проходов");
        Assert.Equal(0, still.Findings.Count(f => f.Check == "Т0"), "бумажная модель досчитала без ошибок");
        var narrow = Run(Map(m => m["meet"]!["abreast_from"]!["v"] = t.WidthPath.D / 2));
        Assert.Near(t.PathFrom.D, M(narrow, "meet.abreast_passes"), 1e-9, "«плечом» уже самой узкой тропы — с порога тропы");
        var wide = Run(Map(m => m["meet"]!["abreast_from"]!["v"] = t.WidthMax.D + 1));
        Assert.True(double.IsPositiveInfinity(M(wide, "meet.abreast_passes")), "«плечом» шире предела — никогда");
        var road = Run(Map(m => m["meet"]!["abreast_from"]!["v"] = (t.WidthRoad.D + t.WidthMax.D) / 2));
        Assert.Near((t.RoadFrom.D + t.Cap.D) / 2, M(road, "meet.abreast_passes"), 1e-9, "между дорогой и пределом — по прямой второго отрезка");
    }

    [Test("заявка геймдизайнера 02.12: нет раздела — метрик нет, путь раздела в недостающих")]
    public static void Track_metrics_say_what_is_missing()
    {
        var noMeet = Run(Map(m => m.AsObject().Remove("meet")));
        Assert.False(noMeet.Paper!.Metrics.Keys.Any(k => k.StartsWith("meet.", StringComparison.Ordinal)), "без раздела meet метрик встреч нет");
        Assert.True(noMeet.Paper.Missing.Contains(("meet", "map.meet", "1")), "в недостающих — раздел map.meet");
        Assert.True(noMeet.Paper.Metrics.ContainsKey("tracks.half_days"), "тропы считаются и без встреч");
        var none = Run(Map(m => { m.AsObject().Remove("meet"); m.AsObject().Remove("tracks"); }));
        Assert.False(none.Paper!.Metrics.Keys.Any(k => k.StartsWith("tracks.", StringComparison.Ordinal)), "без раздела tracks метрик троп нет");
        Assert.True(none.Paper.Missing.Contains(("tracks", "map.tracks", "1")), "в недостающих — раздел map.tracks");
        var open = Run(Map(m => m["tracks"]!["keep"]!.AsObject().Remove("v")));
        Assert.True(open.Paper!.Missing.Contains(("tracks", "map.tracks.keep", "1")), "число раздела открыто — в недостающих его путь");
        Assert.False(open.Paper.Metrics.Keys.Any(k => k.StartsWith("tracks.", StringComparison.Ordinal)), "и метрик троп нет, а не неверные");
    }
}
