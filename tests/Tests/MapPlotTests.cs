using System.Text.Json.Nodes;
using Votchina.Core.Balance;
using Votchina.Core.Maps;

namespace Votchina.Tests;

/// <summary>
/// Места под клин (механика 3.5, 11.1): квадраты 4×4 целиком на пашне со средним плодородием от нормы. Поле honest.farm_plots
/// необязательное и заменяет строку пашни клетками; пока его нет в map.json, норму ставим патчем (<see cref="MapHonestyTests.Norms"/>).
/// </summary>
public static class MapPlotTests
{
    const int Size = 64, S = 32, Need = 10;

    static readonly Lazy<BalanceData> plots = new(() => MapHonestyTests.Norms(("farm_plots", Need)));
    static BalanceData B => plots.Value;
    static long Good => B.Map.Honest.FarmFertility.Value.Raw;
    static int R => B.Map.Honest.Radius.Value.Whole32;

    /// <summary>Луг 64×64 на одной высоте, старт в середине.</summary>
    static MapData Flat()
    {
        var m = new MapData(Size) { StartX = S, StartY = S };
        Array.Fill(m.Height, (short)100);
        return m;
    }

    /// <summary>Луг с озером 5×4 под стартом, в нём рыба по норме: пруд починке не нужен, клинья он не тронет.</summary>
    static MapData WithLake()
    {
        var m = Flat();
        for (int y = S + 10; y < S + 14; y++)
            for (int x = S - 2; x <= S + 2; x++)
            {
                int i = m.Index(x, y);
                m.LandLayer[i] = (byte)Land.Water;
                m.WaterLayer[i] = 1;
                m.Height[i] = -120;
            }
        m.Waters.Add(new WaterBody { Id = 1, River = false, Cells = 20, Fish = B.Map.Nature.FishStock.Value });
        return m;
    }

    /// <summary>Пашня прямоугольником w×h с левым верхним углом (x0, y0), у каждой клетки плодородие f.</summary>
    static void Field(MapData m, int x0, int y0, int w, int h, long f)
    {
        for (int y = y0; y < y0 + h; y++)
            for (int x = x0; x < x0 + w; x++)
            {
                int i = m.Index(x, y);
                m.LandLayer[i] = (byte)Land.Arable;
                m.Fertility[i] = (short)f;
            }
    }

    static long Plots(MapData m, BalanceData b) => Honesty.Check(m, b).Line(Honesty.FarmPlots).Have;

    [Probe("карта: честность")]
    [Test("3.5")]
    public static void Plots_are_whole_4x4_squares_of_arable_with_mean_fertility_from_the_norm()
    {
        int x0 = S + 8, y0 = S - 2, r = R;   // квадрат за площадкой старта и в радиусе
        long good = Good;
        (string What, Action<MapData> Put, long Want)[] cases =
        [
            ("квадрат 4×4, плодородие ровно от нормы", m => Field(m, x0, y0, 4, 4, good), 1),
            ("клетка на единицу слабее — среднее ниже нормы", m => { Field(m, x0, y0, 4, 4, good); m.Fertility[m.Index(x0, y0)]--; }, 0),
            ("слабая клетка среди сильных — в счёт среднее", m => { Field(m, x0, y0, 4, 4, good + 1); m.Fertility[m.Index(x0, y0)] = (short)(good - 15); }, 1),
            ("4×3 — не клин", m => Field(m, x0, y0, 4, 3, good), 0),
            ("в квадрате клетка луга", m => { Field(m, x0, y0, 4, 4, good); m.LandLayer[m.Index(x0 + 3, y0 + 3)] = (byte)Land.Meadow; }, 0),
            ("8×4 — два клина", m => Field(m, x0, y0, 8, 4, good), 2),
            ("7×7 — один: квадраты не перекрываются", m => Field(m, x0, y0, 7, 7, good), 1),
            ("8×8 — четыре", m => Field(m, x0, y0, 8, 8, good), 4),
            ("квадрат задел площадку старта", m => Field(m, S + 2, S - 2, 4, 4, good), 0),
            ($"угол квадрата на √{r * r + 1} — за радиусом", m => Field(m, S + r - 3, S - 1, 4, 4, good), 0),
            ("квадрат у самого края радиуса — в счёт", m => Field(m, S + r - 4, S - 1, 4, 4, good), 1),
            ("за кольцом воды — не дойти", m =>
            {
                Field(m, x0, y0, 4, 4, good);
                for (int y = y0 - 1; y <= y0 + 4; y++)
                    for (int x = x0 - 1; x <= x0 + 4; x++)
                        if (x == x0 - 1 || x == x0 + 4 || y == y0 - 1 || y == y0 + 4) m.LandLayer[m.Index(x, y)] = (byte)Land.Water;
            }, 0),
        ];
        foreach (var (what, put, want) in cases)
        {
            var m = Flat();
            put(m);
            Assert.Equal(want, Plots(m, B), $"мест под клин, когда {what}");
        }
        // граница нормы: 20×8 — ровно 10 клиньев
        var at = Flat();
        Field(at, S - 10, S - 17, 20, 8, good);
        var line = Honesty.Check(at, B).Line(Honesty.FarmPlots);
        Assert.True(line.Ok && line.Have == Need, $"ровно на норме — проходит: {line.Have} из {line.Need}");
        var above = Honesty.Check(at, MapHonestyTests.Norms(("farm_plots", Need + 1))).Line(Honesty.FarmPlots);
        Assert.Equal(above.Need - 1, above.Have, "на клин меньше нормы");
        Assert.False(above.Ok, "на клин меньше нормы проходит");
    }

