using System.Text.Json.Nodes;
using Votchina.Core;
using Votchina.Core.Balance;
using Votchina.Core.Maps;
using Votchina.Core.Sim;
using Votchina.Tools.Stand;

namespace Votchina.Tests;

/// <summary>
/// Тропы и встречные в бумажной модели (заявка геймдизайнера 02.12, хвост досмотра tracksnum). Как и PaperTests, — соотношениями,
/// а не сегодняшними числами: сутки сверяются с ходом самого ядра — проходы шагом жителя, распад на бое часов и ступень по
/// натоптанности после распада; ширина — с шириной у самого ядра. Сменит ядро порядок прохода и распада или поставит ступень
/// до распада — бумажная модель не отстанет тихо: покраснеет этот тест.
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

    /// <summary>
    /// Тропы ходом самого ядра, без формул: на лугу вдали от старта житель раз в час, в середине часа (при ровном потоке
    /// проходы ложатся в среднем сюда), идёт (2, 4) → (5, 4) — каждая клетка, куда он вошёл, получает проход шагом ядра;
    /// распад и ступень на бое часов делает ядро. First — что осталось к первому бою часов от одного прохода с нуля; Hold —
    /// какая доля натоптанности from (клетка (4, 4)) дожила до следующего часа, то есть часовой распад ядра, с точностью до
    /// HoldStep: на бое часов ядро отбрасывает остаток тысячной прохода, и Hold меньше настоящего не больше чем на одну
    /// тысячную из натоптанности from; Day — натоптанность клетки (3, 4) после суток по проходу в час. Below и Above —
    /// ступень, которую ядро ставит на бое часов двум клеткам травы: до распада обе выше порога тропы, после — одна чуть
    /// ниже (останется травой, только если ступень ставится после распада), другая чуть выше (станет тропой).
    /// </summary>
    static (double First, double Hold, double HoldStep, double Day, Surface Below, Surface Above) CoreWear(BalanceData b, double from)
    {
        var meadow = new MapData(32) { StartX = 24, StartY = 24 }; // луг без воды и леса
        Array.Fill(meadow.Height, (short)100);
        var g = Game.New(b, new Settings(1, meadow.Size, Season.Summer), meadow);
        var map = g.W.Map; // у партии своя карта
        var r = g.W.Residents[0];
        int one = map.Index(3, 4), held = map.Index(4, 4), below = map.Index(3, 8), above = map.Index(6, 8);
        long h = g.Clock.HourTicks;
        void NextHour() => g.RunTo(g.W.Tick - g.W.Tick % h + h + 1); // событие часа — в первом тике следующего часа
        void Walk()
        {
            g.RunTo(g.W.Tick + h / 2);
            (r.X, r.Y) = (2, 4);
            var o = g.Submit($"cheat walk {r.Id} 5 4");
            Assert.True(o.Ok, o.Text);
            for (int k = 0; k < 1000 && (r.X, r.Y) != (5, 4); k++) g.Tick();
            Assert.True((r.X, r.Y) == (5, 4) && g.W.Tick % h > h / 2, "дошёл до (5, 4) в том же часе, до боя часов");
        }
        NextHour();
        int f = (int)Math.Round(from * Fx.Scale);
        map.Wear[held] = f;
        Walk();
        NextHour();
        // обе клетки получили по проходу, так что разница — дожившая доля f: floor(f × decay), по самим тысячным
        double first = map.Wear[one] / (double)Fx.Scale, hold = (map.Wear[held] - map.Wear[one]) / (double)f;
        double path = b.Map.Tracks!.PathFrom.D;
        Assert.True(map.Wear[below] == 0 && map.Wear[above] == 0 && (Surface)map.SurfaceLayer[below] == Surface.Grass && (Surface)map.SurfaceLayer[above] == Surface.Grass,
            "клетки ступени — нетоптаная трава");
        var (sBelow, sAbove) = (Surface.Grass, Surface.Grass);
        for (int hour = 1; hour < g.Clock.DayHours; hour++)
        {
            if (hour == 1)
            {
                // натоптанность x ÷ Hold: после боя часов — x, ниже порога тропы на полпути до path ÷ Hold и выше на столько же
                map.Wear[below] = (int)Math.Round(path * (1 + hold) / 2 / hold * Fx.Scale);
                map.Wear[above] = (int)Math.Round(path * (1 + 1 / hold) / 2 / hold * Fx.Scale);
            }
            Walk();
            NextHour();
            if (hour == 1) (sBelow, sAbove) = ((Surface)map.SurfaceLayer[below], (Surface)map.SurfaceLayer[above]);
        }
        return (first, hold, 1.0 / f, map.Wear[one] / (double)Fx.Scale, sBelow, sAbove);
    }

    [Test("заявка геймдизайнера 02.12: сутки троп — ходом самого ядра: проход шагом жителя, распад на бое часов, ступень — после распада")]
    public static void Track_days_follow_the_hourly_wear()
    {
        var r = Run();
        var b = Data();
        var t = b.Map.Tracks!;
        double h = b.Time.Clock.DayHours.D, keep = t.Keep.D, path = t.PathFrom.D, road = t.RoadFrom.D, cap = t.Cap.D, fresh = t.NewPath.D;
        // натоптанность для Hold — с остатком тысячной: распад ядра неточен на HoldStep, и допуск обязан это покрыть
        // (досмотр 06.12: при ровных road_from = 300 Hold точен по удаче числа, при 333,333 допуск 1e-6 давал ложный красный)
        var core = CoreWear(b, road + 1.0 / 3);
        Assert.True(core.First > 0 && core.Hold is > 0 and < 1, $"ядро топчет и распад идёт: от прохода к бою часов {core.First}, за час остаётся {core.Hold}");
        // ступень — по натоптанности после распада: иначе бумажные path_day, rise и keep завышены на долю распада за час
        Assert.Equal(Surface.Grass, core.Below, "до боя часов выше порога тропы, после — ниже: трава");
        Assert.Equal(Surface.Path, core.Above, "после боя часов выше порога тропы: тропа");
        // без ходьбы: за столько суток натоптанность from падает до to — по часовому распаду ядра. Hold меньше настоящего
        // не больше чем на HoldStep, так что за n часов степень ниже не больше чем на n × HoldStep ÷ Hold от себя
        void Falls(string id, double from, double to)
        {
            double n = M(r, id) * h, fell = from * Math.Pow(core.Hold, n);
            Assert.Near(to, fell, fell * n * core.HoldStep / core.Hold + 1e-9 * from, $"{id}: {from} за {M(r, id)} суток — до {to}");
        }
        Falls("tracks.half_days", 1, 0.5);
        Falls("tracks.road_drop_days", cap, keep * road);
        Falls("tracks.road_grass_days", keep * road, keep * path);
        Falls("tracks.path_grass_days", path, keep * path);
        Falls("tracks.new_path_grass_days", fresh, keep * path);
        // с ходьбой — по ответу ядра: натоптанность растёт с числом проходов прямо, так что за сутки по P проходов —
        // P ÷ часов × Day, а предел при c проходах в час — c × First ÷ (1 − Hold). Ядро считает в тысячных прохода и
        // отбрасывает остаток на бое часов: за сутки это меньше 0,1 %; смена порядка прохода и распада — 0,8 %
        double rel = 3e-3, day = path * h / core.Day, rise = road * h * (1 - core.Hold) / core.First;
        Assert.Near(day, M(r, "tracks.path_day_passes"), rel * day, "с нуля за сутки — ровно порог тропы на последнем бое часов, как у ядра");
        Assert.Near(rise, M(r, "tracks.road_rise_passes"), rel * rise, "предел натоптанности у ядра — порог дороги");
        Assert.Near(keep * rise, M(r, "tracks.road_keep_passes"), rel * keep * rise, "предел у ядра — порог, ниже которого дорога сходит");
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

    /// <summary>Выводы документа (stand/claims.json) с этой метрикой — их id: подсадка не держится за имена выводов.</summary>
    static List<string> ClaimsOf(string metric) =>
        [.. JsonNode.Parse(Stand("claims"))!["claims"]!.AsArray().Where(c => (string?)c!["metric"] == metric).Select(c => (string)c!["id"]!)];

    [Probe("В")]
    [Test("досмотр tracksnum 02.12: порча new_path 45 и decay 0,99 — выводы 13.10 «мимо»")]
    public static void Track_claims_catch_the_review_corruptions()
    {
        var clean = Run();
        foreach (var (what, metric, patch) in new (string, string, Action<JsonNode>)[]
        {
            ("decay 0,99", "tracks.half_days", m => m["tracks"]!["decay"]!["v"] = 0.99),
            ("new_path 45", "tracks.new_path_grass_days", m => m["tracks"]!["new_path"]!["v"] = 45),
            ("new_path 45", "tracks.new_path_width_m", m => m["tracks"]!["new_path"]!["v"] = 45),
        })
        {
            var ids = ClaimsOf(metric);
            Assert.True(ids.Count > 0, $"{metric}: в stand/claims.json есть вывод документа с этой метрикой");
            var bad = Run(Map(patch));
            foreach (string id in ids)
            {
                Assert.True(clean.Findings.Any(f => f.Key == "В:" + id && f.Verdict != Verdict.Miss), $"вывод {id}: на живых числах он есть и не «мимо»");
                Assert.Equal(Verdict.Miss, bad.Findings.FirstOrDefault(f => f.Key == "В:" + id)?.Verdict, $"{what}: вывод {id} «мимо»");
            }
        }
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
