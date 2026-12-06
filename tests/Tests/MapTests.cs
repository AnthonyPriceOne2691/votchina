using System.Diagnostics;
using System.Security.Cryptography;
using System.Text;
using Votchina.Core;
using Votchina.Core.Balance;
using Votchina.Core.Maps;

namespace Votchina.Tests;

/// <summary>Карта (механика §3): генератор от старта по зерну, честность (3.5), поляна (3.6), починка (3.4).</summary>
public static class MapTests
{
    public static BalanceData Data { get; } = BalanceLoader.LoadDir(Repo.Balance).Data!;
    public const string North = "north";
    /// <summary>Площадка старта: амбар 3×4 и две избы 2×2 (заявка к генератору, 29.11; амбар 3×4 — с 02.12).</summary>
    const int Pad = 5;

    public static int[] Sizes(BalanceData b) =>
        [b.Map.Size.Small.Value.Whole32, b.Map.Size.Normal.Value.Whole32, b.Map.Size.War.Value.Whole32];

    static int Normal => Data.Map.Size.Normal.Value.Whole32;
    static int Radius => Data.Map.Honest.Radius.Value.Whole32;
    static int Clear => Data.Map.Honest.StartClearingCells.Value.Whole32;

    static MapData Make(ulong seed, int size) => MapGen.Generate(Data, seed, size, North).Map;

    /// <summary>Первый слой, где карты расходятся, или пустая строка.</summary>
    internal static string Diff(MapData a, MapData b)
    {
        if (a.Size != b.Size || a.StartX != b.StartX || a.StartY != b.StartY) return "старт";
        if (!a.Height.AsSpan().SequenceEqual(b.Height)) return "высота";
        if (!a.LandLayer.AsSpan().SequenceEqual(b.LandLayer)) return "земля";
        if (!a.Fertility.AsSpan().SequenceEqual(b.Fertility)) return "плодородие";
        if (!a.TreeLayer.AsSpan().SequenceEqual(b.TreeLayer)) return "деревья";
        if (!a.Growth.AsSpan().SequenceEqual(b.Growth)) return "рост";
        if (!a.ItemLayer.AsSpan().SequenceEqual(b.ItemLayer)) return "предметы";
        if (!a.WaterLayer.AsSpan().SequenceEqual(b.WaterLayer)) return "вода";
        if (a.Waters.Count != b.Waters.Count) return "число водоёмов";
        for (int i = 0; i < a.Waters.Count; i++)
        {
            var (x, y) = (a.Waters[i], b.Waters[i]);
            if (x.Id != y.Id || x.River != y.River || x.Cells != y.Cells || x.Fish != y.Fish) return $"водоём {x.Id}";
        }
        return "";
    }

    /// <summary>Отпечаток карты: SHA-256 по старту, всем слоям и водоёмам, первые 16 знаков.</summary>
    internal static string Hash(MapData m)
    {
        var bytes = new List<byte>();
        bytes.AddRange(BitConverter.GetBytes(m.StartX));
        bytes.AddRange(BitConverter.GetBytes(m.StartY));
        foreach (short h in m.Height) bytes.AddRange(BitConverter.GetBytes(h));
        bytes.AddRange(m.LandLayer);
        foreach (short f in m.Fertility) bytes.AddRange(BitConverter.GetBytes(f));
        bytes.AddRange(m.TreeLayer);
        bytes.AddRange(m.Growth);
        bytes.AddRange(m.ItemLayer);
        bytes.AddRange(m.WaterLayer);
        foreach (var w in m.Waters) bytes.AddRange(Encoding.UTF8.GetBytes($"{w.Id},{w.River},{w.Cells},{w.Fish.Raw};"));
        return Convert.ToHexString(SHA256.HashData(bytes.ToArray()))[..16];
    }

