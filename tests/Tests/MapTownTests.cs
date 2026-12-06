using System.Text.Json.Nodes;
using Votchina.Core;
using Votchina.Core.Balance;
using Votchina.Core.Maps;
using Votchina.Core.Sim;

namespace Votchina.Tests;

/// <summary>
/// Место под город (механика 3.5): клетки-углы, от которых встала бы изба 2×2, и просторная перестройка генератора.
/// Поле honest.build_cells необязательное — норму ставим патчем таблиц (<see cref="MapHonestyTests.Norms"/>), файлы не трогаем.
/// </summary>
public static class MapTownTests
{
    // жадная норма — около медианы мест: «просторно» перестраивает большую часть карт, правилам перестройки есть что проверять.
    // Прежде, по четырём клеткам избы, — 800; по кольцу — 450 (замер 30.11: медиана 438–471). С 06.12 место — как закладка избы с
    // обводом, кучами и поворотом (решения геймдизайнера 06.12): медиана 398 / 444 / 438 — 425. Замер 06.12 на 20 зёрнах каждого
    // размера: при 450 с первой попытки 52 карты из 60, просторно 34; при 425 — 55 и 32; при 400 — 56 и 27, меньше половины
    const int Size = 64, S = 32, Norm = 425;
    const string Rebuilt = "место под город:";
    /// <summary>
    /// Норма для тестов, пока поля нет в map.json (механика 3.5). Заглушка до заявки «рельеф плавный»
    /// (2026-11-30-ядро-рельеф-плавный.md); 700 вернуть по её мерке — просторно при 700 не больше 15 % карт (слово
    /// геймдизайнера 02.12: цель — 700 по кольцу, решение 30.11). Геймдизайнер ставил 700 по четырём клеткам избы; по кольцу
    /// 4 × 4 (физика, 14.9) мест меньше — замер 02.12 на 200 зёрнах каждого размера (64 / 96 / 128): p5 244 / 307 / 322,
    /// медиана 432 / 480 / 472; ниже 700 — 197 / 189 / 195 карт из 200, ниже 300 — 29 / 9 / 8 (вместе 46). С 06.12 место под
    /// город — как закладка избы с обводом и кучами, с поворотом (решения геймдизайнера 06.12); тот же замер: p5 203 / 269 / 297,
    /// медиана 398 / 444 / 438; ниже 300 — 40 / 20 / 11, ниже 275 — 33 / 13 / 9, ниже 250 — 24 / 4 / 5. Заглушка — по правилу
    /// геймдизайнера 06.12: шагом 25 вниз от 300 до первой, при которой тесты зелёные и карт ниже неё вместе не больше 46 из 600.
    /// При 300 — четыре новых долга; при 275 долги прежние, но карт ниже — 55; при 250 — долги прежние, карт ниже — 33.
    /// </summary>
    internal const int DesignerNorm = 250;

    /// <summary>
    /// Карты, честные только со второй попытки при <see cref="DesignerNorm"/>, — долг починки, кольцо (решение судьи 02.12):
    /// «просторно» у них не дотягивает места под город (64, 32: 240 из 250, вторая попытка — 421), новая попытка — уже другая карта. Снимет заявка
    /// «рельеф плавный»; любая другая карта не с первой попытки красит тест, снятый долг — тоже: строку здесь убирают руками.
    /// </summary>
    const string RingDebt = "(64, 32)";

    static readonly Lazy<BalanceData> withTown = new(() =>
        MapHonestyTests.Norms(("build_cells", MapTests.Data.Map.Honest.BuildCells?.Value.Whole32 ?? DesignerNorm)));

    /// <summary>
    /// Таблицы со строкой «место под город»: норма как в map.json, а нет там поля — порог геймдизайнера; пашня — клетками
    /// (<see cref="MapHonestyTests.Norms"/>).
    /// </summary>
    internal static BalanceData WithTown => withTown.Value;

    static BalanceData Data => MapTests.Data;
    static int R => Data.Map.Honest.Radius.Value.Whole32;
    static int SlopeCm => BuildGround.SlopeCm(Data);

    /// <summary>Луг 64×64 на одной высоте, старт в середине: круг честности целиком на карте.</summary>
    static MapData Flat()
    {
        var m = new MapData(Size) { StartX = S, StartY = S };
        Array.Fill(m.Height, (short)100);
        return m;
    }

    static long Town(MapData m, BalanceData b) => Honesty.Check(m, b).Line(Honesty.Town).Have;

