using System.Text.Json.Nodes;
using Votchina.Core;
using Votchina.Core.Balance;
using Votchina.Core.Maps;
using Votchina.Core.Sim;

namespace Votchina.Tests;

/// <summary>
/// Честность (3.5, 3.6) и починка (3.4) на карте, собранной руками: каждая строка ровно на норме из map.json.
/// Так видно и «на норме — проходит», и «на единицу ниже — мимо», и границы радиуса, поляны и плодородия.
/// </summary>
public static class MapHonestyTests
{
    const int Size = 64, S = 32, LandCm = 100;

    static BalanceData Data => MapTests.Data;
    static long Good => Data.Map.Honest.FarmFertility.Value.Raw;

    /// <summary>Карта на норме и где что лежит: лес для дичи, пашня, озеро, глина, ягоды, борти.</summary>
    sealed record Plot(MapData Map, List<int> Wood, List<int> Copse, List<int> Farm, List<int> Lake, List<int> Clay, List<int> Forage, List<int> Bees);

    /// <summary>
    /// Луг 64×64, старт в середине. Сплошной лес — ровно на норме дичи, остальные деревья — отдельной рощей,
    /// пашня, озеро с рыбой, глина и ягоды — ровно по норме, борти — на первых деревьях леса. Всё за поляной и в радиусе.
    /// </summary>
    static Plot AtNorm()
    {
        var h = Data.Map.Honest;
        int game = h.GameForestCells.Value.Whole32, trees = h.Trees.Value.Whole32, clay = h.ClayStoneSpots.Value.Whole32;
        Assert.True(trees >= game, "норма деревьев не меньше леса для дичи — иначе карту на норме так не собрать");
        var m = new MapData(Size) { StartX = S, StartY = S };
        Array.Fill(m.Height, (short)LandCm);
        var wood = Fill(m, S + 9, S - 6, 12, game, i => Tree(m, i));
        var copse = Fill(m, S - 18, S - 5, 10, trees - game, i => Tree(m, i));
        var farm = Fill(m, S - 8, S - 18, 10, h.FarmCells.Value.Whole32, i => Field(m, i, Good));
        var lake = Fill(m, S - 2, S + 10, 4, h.FishWaterCells.Value.Whole32, i => Wet(m, i));
        m.Waters.Add(new WaterBody { Id = 1, River = false, Cells = lake.Count, Fish = Data.Map.Nature.FishStock.Value });
        var clayAt = Fill(m, S - 6, S + 16, 1, clay, i => m.ItemLayer[i] = (byte)Item.Clay);
        var forage = Fill(m, S - 6 + clay, S + 16, 1, h.ForageSpots.Value.Whole32, i => m.ItemLayer[i] = (byte)Item.Berries);
        var bees = wood.Take(h.BeeTrees.Value.Whole32).ToList();
        foreach (int i in bees) m.ItemLayer[i] = (byte)Item.BeeTree;
        return new Plot(m, wood, copse, farm, lake, clayAt, forage, bees);
    }

    /// <summary>count клеток столбцами высотой rows от (x0, y0); каждая — свободный луг за поляной и в радиусе.</summary>
    static List<int> Fill(MapData m, int x0, int y0, int rows, int count, Action<int> put)
    {
        int r = Data.Map.Honest.Radius.Value.Whole32, c = Data.Map.Honest.StartClearingCells.Value.Whole32;
        var cells = new List<int>();
        for (int k = 0; k < count; k++)
        {
            int x = x0 + k / rows, y = y0 + k % rows, d2 = MapData.Dist2(x, y, S, S), i = m.Index(x, y);
            Assert.True(d2 > c * c && d2 <= r * r, $"карта на норме: клетка ({x}, {y}) за поляной и в радиусе");
            Assert.True(m.LandLayer[i] == (byte)Land.Meadow && m.ItemLayer[i] == 0, $"карта на норме: клетка ({x}, {y}) ещё свободна");
            put(i);
            cells.Add(i);
        }
        return cells;
    }

    static void Tree(MapData m, int i)
    {
        m.LandLayer[i] = (byte)Land.Forest;
        m.TreeLayer[i] = (byte)TreeKind.Spruce;
        m.Growth[i] = 100;
    }

    static void Field(MapData m, int i, long fertility)
    {
        m.LandLayer[i] = (byte)Land.Arable;
        m.Fertility[i] = (short)fertility;
    }

    static void Wet(MapData m, int i)
    {
        m.LandLayer[i] = (byte)Land.Water;
        m.WaterLayer[i] = 1;
        m.Height[i] = -120;
    }