    [Test("3.4")]
    public static void Maps_without_the_optional_fields_match_the_reference()
    {
        // Эталон 30.11: без необязательных полей честности (honest.build_cells, honest.farm_plots) карты побайтно прежние.
        // Ловит и правку генератора, которую не видят другие тесты (порча NearAlong + 1 меняла 798 карт из 1200 при зелёных
        // тестах). Таблицы карты и края — замороженные копии 30.11 (Fixtures/reference-*.json): числа геймдизайнера эталон
        // не роняют, его роняет только код генератора. Эталон меняется только намеренно — правкой генератора, с записью
        // в журнал баланса: что поменялось и на скольких картах. Сменён 30.11: холм отошёл от воды на 5 клеток и берег без
        // обрывов (суша у воды не выше 1,3 м) — разошлись все 1200 карт (зёрна 1–400 × 64/96/128). Сменён 02.12: скала для
        // ломки во всю клетку — закрыта для заливки честности, под деревом её нет, лес для дичи на неё не растёт (решение
        // геймдизайнера 02.12) — разошлись 1130 из 1200, все честны с первой попытки.
        var r = BalanceLoader.Load(n => n is "map" or "regions"
            ? File.ReadAllText(Path.Combine(Repo.Root, "tests", "Tests", "Fixtures", $"reference-{n}.json"))
            : Repo.ReadBalance(n));
        Assert.True(r.Ok, "замороженные таблицы эталона грузятся: " + string.Join("; ", r.Errors));
        var b = r.Data!;
        Assert.True(b.Map.Honest.BuildCells is null && b.Map.Honest.FarmPlots is null, "в таблицах эталона необязательных полей нет");
        (int Size, ulong Seed, string Hash)[] reference =
        [
            (64, 1, "424DCC4257649583"), (64, 2, "3BB361A49159F5F9"),
            (96, 1, "14215F2E5A22538B"), (96, 2, "A74D46AC24EF7E21"),
            (128, 1, "75CA20FFEF3BC9C1"), (128, 2, "DBC63ACCC742B72D"),
        ];
        var wrong = new List<string>();
        foreach (var (size, seed, hash) in reference)
        {
            string got = Hash(MapGen.Generate(b, seed, size, North).Map);
            if (got != hash) wrong.Add($"карта {size}, зерно {seed}: эталон {hash}, вышло {got}");
        }
        Assert.True(wrong.Count == 0, "карты разошлись с эталоном: " + string.Join("; ", wrong));
    }

    [Probe("карта: скала без дерева")]
    [Test("3.3")]
    public static void No_rock_shares_a_cell_with_a_tree()
    {
        // скала для ломки — во всю клетку (решение геймдизайнера 02.12): дерева в её клетке нет ни после раскладки, ни после
        // починки. До 02.12 камень на склоне холма ложился и под дерево (около 7 клеток на карту 64), а лес для дичи рос на скалы
        int rocks = 0;
        foreach (int size in Sizes(Data))
            for (ulong seed = 1; seed <= 40; seed++)
            {
                var m = Make(seed, size);
                for (int i = 0; i < m.Cells; i++)
                {
                    if (m.ItemLayer[i] != (byte)Item.StoneDeposit) continue;
                    rocks++;
                    Assert.True(m.TreeLayer[i] == 0, $"карта {size}, зерно {seed}: скала и дерево в клетке ({i % size}, {i / size})");
                }
            }
        Assert.True(rocks > 1000, $"скал на картах {rocks} — проверять было что");
    }

    [Probe("карта: скала на суше")]
    [Test("3.3")]
    public static void No_rock_lies_on_water_or_bog()
    {
        // скала — во всю клетку на твёрдой земле (06.12): ни на воде, ни на болоте ни после раскладки, ни после починки. Зимой по
        // льду ходят (13.6) — скала на льду закрыла бы переход; ход по ней закрыт и так (RockTests), но генератор её туда не кладёт
        var rocks = new Dictionary<Land, int>();
        foreach (int size in Sizes(Data))
            for (ulong seed = 1; seed <= 40; seed++)
            {
                var m = Make(seed, size);
                for (int i = 0; i < m.Cells; i++)
                {
                    if (m.ItemLayer[i] != (byte)Item.StoneDeposit) continue;
                    var land = (Land)m.LandLayer[i];
                    rocks[land] = rocks.GetValueOrDefault(land) + 1;
                    Assert.True(land is not (Land.Water or Land.Bog), $"карта {size}, зерно {seed}: скала на земле «{land}» в клетке ({i % size}, {i / size})");
                }
            }
        // проверять было что: скалы и на каменистой земле, и на склоне холма — на лугу
        Assert.True(rocks.GetValueOrDefault(Land.Stone) > 1000 && rocks.GetValueOrDefault(Land.Meadow) > 100,
            "скал по земле: " + string.Join(", ", rocks.Select(kv => $"{kv.Key} {kv.Value}")));
    }