    /// <summary>
    /// Таблицы с нормами и постройками без обводов (<see cref="TestWorld.Plain"/>): изба — участок 2×2 и кольцо 4 × 4 вокруг
    /// него. Здесь тесты счёта углов, края и достижимости; обвод, кучи и поворот — <see cref="Town_place_is_the_house_site_check_at_some_right_angle"/>.
    /// </summary>
    static BalanceData Bare(params (string Key, int? V)[] norms) => MapHonestyTests.NormsOn(n =>
    {
        string text = Repo.ReadBalance(n);
        if (n != "buildings") return text;
        var root = JsonNode.Parse(text)!;
        TestWorld.Plain(root);
        return root.ToJsonString();
    }, norms);

    /// <summary>Вода квадратом 5×5 с серединой (cx, cy): кольцом (середина 3×3 — луг) или сплошь; в кольце можно оставить проход.</summary>
    static MapData Pond(int cx, int cy, bool ring, bool gap)
    {
        var m = Flat();
        for (int dy = -2; dy <= 2; dy++)
            for (int dx = -2; dx <= 2; dx++)
            {
                bool edge = Math.Max(Math.Abs(dx), Math.Abs(dy)) == 2;
                if ((ring && !edge) || (gap && dx == 2 && dy == 0)) continue;
                m.LandLayer[m.Index(cx + dx, cy + dy)] = (byte)Land.Water;
            }
        return m;
    }

    [Probe("карта: честность")]
    [Test("3.5")]
    public static void Town_counts_corners_of_a_2x2_house_on_reachable_flat_buildable_land()
    {
        var b = Bare(("build_cells", Norm));
        int r = R, slope = SlopeCm, lattice = 0;
        Assert.True(S + r + 1 < Size, "круг честности и клетка за ним — на карте");
        for (int dy = -r; dy <= r; dy++)
            for (int dx = -r; dx <= r; dx++)
                if (dx * dx + dy * dy <= r * r) lattice++;
        Assert.Equal((long)lattice, Town(Flat(), b), "ровный луг: угол избы — каждая клетка круга, изба — вправо и вниз от него");
        int p = S + 3;
        (string What, Action<MapData> Put, int Change)[] cases =
        [
            ($"перепад ровно {slope} см", m => m.Height[m.Index(p, p)] += (short)slope, 0),
            // перепад меряется по кольцу 4 × 4 вокруг избы (14.9, физика 30.11): клетка выше на slope + 1 — в кольце 16 углов
            ($"перепад {slope + 1} см", m => m.Height[m.Index(p, p)] += (short)(slope + 1), -16),
            ("камень", m => m.LandLayer[m.Index(p, p)] = (byte)Land.Stone, -4),
            ("болото", m => m.LandLayer[m.Index(p, p)] = (byte)Land.Bog, -4),
            ("вода", m => m.LandLayer[m.Index(p, p)] = (byte)Land.Water, -4),
            ("дерево — его срубят", m => { m.LandLayer[m.Index(p, p)] = (byte)Land.Forest; m.TreeLayer[m.Index(p, p)] = (byte)TreeKind.Spruce; }, 0),
            ("пашня и песок — под стройку", m => { m.LandLayer[m.Index(p, p)] = (byte)Land.Arable; m.LandLayer[m.Index(p + 1, p)] = (byte)Land.Sand; }, 0),
            // клетка за радиусом — в избах трёх углов круга: (r−1, 0), (r, 0), (r−1, 1)
            ($"камень на √{r * r + 1}", m => m.LandLayer[m.Index(S + r, S + 1)] = (byte)Land.Stone, -3),
            // а здесь — только в избе угла (r, 0)
            ($"камень на √{(r + 1) * (r + 1)}", m => m.LandLayer[m.Index(S + r + 1, S)] = (byte)Land.Stone, -1),
        ];
        foreach (var (what, put, change) in cases)
        {
            var m = Flat();
            put(m);
            Assert.Equal((long)(lattice + change), Town(m, b), $"клеток-углов, когда {what}");
        }
        // поляна 3×3 за кольцом воды недостижима: её углы не в счёт; проход в кольце — и в избу 2×2 на поляне можно дойти
        long closed = Town(Pond(S - 10, S, ring: true, gap: false), b);
        Assert.Equal(Town(Pond(S - 10, S, ring: false, gap: false), b), closed, "поляна за водой — как сама вода");
        Assert.Equal(closed + 4, Town(Pond(S - 10, S, ring: true, gap: true), b), "через проход поляна 3×3 даёт 4 угла избы");
        // граница нормы
        var at = Honesty.Check(Flat(), Bare(("build_cells", lattice))).Line(Honesty.Town);
        Assert.True(at.Ok && at.Have == at.Need, $"ровно на норме — проходит: {at.Have} из {at.Need}");
        var above = Honesty.Check(Flat(), Bare(("build_cells", lattice + 1))).Line(Honesty.Town);
        Assert.Equal(above.Need - 1, above.Have, "на угол меньше нормы");
        Assert.False(above.Ok, "на угол меньше нормы проходит");
    }