    static HonestyLine Line(MapData m, string what) => Honesty.Check(m, Data).Line(what);

    /// <summary>Свободный луг в кольце починки — камень: ни пашни, ни леса там не сделать.</summary>
    static void Stony(MapData m)
    {
        int r = Data.Map.Honest.Radius.Value.Whole32, c = Data.Map.Honest.StartClearingCells.Value.Whole32;
        for (int i = 0; i < m.Cells; i++)
        {
            int d2 = MapData.Dist2(i % Size, i / Size, S, S);
            if (d2 > c * c && d2 <= r * r && m.LandLayer[i] == (byte)Land.Meadow && m.ItemLayer[i] == 0) m.LandLayer[i] = (byte)Land.Stone;
        }
    }

    static void ToStone(MapData m, IEnumerable<int> cells)
    {
        foreach (int i in cells)
        {
            m.LandLayer[i] = (byte)Land.Stone;
            m.TreeLayer[i] = 0;
            m.Growth[i] = 0;
            m.Fertility[i] = 0;
        }
    }

    static string Repair(MapData m) => string.Join("; ", MapRepair.Repair(m, Data, MapTests.North, 1));

    [Probe("карта: починка")]
    [Test("3.4")]
    public static void Repair_plants_no_trees_on_farmland_that_is_only_at_the_norm()
    {
        var p = AtNorm();
        Stony(p.Map);
        ToStone(p.Map, p.Copse.Take(10));   // деревьев на 10 меньше нормы, досадить можно только на пашню — а её ровно норма
        string notes = Repair(p.Map);
        var farm = Line(p.Map, Honesty.Farm);
        Assert.Equal(farm.Need, farm.Have, "пашня ровно на норме — лес на неё не садят · " + notes);
        Assert.Contains("не дотянуть до нормы: " + Honesty.Trees, notes, "заметка честно говорит, чего не хватило");
    }

    [Probe("карта: починка")]
    [Test("3.4")]
    public static void Game_forest_takes_strong_farmland_only_above_the_norm()
    {
        var p = AtNorm();
        var m = p.Map;
        var strip = Fill(m, S + 9, S - 7, 1, 10, i => Field(m, i, Good));   // сильная пашня вдоль леса
        ToStone(m, p.Farm.Take(strip.Count - 3));                           // сверх нормы — 3 клетки
        Fill(m, S - 15, S - 5, 10, 10, i => Tree(m, i));                      // деревья целы,
        ToStone(m, p.Wood.TakeLast(10));                                      // а лес для дичи на 10 клеток меньше
        Stony(m);
        string notes = Repair(m);
        var farm = Line(m, Honesty.Farm);
        Assert.Equal(farm.Need, farm.Have, "лес для дичи взял пашни ровно сверх нормы · " + notes);
        Assert.Contains("не дотянуть до нормы: " + Honesty.GameForest, notes, "заметка честно говорит, чего не хватило");
    }

    [Probe("карта: починка")]
    [Test("3.4")]
    public static void Farmland_cuts_the_big_wood_only_above_the_game_norm()
    {
        var p = AtNorm();
        var m = p.Map;
        // деревья сверх нормы — в грибной роще, которую не рубят (места заняты); пашни нет совсем
        Fill(m, S + 4, S + 7, 10, 60, i => { Tree(m, i); m.ItemLayer[i] = (byte)Item.Mushrooms; });
        ToStone(m, p.Farm);
        Stony(m);
        string notes = Repair(m);
        var game = Line(m, Honesty.GameForest);
        Assert.True(game.Ok, $"лес для дичи пашня не режет ниже нормы с запасом: {game.Have} из {game.Need} · " + notes);
        Assert.Contains("не дотянуть до нормы: " + Honesty.Farm, notes, "заметка честно говорит, чего не хватило");
    }

    [Probe("карта: починка")]
    [Test("3.4")]
    public static void Pond_keeps_three_cells_from_other_water()
    {
        var p = AtNorm();
        var m = p.Map;
        // земля поднимается от озера: самое низкое место для пруда — у самого озера
        for (int i = 0; i < m.Cells; i++)
        {
            if (m.LandLayer[i] == (byte)Land.Water) continue;
            int away = p.Lake.Min(j => Math.Max(Math.Abs(i % Size - j % Size), Math.Abs(i / Size - j / Size)));
            m.Height[i] = (short)(LandCm + 10 * away);
        }
        m.Waters[0].Fish = Fx.Zero;
        string notes = Repair(m);
        Assert.Contains("выкопан пруд", notes, "рыбы нет — пруд");
        int near = int.MaxValue;
        for (int i = 0; i < m.Cells; i++)
            if (m.WaterLayer[i] == 2)
                foreach (int j in p.Lake) near = Math.Min(near, MapData.Dist2(i % Size, i / Size, j % Size, j / Size));
        Assert.True(near >= 9, $"от пруда до озера не меньше трёх клеток, а ближе всего — √{near}");
    }