    [Test("3.4")]
    public static void Same_seed_gives_the_same_map_and_another_seed_another()
    {
        foreach (int size in Sizes(Data))
        {
            var (a, ra) = MapGen.Generate(Data, 42, size, North);
            var (b, rb) = MapGen.Generate(Data, 42, size, North);
            Assert.Equal("", Diff(a, b), $"карта {size}, зерно 42 дважды — расходится слой");
            Assert.Equal(ra.Attempts, rb.Attempts, "попыток столько же");
            Assert.Equal(string.Join(" | ", ra.Repairs), string.Join(" | ", rb.Repairs), "починки те же");
            var c = Make(43, size);
            Assert.True(Diff(a, c) != "", $"карта {size}: зерно 43 даёт другую карту");
            Assert.False(a.Height.AsSpan().SequenceEqual(c.Height), $"карта {size}: у зерна 43 другой рельеф");
        }
    }

    [Test("3.5")]
    public static void Maps_are_honest_on_50_seeds_of_each_size()
    {
        var misses = new List<string>();
        int maps = 0;
        foreach (int size in Sizes(Data))
            for (ulong seed = 1; seed <= 50; seed++)
            {
                var (map, report) = MapGen.Generate(Data, seed, size, North);
                var h = Honesty.Check(map, Data);
                maps++;
                // повторы прячут поломки починки: честна с первой попытки, и отчёт это знает
                if (!h.Ok || report.Attempts != 1 || !report.Honest)
                    misses.Add($"карта {size}, зерно {seed}: {h.Misses} (попыток {report.Attempts}, честна по отчёту: {report.Honest})");
            }
        Assert.Equal(150, maps, "карт проверено");
        Assert.True(misses.Count == 0, "нечестные карты: " + string.Join("; ", misses));
    }

    [Test("3.6")]
    public static void Start_sits_on_a_clearing_and_a_flat_buildable_pad()
    {
        foreach (int size in Sizes(Data))
            for (ulong seed = 1; seed <= 10; seed++)
            {
                var m = Make(seed, size);
                int sx = m.StartX, sy = m.StartY, h0 = m.HeightAt(sx, sy);
                string at = $"карта {size}, зерно {seed}";
                Assert.True(Math.Abs(sx - size / 2) <= size / 10 && Math.Abs(sy - size / 2) <= size / 10, $"{at}: старт у середины, а он ({sx}, {sy})");
                for (int y = 0; y < size; y++)
                    for (int x = 0; x < size; x++)
                    {
                        int d2 = MapData.Dist2(x, y, sx, sy);
                        if (d2 <= Clear * Clear) Assert.False(m.HasTree(x, y), $"{at}: дерево на поляне в ({x}, {y})");
                        if (d2 > Pad * Pad) continue;
                        Assert.True(m.BuildableLand(x, y), $"{at}: на площадке старта земля не под стройку в ({x}, {y}): {m.LandAt(x, y)}");
                        Assert.Equal(Item.None, m.ItemAt(x, y), $"{at}: предмет на площадке старта в ({x}, {y})");
                        Assert.Equal(h0, m.HeightAt(x, y), $"{at}: площадка старта ровная, ({x}, {y})");
                    }
            }
    }