    [Probe("карта: честность")]
    [Test("3.5")]
    public static void Town_corners_reach_the_map_edge_but_not_the_last_row_or_column()
    {
        // карта 32, круг честности вылезает за края: у правого и нижнего — угол избы не в последнем столбце и не в последней
        // строке (изба идёт вправо и вниз), у левого и верхнего — с нулевой клетки
        const int n = 32;
        var b = Bare(("build_cells", Norm));
        int r = R;
        foreach (var (sx, sy) in new[] { (n - 4, n - 4), (3, 3) })
        {
            var m = new MapData(n) { StartX = sx, StartY = sy };
            Array.Fill(m.Height, (short)100);
            long want = 0;
            for (int y = 0; y <= n - 2; y++)
                for (int x = 0; x <= n - 2; x++)
                    if (MapData.Dist2(x, y, sx, sy) <= r * r) want++;
            Assert.Equal(want, Town(m, b), $"ровный луг {n}×{n}, старт ({sx}, {sy}): углов избы");
        }
    }

    [Probe("карта: место под город = закладка")]
    [Test("3.5")]
    public static void Town_place_is_the_house_site_check_at_some_right_angle()
    {
        // одно правило на закладку и честность (решения геймдизайнера 06.12): угол в счёт, если изба с обводом и кучами встаёт
        // хоть под одним прямым углом. Луг 32×32; одна плохая клетка — вода, болото, скала, каменистая земля или кочка выше
        // допуска перепада (кольцо перепада — по рамке обвода) — на каждой клетке вокруг участка с запасом в две. Честность — с
        // радиусом 0 и стартом в углу избы: в счёте только он; закладка — на той же земле со стартом вдали, углы 0, 90, 180, 270.
        // И у края карты: угол вплотную к краю и в клетке-двух от него
        const int n = 32, cx = 20, cy = 18;
        short bump = (short)(SlopeCm + 1);
        var tables = TestWorld.B;
        var town = MapHonestyTests.Norms(("build_cells", 1), ("radius", 0));
        int fits = 0, refused = 0;
        Same("ровный луг", cx, cy, null);
        (string What, Action<MapData, int> Put)[] bad =
        [
            ("вода", (m, i) => m.LandLayer[i] = (byte)Land.Water),
            ("болото", (m, i) => m.LandLayer[i] = (byte)Land.Bog),
            ("скала", (m, i) => m.ItemLayer[i] = (byte)Item.StoneDeposit),
            ("каменистая земля", (m, i) => m.LandLayer[i] = (byte)Land.Stone),
            ($"кочка выше на {bump} см", (m, i) => m.Height[i] += bump),
        ];
        foreach (var (what, put) in bad)
            for (int dy = -2; dy <= 3; dy++)
                for (int dx = -2; dx <= 3; dx++)
                {
                    int x = cx + dx, y = cy + dy;
                    Same($"{what} в ({dx}, {dy}) от угла", cx, cy, m => put(m, m.Index(x, y)));
                }
        foreach (var (x, y) in new[] { (n - 2, cy), (n - 3, cy), (n - 4, cy), (cx, n - 2), (cx, n - 3), (cx, n - 4), (0, cy), (1, cy), (2, cy), (cx, 0), (cx, 1), (cx, 2) })
            Same($"угол ({x}, {y}) у края карты", x, y, null);
        // перед участком — суша: болото в первом ряду с юга и с севера. Под 0 и 180° оно перед дверью (крыльцо и вход), под 90 и
        // 270° — под кучами стройки; опора и кольцо чисты, а места нет ни под одним углом
        int was = refused;
        Same("болото в первом ряду с юга и с севера", cx, cy, m =>
        {
            foreach (var (dx, dy) in new[] { (0, 2), (0, -1) }) m.LandLayer[m.Index(cx + dx, cy + dy)] = (byte)Land.Bog;
        });
        Assert.Equal(was + 1, refused, "болото перед дверью с двух сторон — изба не встаёт ни под одним углом");
        Assert.True(fits > 20 && refused > 20, $"встала {fits}, отказов {refused} — проверке есть что сравнивать");
        // кольцо перепада — по рамке обвода, а не 4 × 4 вокруг участка: у избы со стеной на 1,5 м перед участком (можно до 2,1 м,
        // §12) кочка во втором ряду перед ним — в кольце и у закладки, и у места под город: середина ряда ровно в клетке от стены,
        // кольцо — включительно
        void Long(JsonNode root)
        {
            var house = root["buildings"]!.AsArray().First(x => (string?)x!["id"] == "house")!.AsObject();
            house["outline"] = new JsonArray(new JsonObject { ["x"] = new JsonArray(-3.40, 3.40), ["z"] = new JsonArray(-3.40, 4.50) });
        }
        tables = TestWorld.Patched("buildings", Long);
        town = MapHonestyTests.NormsOn(f =>
        {
            string text = Repo.ReadBalance(f);
            if (f != "buildings") return text;
            var root = JsonNode.Parse(text)!;
            Long(root);
            return root.ToJsonString();
        }, ("build_cells", 1), ("radius", 0));
        int before = refused;
        for (int dy = -2; dy <= 4; dy++)
            for (int dx = -2; dx <= 3; dx++)
            {
                int x = cx + dx, y = cy + dy;
                Same($"стена на 1,5 м вперёд, кочка в ({dx}, {dy}) от угла", cx, cy, m => m.Height[m.Index(x, y)] += bump);
            }
        Assert.True(refused - before >= 4, $"у избы со стеной вперёд кочки отказали {refused - before} раз — кольцу есть что проверять");
        // кочки во втором ряду со всех четырёх сторон: под каждым углом стена смотрит на одну из них, и та — в кольце ровно на его
        // краю; изба не встаёт ни под одним углом. Кольцо 4 × 4 вокруг участка или без края не видело бы ни одной
        was = refused;
        Same("стена на 1,5 м вперёд, кочки во втором ряду со всех сторон", cx, cy, m =>
        {
            foreach (var (dx, dy) in new[] { (0, 3), (0, -2), (-2, 0), (3, 0) }) m.Height[m.Index(cx + dx, cy + dy)] += bump;
        });
        Assert.Equal(was + 1, refused, "кочки во втором ряду со всех сторон — изба не встаёт ни под одним углом");

        void Same(string at, int x, int y, Action<MapData>? put)
        {
            MapData Make(int sx, int sy)
            {
                var m = new MapData(n) { StartX = sx, StartY = sy };
                Array.Fill(m.Height, (short)100);
                put?.Invoke(m);
                return m;
            }
            bool counted = Town(Make(x, y), town) == 1;
            var g = Game.New(tables, new Settings(1, n, Season.Summer), Make(6, 6));
            var codes = new List<string>();
            bool built = false;
            foreach (int angle in new[] { 0, 90, 180, 270 })
            {
                var o = g.Submit(TestWorld.Build("house", x, y, angle));
                codes.Add($"{angle}° {o.Code}");
                if (built = o.Ok) break;
            }
            Assert.Equal(built, counted, $"{at}: закладка — {string.Join(", ", codes)}; место под город — {(counted ? "в счёте" : "нет")}");
            if (built) fits++;
            else refused++;
        }
    }