    [Probe("карта: честность")]
    [Test("3.5")]
    public static void Each_line_passes_at_the_norm_and_misses_one_below()
    {
        var h = Honesty.Check(AtNorm().Map, Data);
        Assert.True(h.Ok, "карта на норме честна: " + h.Misses);
        foreach (var l in h.Lines.Where(l => l.What != Honesty.Clearing))
            Assert.Equal(l.Need, l.Have, $"строка «{l.What}» ровно на норме");
        (string What, Action<Plot> Cut)[] cuts =
        [
            (Honesty.Trees, p => p.Map.TreeLayer[p.Wood[^1]] = 0),                  // земля — лес, дерева нет
            (Honesty.Farm, p => p.Map.Fertility[p.Farm[^1]] = (short)(Good - 1)),
            (Honesty.Fish, p => { p.Map.LandLayer[p.Lake[^1]] = (byte)Land.Meadow; p.Map.WaterLayer[p.Lake[^1]] = 0; }),
            (Honesty.ClayStone, p => p.Map.ItemLayer[p.Clay[^1]] = 0),
            (Honesty.Forage, p => p.Map.ItemLayer[p.Forage[^1]] = 0),
            (Honesty.Bees, p => p.Map.ItemLayer[p.Bees[^1]] = 0),
            (Honesty.GameForest, p => p.Map.LandLayer[p.Wood[^1]] = (byte)Land.Meadow),  // дерево цело, сплошного леса меньше
        ];
        foreach (var (what, cut) in cuts)
        {
            var p = AtNorm();
            cut(p);
            var line = Line(p.Map, what);
            Assert.Equal(line.Need - 1, line.Have, $"«{what}» на единицу ниже нормы");
            Assert.False(line.Ok, $"«{what}» на единицу ниже нормы проходит");
        }
    }

    [Probe("карта: честность")]
    [Test("3.5")]
    public static void Radius_counts_a_cell_at_root_400_and_not_at_root_401()
    {
        int r = Data.Map.Honest.Radius.Value.Whole32;
        Assert.True(S + r < Size, "граница радиуса на карте");
        (string What, Action<MapData, int> Put)[] kinds =
        [
            (Honesty.Trees, Tree),
            (Honesty.Farm, (m, i) => Field(m, i, Good)),
            (Honesty.Fish, Wet),
            (Honesty.ClayStone, (m, i) => m.ItemLayer[i] = (byte)Item.StoneDeposit),
            (Honesty.Forage, (m, i) => m.ItemLayer[i] = (byte)Item.Mushrooms),
            (Honesty.Bees, (m, i) => { Tree(m, i); m.ItemLayer[i] = (byte)Item.BeeTree; }),
        ];
        foreach (var (what, put) in kinds)
            foreach (var (dy, gain) in new[] { (0, 1L), (1, 0L) })
            {
                var p = AtNorm();
                long before = Line(p.Map, what).Have;
                put(p.Map, p.Map.Index(S + r, S + dy));
                Assert.Equal(gain, Line(p.Map, what).Have - before, $"«{what}»: клетка на √{r * r + dy * dy} от старта");
            }
        // лес для дичи: отросток от сплошного леса до границы радиуса
        foreach (var (dy, gain) in new[] { (0, 2L), (1, 1L) })
        {
            var p = AtNorm();
            long before = Line(p.Map, Honesty.GameForest).Have;
            p.Map.LandLayer[p.Map.Index(S + r - 1, S + dy)] = (byte)Land.Forest;
            p.Map.LandLayer[p.Map.Index(S + r, S + dy)] = (byte)Land.Forest;
            Assert.Equal(gain, Line(p.Map, Honesty.GameForest).Have - before, $"лес для дичи: отросток до √{r * r + dy * dy}");
        }
    }

    [Probe("карта: честность")]
    [Test("3.6")]
    public static void Tree_at_8_0_from_the_start_misses_and_at_8_1_passes()
    {
        int c = Data.Map.Honest.StartClearingCells.Value.Whole32;
        var near = AtNorm().Map;
        Tree(near, near.Index(S + c, S));
        Assert.False(Line(near, Honesty.Clearing).Ok, $"дерево в ({c}, 0) от старта — на поляне");
        var far = AtNorm().Map;
        Tree(far, far.Index(S + c, S + 1));
        Assert.True(Line(far, Honesty.Clearing).Ok, $"дерево в ({c}, 1) от старта — за поляной");
    }