    [Test("3.1")]
    public static void Tree_kinds_on_a_normal_map_follow_the_region()
    {
        var f = Data.RegionOrThrow(North).Forest;
        (TreeKind Kind, long Share)[] want =
            [(TreeKind.Spruce, f.Spruce.Value.Raw), (TreeKind.Pine, f.Pine.Value.Raw), (TreeKind.Birch, f.Birch.Value.Raw), (TreeKind.Oak, f.Oak.Value.Raw)];
        for (ulong seed = 1; seed <= 6; seed++)
        {
            var m = Make(seed, Normal);
            var count = new int[5];
            long[] shore = new long[5];
            var water = WaterDistance(m);
            int total = 0;
            for (int i = 0; i < m.Cells; i++)
            {
                if (m.TreeLayer[i] == 0) continue;
                count[m.TreeLayer[i]]++;
                shore[m.TreeLayer[i]] += water[i];
                total++;
            }
            Assert.True(total > 1000, $"зерно {seed}: деревьев на карте {Normal} больше тысячи (их {total})");
            foreach (var (kind, share) in want)
            {
                long got = count[(int)kind] * 1000L / total;
                Assert.True(Math.Abs(got - share) <= 30, $"зерно {seed}: доля {kind} {got} ‰, у края {share} ‰ (допуск ±30 ‰)");
            }
            // места по условиям: дуб у реки, сосна посуше ели
            long Mean(TreeKind k) => count[(int)k] == 0 ? 0 : shore[(int)k] / count[(int)k];
            Assert.True(Mean(TreeKind.Oak) < Mean(TreeKind.Spruce), $"зерно {seed}: дуб ближе к воде, чем ель");
            Assert.True(Mean(TreeKind.Pine) > Mean(TreeKind.Oak), $"зерно {seed}: сосна дальше от воды, чем дуб");
        }
    }

    /// <summary>Расстояние до воды в шагах по 4 соседям — для проверок «у реки».</summary>
    static int[] WaterDistance(MapData m)
    {
        int n = m.Size;
        var d = new int[n * n];
        var queue = new Queue<int>();
        for (int i = 0; i < d.Length; i++)
        {
            d[i] = m.LandLayer[i] == (byte)Land.Water ? 0 : int.MaxValue;
            if (d[i] == 0) queue.Enqueue(i);
        }
        while (queue.Count > 0)
        {
            int i = queue.Dequeue(), x = i % n, y = i / n;
            foreach (var (nx, ny) in new[] { (x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1) })
            {
                if (!m.In(nx, ny) || d[ny * n + nx] != int.MaxValue) continue;
                d[ny * n + nx] = d[i] + 1;
                queue.Enqueue(ny * n + nx);
            }
        }
        return d;
    }

    [Test("3.3")]
    public static void Fertility_lives_only_on_arable_land_within_the_table_range()
    {
        long lo = Data.Map.Land.Fertility.LoValue.Raw, hi = Data.Map.Land.Fertility.HiValue.Raw;
        foreach (int size in Sizes(Data))
            for (ulong seed = 1; seed <= 5; seed++)
            {
                var m = Make(seed, size);
                for (int i = 0; i < m.Cells; i++)
                {
                    int f = m.Fertility[i];
                    if (m.LandLayer[i] == (byte)Land.Arable)
                        Assert.True(f >= lo && f <= hi, $"карта {size}, зерно {seed}: плодородие пашни {f} вне {lo}…{hi}");
                    else Assert.Equal(0, f, $"карта {size}, зерно {seed}: плодородие у {(Land)m.LandLayer[i]}");
                }
            }
    }

    [Test("3.3")]
    public static void Every_land_kind_shows_up_on_a_normal_map()
    {
        for (ulong seed = 1; seed <= 10; seed++)
        {
            var m = Make(seed, Normal);
            var seen = new int[7];
            foreach (byte k in m.LandLayer) seen[k]++;
            foreach (Land k in Enum.GetValues<Land>())
                Assert.True(seen[(int)k] > 0, $"зерно {seed}: на карте {Normal} нет вида земли {k}");
            Assert.True(seen[(int)Land.Forest] > m.Cells / 3, $"зерно {seed}: север лесной — лес больше трети карты");
        }
    }

