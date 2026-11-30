using Votchina.Core.Balance;

namespace Votchina.Core.Maps;

/// <summary>Строка честности: что считали, сколько есть, сколько надо (для поляны — сколько можно), прошла ли.</summary>
public sealed record HonestyLine(string What, long Have, long Need, bool Ok);

/// <summary>Отчёт честности карты (механика 3.5, 3.6).</summary>
public sealed record HonestyReport(IReadOnlyList<HonestyLine> Lines)
{
    public bool Ok => Lines.All(l => l.Ok);

    /// <summary>Строка по имени (<see cref="Honesty.Trees"/> и соседи).</summary>
    public HonestyLine Line(string what) =>
        Lines.FirstOrDefault(l => l.What == what) ?? throw new KeyNotFoundException($"в отчёте честности нет строки «{what}»");

    /// <summary>Не прошедшие строки одной строкой: «пашня 120 из 160; борти 1 из 2».</summary>
    public string Misses => string.Join("; ", Lines.Where(l => !l.Ok).Select(l => $"{l.What} {l.Have} из {l.Need}"));
}

/// <summary>
/// Честность карты (механика 3.5): в радиусе honest.radius от середины старта и только по достижимой суше —
/// деревья, пашня с плодородием от нормы, вода с рыбой, глина или камень, ягоды и грибы, борти, сплошной лес для дичи.
/// Поляна старта (3.6): деревьев ближе start_clearing_cells нет. Все пороги — из map.json.
/// Достижимо — заливкой от старта по проходимой земле (<see cref="MapData.Walkable"/>), 4 соседа.
/// </summary>
public static class Honesty
{
    public const string Trees = "деревья";
    public const string Farm = "пашня от нормы плодородия";
    public const string Fish = "вода с рыбой";
    public const string ClayStone = "глина или камень";
    public const string Forage = "ягоды и грибы";
    public const string Bees = "борти";
    public const string GameForest = "сплошной лес для дичи";
    public const string Clearing = "деревья на поляне старта";
    public const string Town = "место под город";

    public static HonestyReport Check(MapData map, BalanceData b)
    {
        ArgumentNullException.ThrowIfNull(map);
        ArgumentNullException.ThrowIfNull(b);
        var h = b.Map.Honest;
        int r = h.Radius.Value.Whole32, clear = h.StartClearingCells.Value.Whole32;
        var reach = Reach(map);
        var t = Count(map, reach, r * r, clear * clear, h.FarmFertility.Value.Raw);
        int game = LargestWood(map, reach, r * r).Count;
        int fish = FishCells(map, reach, r * r);
        List<HonestyLine> lines =
        [
            AtLeast(Trees, t.Trees, h.Trees),
            AtLeast(Farm, t.Farm, h.FarmCells),
            AtLeast(Fish, fish, h.FishWaterCells),
            AtLeast(ClayStone, t.ClayStone, h.ClayStoneSpots),
            AtLeast(Forage, t.Forage, h.ForageSpots),
            AtLeast(Bees, t.Bees, h.BeeTrees),
            AtLeast(GameForest, game, h.GameForestCells),
            new HonestyLine(Clearing, t.Clearing, 0, t.Clearing == 0),
        ];
        // поле необязательное: пока геймдизайнер не внёс его в map.json, строки нет
        if (h.BuildCells is { } town) lines.Add(AtLeast(Town, TownCells(map, reach, r * r, SlopeCm(b)), town));
        return new HonestyReport(lines);
    }

    /// <summary>Перепад под постройкой не больше (buildings.json, construction.slope_max; механика 14.9), в сантиметрах.</summary>
    internal static int SlopeCm(BalanceData b) => (b.Buildings.Construction.SlopeMax.Value * 100L).Whole32;

    /// <summary>
    /// Место под город (3.5): клетки-углы в радиусе, от которых встала бы изба 2×2 — угол и клетки справа и снизу.
    /// Все четыре — достижимая суша под стройку (не вода, не болото, не камень), перепад по ним не больше slopeCm.
    /// Деревья не в счёт: их срубят.
    /// </summary>
    internal static int TownCells(MapData map, bool[] reach, int r2, int slopeCm)
    {
        int n = map.Size, sx = map.StartX, sy = map.StartY, r = Noise.Sqrt(r2), count = 0;
        for (int y = Math.Max(0, sy - r); y <= Math.Min(n - 2, sy + r); y++)
            for (int x = Math.Max(0, sx - r); x <= Math.Min(n - 2, sx + r); x++)
                if (MapData.Dist2(x, y, sx, sy) <= r2 && HouseFits(map, reach, y * n + x, slopeCm)) count++;
        return count;
    }

    /// <summary>Изба 2×2 с углом в клетке i (угол в столбце не у правого края и не в нижней строке): суша под стройку, ровно.</summary>
    internal static bool HouseFits(MapData map, bool[] reach, int i, int slopeCm)
    {
        int n = map.Size, lo = int.MaxValue, hi = int.MinValue;
        ReadOnlySpan<int> house = [i, i + 1, i + n, i + n + 1];
        foreach (int j in house)
        {
            // достижимая клетка — уже не вода и не болото (Reach)
            if (!reach[j] || map.LandLayer[j] == (byte)Land.Stone) return false;
            lo = Math.Min(lo, map.Height[j]);
            hi = Math.Max(hi, map.Height[j]);
        }
        return hi - lo <= slopeCm;
    }

