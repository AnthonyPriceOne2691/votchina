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
    public const string FarmPlots = "места под клин";
    /// <summary>Клин — квадрат 4×4 клетки (механика 11.1).</summary>
    public const int PlotSide = 4;

    /// <summary>Строка пашни по таблицам: места под клин, когда в map.json есть farm_plots, иначе — клетки пашни.</summary>
    public static string FarmLine(BalanceData b)
    {
        ArgumentNullException.ThrowIfNull(b);
        return b.Map.Honest.FarmPlots is null ? Farm : FarmPlots;
    }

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
            FarmLineOf(map, reach, r * r, h, t.Farm),
            AtLeast(Fish, fish, h.FishWaterCells),
            AtLeast(ClayStone, t.ClayStone, h.ClayStoneSpots),
            AtLeast(Forage, t.Forage, h.ForageSpots),
            AtLeast(Bees, t.Bees, h.BeeTrees),
            AtLeast(GameForest, game, h.GameForestCells),
            new HonestyLine(Clearing, t.Clearing, 0, t.Clearing == 0),
        ];
        // поле необязательное: пока геймдизайнер не внёс его в map.json, строки нет
        if (h.BuildCells is { } town) lines.Add(AtLeast(Town, TownCells(map, reach, r * r, BuildGround.SlopeCm(b), BuildGround.House(b)), town));
        return new HonestyReport(lines);
    }

    /// <summary>
    /// Место под город (3.5): клетки-углы в радиусе, от которых встала бы изба хоть под одним прямым углом — 0, 90, 180 или 270°
    /// (решение геймдизайнера 06.12: игрок избу поворачивает). Участок — достижимая суша под стройку (не вода, не болото, не
    /// камень), перепад по кольцу не больше slopeCm; под обводом избы скалы нет, перед участком и под кучами стройки — суша
    /// (house). Деревья не в счёт: их срубят.
    /// </summary>
    internal static int TownCells(MapData map, bool[] reach, int r2, int slopeCm, IReadOnlyList<BuildGround.HouseShape> house)
    {
        int n = map.Size, sx = map.StartX, sy = map.StartY, r = Noise.Sqrt(r2), count = 0;
        for (int y = Math.Max(0, sy - r); y <= Math.Min(n - 1, sy + r); y++)
            for (int x = Math.Max(0, sx - r); x <= Math.Min(n - 1, sx + r); x++)
            {
                if (MapData.Dist2(x, y, sx, sy) > r2) continue;
                foreach (var shape in house)
                    if (HouseFits(map, reach, x, y, slopeCm, shape))
                    {
                        count++;
                        break;
                    }
            }
        return count;
    }

    /// <summary>
    /// Изба под одним углом (house) с углом участка в клетке (x, y): участок на карте, достижимая суша под стройку, а перепад по
    /// кольцу вокруг него не больше slope_max — то же правило места, что у стройки (<see cref="BuildGround"/>). Как закладка избы
    /// (решение геймдизайнера 06.12): под обводом нет скалы, перед участком и под кучами — суша; клетка за краем карты — не суша.
    /// </summary>
    internal static bool HouseFits(MapData map, bool[] reach, int x, int y, int slopeCm, BuildGround.HouseShape house)
    {
        int n = map.Size;
        if (!map.In(x + house.W - 1, y + house.H - 1)) return false;
        for (int dy = 0; dy < house.H; dy++)
            for (int dx = 0; dx < house.W; dx++)
            {
                int j = (y + dy) * n + x + dx;
                if (!reach[j] || !BuildGround.Buildable(map, j)) return false;
            }
        foreach (var (dx, dy) in house.NoRock)
            if (map.In(x + dx, y + dy) && map.ItemLayer[(y + dy) * n + x + dx] == (byte)Item.StoneDeposit) return false;
        foreach (var (dx, dy) in house.Ground)
            if (!map.In(x + dx, y + dy) || !map.WalkableAt((y + dy) * n + x + dx)) return false;
        // перепад суши по кольцу (14.9), клетки за краем карты не в счёт — как Outline.Range по Outline.Ring у закладки
        int lo = int.MaxValue, hi = int.MinValue;
        foreach (var (dx, dy) in house.Ring)
        {
            if (!map.In(x + dx, y + dy)) continue;
            int v = map.LandCm((y + dy) * n + x + dx);
            lo = Math.Min(lo, v);
            hi = Math.Max(hi, v);
        }
        return hi - lo <= slopeCm; // slopeCm — BuildGround.SlopeCm, та же мера, что SpreadFits
    }

    /// <summary>Пашня (3.5): места под клин, когда в таблицах есть farm_plots, — они заменяют строку клеток; иначе клетки пашни.</summary>
    static HonestyLine FarmLineOf(MapData map, bool[] reach, int r2, HonestSection h, int cells) =>
        h.FarmPlots is { } plots ? AtLeast(FarmPlots, PlotCorners(map, reach, r2, h.FarmFertility.Value.Raw).Count, plots)
        : h.FarmCells is { } need ? AtLeast(Farm, cells, need)
        : throw new InvalidOperationException("в map.json нет ни honest.farm_plots, ни honest.farm_cells — загрузчик таблиц такого не пускает");

    /// <summary>
    /// Места под клин (3.5, 11.1): квадраты 4×4 по клеткам карты, все 16 клеток — достижимая пашня в радиусе и не на площадке
    /// старта (там встают амбар и избы), среднее плодородие — от goodSoil. Не перекрываются: обход строками сверху вниз и
    /// слева направо, подошедший квадрат берётся сразу — мест не меньше насчитанного. Ответ — левые верхние углы, по порядку обхода.
    /// </summary>
    internal static List<int> PlotCorners(MapData map, bool[] reach, int r2, long goodSoil)
    {
        int n = map.Size, sx = map.StartX, sy = map.StartY, r = Noise.Sqrt(r2);
        var taken = new bool[n * n];
        var corners = new List<int>();
        for (int y = Math.Max(0, sy - r); y <= Math.Min(n - PlotSide, sy + r); y++)
            for (int x = Math.Max(0, sx - r); x <= Math.Min(n - PlotSide, sx + r); x++)
            {
                if (PlotSoil(map, reach, taken, y * n + x, r2) < goodSoil * PlotSide * PlotSide) continue;
                for (int dy = 0; dy < PlotSide; dy++)
                    for (int dx = 0; dx < PlotSide; dx++) taken[(y + dy) * n + x + dx] = true;
                corners.Add(y * n + x);
            }
        return corners;
    }

    /// <summary>Плодородие квадрата 4×4 с левым верхним углом corner, если все клетки годятся под клин и не заняты; иначе −1.</summary>
    static long PlotSoil(MapData map, bool[] reach, bool[] taken, int corner, int r2)
    {
        int n = map.Size, pad2 = MapBuilder.StartPadCells * MapBuilder.StartPadCells;
        long soil = 0;
        for (int dy = 0; dy < PlotSide; dy++)
            for (int dx = 0; dx < PlotSide; dx++)
            {
                int i = corner + dy * n + dx, d2 = MapData.Dist2(i % n, i / n, map.StartX, map.StartY);
                if (d2 > r2 || d2 <= pad2 || taken[i] || !reach[i] || map.LandLayer[i] != (byte)Land.Arable) return -1;
                soil += map.Fertility[i];
            }
        return soil;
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
                if (!reach[i])
                {
                    if (map.ItemLayer[i] == (byte)Item.StoneDeposit && Beside(map, reach, i)) t.ClayStone++; // скалу бьют с соседней клетки
                    continue;
                }
                if (tree) t.Trees++;
                if (map.LandLayer[i] == (byte)Land.Arable && map.Fertility[i] >= goodSoil) t.Farm++;
                switch ((Item)map.ItemLayer[i])
                {
                    case Item.Clay: t.ClayStone++; break;
                    case Item.Berries or Item.Mushrooms: t.Forage++; break;
                    case Item.BeeTree when tree: t.Bees++; break;
                }
            }
        return t;
    }

    /// <summary>Хоть одна из четырёх соседних клеток достижима: оттуда камнетёс бьёт скалу (решение геймдизайнера 02.12).</summary>
    static bool Beside(MapData map, bool[] reach, int i)
    {
        for (int k = 0; k < 4; k++)
        {
            int j = Grid.Side(map.Size, i, k);
            if (j >= 0 && reach[j]) return true;
        }
        return false;
    }

    /// <summary>Достижимая суша: заливка от середины старта по проходимым клеткам (<see cref="MapData.WalkableAt"/>: скала закрыта), 4 соседа.</summary>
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
                if (j < 0 || reach[j] || !map.WalkableAt(j)) continue;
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