    [Test("3.3")]
    public static void Waters_are_numbered_in_a_row_and_hold_fish()
    {
        var fish = Data.Map.Nature.FishStock.Value;
        foreach (int size in Sizes(Data))
            for (ulong seed = 1; seed <= 5; seed++)
            {
                var m = Make(seed, size);
                string at = $"карта {size}, зерно {seed}";
                Assert.True(m.Waters.Count >= 2, $"{at}: русло и хоть одно озеро");
                Assert.True(m.Waters.Any(w => w.River) && m.Waters.Any(w => !w.River), $"{at}: есть и река, и озеро");
                var cells = new int[m.Waters.Count + 1];
                for (int i = 0; i < m.Cells; i++)
                {
                    bool wet = m.LandLayer[i] == (byte)Land.Water;
                    int id = m.WaterLayer[i];
                    Assert.True(wet == (id != 0), $"{at}: номер водоёма только у воды (клетка {i})");
                    cells[id]++;
                }
                for (int k = 0; k < m.Waters.Count; k++)
                {
                    var w = m.Waters[k];
                    Assert.Equal(k + 1, w.Id, $"{at}: номера подряд");
                    Assert.Equal(cells[w.Id], w.Cells, $"{at}: клеток у водоёма {w.Id}");
                    Assert.Equal(fish, w.Fish, $"{at}: рыбы в водоёме {w.Id}");
                }
            }
    }

    [Test("3.3")]
    public static void One_water_plane_and_no_cliffs_off_the_hill()
    {
        const int Cliff = 110, HillReach = 22, TopCells = 113;   // ровная вершина — не меньше круга радиуса 6
        foreach (int size in Sizes(Data))
            for (ulong seed = 1; seed <= 5; seed++)
            {
                var m = Make(seed, size);
                string at = $"карта {size}, зерно {seed}";
                int top = int.MinValue;
                for (int i = 0; i < m.Cells; i++)
                {
                    bool wet = m.LandLayer[i] == (byte)Land.Water;
                    Assert.True(wet ? m.Height[i] < 0 : m.Height[i] > 0, $"{at}: вода ниже нуля, суша выше (клетка {i}: {m.Height[i]})");
                    if (!wet) top = Math.Max(top, m.Height[i]);
                }
                long cx = 0, cy = 0, flat = 0;
                for (int i = 0; i < m.Cells; i++)
                    if (m.Height[i] == top) { cx += i % size; cy += i / size; flat++; }
                Assert.True(flat >= TopCells, $"{at}: вершина холма ровная, {flat} клеток");
                Assert.True(top is >= 900 and <= 1500, $"{at}: холм 9–15 м, а он {top} см");
                cx /= flat;
                cy /= flat;
                for (int y = 0; y < size; y++)
                    for (int x = 0; x < size; x++)
                    {
                        if (m.LandAt(x, y) == Land.Water || MapData.Dist2(x, y, (int)cx, (int)cy) <= HillReach * HillReach) continue;
                        for (int dy = 0; dy <= 1; dy++)
                            for (int dx = -1; dx <= 1; dx++)
                            {
                                int ax = x + dx, ay = y + dy;
                                if ((dy == 0 && dx <= 0) || !m.In(ax, ay) || m.LandAt(ax, ay) == Land.Water) continue;
                                int step = Math.Abs(m.HeightAt(ax, ay) - m.HeightAt(x, y));
                                Assert.True(step <= Cliff, $"{at}: обрыв {step} см между ({x}, {y}) и ({ax}, {ay}) вдали от холма");
                            }
                    }
            }
    }

    [Test("3.3")]
    public static void Land_by_the_water_stands_at_most_1_3_m_above_it()
    {
        // берег без обрывов (находка окна 30.11: у холма — до 11,7 м прямо у воды): суша рядом с водой (8 соседей) не выше
        // 30 см над водой и ещё метра — как обрыв между клетками суши. На холме тоже: его склон к воде сходит на суше
        const int Bank = 130;
        var high = new List<string>();
        foreach (int size in Sizes(Data))
            for (ulong seed = 1; seed <= 100; seed++)
            {
                var m = Make(seed, size);
                int top = 0;
                for (int y = 0; y < size; y++)
                    for (int x = 0; x < size; x++)
                        if (m.LandAt(x, y) != Land.Water && NextToWater(m, x, y)) top = Math.Max(top, m.HeightAt(x, y));
                if (top > Bank) high.Add($"карта {size}, зерно {seed}: {top} см");
            }
        Assert.True(high.Count == 0, $"суша у воды выше {Bank} см на {high.Count} картах из 300: " + string.Join("; ", high.Take(10)));
    }

