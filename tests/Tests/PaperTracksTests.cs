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
/// натоптанности после распада у каждого перехода, вверх и вниз; ширина — с шириной у самого ядра. Сменит ядро порядок
/// прохода и распада или поставит ступень до распада хоть одному переходу — бумажная модель не отстанет тихо: покраснеет
/// этот тест.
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
    /// Переход ступени (механика 13.10): со ступени Now на ступень To; порог At в тысячных прохода — первая натоптанность,
    /// при которой ядро ставит ступень Over (подъём встаёт на пороге, спад не идёт, пока натоптанность не ниже keep × порога);
    /// на тысячную ниже — ступень Under. Подъём кончается на To в Over, спад — на To в Under.
    /// </summary>
    readonly record struct Edge(Surface Now, Surface To, long At, Surface Under, Surface Over)
    {
        public string Name => $"{Word(Now)} → {Word(To)}";
    }

    static string Word(Surface s) => s switch { Surface.Grass => "трава", Surface.Path => "тропа", Surface.Road => "дорога", _ => s.ToString() };

    /// <summary>
    /// Все переходы ступеней у ядра — вверх и вниз, по числам таблицы и по правилу ядра (Trails.Restage): сходящая дорога —
    /// в тропу, пока натоптанность не ниже порога тропы, ниже — в траву. Дорога держится до keep × road_from, и это выше
    /// path_from: таблицу с keep × road_from не выше path_from (и с keep 0) ядро при загрузке не пускает (просьба ведущего
    /// 07.12, запрет в core/loadfix). У такой таблицы дорога сходила бы сразу в траву, а бумажная модель считает спад через
    /// тропу, — такие числа здесь красный с причиной, а не переходы по другому правилу (прежде их считал отдельный путь, и
    /// три таблицы под него перестали бы грузиться).
    /// </summary>
    static Edge[] Edges(TracksSection t) => Edges(t.PathFrom.Value.Raw, t.RoadFrom.Value.Raw, t.Keep.Value.Raw);

    /// <summary>Переходы по порогам path и road в тысячных прохода и keep в тысячных — как <see cref="Edges(TracksSection)"/>.</summary>
    static Edge[] Edges(long path, long road, long keep)
    {
        // спад — ниже keep × порога: держится с первой тысячной, где w × Scale не меньше порог × keep
        long Kept(long edge) => (edge * keep + Fx.Scale - 1) / Fx.Scale;
        long drop = Kept(road);
        Assert.True(drop > path, $"keep {keep} × road_from {road} тысячных не выше path_from {path} тысячных: такую таблицу ядро при загрузке не пускает, "
            + "а бумажная модель считает спад дороги через тропу");
        return
        [
            new(Surface.Grass, Surface.Path, path, Surface.Grass, Surface.Path),
            new(Surface.Grass, Surface.Road, road, Surface.Path, Surface.Road),
            new(Surface.Path, Surface.Road, road, Surface.Path, Surface.Road),
            new(Surface.Path, Surface.Grass, Kept(path), Surface.Grass, Surface.Path),
            new(Surface.Road, Surface.Path, drop, Surface.Path, Surface.Road),
            new(Surface.Road, Surface.Grass, path, Surface.Grass, Surface.Path),
        ];
    }

    /// <summary>
    /// Самая малая допустимая таблица (просьба ведущего 07.12, к запрету keep × road_from ≤ path_from в core/loadfix): keep и
    /// road_from живые, path_from — на тысячную прохода ниже keep × road_from (в тысячных — с округлением вверх, как у ядра),
    /// так что дорога держится до path_from + 0,001 и сходит в тропу, а не в траву. Тропа к постройке не ниже порога тропы —
    /// условие загрузки, поэтому new_path поднят до path_from, если был ниже. Грузится и до запрета, и после.
    /// </summary>
    static void Least(JsonNode map, TracksSection live)
    {
        long path = (live.RoadFrom.Value.Raw * live.Keep.Value.Raw + Fx.Scale - 1) / Fx.Scale - 1;
        map["tracks"]!["path_from"]!["v"] = (decimal)path / Fx.Scale;
        if (live.NewPath.Value.Raw < path) map["tracks"]!["new_path"]!["v"] = (decimal)path / Fx.Scale;
    }

    /// <summary>Партия на лугу 32 × 32 без воды и леса, старт в (24, 24) — вдали от клеток проверки.</summary>
    static Game Meadow(BalanceData b)
    {
        var meadow = new MapData(32) { StartX = 24, StartY = 24 };
        Array.Fill(meadow.Height, (short)100);
        return Game.New(b, new Settings(1, meadow.Size, Season.Summer), meadow);
    }

    /// <summary>До боя часов и через него: событие часа — в первом тике следующего часа.</summary>
    static void NextHour(Game g)
    {
        long h = g.Clock.HourTicks;
        g.RunTo(g.W.Tick - g.W.Tick % h + h + 1);
    }

    /// <summary>Клетки у порогов — по паре на переход в рядах 8 и 10, вдали от старта и от хода жителя; натоптанность under и over.</summary>
    static List<(Edge E, int Under, int Over)> Place(MapData map, Edge[] edges, Func<Edge, long> under, Func<Edge, long> over)
    {
        var cells = new List<(Edge E, int Under, int Over)>();
        for (int k = 0; k < edges.Length; k++)
        {
            var e = edges[k];
            int u = map.Index(2 + k, 8), o = map.Index(2 + k, 10);
            Assert.True(new[] { u, o }.All(c => map.Wear[c] == 0 && (Surface)map.SurfaceLayer[c] == Surface.Grass), $"{e.Name}: клетки ступени — нетоптаная трава");
            foreach (var (c, raw) in new[] { (u, under(e)), (o, over(e)) })
            {
                map.Wear[c] = (int)raw;
                map.SetSurface(c, e.Now);
            }
            cells.Add((e, u, o));
        }
        return cells;
    }

    /// <summary>Ступени, что ядро поставило клеткам на бое часов. Нижняя клетка после него ниже порога, верхняя — не ниже: иначе проверка мимо цели.</summary>
    static List<(Edge E, Surface Under, Surface Over)> Staged(MapData map, List<(Edge E, int Under, int Over)> cells)
    {
        foreach (var (e, u, o) in cells)
            Assert.True(map.Wear[u] < e.At && map.Wear[o] >= e.At, $"{e.Name}: после боя часов нижняя клетка ниже порога {e.At} ({map.Wear[u]}), верхняя — не ниже ({map.Wear[o]})");
        return [.. cells.Select(c => (c.E, (Surface)map.SurfaceLayer[c.Under], (Surface)map.SurfaceLayer[c.Over]))];
    }

    /// <summary>
    /// Тропы ходом самого ядра, без формул: на лугу вдали от старта житель раз в час, в середине часа (при ровном потоке
    /// проходы ложатся в среднем сюда), идёт (2, 4) → (5, 4) — каждая клетка, куда он вошёл, получает проход шагом ядра;
    /// распад и ступень на бое часов делает ядро. First — что осталось к первому бою часов от одного прохода с нуля; Hold —
    /// какая доля натоптанности from дожила до следующего часа на траве, тропе и дороге (клетки (2..4, 12), вне хода жителя):
    /// часовой распад ядра — один на всех ступенях, иначе красный (досмотр trackfall 06.12: Hold с одной травы пропускал
    /// распад дороги и тропы слабее на 1/1000, а он уходит в road_drop_days и *_grass_days). Точность — HoldStep: на бое
    /// часов ядро отбрасывает остаток тысячной прохода, и Hold меньше настоящего не больше чем на одну тысячную из
    /// натоптанности from; Day — натоптанность клетки (3, 4) после суток по проходу в час. Stages — ступени, которые ядро
    /// ставит на бое часов клеткам у каждого порога (<see cref="Edges"/>): до распада обе клетки пары не ниже порога, после —
    /// нижняя ниже, верхняя не ниже. Under нижней ядро ставит, только если ступень считается после распада.
    /// </summary>
    static (double First, double Hold, double HoldStep, double Day, List<(Edge E, Surface Under, Surface Over)> Stages) CoreWear(BalanceData b, double from)
    {
        var g = Meadow(b);
        var map = g.W.Map; // у партии своя карта
        var r = g.W.Residents[0];
        int one = map.Index(3, 4);
        Surface[] kinds = [Surface.Grass, Surface.Path, Surface.Road];
        int[] held = [.. kinds.Select((_, k) => map.Index(2 + k, 12))];
        long h = g.Clock.HourTicks;
        void Walk()
        {
            g.RunTo(g.W.Tick + h / 2);
            (r.X, r.Y) = (2, 4);
            var o = g.Submit($"cheat walk {r.Id} 5 4");
            Assert.True(o.Ok, o.Text);
            for (int k = 0; k < 1000 && (r.X, r.Y) != (5, 4); k++) g.Tick();
            Assert.True((r.X, r.Y) == (5, 4) && g.W.Tick % h > h / 2, "дошёл до (5, 4) в том же часе, до боя часов");
        }
        NextHour(g);
        int f = (int)Math.Round(from * Fx.Scale);
        for (int k = 0; k < held.Length; k++)
        {
            Assert.True(map.Wear[held[k]] == 0 && (Surface)map.SurfaceLayer[held[k]] == Surface.Grass, "клетки распада — нетоптаная трава");
            map.Wear[held[k]] = f;
            map.SetSurface(held[k], kinds[k]);
        }
        Walk();
        NextHour(g);
        // проходов у клеток распада нет: что дожило — floor(f × decay) по самим тысячным, и у всех ступеней поровну
        string kept = string.Join(", ", kinds.Select((s, k) => $"{Word(s)} {map.Wear[held[k]]}"));
        Assert.True(held.All(c => map.Wear[c] == map.Wear[held[0]]), $"распад один на всех ступенях: из {f} тысячных за час — {kept}");
        double first = map.Wear[one] / (double)Fx.Scale, hold = map.Wear[held[0]] / (double)f;
        // час 1 — клетки у порогов. Натоптанность x ÷ Hold после боя часов — x: нижняя ниже порога на полпути до порог ÷ Hold,
        // а до боя часов — не ниже порога (ступень до распада поставила бы ей Over); верхняя выше порога на столько же
        var cells = Place(map, Edges(b.Map.Tracks!), e => (long)Math.Round(e.At * (1 + hold) / 2 / hold), e => (long)Math.Round(e.At * (1 + 1 / hold) / 2 / hold));
        Assert.True(cells.All(c => map.Wear[c.Under] >= c.E.At), "нижние клетки до боя часов — не ниже порога");
        Walk();
        NextHour(g);
        var stages = Staged(map, cells);
        for (int hour = 2; hour < g.Clock.DayHours; hour++)
        {
            Walk();
            NextHour(g);
        }
        return (first, hold, 1.0 / f, map.Wear[one] / (double)Fx.Scale, stages);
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
        // ступень — по натоптанности после распада, у каждого перехода вверх и вниз (досмотр 06.12): иначе бумажная модель
        // молча отстаёт на час — path_day, rise и keep на подъёме, *_grass_days и road_drop_days на спаде
        foreach (var (e, under, over) in core.Stages)
        {
            Assert.Equal(e.Under, under, $"{e.Name}: до боя часов не ниже порога, после — ниже: {e.Under}");
            Assert.Equal(e.Over, over, $"{e.Name}: и после боя часов не ниже порога: {e.Over}");
        }
        // без ходьбы: за столько суток натоптанность from падает до to — по часовому распаду ядра. Hold меньше настоящего
        // не больше чем на HoldStep, так что за n часов степень ниже не больше чем в (1 + HoldStep ÷ Hold)^n раз
        void Falls(string id, double from, double to)
        {
            double n = M(r, id) * h, fell = from * Math.Pow(core.Hold, n);
            Assert.Near(to, fell, fell * (Math.Pow(1 + core.HoldStep / core.Hold, n) - 1) + 1e-9 * from, $"{id}: {from} за {M(r, id)} суток — до {to}");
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

    [Test("досмотр 06.12: ровно на пороге ступень встаёт, а у keep × порога держится — так считает и бумажная модель (path_day_passes, road_keep_passes)")]
    public static void Stages_turn_exactly_at_the_edges()
    {
        var live = Data().Map.Tracks!;
        foreach (var (what, table) in new (string, Action<JsonNode>?)[]
        {
            ("живые числа", null),
            ("самая малая допустимая таблица: дорога держится до path_from + 0,001 и сходит в тропу", m => Least(m, live)),
        })
        {
            // без распада (decay 1) натоптанность после боя часов та же, что до: клетку ставим ровно на порог и на тысячную ниже
            var b = Data(Map(m =>
            {
                m["tracks"]!["decay"]!["v"] = 1;
                table?.Invoke(m);
            }));
            var g = Meadow(b);
            var cells = Place(g.W.Map, Edges(b.Map.Tracks!), e => e.At - 1, e => e.At);
            NextHour(g);
            foreach (var (e, under, over) in Staged(g.W.Map, cells))
            {
                Assert.Equal(e.Over, over, $"{what}, {e.Name}: ровно на пороге, {e.At} тысячных прохода — {e.Over}");
                Assert.Equal(e.Under, under, $"{what}, {e.Name}: на тысячную ниже — {e.Under}");
            }
        }
    }

    [Test("досмотр trackfall 06.12: переходы ступеней — все шесть пар, и у самой малой допустимой таблицы; keep × road_from не выше path_from — красный с причиной")]
    public static void Edges_cover_every_stage_change()
    {
        var live = Data().Map.Tracks!;
        Surface[] stages = [Surface.Grass, Surface.Path, Surface.Road];
        string Missing(TracksSection t)
        {
            var edges = Edges(t);
            foreach (var e in edges)
                Assert.True(e.To != e.Now && (e.To > e.Now ? e.Over : e.Under) == e.To, $"{e.Name}: подъём кончается на To в Over, спад — на To в Under");
            var pairs = edges.Select(e => (e.Now, e.To)).ToHashSet();
            return string.Join(", ", stages.SelectMany(a => stages.Where(z => z != a && !pairs.Contains((a, z))).Select(z => $"{Word(a)} → {Word(z)}")));
        }
        Assert.Equal("", Missing(live), "на живых числах у ядра все шесть переходов ступеней — и все в проверке");
        var least = Data(Map(m => Least(m, live))).Map.Tracks!;
        Assert.Equal("", Missing(least), "самая малая допустимая таблица — тоже все шесть: сходящая дорога сначала тропа");
        var road = Edges(least).Single(e => (e.Now, e.To) == (Surface.Road, Surface.Path));
        Assert.True(road.At == least.PathFrom.Value.Raw + 1 && road.Under == Surface.Path
            && (least.Keep.Value.Raw, least.RoadFrom.Value.Raw) == (live.Keep.Value.Raw, live.RoadFrom.Value.Raw),
            $"самая малая допустимая: keep и road_from живые, дорога держится до path_from + 0,001 ({road.At} тысячных при path_from {least.PathFrom.Value.Raw}) "
            + $"и сходит в тропу ({road.Under})");
        // keep × road_from ровно на path_from и keep 0 — такие таблицы ядро при загрузке не пускает (отказ держат тесты загрузки
        // ядра), поэтому сверяем без загрузки: дошли сюда — красный с причиной, а не переходы по чужому правилу
        long path = live.PathFrom.Value.Raw, roadFrom = live.RoadFrom.Value.Raw;
        foreach (long keep in new[] { path * Fx.Scale / roadFrom, 0 })
            Assert.Contains("не выше path_from", Assert.Throws<AssertException>(() => Edges(path, roadFrom, keep), $"keep {keep} тысячных").Message,
                $"keep {keep} тысячных: keep × road_from не выше path_from — сказано, почему");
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