    [Test("3.5")]
    public static void No_town_line_without_the_field()
    {
        var without = MapHonestyTests.Norms(("build_cells", null));
        Assert.True(Honesty.Check(Flat(), without).Lines.All(l => l.What != Honesty.Town), "поля honest.build_cells нет — строки «место под город» нет");
        var with = Honesty.Check(Flat(), MapHonestyTests.Norms(("build_cells", Norm))).Line(Honesty.Town);
        Assert.Equal((long)Norm, with.Need, "поле есть — строка с нормой из таблиц");
    }

    [Test("3.5")]
    public static void Maps_are_honest_on_50_seeds_of_each_size_with_the_town_norm()
    {
        // норма патчем, пока её нет в map.json (DesignerNorm — заглушка). Все карты честны и все — с первой попытки, кроме
        // названного долга (RingDebt): по решению судьи 30.11 «не с первой» — «мимо», доля повторов — только заявкой с прогоном
        var b = MapHonestyTests.Norms(("build_cells", DesignerNorm));
        var misses = new List<string>();
        var later = new List<string>();
        int maps = 0;
        foreach (int size in MapTests.Sizes(b))
            for (ulong seed = 1; seed <= 50; seed++)
            {
                var (map, report) = MapGen.Generate(b, seed, size, MapTests.North);
                var h = Honesty.Check(map, b);
                maps++;
                if (!h.Ok || !report.Honest)
                    misses.Add($"карта {size}, зерно {seed}: {h.Misses} (попыток {report.Attempts}, честна по отчёту: {report.Honest})");
                if (report.Attempts != 1) later.Add($"({size}, {seed})");
            }
        Assert.Equal(150, maps, "карт проверено");
        Assert.True(misses.Count == 0, "нечестные карты: " + string.Join("; ", misses));
        Assert.Equal(RingDebt, string.Join(" ", later), "не с первой попытки — только долг починки (кольцо); новая карта здесь — «мимо», снятый долг — убрать из RingDebt");
    }