    static bool NextToWater(MapData m, int x, int y)
    {
        for (int dy = -1; dy <= 1; dy++)
            for (int dx = -1; dx <= 1; dx++)
                if (m.In(x + dx, y + dy) && m.LandAt(x + dx, y + dy) == Land.Water) return true;
        return false;
    }

    [Test("3.3")]
    public static void River_crosses_the_map_and_passes_near_the_start()
    {
        foreach (int size in Sizes(Data))
            for (ulong seed = 1; seed <= 10; seed++)
            {
                var m = Make(seed, size);
                string at = $"карта {size}, зерно {seed}";
                var edges = new HashSet<int>();
                int nearest = int.MaxValue;
                for (int y = 0; y < size; y++)
                    for (int x = 0; x < size; x++)
                    {
                        var w = m.WaterAt(x, y);
                        if (w is null || !w.River) continue;
                        nearest = Math.Min(nearest, MapData.Dist2(x, y, m.StartX, m.StartY));
                        if (x == 0) edges.Add(0);
                        if (x == size - 1) edges.Add(1);
                        if (y == 0) edges.Add(2);
                        if (y == size - 1) edges.Add(3);
                    }
                Assert.True(edges.Count >= 2, $"{at}: русло входит и выходит на краях (краёв {edges.Count})");
                Assert.True(nearest is >= 36 and <= 100, $"{at}: русло в 6–10 клетках от старта, а ближняя вода — √{nearest}");
            }
    }

    [Test("3.3")]
    public static void Trees_and_items_sit_where_they_belong()
    {
        var ash = Data.Map.Land.AshSites;
        foreach (int size in Sizes(Data))
            for (ulong seed = 1; seed <= 5; seed++)
            {
                var m = Make(seed, size);
                string at = $"карта {size}, зерно {seed}";
                int ashes = 0;
                for (int i = 0; i < m.Cells; i++)
                {
                    var land = (Land)m.LandLayer[i];
                    bool tree = m.TreeLayer[i] != 0;
                    Assert.True(tree == (land == Land.Forest), $"{at}: дерево — на каждой клетке леса и только там (клетка {i}, {land})");
                    Assert.Equal(tree ? 100 : 0, (int)m.Growth[i], $"{at}: рост дерева на старте");
                    var item = (Item)m.ItemLayer[i];
                    if (item == Item.None) continue;
                    Assert.True(MapData.Dist2(i % size, i / size, m.StartX, m.StartY) > Pad * Pad, $"{at}: предмет на площадке старта");
                    Assert.True(Fits(item, land, tree), $"{at}: {item} на земле {land}");
                    if (item == Item.AshSite)
                    {
                        ashes++;
                        Assert.True(MapData.Dist2(i % size, i / size, m.StartX, m.StartY) > Clear * Clear, $"{at}: пепелище на поляне старта");
                    }
                }
                Assert.True(ashes >= ash.LoValue.Whole && ashes <= ash.HiValue.Whole, $"{at}: пепелищ {ashes}, по таблице {ash.LoValue}…{ash.HiValue}");
            }
    }

    static bool Fits(Item item, Land land, bool tree) => item switch
    {
        Item.BeeTree => tree && land == Land.Forest,
        Item.Mushrooms => land == Land.Forest,
        Item.Berries => land is Land.Forest or Land.Meadow or Land.Sand or Land.Bog,
        Item.Ore => land == Land.Bog,
        Item.Clay => land is Land.Meadow or Land.Sand or Land.Forest,
        Item.StoneDeposit => land is Land.Stone or Land.Meadow or Land.Forest or Land.Sand,
        Item.AshSite => land is Land.Meadow or Land.Sand,
        _ => false,
    };