    static HonestyLine AtLeast(string what, long have, P need)
    {
        long want = need.Value.Whole;
        return new HonestyLine(what, have, want, have >= want);
    }

    sealed class Tally
    {
        public int Trees, Farm, ClayStone, Forage, Bees, Clearing;
    }

    static Tally Count(MapData map, bool[] reach, int r2, int clear2, long goodSoil)
    {
        var t = new Tally();
        int sx = map.StartX, sy = map.StartY, r = Noise.Sqrt(r2);
        for (int y = Math.Max(0, sy - r); y <= Math.Min(map.Size - 1, sy + r); y++)
            for (int x = Math.Max(0, sx - r); x <= Math.Min(map.Size - 1, sx + r); x++)
            {
                int d2 = MapData.Dist2(x, y, sx, sy), i = y * map.Size + x;
                if (d2 > r2) continue;
                bool tree = map.TreeLayer[i] != 0;
                if (tree && d2 <= clear2) t.Clearing++;
                if (!reach[i]) continue;
                if (tree) t.Trees++;
                if (map.LandLayer[i] == (byte)Land.Arable && map.Fertility[i] >= goodSoil) t.Farm++;
                switch ((Item)map.ItemLayer[i])
                {
                    case Item.Clay or Item.StoneDeposit: t.ClayStone++; break;
                    case Item.Berries or Item.Mushrooms: t.Forage++; break;
                    case Item.BeeTree when tree: t.Bees++; break;
                }
            }
        return t;
    }

    /// <summary>Достижимая суша: заливка от середины старта по проходимым клеткам, 4 соседа.</summary>
    internal static bool[] Reach(MapData map)
    {
        int n = map.Size;
        var reach = new bool[n * n];
        if (!map.Walkable(map.StartX, map.StartY)) return reach;
        var queue = new int[n * n];
        int head = 0, tail = 0, s = map.Index(map.StartX, map.StartY);
        reach[s] = true;
        queue[tail++] = s;
        while (head < tail)
        {
            int i = queue[head++];
            for (int k = 0; k < 4; k++)
            {
                int j = Grid.Side(n, i, k);
                if (j < 0 || reach[j] || map.LandLayer[j] is (byte)Land.Water or (byte)Land.Bog) continue;
                reach[j] = true;
                queue[tail++] = j;
            }
        }
        return reach;
    }

    /// <summary>Клетки воды в радиусе, чей водоём с рыбой граничит с достижимой сушей.</summary>
    static int FishCells(MapData map, bool[] reach, int r2)
    {
        int n = map.Size, bodies = map.Waters.Count;
        var open = new bool[bodies + 1];
        for (int i = 0; i < n * n; i++)
        {
            int id = map.WaterLayer[i];
            if (id == 0 || id > bodies || open[id] || map.LandLayer[i] != (byte)Land.Water) continue;
            for (int k = 0; k < 4; k++)
            {
                int j = Grid.Side(n, i, k);
                if (j >= 0 && reach[j]) open[id] = true;
            }
        }
        int count = 0, sx = map.StartX, sy = map.StartY;
        for (int i = 0; i < n * n; i++)
        {
            int id = map.WaterLayer[i];
            if (id == 0 || id > bodies || !open[id] || map.LandLayer[i] != (byte)Land.Water) continue;
            if (MapData.Dist2(i % n, i / n, sx, sy) <= r2 && map.Waters[id - 1].Fish.Raw > 0) count++;
        }
        return count;
    }

    /// <summary>Самая большая область леса по 4 соседям в радиусе, только достижимые клетки.</summary>
    internal static List<int> LargestWood(MapData map, bool[] reach, int r2)
    {
        var (label, sizes) = WoodPieces(map, reach, r2);
        int best = 0;
        for (int id = 1; id < sizes.Count; id++)
            if (sizes[id] > sizes[best]) best = id;
        var cells = new List<int>();
        if (best == 0) return cells;
        for (int i = 0; i < label.Length; i++)
            if (label[i] == best) cells.Add(i);
        return cells;
    }

    /// <summary>Куски леса по 4 соседям в радиусе, только достижимые клетки: номер куска у клетки (0 — не лес) и размеры (sizes[0] = 0).</summary>
    internal static (int[] Label, List<int> Sizes) WoodPieces(MapData map, bool[] reach, int r2)
    {
        int n = map.Size, sx = map.StartX, sy = map.StartY;
        var wood = new bool[n * n];
        int r = Noise.Sqrt(r2);
        for (int y = Math.Max(0, sy - r); y <= Math.Min(n - 1, sy + r); y++)
            for (int x = Math.Max(0, sx - r); x <= Math.Min(n - 1, sx + r); x++)
            {
                int i = y * n + x;
                wood[i] = reach[i] && map.LandLayer[i] == (byte)Land.Forest && MapData.Dist2(x, y, sx, sy) <= r2;
            }
        var sizes = new List<int>();
        return (Grid.Label(n, wood, sizes), sizes);
    }
}