    [Probe("карта: честность")]
    [Test("3.5")]
    public static void Farm_counts_fertility_from_0_800_and_not_0_799()
    {
        foreach (var (f, gain) in new[] { (Good, 1L), (Good - 1, 0L) })
        {
            var m = AtNorm().Map;
            long before = Line(m, Honesty.Farm).Have;
            Field(m, m.Index(S + 12, S + 12), f);
            Assert.Equal(gain, Line(m, Honesty.Farm).Have - before, $"пашня с плодородием {f} ‰");
        }
    }

    [Probe("карта: честность")]
    [Test("3.5")]
    public static void Probe_fish_behind_a_bog_does_not_count()
    {
        var p = AtNorm();
        var m = p.Map;
        // берег озера — болото: до воды не дойти
        foreach (int i in p.Lake)
            foreach (var (dx, dy) in new[] { (1, 0), (-1, 0), (0, 1), (0, -1) })
            {
                int j = m.Index(i % Size + dx, i / Size + dy);
                if (m.LandLayer[j] != (byte)Land.Water) m.LandLayer[j] = (byte)Land.Bog;
            }
        var line = Line(m, Honesty.Fish);
        Assert.Equal(0L, line.Have, "рыба за болотом не в счёт");
        Assert.False(line.Ok, "вода с рыбой за болотом — «мимо»");
    }

    [Probe("карта: честность")]
    [Test("3.5")]
    public static void Probe_bee_tree_without_a_tree_does_not_count()
    {
        var p = AtNorm();
        p.Map.TreeLayer[p.Bees[0]] = 0;   // борть на месте, дерева нет
        var line = Line(p.Map, Honesty.Bees);
        Assert.Equal(line.Need - 1, line.Have, "борть без дерева не в счёт");
        Assert.False(line.Ok, "борти без дерева — «мимо»");
    }

    [Probe("карта: починка")]
    [Test("3.6")]
    public static void Repair_takes_forest_places_off_the_clearing_with_the_trees()
    {
        var m = AtNorm().Map;
        int mush = m.Index(S + 7, S), bee = m.Index(S + 6, S + 2), berry = m.Index(S + 2, S + 6);
        foreach (int i in new[] { mush, bee, berry }) Tree(m, i);
        m.ItemLayer[mush] = (byte)Item.Mushrooms;
        m.ItemLayer[bee] = (byte)Item.BeeTree;
        m.ItemLayer[berry] = (byte)Item.Berries;
        Assert.False(Line(m, Honesty.Clearing).Ok, "до починки на поляне лес");
        var notes = string.Join("; ", MapRepair.Repair(m, Data, MapTests.North, 1));
        var h = Honesty.Check(m, Data);
        Assert.True(h.Ok, "после починки карта честна: " + h.Misses + " · " + notes);
        foreach (int i in new[] { mush, bee, berry })
            Assert.Equal(Land.Meadow, (Land)m.LandLayer[i], "лес на поляне стал лугом");
        Assert.Equal(Item.None, (Item)m.ItemLayer[mush], "грибы ушли вместе с лесом");
        Assert.Equal(Item.None, (Item)m.ItemLayer[bee], "борть ушла вместе с деревом");
        Assert.Equal(Item.Berries, (Item)m.ItemLayer[berry], "ягоды растут и на лугу — остались");
        Assert.Contains("убрано деревьев 3, лесных мест 2", notes, "заметка о поляне");
    }

    [Probe("карта: починка")]
    [Test("3.4")]
    public static void Pond_spares_the_hill_top_and_the_start_pad()
    {
        int dug = 0, maps = 0;
        var misses = new List<string>();
        foreach (int size in MapTests.Sizes(Data))
            for (ulong seed = 1; seed <= 10; seed++)
            {
                var m = MapGen.Generate(Data, seed, size, MapTests.North).Map;
                var was = (short[])m.Height.Clone();
                int top = int.MinValue;
                for (int i = 0; i < m.Cells; i++)
                    if (m.LandLayer[i] != (byte)Land.Water) top = Math.Max(top, m.Height[i]);
                foreach (var w in m.Waters) w.Fish = Fx.Zero;
                var notes = MapRepair.Repair(m, Data, MapTests.North, seed);
                maps++;
                if (notes.Any(s => s.Contains("выкопан пруд", StringComparison.Ordinal))) dug++;
                int cut = 0, pad = 0;
                for (int i = 0; i < m.Cells; i++)
                {
                    if (m.Height[i] == was[i]) continue;
                    if (was[i] == top && m.LandLayer[i] != (byte)Land.Water) cut++;
                    if (MapData.Dist2(i % size, i / size, m.StartX, m.StartY) <= 25) pad++;
                }
                if (cut + pad > 0) misses.Add($"карта {size}, зерно {seed}: срезано клеток вершины {cut}, площадки {pad}");
            }
        Assert.True(misses.Count == 0, "пруд срезал холм или площадку: " + string.Join("; ", misses));
        Assert.True(dug * 2 >= maps, $"пруд выкопан на {dug} картах из {maps} — проверке есть что проверять");
    }