    [Test("3.4")]
    public static void Repair_brings_a_broken_map_back_to_honest()
    {
        var m = Make(5, Normal);
        long lo = Data.Map.Land.Fertility.LoValue.Raw;
        InRadius(m, i =>
        {
            m.ItemLayer[i] = 0;
            if (m.LandLayer[i] == (byte)Land.Arable) m.Fertility[i] = (short)lo;
            if (m.LandLayer[i] != (byte)Land.Forest) return;
            m.LandLayer[i] = (byte)Land.Meadow;
            m.TreeLayer[i] = 0;
            m.Growth[i] = 0;
        });
        foreach (var w in m.Waters) w.Fish = Fx.Zero;
        var broken = Honesty.Check(m, Data);
        Assert.True(broken.Lines.Count(l => !l.Ok) >= 6, "карта сломана по многим строкам: " + broken.Misses);
        var notes = MapRepair.Repair(m, Data, North, 5);
        var h = Honesty.Check(m, Data);
        Assert.True(h.Ok, "после починки карта честна: " + h.Misses + " · починки: " + string.Join("; ", notes));
        Assert.True(notes.Any(s => s.Contains("пруд", StringComparison.Ordinal)), "рыбы нет — выкопан пруд: " + string.Join("; ", notes));
        Assert.Equal(m.Waters.Count, m.Waters[^1].Id, "пруд получил следующий номер");
        Assert.Equal(0, MapRepair.Repair(m, Data, North, 5).Count, "честную карту не чинят");
    }

    [Test("3.4")]
    public static void Any_size_from_32_to_256_builds()
    {
        foreach (int size in new[] { 32, 47, 100, 200, 256 })
            for (ulong seed = 1; seed <= 2; seed++)
            {
                var (m, report) = MapGen.Generate(Data, seed, size, North);
                Assert.True(m.In(m.StartX, m.StartY), $"карта {size}: старт на карте");
                Assert.True(report.Attempts is >= 1 and <= MapGen.MaxAttempts, $"карта {size}: попыток {report.Attempts}");
                for (int k = 0; k < m.Waters.Count; k++) Assert.Equal(k + 1, m.Waters[k].Id, $"карта {size}: номера водоёмов подряд");
            }
        Assert.Throws<ArgumentOutOfRangeException>(() => MapGen.Generate(Data, 1, 16, North), "карта 16 — мала");
        Assert.Throws<KeyNotFoundException>(() => MapGen.Generate(Data, 1, 64, "south"), "края «south» нет в таблицах");
    }

    [Test("производство §9: карта «Войны» строится быстро")]
    public static void War_map_builds_within_50_ms()
    {
        int war = Data.Map.Size.War.Value.Whole32;
        Make(1, war);
        // время процессора, а не настенные часы: под нагрузкой студии часы гейта плавали (как тест слоя 0 у стенда, 1b06321)
        var cpu = Process.GetCurrentProcess().TotalProcessorTime;
        for (ulong seed = 2; seed <= 6; seed++) Make(seed, war);
        long each = (long)(Process.GetCurrentProcess().TotalProcessorTime - cpu).TotalMilliseconds / 5;
        Assert.True(each <= 50, $"карта {war} строится за {each} мс процессора, предел 50");
    }

    // ---------- подсадки: честная карта, нарочно сломанная по одной строке ----------

    static MapData HonestMap()
    {
        var m = Make(3, Normal);
        var h = Honesty.Check(m, Data);
        Assert.True(h.Ok, "до подсадки карта честна: " + h.Misses);
        return m;
    }

    static void InRadius(MapData m, Action<int> act)
    {
        for (int y = 0; y < m.Size; y++)
            for (int x = 0; x < m.Size; x++)
                if (MapData.Dist2(x, y, m.StartX, m.StartY) <= Radius * Radius) act(m.Index(x, y));
    }

    static void ExpectMiss(MapData m, string what)
    {
        var line = Honesty.Check(m, Data).Line(what);
        Assert.False(line.Ok, $"подсадка: строка «{what}» — «мимо» ({line.Have} из {line.Need})");
    }

    [Probe("карта: честность")]
    [Test("3.5")]
    public static void Probe_tree_five_cells_from_the_start()
    {
        var m = HonestMap();
        int i = m.Index(m.StartX + 5, m.StartY);
        m.LandLayer[i] = (byte)Land.Forest;
        m.TreeLayer[i] = (byte)TreeKind.Spruce;
        m.Growth[i] = 100;
        ExpectMiss(m, Honesty.Clearing);
    }

