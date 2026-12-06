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
    /// <summary>Прежняя норма пашни клетками (30.11, «это 10 клиньев») — если в map.json её уже нет.</summary>
    const int FarmCells = 160;

    static readonly Lazy<BalanceData> cells = new(() => Norms());

    /// <summary>Таблицы как в map.json, пашня — клетками (<see cref="Norms"/>): тесты этого файла — про строку «пашня от нормы плодородия».</summary>
    static BalanceData Data => cells.Value;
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
        var farm = Fill(m, S - 8, S - 18, 10, h.FarmCells!.Value.Whole32, i => Field(m, i, Good));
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

    /// <summary>
    /// Таблицы с другими нормами честности: map.json → honest.ключ (null — поля нет). Файлы не трогаем.
    /// Пашня — клетками (farm_cells), если вызов сам не назвал farm_plots: здесь тесты своих строк, и строка пашни у них одна,
    /// что бы ни лежало в map.json; места под клин проверяет MapPlotTests.
    /// </summary>
    internal static BalanceData Norms(params (string Key, int? V)[] norms) => NormsOn(Repo.ReadBalance, norms);

    /// <summary>То же на своих таблицах: read — текст файла по имени (например, постройки без обводов).</summary>
    internal static BalanceData NormsOn(Func<string, string> read, params (string Key, int? V)[] norms)
    {
        var r = BalanceLoader.Load(n =>
        {
            string text = read(n);
            if (n != "map") return text;
            var root = JsonNode.Parse(text)!;
            var honest = root["honest"]!.AsObject();
            if (!norms.Any(x => x.Key == "farm_plots"))
            {
                honest.Remove("farm_plots");
                if (honest["farm_cells"] is null) honest["farm_cells"] = new JsonObject { ["name"] = "farm_cells", ["v"] = FarmCells, ["unit"] = "клетка", ["st"] = "прикидка" };
            }
            foreach (var (key, v) in norms)
            {
                if (v is null) honest.Remove(key);
                else if (honest[key] is JsonObject field) field["v"] = v;
                else honest[key] = new JsonObject { ["name"] = key, ["v"] = v, ["unit"] = "клетка", ["st"] = "прикидка" };
            }
            return root.ToJsonString();
        });
        Assert.True(r.Ok, "таблицы с другими нормами грузятся: " + string.Join("; ", r.Errors));
        return r.Data!;
    }

    /// <summary>Строки отчёта «попытка N не честна: …» — номера N по порядку.</summary>
    internal static string Tries(MapReport report) => string.Join(",", report.Repairs
        .Where(x => x.StartsWith("попытка ", StringComparison.Ordinal))
        .Select(x => x.Split(' ')[1]));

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

    /// <summary>
    /// Место под город ровно на норме таблиц b: камень на свободном лугу в радиусе — через клетку и через ряд, так что каждый
    /// убирает 4 угла избы, — потом по клетке сразу за радиусом внизу (каждая убирает 1–3 угла), пока углов не станет столько,
    /// сколько велит норма. Камень не трогает другие строки: он проходим, а глина и камень для ломки — предметы, не земля.
    /// Изба угла (S + r, S) цела — её срезает подсадка «на единицу ниже».
    /// </summary>
    static List<int> TownStones(BalanceData b)
    {
        var m = AtNorm().Map;
        int r = Data.Map.Honest.Radius.Value.Whole32;
        long need = b.Map.Honest.BuildCells!.Value.Whole, have = TownHave(m, b);
        Assert.True(have >= need, $"карта на норме: углов избы {have}, меньше нормы {need} — карту на норме так не собрать");
        var inside = new List<int>();
        var below = new List<int>();
        for (int y = 0; y < Size; y++)
            for (int x = 0; x < Size; x++)
            {
                int d2 = MapData.Dist2(x, y, S, S), i = m.Index(x, y);
                if (m.LandLayer[i] != (byte)Land.Meadow || m.ItemLayer[i] != 0 || (x >= S + r - 2 && Math.Abs(y - S) <= 2)) continue;
                if (d2 <= r * r && (x - S) % 2 == 0 && (y - S) % 2 == 0) inside.Add(i);
                else if (d2 > r * r && d2 <= (r + 2) * (r + 2) && y > S + r / 2) below.Add(i);
            }
        var stones = new List<int>();
        foreach (int i in inside.Concat(below))
        {
            if (have == need) break;
            m.LandLayer[i] = (byte)Land.Stone;
            long now = TownHave(m, b);
            if (now < need) { m.LandLayer[i] = (byte)Land.Meadow; continue; }
            have = now;
            stones.Add(i);
        }
        Assert.Equal(need, have, "место под город сведено ровно к норме");
        return stones;
    }

    static long TownHave(MapData m, BalanceData b) => Honesty.Check(m, b).Line(Honesty.Town).Have;

    [Probe("карта: честность")]
    [Test("3.5")]
    public static void Each_line_passes_at_the_norm_and_misses_one_below()
    {
        // строка «место под город» — с нормой из map.json; нет там поля — с нормой, равной месту на этой карте: заглушку
        // порога (MapTownTests.DesignerNorm, до слова геймдизайнера о кольце) камнями в круге не достать — кольцо 30.11
        var b = Data.Map.Honest.BuildCells is null
            ? Norms(("build_cells", (int)TownHave(AtNorm().Map, MapTownTests.WithTown)))
            : MapTownTests.WithTown;
        var stones = TownStones(b);
        int r = Data.Map.Honest.Radius.Value.Whole32;
        Plot Fresh()
        {
            var p = AtNorm();
            foreach (int i in stones) p.Map.LandLayer[i] = (byte)Land.Stone;
            return p;
        }
        var h = Honesty.Check(Fresh().Map, b);
        Assert.True(h.Ok, "карта на норме честна: " + h.Misses);
        Assert.True(h.Lines.Any(l => l.What == Honesty.Town), "строка «место под город» в отчёте есть");
        foreach (var l in h.Lines.Where(l => l.What != Honesty.Clearing))
            Assert.Equal(l.Need, l.Have, $"строка «{l.What}» ровно на норме");
        (string What, Action<Plot> Cut)[] cuts =
        [
            // клетка за радиусом — только в избе угла (r, 0)
            (Honesty.Town, p => p.Map.LandLayer[p.Map.Index(S + r + 1, S)] = (byte)Land.Stone),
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
            var p = Fresh();
            cut(p);
            var line = Honesty.Check(p.Map, b).Line(what);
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
    public static void Rock_counts_from_a_reachable_neighbour_and_walls_off_what_lies_behind()
    {
        // скала для ломки — во всю клетку, клетка закрыта (решение геймдизайнера 02.12): камнетёс бьёт её с соседней клетки —
        // место камня в счёт, если до соседней дойти; а сама скала — препятствие, как болото у рыбы
        var p = AtNorm();
        p.Map.ItemLayer[p.Clay[^1]] = 0; // место глины — скалой в стороне от остальных мест
        int spot = p.Map.Index(S + 12, S + 12);
        Assert.True(p.Map.LandLayer[spot] == (byte)Land.Meadow && p.Map.ItemLayer[spot] == 0 && Line(p.Map, Honesty.ClayStone).Have == Line(p.Map, Honesty.ClayStone).Need - 1,
            "клетка (S + 12, S + 12) — свободный луг, мест глины на одно меньше нормы");
        p.Map.ItemLayer[spot] = (byte)Item.StoneDeposit;
        var line = Line(p.Map, Honesty.ClayStone);
        Assert.Equal(line.Need, line.Have, "скала — в счёт: до соседних клеток дойти можно");
        foreach (var (dx, dy) in new[] { (1, 0), (-1, 0), (0, 1), (0, -1) })
            p.Map.LandLayer[p.Map.Index(spot % Size + dx, spot / Size + dy)] = (byte)Land.Bog;
        line = Line(p.Map, Honesty.ClayStone);
        Assert.Equal(line.Need - 1, line.Have, "скала среди болота — не в счёт: встать рядом негде");
        // берег озера — скалы: до воды не дойти, рыба не в счёт
        var q = AtNorm();
        var m = q.Map;
        foreach (int i in q.Lake)
            foreach (var (dx, dy) in new[] { (1, 0), (-1, 0), (0, 1), (0, -1) })
            {
                int j = m.Index(i % Size + dx, i / Size + dy);
                if (m.LandLayer[j] != (byte)Land.Water) m.ItemLayer[j] = (byte)Item.StoneDeposit;
            }
        var fish = Line(m, Honesty.Fish);
        Assert.Equal(0L, fish.Have, "рыба за стеной скал не в счёт");
        Assert.False(fish.Ok, "вода с рыбой за скалами — «мимо»");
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
                    // холм с плечом: суша не ниже вершины − 3 м (там встанут стены детинца)
                    if (was[i] >= top - 300 && m.LandLayer[i] != (byte)Land.Water) cut++;
                    if (MapData.Dist2(i % size, i / size, m.StartX, m.StartY) <= 25) pad++;
                }
                if (cut + pad > 0) misses.Add($"карта {size}, зерно {seed}: срезано клеток холма {cut}, площадки {pad}");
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
        // в круге радиусом 20 клеток столько деревьев не встанет; место под город снято явно: на карте 32 круг честности
        // обрезан краями, и у иной попытки промахов было бы два (место под город проверяет MapTownTests)
        var greedy = Norms(("trees", 99_999), ("build_cells", null));
        var e = Assert.Throws<DishonestMapException>(() => Game.New(greedy, s), "ни одна попытка не честна");
        Assert.False(e.Report.Honest, "отчёт знает, что карта нечестна");
        // разведка 04, шаг 8: «не больше восьми» — число из правила, а не та же константа
        Assert.Equal(8, e.Report.Attempts, "перебраны все восемь попыток");
        Assert.Equal("1,2,3,4,5,6,7,8", Tries(e.Report), "по строке «попытка N не честна» на каждую попытку");
        Assert.Contains("зерну 1", e.Message, "в ошибке — зерно");
        Assert.Contains(Honesty.Trees, e.Message, "и строка, что не сошлась");
        // все восемь попыток промахиваются по одной строке — при равных промахах лучшей остаётся первая
        var (map, report) = MapGen.Generate(greedy, 1, 32, MapTests.North);
        string first = report.Repairs[0];
        Assert.Equal(first[(first.IndexOf(": ", StringComparison.Ordinal) + 2)..], Honesty.Check(map, greedy).Misses, "отдана первая попытка: " + first);
    }

    [Test("3.4")]
    public static void Game_forest_grows_the_next_wood_when_the_biggest_is_boxed_in()
    {
        // На этих зёрнах самый большой лес зажат сильной пашней на норме, камнем, краем радиуса и недостижимыми клетками.
        // Раньше починка тут сдавалась и честной выходила только вторая попытка (замер 30.11 после берега без обрывов: порча
        // «растёт только самый большой лес» роняет первую попытку у 4 карт из 1200 — 64/151, 64/364, 96/62, 96/319).
        // Замер — на картах без места под город: с полем иная карта перестраивается «просторно», и это уже другая карта.
        var b = Norms(("build_cells", null));
        foreach (var (size, seed) in new[] { (64, 151UL), (64, 364UL), (96, 62UL), (96, 319UL) })
        {
            var (m, report) = MapGen.Generate(b, seed, size, MapTests.North);
            string at = $"карта {size}, зерно {seed}: " + string.Join("; ", report.Repairs);
            Assert.Equal(1, report.Attempts, at + " — честна с первой попытки");
            Assert.True(report.Repairs.Any(s => s.StartsWith("лес для дичи: прирос", StringComparison.Ordinal)), at + " — лес для дичи дорастила починка");
            Assert.True(Honesty.Check(m, b).Line(Honesty.GameForest).Ok, at);
        }
    }

    [Test("3.4")]
    public static void Repair_heals_90_maps_broken_on_many_lines()
    {
        // Подсадка «сломана по многим строкам» на 30 зёрнах каждого размера: лес в радиусе стал лугом, предметов нет,
        // пашня слабая, рыбы нет. До 30.11 трём картам из 90 не хватало леса для дичи (64/2, 64/11, 128/26).
        // Место под город починка не лечит — его даёт генератор («просторно», новая попытка) — и бережёт: пруд не уводит его
        // ниже нормы (Pond_does_not_take_the_town_below_the_norm). Поэтому поле здесь снято явно: без рыбы на карте у самой
        // нормы места пруду честно нет, и это не поломка починки.
        var b = Norms(("build_cells", null));
        int r = b.Map.Honest.Radius.Value.Whole32;
        long lo = Data.Map.Land.Fertility.LoValue.Raw;
        var misses = new List<string>();
        foreach (int size in MapTests.Sizes(Data))
            for (ulong seed = 1; seed <= 30; seed++)
            {
                var m = MapGen.Generate(b, seed, size, MapTests.North).Map;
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
                MapRepair.Repair(m, b, MapTests.North, seed);
                var h = Honesty.Check(m, b);
                if (!h.Ok) misses.Add($"карта {size}, зерно {seed}: {h.Misses}");
            }
        Assert.True(misses.Count == 0, "после починки нечестны: " + string.Join("; ", misses));
    }
    [Test("3.4")]
    public static void Map_honest_only_on_the_fifth_attempt_still_starts_a_game()
    {
        // лес для дичи 700 клеток: у зерна 3 на карте 128 честна только пятая попытка (замер 30.11, без места под город)
        var b = Norms(("game_forest_cells", 700), ("build_cells", null));
        var (map, report) = MapGen.Generate(b, 3, 128, MapTests.North);
        string at = "карта 128, зерно 3: " + string.Join("; ", report.Repairs);
        Assert.Equal(5, report.Attempts, at + " — попыток");
        Assert.True(report.Honest && Honesty.Check(map, b).Ok, at + " — пятая попытка честна");
        Assert.Equal("1,2,3,4", Tries(report), at + " — до неё четыре нечестных");
        var g = Game.New(b, new Settings(3, 128, Season.Summer));
        Assert.Equal("", MapTests.Diff(map, g.W.Map), "партия — на той же карте, что дал генератор");
        Assert.True(g.W.Buildings.Count > 0, "партия начата: на старте стоят постройки");
    }

    [Probe("партия: нечестная карта")]
    [Test("3.4")]
    public static void Dishonest_map_is_the_attempt_with_the_fewest_misses()
    {
        // деревьев не хватит ни разу; лес для дичи 700 — только в пятой попытке (зерно 3, карта 128, без места под город)
        var b = Norms(("trees", 99_999), ("game_forest_cells", 700), ("build_cells", null));
        var (map, report) = MapGen.Generate(b, 3, 128, MapTests.North);
        Assert.False(report.Honest, "ни одна попытка не честна");
        Assert.True(map is { Size: 128 }, "лучшая из нечестных карт отдана, а не пусто");
        var tries = report.Repairs.Where(x => x.StartsWith("попытка ", StringComparison.Ordinal))
            .Select(x => x[(x.IndexOf(": ", StringComparison.Ordinal) + 2)..]).ToList();
        int fewest = tries.Min(t => t.Split("; ").Length);
        Assert.True(tries.Any(t => t.Split("; ").Length > fewest), "попытки разные по числу промахов: " + string.Join(" | ", tries));
        Assert.Equal(tries.First(t => t.Split("; ").Length == fewest), Honesty.Check(map, b).Misses, "отдана первая попытка с наименьшим числом промахов");
    }

    [Probe("карта: починка")]
    [Test("3.4")]
    public static void Pond_does_not_take_the_town_below_the_norm()
    {
        // рыбы нет; норма места под город — ровно столько углов, сколько есть: любой пруд её нарушит — пруда нет, и это сказано.
        // На 60 углов меньше — пруд встаёт (он съедает около 30), и место под город всё равно в норме
        long have = Honesty.Check(AtNorm().Map, MapTownTests.WithTown).Line(Honesty.Town).Have;
        foreach (var (norm, dug) in new[] { (have, false), (have - 60, true) })
        {
            var b = Norms(("build_cells", (int)norm));
            var m = AtNorm().Map;
            m.Waters[0].Fish = Fx.Zero;
            string notes = string.Join("; ", MapRepair.Repair(m, b, MapTests.North, 1));
            var town = Honesty.Check(m, b).Line(Honesty.Town);
            Assert.True(town.Ok, $"норма {norm}: место под город {town.Have} из {town.Need} — пруд его не уводит ниже нормы · {notes}");
            Assert.Equal(dug, notes.Contains("выкопан пруд", StringComparison.Ordinal), $"норма {norm}: пруд {(dug ? "выкопан" : "не копали")} · {notes}");
            if (!dug) Assert.Contains("место под город ушло бы ниже нормы", notes, "заметка говорит, почему пруда нет");
        }
    }

    [Probe("карта: починка")]
    [Test("3.4")]
    public static void Pond_spares_the_hill_shoulder_from_top_minus_3_m()
    {
        // вершина 10 м — в углу карты; клетка у первого места пруда (верх кольца) на «вершина − 3 м» цела, на сантиметр ниже — опущена
        foreach (var (cm, kept) in new[] { (700, true), (699, false) })
        {
            var m = AtNorm().Map;
            m.Height[m.Index(0, 0)] = 1000;
            int shoulder = m.Index(S + 3, S - 17);
            m.Height[shoulder] = (short)cm;
            m.Waters[0].Fish = Fx.Zero;
            string notes = Repair(m);
            Assert.Contains("выкопан пруд", notes, "рыбы нет — пруд");
            Assert.Equal(kept, m.Height[shoulder] == cm, $"клетка на {cm} см при вершине 1000 см: {(kept ? "цела" : "опущена берегом")} · {notes}");
        }
    }

    [Probe("карта: починка")]
    [Test("3.4")]
    public static void Pond_spares_the_start_pad_to_root_25_and_not_root_26()
    {
        // середина старта высокая — вершины выше площадки нет, бережёт одна площадка: до √25 от старта цела, на √26 — опущена
        foreach (var (dx, kept) in new[] { (0, true), (1, false) })
        {
            var m = AtNorm().Map;
            int start = m.Index(S, S), cell = m.Index(S + dx, S - 5);
            m.Height[start] = 1000;
            m.Height[cell] = 1000;
            m.Waters[0].Fish = Fx.Zero;
            string notes = Repair(m);
            Assert.Contains("выкопан пруд", notes, "рыбы нет — пруд");
            Assert.Equal(1000, (int)m.Height[start], "середина старта цела");
            Assert.Equal(kept, m.Height[cell] == 1000, $"клетка на √{dx * dx + 25} от старта: {(kept ? "цела" : "опущена берегом")} · {notes}");
        }
    }

    [Probe("карта: починка")]
    [Test("3.4")]
    public static void Game_forest_does_not_grow_over_an_ash_site()
    {
        var p = AtNorm();
        var m = p.Map;
        m.LandLayer[p.Wood[^1]] = (byte)Land.Meadow;   // сплошного леса на клетку меньше, дерево цело
        int ash = m.Index(S + 8, S - 6);              // луг вплотную к лесу для дичи
        Assert.Equal(Land.Forest, (Land)m.LandLayer[m.Index(S + 9, S - 6)], "пепелище — у самого леса");
        m.ItemLayer[ash] = (byte)Item.AshSite;
        string notes = Repair(m);
        Assert.True(Line(m, Honesty.GameForest).Ok, "лес для дичи дорос · " + notes);
        Assert.Equal(Land.Meadow, (Land)m.LandLayer[ash], "пепелище осталось лугом · " + notes);
        Assert.Equal(Item.AshSite, (Item)m.ItemLayer[ash], "и пепелищем");
        Assert.Equal(0, (int)m.TreeLayer[ash], "дерево на пепелище не посажено");
    }
}