    [Test("3.5")]
    public static void Maps_with_the_town_norm_are_honest_and_rebuilt_roomy_only_when_short()
    {
        var with = MapHonestyTests.Norms(("build_cells", Norm));
        var without = MapHonestyTests.Norms(("build_cells", null));
        int maps = 0, first = 0, roomy = 0, same = 0;
        var misses = new List<string>();
        foreach (int size in MapTests.Sizes(Data))
            for (ulong seed = 1; seed <= 20; seed++)
            {
                var (m, report) = MapGen.Generate(with, seed, size, MapTests.North);
                string at = $"карта {size}, зерно {seed}";
                var h = Honesty.Check(m, with);
                maps++;
                if (!report.Honest || !h.Ok) misses.Add($"{at}: {h.Misses}");
                if (report.Attempts == 1) first++;
                if (report.Repairs.Any(x => x.StartsWith(Rebuilt, StringComparison.Ordinal)))
                {
                    roomy++;
                    RoomyRules(m, report, at);
                }
                else if (report.Attempts == 1)
                {
                    // места хватило с первого раза — карта побайтно та же, что без поля
                    Assert.Equal("", MapTests.Diff(MapGen.Generate(without, seed, size, MapTests.North).Map, m), at + ": расходится слой");
                    same++;
                }
            }
        Assert.True(misses.Count == 0, "нечестные карты: " + string.Join("; ", misses));
        // жадная норма: с холмом сразу за кругом (просьба геймдизайнера 30.11) его склон заходит в круг, и при 800 честны с
        // первой попытки около 93 % карт; при пороге геймдизайнера 700 — все (замер 30.11 на 3000 картах)
        Assert.True(first * 100 >= maps * 90, $"с первой попытки честны {first} карт из {maps}, нужно не меньше 90 %");
        Assert.True(roomy * 2 >= maps && same > 0, $"перестроено просторно {roomy}, как было {same} из {maps} — проверке есть что проверять");
    }

    /// <summary>
    /// Просторная карта: русло в 9–10 клетках от старта (правило 6–10), в круге честности (с клеткой запаса)
    /// озёра и болото не подходят к достижимой суше; холм «сразу за кругом» — ровная вершина за кругом честности:
    /// её середина не ближе R + 1 + 6 клеток (6 — радиус меньшей вершины) и не дальше 30 (просьба геймдизайнера 30.11),
    /// с клеткой допуска на середину ровной вершины.
    /// </summary>
    static void RoomyRules(MapData m, MapReport report, string at)
    {
        int n = m.Size, room = R + 1, nearest = int.MaxValue;
        var reach = Reach(m);
        for (int i = 0; i < m.Cells; i++)
        {
            int d2 = MapData.Dist2(i % n, i / n, m.StartX, m.StartY);
            if (m.WaterAt(i % n, i / n) is { River: true }) nearest = Math.Min(nearest, d2);
            bool lakeOrBog = m.LandLayer[i] == (byte)Land.Bog || m.WaterAt(i % n, i / n) is { River: false };
            if (!lakeOrBog || d2 > room * room) continue;
            for (int k = 0; k < 4; k++)
            {
                int x = i % n + (k == 0 ? 1 : k == 1 ? -1 : 0), y = i / n + (k == 2 ? 1 : k == 3 ? -1 : 0);
                Assert.False(m.In(x, y) && reach[m.Index(x, y)], $"{at}: просторно, а у достижимой суши в круге — {(Land)m.LandLayer[i]} в ({i % n}, {i / n})");
            }
        }
        Assert.True(nearest is >= 81 and <= 100, $"{at}: просторно русло в 9–10 клетках от старта, а ближе всего √{nearest}");
        if (!report.Repairs.Contains(Behind)) return;
        int top2 = HillFromStart2(m), near = R + 1 + 6 - 1, far = 30 + 1;
        Assert.True(top2 >= near * near && top2 <= far * far, $"{at}: холм сразу за кругом, а вершина в √{top2} от старта — нужно {near}…{far} клеток");
    }