    [Test("3.5")]
    public static void Plots_line_replaces_the_farm_cells_line()
    {
        var cells = MapHonestyTests.Norms();
        Assert.True(Honesty.Check(Flat(), cells).Lines.Any(l => l.What == Honesty.Farm), "без farm_plots — строка пашни клетками");
        Assert.True(Honesty.Check(Flat(), cells).Lines.All(l => l.What != Honesty.FarmPlots), "без farm_plots — строки клиньев нет");
        var lines = Honesty.Check(Flat(), B).Lines;
        Assert.True(lines.Any(l => l.What == Honesty.FarmPlots) && lines.All(l => l.What != Honesty.Farm), "с farm_plots — строка клиньев вместо строки клеток");
        Assert.Equal(Honesty.FarmPlots, Honesty.FarmLine(B), "имя строки пашни по таблицам");
        Assert.Equal(Honesty.Farm, Honesty.FarmLine(cells), "имя строки пашни по таблицам без клиньев");
        // farm_cells можно убрать, когда есть farm_plots; нет обоих — таблицы не грузятся
        Assert.True(Load(keepPlots: true).Ok, "farm_plots без farm_cells — таблицы грузятся");
        var none = Load(keepPlots: false);
        Assert.False(none.Ok, "ни farm_plots, ни farm_cells — таблицы не грузятся");
        Assert.Contains("farm_plots", string.Join("; ", none.Errors), "ошибка называет поле");
    }

    static LoadResult Load(bool keepPlots) => BalanceLoader.Load(n =>
    {
        string text = Repo.ReadBalance(n);
        if (n != "map") return text;
        var root = JsonNode.Parse(text)!;
        var honest = root["honest"]!.AsObject();
        honest.Remove("farm_cells");
        honest.Remove("farm_plots");
        if (keepPlots) honest["farm_plots"] = new JsonObject { ["name"] = "мест под клин", ["v"] = Need, ["unit"] = "клин", ["st"] = "прикидка" };
        return root.ToJsonString();
    });

    [Probe("карта: починка")]
    [Test("3.4")]
    public static void Repair_lays_plots_on_meadow_and_raises_weak_fields_first()
    {
        var m = WithLake();
        long good = Good;
        Field(m, S - 10, S - 17, 16, 4, good);              // 4 клина есть
        Field(m, S + 8, S - 2, 4, 4, good);                  // квадрат, где слабая одна клетка из 16:
        int weak = m.Index(S + 8, S - 2);
        m.Fertility[weak] = (short)(good - 400);              // среднее ниже нормы — пока не клин
        Assert.Equal(4L, Plots(m, B), "до починки — 4 клина");
        string notes = string.Join("; ", MapRepair.Repair(m, B, MapTests.North, 1));
        var line = Honesty.Check(m, B).Line(Honesty.FarmPlots);
        Assert.True(line.Ok, $"после починки мест под клин {line.Have} из {line.Need} · {notes}");
        Assert.True(m.Fertility[weak] >= good, $"квадрат почти готов — подняли его слабую клетку ({m.Fertility[weak]} ‰) · {notes}");
        Assert.Contains("места под клин: было 4 из 10, сложено ещё", notes, "заметка — сколько было и сколько сложено");
        for (int i = 0; i < m.Cells; i++)
            if (m.LandLayer[i] == (byte)Land.Arable) Assert.Equal(Item.None, (Item)m.ItemLayer[i], "на пашне предметов нет");
    }

    [Probe("карта: починка")]
    [Test("3.4")]
    public static void Trees_take_farmland_only_beyond_the_counted_plots()
    {
        // деревьев нет, свободной земли в кольце нет (камень): досадить лес можно только на пашню. 10 клиньев ровно на норме
        // лес не трогает; одиннадцатый — сверх нормы, на нём лес встаёт
        foreach (var (spare, planted) in new[] { (false, false), (true, true) })
        {
            var m = WithLake();
            long good = Good;
            Field(m, S - 10, S - 17, 20, 8, good);
            if (spare) Field(m, S + 8, S + 6, 4, 4, good);
            int c = B.Map.Honest.StartClearingCells.Value.Whole32, r = R;
            for (int i = 0; i < m.Cells; i++)
            {
                int d2 = MapData.Dist2(i % Size, i / Size, S, S);
                if (d2 > c * c && d2 <= r * r && m.LandLayer[i] == (byte)Land.Meadow) m.LandLayer[i] = (byte)Land.Stone;
            }
            string notes = string.Join("; ", MapRepair.Repair(m, B, MapTests.North, 1));
            var line = Honesty.Check(m, B).Line(Honesty.FarmPlots);
            Assert.True(line.Ok, $"клиньев {line.Have} из {line.Need} — лес их не взял · {notes}");
            Assert.Equal(planted, notes.Contains("деревья: досажено", StringComparison.Ordinal), $"{(spare ? "лишний клин — лес на нём" : "клинья на норме — леса нет")} · {notes}");
        }
    }

    [Test("3.5")]
    public static void Maps_are_honest_on_50_seeds_of_each_size_with_farm_plots_10()
    {
        // норма клиньев патчем, пока её нет в map.json: внесёт — гейт не покраснеет
        var misses = new List<string>();
        foreach (int size in MapTests.Sizes(B))
            for (ulong seed = 1; seed <= 50; seed++)
            {
                var (map, report) = MapGen.Generate(B, seed, size, MapTests.North);
                var h = Honesty.Check(map, B);
                if (!h.Ok || report.Attempts != 1 || !report.Honest)
                    misses.Add($"карта {size}, зерно {seed}: {h.Misses} (попыток {report.Attempts})");
            }
        Assert.True(misses.Count == 0, "нечестные карты: " + string.Join("; ", misses));
    }
}