    [Probe("партия: нечестная карта")]
    [Test("3.5")]
    public static void Game_does_not_start_on_a_dishonest_map()
    {
        var s = new Settings(1, 32, Season.Summer);
        Assert.True(Game.New(Data, s).W.Map.Size == 32, "на честной карте партия начинается");
        var greedy = BalanceLoader.Load(n =>
        {
            string text = Repo.ReadBalance(n);
            if (n != "map") return text;
            var root = JsonNode.Parse(text)!;
            root["honest"]!["trees"]!["v"] = 99_999; // в круге радиусом 20 клеток столько деревьев не встанет
            return root.ToJsonString();
        });
        Assert.True(greedy.Ok, "таблицы с жадной нормой грузятся");
        var e = Assert.Throws<DishonestMapException>(() => Game.New(greedy.Data!, s), "ни одна попытка не честна");
        Assert.False(e.Report.Honest, "отчёт знает, что карта нечестна");
        Assert.Equal(MapGen.MaxAttempts, e.Report.Attempts, "перебраны все попытки");
        Assert.Contains("зерну 1", e.Message, "в ошибке — зерно");
        Assert.Contains(Honesty.Trees, e.Message, "и строка, что не сошлась");
    }

    [Test("3.4")]
    public static void Game_forest_grows_the_next_wood_when_the_biggest_is_boxed_in()
    {
        // На этих зёрнах самый большой лес зажат сильной пашней на норме, камнем, краем радиуса и недостижимыми клетками.
        // Раньше починка тут сдавалась и честной выходила только вторая попытка (замер 30.11: 3 карты из 1200).
        foreach (var (size, seed) in new[] { (64, 364UL), (96, 319UL), (128, 190UL) })
        {
            var (m, report) = MapGen.Generate(Data, seed, size, MapTests.North);
            string at = $"карта {size}, зерно {seed}: " + string.Join("; ", report.Repairs);
            Assert.Equal(1, report.Attempts, at + " — честна с первой попытки");
            Assert.True(report.Repairs.Any(s => s.StartsWith("лес для дичи: прирос", StringComparison.Ordinal)), at + " — лес для дичи дорастила починка");
            Assert.True(Line(m, Honesty.GameForest).Ok, at);
        }
    }

    [Test("3.4")]
    public static void Repair_heals_90_maps_broken_on_many_lines()
    {
        // Подсадка «сломана по многим строкам» на 30 зёрнах каждого размера: лес в радиусе стал лугом, предметов нет,
        // пашня слабая, рыбы нет. До 30.11 трём картам из 90 не хватало леса для дичи (64/2, 64/11, 128/26).
        int r = Data.Map.Honest.Radius.Value.Whole32;
        long lo = Data.Map.Land.Fertility.LoValue.Raw;
        var misses = new List<string>();
        foreach (int size in MapTests.Sizes(Data))
            for (ulong seed = 1; seed <= 30; seed++)
            {
                var m = MapGen.Generate(Data, seed, size, MapTests.North).Map;
                for (int i = 0; i < m.Cells; i++)
                {
                    if (MapData.Dist2(i % size, i / size, m.StartX, m.StartY) > r * r) continue;
                    m.ItemLayer[i] = 0;
                    if (m.LandLayer[i] == (byte)Land.Arable) m.Fertility[i] = (short)lo;
                    if (m.LandLayer[i] != (byte)Land.Forest) continue;
                    m.LandLayer[i] = (byte)Land.Meadow;
                    m.TreeLayer[i] = 0;
                    m.Growth[i] = 0;
                }
                foreach (var w in m.Waters) w.Fish = Fx.Zero;
                MapRepair.Repair(m, Data, MapTests.North, seed);
                var h = Honesty.Check(m, Data);
                if (!h.Ok) misses.Add($"карта {size}, зерно {seed}: {h.Misses}");
            }
        Assert.True(misses.Count == 0, "после починки нечестны: " + string.Join("; ", misses));
    }
}