    const string Behind = "просторно: холм сразу за кругом честности";

    /// <summary>Квадрат расстояния от старта до середины ровной вершины холма (вся суша на самой большой высоте).</summary>
    static int HillFromStart2(MapData m)
    {
        int top = int.MinValue;
        for (int i = 0; i < m.Cells; i++)
            if (m.LandLayer[i] != (byte)Land.Water) top = Math.Max(top, m.Height[i]);
        long cx = 0, cy = 0, flat = 0;
        for (int i = 0; i < m.Cells; i++)
            if (m.Height[i] == top) { cx += i % m.Size; cy += i / m.Size; flat++; }
        return MapData.Dist2((int)(cx / flat), (int)(cy / flat), m.StartX, m.StartY);
    }

    [Test("3.5")]
    public static void Roomy_hill_stands_right_behind_the_circle_where_it_fits()
    {
        // просьба геймдизайнера 30.11: просторно холм — сразу за кругом, вершиной в 25–30 клетках, а не «дальше по реке».
        // Не влез за кругом (мала карта, река петляет) — стоит как обычно, строкой в отчёте
        var with = MapHonestyTests.Norms(("build_cells", Norm));
        int roomy = 0, behind = 0;
        foreach (int size in MapTests.Sizes(Data))
            for (ulong seed = 1; seed <= 20; seed++)
            {
                var (_, report) = MapGen.Generate(with, seed, size, MapTests.North);
                if (!report.Repairs.Any(x => x.StartsWith(Rebuilt, StringComparison.Ordinal))) continue;
                roomy++;
                if (report.Repairs.Contains(Behind)) behind++;
                else Assert.True(report.Repairs.Contains("просторно: за кругом холм не влез — стоит как обычно")
                    || report.Repairs.Contains("холм под детинец не поместился: карта мала"), $"карта {size}, зерно {seed}: где холм — сказано в отчёте");
            }
        Assert.True(behind * 2 >= roomy && roomy >= 20, $"холм сразу за кругом у {behind} просторных карт из {roomy}, нужно не меньше половины");
    }

    /// <summary>Достижимая суша: заливка от старта по 4 соседям мимо воды и болота.</summary>
    static bool[] Reach(MapData m)
    {
        var reach = new bool[m.Cells];
        var queue = new Queue<int>();
        reach[m.Index(m.StartX, m.StartY)] = true;
        queue.Enqueue(m.Index(m.StartX, m.StartY));
        while (queue.Count > 0)
        {
            int i = queue.Dequeue(), x = i % m.Size, y = i / m.Size;
            foreach (var (ax, ay) in new[] { (x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1) })
            {
                if (!m.In(ax, ay) || reach[m.Index(ax, ay)] || !m.Walkable(ax, ay)) continue;
                reach[m.Index(ax, ay)] = true;
                queue.Enqueue(m.Index(ax, ay));
            }
        }
        return reach;
    }

    [Probe("партия: нечестная карта")]
    [Test("3.5")]
    public static void Game_does_not_start_without_room_for_a_town()
    {
        // в круге радиусом 20 клеток углов всего 1257: на 5000 места нет ни в одной попытке, и просторно тоже
        var greedy = MapHonestyTests.Norms(("build_cells", 5000));
        var e = Assert.Throws<DishonestMapException>(() => Game.New(greedy, new Settings(1, 64, Season.Summer)), "места под город нет");
        Assert.Contains(Honesty.Town, e.Message, "в ошибке — строка, что не сошлась");
        Assert.True(e.Report.Repairs.Any(x => x.StartsWith(Rebuilt, StringComparison.Ordinal)), "до новой попытки карту перестраивали просторнее");
    }
}