    [Probe("карта: честность")]
    [Test("3.5")]
    public static void Probe_trees_felled_around_the_start()
    {
        var m = HonestMap();
        InRadius(m, i =>
        {
            if (m.ItemLayer[i] == (byte)Item.BeeTree) return;
            m.TreeLayer[i] = 0;
            m.Growth[i] = 0;
        });
        ExpectMiss(m, Honesty.Trees);
    }

    [Probe("карта: честность")]
    [Test("3.5")]
    public static void Probe_poor_soil_around_the_start()
    {
        var m = HonestMap();
        long lo = Data.Map.Land.Fertility.LoValue.Raw;
        InRadius(m, i => { if (m.LandLayer[i] == (byte)Land.Arable) m.Fertility[i] = (short)lo; });
        ExpectMiss(m, Honesty.FarmLine(Data));
    }

    [Probe("карта: честность")]
    [Test("3.5")]
    public static void Probe_water_without_fish_or_without_water()
    {
        var m = HonestMap();
        foreach (var w in m.Waters) w.Fish = Fx.Zero;
        ExpectMiss(m, Honesty.Fish);

        var dry = HonestMap();
        InRadius(dry, i =>
        {
            if (dry.LandLayer[i] != (byte)Land.Water) return;
            dry.LandLayer[i] = (byte)Land.Meadow;
            dry.WaterLayer[i] = 0;
        });
        ExpectMiss(dry, Honesty.Fish);
    }

    [Probe("карта: честность")]
    [Test("3.5")]
    public static void Probe_no_clay_or_stone()
    {
        var m = HonestMap();
        InRadius(m, i => { if (m.ItemLayer[i] is (byte)Item.Clay or (byte)Item.StoneDeposit) m.ItemLayer[i] = 0; });
        ExpectMiss(m, Honesty.ClayStone);
    }

    [Probe("карта: честность")]
    [Test("3.5")]
    public static void Probe_no_berries_or_mushrooms()
    {
        var m = HonestMap();
        InRadius(m, i => { if (m.ItemLayer[i] is (byte)Item.Berries or (byte)Item.Mushrooms) m.ItemLayer[i] = 0; });
        ExpectMiss(m, Honesty.Forage);
    }

    [Probe("карта: честность")]
    [Test("3.5")]
    public static void Probe_no_bee_trees()
    {
        var m = HonestMap();
        InRadius(m, i => { if (m.ItemLayer[i] == (byte)Item.BeeTree) m.ItemLayer[i] = 0; });
        ExpectMiss(m, Honesty.Bees);
    }

    [Probe("карта: честность")]
    [Test("3.5")]
    public static void Probe_forest_cut_into_strips()
    {
        var m = HonestMap();
        // просеки через три клетки: деревья целы, а сплошного леса нет
        InRadius(m, i =>
        {
            if (m.LandLayer[i] == (byte)Land.Forest && (i % m.Size % 4 == 0 || i / m.Size % 4 == 0))
                m.LandLayer[i] = (byte)Land.Meadow;
        });
        ExpectMiss(m, Honesty.GameForest);
        Assert.True(Honesty.Check(m, Data).Line(Honesty.Trees).Ok, "деревья целы — строка деревьев в норме");
    }

    [Probe("карта: честность")]
    [Test("3.5")]
    public static void Probe_bog_ring_cuts_the_start_off()
    {
        var m = HonestMap();
        // кольцо болота за поляной: всё за ним недостижимо
        InRadius(m, i =>
        {
            int d2 = MapData.Dist2(i % m.Size, i / m.Size, m.StartX, m.StartY);
            if (d2 > (Clear + 1) * (Clear + 1) && d2 <= (Clear + 2) * (Clear + 2)) m.LandLayer[i] = (byte)Land.Bog;
        });
        ExpectMiss(m, Honesty.Trees);
        ExpectMiss(m, Honesty.GameForest);
    }
}
