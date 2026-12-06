using Votchina.Core.Balance;

namespace Votchina.Core.Maps;

/// <summary>
/// Починка карты (механика 3.4; разведка 04, приложение Г, шаг 6): чего не хватает для честности (3.5) —
/// добрать в кольце от поляны старта до радиуса честности, на достижимой суше. Годится и для карты, сделанной руками.
/// </summary>
public static class MapRepair
{
    /// <summary>Чинит карту на месте; ответ — что сделано, по строке на починку.</summary>
    public static IReadOnlyList<string> Repair(MapData map, BalanceData b, string region, ulong seed)
    {
        ArgumentNullException.ThrowIfNull(map);
        ArgumentNullException.ThrowIfNull(b);
        ArgumentNullException.ThrowIfNull(region);
        return new Fixer(map, b, b.RegionOrThrow(region), Hash.Mix(seed ^ Hash.Str("map-repair"))).Run();
    }
}

/// <summary>
/// Починки по порядку: поляна, вода, пашня (клетками или местами под клин — как в таблицах), деревья, лес для дичи,
/// глина или камень, ягоды и грибы, борти. Пятна растут от своих: пашня — от пашни, лес — от леса, поэтому починенное
/// выглядит как своё.
/// </summary>
internal sealed class Fixer
{
    const int PondDepthCm = 120;      // пруд: дно на 1,2 м ниже воды
    const int PondBankCm = 20;        // берег пруда — на 20 см над водой, дальше земля поднимается
    const int PondSlopeCm = 70;       // не круче 70 см на клетку
    const int BankReach = 16;         // берег опускает землю до 16 клеток от края пруда
    const int ShoulderCm = 300;       // плечо холма: суша не ниже вершины − 3 м — там встанут стены детинца, пруд её не режет
    const int GameRounds = 40;        // лес для дичи растёт кольцами, не больше 40 колец
    const int GameMargin = 12;        // пашня берёт край большого леса, оставляя ему запас сверх нормы
    const int PlotRounds = 40;        // места под клин складываются по одному, не больше 40
    const long SaltSoil = 11, SaltOrder = 12;

    readonly MapData map;
    readonly BalanceData b;
    readonly ulong key;
    readonly int n, sx, sy, radius2, clear2;
    readonly long goodSoil, topSoil;
    readonly TreeKind regrowth;
    readonly List<string> notes = [];
    bool[] reach = [];
    readonly List<int> ring = [];

    public Fixer(MapData map, BalanceData b, Region region, ulong key)
    {
        this.map = map;
        this.b = b;
        this.key = key;
        n = map.Size;
        sx = map.StartX;
        sy = map.StartY;
        int r = b.Map.Honest.Radius.Value.Whole32, clear = b.Map.Honest.StartClearingCells.Value.Whole32;
        radius2 = r * r;
        clear2 = clear * clear;
        goodSoil = b.Map.Honest.FarmFertility.Value.Raw;
        topSoil = Math.Max(goodSoil, b.Map.Land.Fertility.HiValue.Raw);
        regrowth = Regrowth(region);
    }

    /// <summary>Порода, что встаёт на вырубке (regions.json, regrowth): ею починка досаживает лес.</summary>
    static TreeKind Regrowth(Region region)
    {
        string id = region.Regrowth.Ids.Length > 0 ? region.Regrowth.Ids[0] : "birch";
        return id switch
        {
            "spruce" => TreeKind.Spruce,
            "pine" => TreeKind.Pine,
            "birch" => TreeKind.Birch,
            "oak" => TreeKind.Oak,
            _ => throw new InvalidOperationException($"край «{region.Id}»: порода вырубки «{id}» карте не известна"),
        };
    }

    public List<string> Run()
    {
        ClearClearing();
        DigPond();
        if (b.Map.Honest.FarmPlots is null) Fields();
        else FarmPlots();
        Woods();
        GameWoods();
        Spots(Honesty.ClayStone, ClayRank, i => map.LandLayer[i] == (byte)Land.Stone ? Item.StoneDeposit : Item.Clay);
        Spots(Honesty.Forage, ForageRank, i => map.LandLayer[i] == (byte)Land.Forest && !Rim(i) ? Item.Mushrooms : Item.Berries);
        Spots(Honesty.Bees, BeeRank, _ => Item.BeeTree);
        // до нормы не дотянули — так и сказать, а не молчать
        foreach (var l in Honesty.Check(map, b).Lines.Where(l => !l.Ok))
            notes.Add($"не дотянуть до нормы: {l.What} {l.Have} из {l.Need}");
        return notes;
    }

    HonestyLine Line(string what) => Honesty.Check(map, b).Line(what);

    Land LandOf(int i) => (Land)map.LandLayer[i];
    bool Free(int i) => map.ItemLayer[i] == (byte)Item.None;
    bool Weak(int i) => LandOf(i) == Land.Arable && map.Fertility[i] < goodSoil;
    int D2(int i) => MapData.Dist2(i % n, i / n, sx, sy);
    int Roll(int i, long salt, int bound) => Hash.Roll(Hash.Key(key, i, salt), bound);

    /// <summary>Достижимая суша и кольцо починки: от поляны старта до радиуса честности.</summary>
    void Refresh()
    {
        reach = Honesty.Reach(map);
        ring.Clear();
        int r = Noise.Sqrt(radius2);
        for (int y = Math.Max(0, sy - r); y <= Math.Min(n - 1, sy + r); y++)
            for (int x = Math.Max(0, sx - r); x <= Math.Min(n - 1, sx + r); x++)
            {
                int i = y * n + x, d2 = MapData.Dist2(x, y, sx, sy);
                if (d2 > clear2 && d2 <= radius2 && reach[i]) ring.Add(i);
            }
    }

    /// <summary>Поляна (3.6): деревья ближе нормы — вон, лес там — луг; лесные места (борти, грибы) уходят вместе с лесом.</summary>
    void ClearClearing()
    {
        int removed = 0, places = 0;
        for (int i = 0; i < map.Cells; i++)
        {
            if (D2(i) > clear2 || map.TreeLayer[i] == 0) continue;
            map.TreeLayer[i] = 0;
            map.Growth[i] = 0;
            removed++;
            var item = (Item)map.ItemLayer[i];
            // борть без дерева не живёт, грибы на лугу не растут
            bool forestOnly = item == Item.BeeTree || (item == Item.Mushrooms && LandOf(i) == Land.Forest);
            if (LandOf(i) == Land.Forest) map.LandLayer[i] = (byte)Land.Meadow;
            if (!forestOnly) continue;
            map.ItemLayer[i] = (byte)Item.None;
            places++;
        }
        if (removed > 0) notes.Add(places > 0 ? $"поляна: убрано деревьев {removed}, лесных мест {places}" : $"поляна: убрано деревьев {removed}");
    }

    /// <summary>
    /// Мало воды с рыбой — пруд: круг на низком месте, вокруг достижимая суша, до другой воды не меньше трёх клеток;
    /// пологий берег не срезает ни площадку старта, ни вершину холма с плечом (<see cref="Keep"/>).
    /// Место под город (3.5) починка не лечит — его даёт генератор («просторно», новая попытка), — но и не портит:
    /// пруд, после которого углов избы стало бы меньше нормы, не копают (<see cref="TownToKeep"/>).
    /// </summary>
    void DigPond()
    {
        var line = Line(Honesty.Fish);
        if (line.Ok) return;
        Refresh();
        int r2 = 2;
        while (DiscCells(r2) < line.Need - line.Have && r2 < 40) r2++;
        int rp = Noise.Sqrt(r2) + 1, inner = Noise.Sqrt(clear2) + rp, outer = Noise.Sqrt(radius2) - rp;
        var spots = ring.Where(i => D2(i) >= inner * inner && D2(i) <= outer * outer)
            .OrderBy(i => map.Height[i]).ThenBy(i => i).ToList();
        var keep = Keep();
        long? town = TownToKeep();
        bool townStopped = false;
        foreach (int c in spots)
        {
            if (!PondFits(c, r2) || CutsKept(c, r2, keep)) continue;
            var before = town is null ? null : new Layers(map);
            int cells = Dig(c, r2);
            if (before is not null && Honesty.TownCells(map, Honesty.Reach(map), radius2, BuildGround.SlopeCm(b), BuildGround.House(b)) < town)
            {
                before.Restore(map);
                townStopped = true;
                continue;
            }
            notes.Add($"вода: выкопан пруд в {cells} клеток");
            return;
        }
        notes.Add(townStopped ? "вода: пруду не нашлось места — место под город ушло бы ниже нормы" : "вода: пруду не нашлось места");
    }

    /// <summary>Норма места под город, если строка есть и проходит, — её пруд не нарушает; иначе беречь нечего (null).</summary>
    long? TownToKeep() => Honesty.Check(map, b).Lines.FirstOrDefault(l => l.What == Honesty.Town) is { Ok: true } town ? town.Need : null;

    /// <summary>Слои карты, что меняет пруд, и число водоёмов — чтобы вернуть карту как была.</summary>
    sealed class Layers(MapData m)
    {
        readonly short[] height = (short[])m.Height.Clone(), fertility = (short[])m.Fertility.Clone();
        readonly byte[] land = (byte[])m.LandLayer.Clone(), tree = (byte[])m.TreeLayer.Clone(), growth = (byte[])m.Growth.Clone();
        readonly byte[] item = (byte[])m.ItemLayer.Clone(), water = (byte[])m.WaterLayer.Clone();
        readonly int waters = m.Waters.Count;

        public void Restore(MapData to)
        {
            height.CopyTo(to.Height, 0);
            fertility.CopyTo(to.Fertility, 0);
            land.CopyTo(to.LandLayer, 0);
            tree.CopyTo(to.TreeLayer, 0);
            growth.CopyTo(to.Growth, 0);
            item.CopyTo(to.ItemLayer, 0);
            water.CopyTo(to.WaterLayer, 0);
            to.Waters.RemoveRange(waters, to.Waters.Count - waters);
        }
    }

    static int DiscCells(int r2)
    {
        int r = Noise.Sqrt(r2), count = 0;
        for (int dy = -r; dy <= r; dy++)
            for (int dx = -r; dx <= r; dx++)
                if (dx * dx + dy * dy <= r2) count++;
        return count;
    }

    bool PondFits(int c, int r2)
    {
        int cx = c % n, cy = c / n, rp = Noise.Sqrt(r2) + 1, gap = rp + 2;
        for (int dy = -gap; dy <= gap; dy++)
            for (int dx = -gap; dx <= gap; dx++)
            {
                int x = cx + dx, y = cy + dy, d2 = dx * dx + dy * dy;
                if (!map.In(x, y)) return false;
                int i = y * n + x;
                if (d2 <= gap * gap && LandOf(i) == Land.Water) return false;
                if (d2 <= (rp + 1) * (rp + 1) && (!reach[i] || LandOf(i) == Land.Stone)) return false;
            }
        return true;
    }

    /// <summary>
    /// Что пруд не срезает: площадку старта (амбар и избы) и холм под детинец с плечом — всю сушу не ниже
    /// самой большой высоты без <see cref="ShoulderCm"/>, если вершина выше площадки (у ровной карты вершины нет).
    /// Берег пруда опускает землю конусом; задел бы конус такую клетку — место пруду не годится.
    /// </summary>
    List<int> Keep()
    {
        int top = int.MinValue, pad2 = MapBuilder.StartPadCells * MapBuilder.StartPadCells, padCm = map.Height[sy * n + sx];
        for (int i = 0; i < map.Cells; i++)
            if (LandOf(i) != Land.Water) top = Math.Max(top, map.Height[i]);
        var keep = new List<int>();
        for (int i = 0; i < map.Cells; i++)
            if (LandOf(i) != Land.Water && ((map.Height[i] >= top - ShoulderCm && top > padCm) || D2(i) <= pad2)) keep.Add(i);
        return keep;
    }

    /// <summary>Конус берега пруда с серединой c опустил бы клетку из keep.</summary>
    bool CutsKept(int c, int r2, List<int> keep)
    {
        int cx = c % n, cy = c / n, reachCells = Noise.Sqrt(r2) + BankReach;
        foreach (int i in keep)
        {
            int x = i % n, y = i / n;
            if (Math.Abs(x - cx) <= reachCells && Math.Abs(y - cy) <= reachCells && BankCm(x, y, cx, cy, r2) < map.Height[i]) return true;
        }
        return false;
    }

    /// <summary>Сколько может быть суше у пруда радиуса √r2 с серединой (cx, cy): берег над водой, дальше подъём не круче PondSlopeCm.</summary>
    static int BankCm(int x, int y, int cx, int cy, int r2)
    {
        int over16 = Math.Max(0, Noise.Sqrt(256L * MapData.Dist2(x, y, cx, cy)) - Noise.Sqrt(r2) * 16);
        return PondBankCm + over16 * PondSlopeCm / 16;
    }

    /// <summary>Копает пруд; ответ — сколько клеток воды.</summary>
    int Dig(int c, int r2)
    {
        int cx = c % n, cy = c / n, rp = Noise.Sqrt(r2), id = map.Waters.Count + 1, cells = 0;
        if (id > byte.MaxValue) throw new InvalidOperationException($"водоёмов {id}: номер не влезает в слой");
        for (int dy = -rp; dy <= rp; dy++)
            for (int dx = -rp; dx <= rp; dx++)
            {
                if (dx * dx + dy * dy > r2) continue;
                int i = (cy + dy) * n + cx + dx;
                map.LandLayer[i] = (byte)Land.Water;
                map.TreeLayer[i] = 0;
                map.Growth[i] = 0;
                map.ItemLayer[i] = (byte)Item.None;
                map.Fertility[i] = 0;
                map.WaterLayer[i] = (byte)id;
                map.Height[i] = -PondDepthCm;
                cells++;
            }
        map.Waters.Add(new WaterBody { Id = id, River = false, Cells = cells, Fish = b.Map.Nature.FishStock.Value });
        // берег пологий: суша вокруг опускается к воде конусом
        int reachCells = rp + BankReach;
        for (int y = Math.Max(0, cy - reachCells); y <= Math.Min(n - 1, cy + reachCells); y++)
            for (int x = Math.Max(0, cx - reachCells); x <= Math.Min(n - 1, cx + reachCells); x++)
            {
                int i = y * n + x;
                if (LandOf(i) == Land.Water) continue;
                map.Height[i] = (short)Math.Min(map.Height[i], BankCm(x, y, cx, cy, r2));
            }
        return cells;
    }

    /// <summary>Мало пашни от нормы плодородия — луг становится пашней (поле растёт от поля), потом слабая пашня — сильной.</summary>
    void Fields()
    {
        var line = Line(Honesty.Farm);
        if (line.Ok) return;
        Refresh();
        long want = line.Need - line.Have;
        int made = Grow(Good, i => LandOf(i) == Land.Meadow && Free(i), want, MakeField, NearFirst);
        int raised = 0;
        foreach (int i in ring.Where(Weak).OrderBy(NearFirst).ToList())
        {
            if (made + raised >= want) break;
            MakeField(i);
            raised++;
        }
        int cleared = made + raised < want ? ClearCopses(want - made - raised) : 0;
        int trimmed = made + raised + cleared < want ? TrimWoods(want - made - raised - cleared) : 0;
        if (made > 0) notes.Add($"пашня: {made} клеток луга стали пашней");
        if (raised > 0) notes.Add($"пашня: {raised} клеткам поднято плодородие");
        if (cleared + trimmed > 0) notes.Add($"пашня: {cleared + trimmed} клеток леса расчищено");
    }

    /// <summary>Последнее средство: край большого леса — только сверх нормы деревьев и леса для дичи, с запасом.</summary>
    int TrimWoods(long want)
    {
        var trees = Line(Honesty.Trees);
        var main = Honesty.LargestWood(map, reach, radius2);
        long spare = Math.Min(trees.Have - trees.Need, main.Count - b.Map.Honest.GameForestCells.Value.Whole - GameMargin);
        if (spare <= 0) return 0;
        var inMain = new bool[n * n];
        foreach (int i in main) inMain[i] = true;
        return Grow(Good, i => inMain[i] && Free(i), Math.Min(want, spare), MakeField, NearFirst);
    }

    /// <summary>Пашня из перелесков: лес вне самого большого леса и только сверх нормы деревьев — лес для дичи не страдает.</summary>
    int ClearCopses(long want)
    {
        var trees = Line(Honesty.Trees);
        long spare = trees.Have - trees.Need;
        if (spare <= 0) return 0;
        var main = new bool[n * n];
        foreach (int i in Honesty.LargestWood(map, reach, radius2)) main[i] = true;
        return Grow(Good, i => LandOf(i) == Land.Forest && !main[i] && Free(i), Math.Min(want, spare), MakeField, NearFirst);
    }

    bool Good(int i) => LandOf(i) == Land.Arable && map.Fertility[i] >= goodSoil;

    void MakeField(int i)
    {
        map.LandLayer[i] = (byte)Land.Arable;
        map.Fertility[i] = (short)(goodSoil + Roll(i, SaltSoil, (int)(topSoil - goodSoil + 1)));
        map.TreeLayer[i] = 0;
        map.Growth[i] = 0;
    }

    /// <summary>Мало деревьев — досадить лес к лесу: луг и песок, потом слабая пашня; сильную пашню — только сверх нормы.</summary>
    void Woods()
    {
        var line = Line(Honesty.Trees);
        if (line.Ok) return;
        Refresh();
        long want = line.Need - line.Have;
        int planted = Grow(Wooded, i => Free(i) && (LandOf(i) is Land.Meadow or Land.Sand || Bare(i)), want, Plant, FarFirst);
        var kept = KeptPlots();
        if (planted < want) planted += Grow(Wooded, i => Free(i) && Weak(i) && !Kept(kept, i), want - planted, Plant, FarFirst);
        long spare = kept is null ? Math.Max(0, Line(Honesty.Farm).Have - Line(Honesty.Farm).Need) : long.MaxValue;
        if (planted < want && spare > 0)
            planted += Grow(Wooded, i => Free(i) && LandOf(i) == Land.Arable && !Kept(kept, i), Math.Min(spare, want - planted), Plant, FarFirst);
        if (planted > 0) notes.Add($"деревья: досажено {planted}");
    }

    bool Wooded(int i) => LandOf(i) == Land.Forest && map.TreeLayer[i] != 0;
    bool Bare(int i) => LandOf(i) == Land.Forest && map.TreeLayer[i] == 0;

    void Plant(int i)
    {
        map.LandLayer[i] = (byte)Land.Forest;
        map.TreeLayer[i] = (byte)regrowth;
        map.Growth[i] = 100;
        map.Fertility[i] = 0;
    }

    /// <summary>
    /// Лес для дичи мал — растить лес кольцами, пока самый большой кусок не дорастёт до нормы. Растёт самый большой кусок,
    /// которому есть куда: зажат пашней на норме, камнем, краем радиуса — растёт следующий по величине, пока куски не срастутся.
    /// </summary>
    void GameWoods()
    {
        long need = b.Map.Honest.GameForestCells.Value.Whole;
        int grown = 0;
        for (int round = 0; round < GameRounds; round++)
        {
            Refresh();
            var (label, sizes) = Honesty.WoodPieces(map, reach, radius2);
            if (sizes.Max() >= need) break;
            var pieces = new List<int>[sizes.Count];
            for (int id = 1; id < sizes.Count; id++) pieces[id] = [];
            for (int i = 0; i < label.Length; i++)
                if (label[i] != 0) pieces[label[i]].Add(i);
            var inRing = new bool[n * n];
            foreach (int i in ring) inRing[i] = true;
            var kept = KeptPlots();
            long spare = kept is null ? Line(Honesty.Farm).Have - Line(Honesty.Farm).Need : 0;
            List<int> layer = [];
            foreach (int id in Enumerable.Range(1, sizes.Count - 1).OrderByDescending(id => sizes[id]).ThenBy(id => id))
            {
                layer = GameLayer(pieces[id], inRing, spare, kept);
                if (layer.Count > 0) break;
            }
            if (layer.Count == 0) break;
            foreach (int i in layer) Plant(i);
            grown += layer.Count;
        }
        if (grown > 0) notes.Add($"лес для дичи: прирос на {grown} клеток");
    }

    /// <summary>
    /// Кольцо вокруг куска леса: луг, песок, слабая пашня; сильная — только сверх нормы пашни. Пашня местами под клин
    /// (kept — их клетки) — любая, кроме насчитанных клиньев. Пепелища не трогаем. Скалы в кольце нет: она во всю клетку,
    /// клетка закрыта (<see cref="MapData.WalkableAt"/>), а кольцо — только достижимые клетки, так что лес на скалу не вырастет
    /// (решение геймдизайнера 02.12; держит MapTests.No_rock_shares_a_cell_with_a_tree).
    /// </summary>
    List<int> GameLayer(List<int> piece, bool[] inRing, long spare, bool[]? kept)
    {
        var layer = new List<int>();
        foreach (int c in piece)
            for (int k = 0; k < 4; k++)
            {
                int j = Grid.Side(n, c, k);
                if (j < 0 || !inRing[j] || map.ItemLayer[j] == (byte)Item.AshSite) continue;
                bool good = Good(j), field = LandOf(j) == Land.Arable;
                bool fits = LandOf(j) is Land.Meadow or Land.Sand || (kept is null ? Weak(j) || (good && spare > 0) : field && !kept[j]);
                if (!fits) continue;
                if (kept is null && good) spare--;
                inRing[j] = false;
                layer.Add(j);
            }
        return layer;
    }

    /// <summary>
    /// Мало мест под клин (3.5, 11.1) — сложить клинья, как поле растёт у пашни: квадрат 4×4 на достижимой суше в радиусе
    /// (не на площадке старта), где каждая клетка — пашня, свободный луг или свободный лес, становится сильной пашней целиком:
    /// луг и лес — пашней, слабая пашня — сильной (<see cref="BestPlot"/>). Насчитанных клиньев квадрат не задевает.
    /// Заметка — сколько мест было и сколько сложено.
    /// </summary>
    void FarmPlots()
    {
        var line = Line(Honesty.FarmPlots);
        if (line.Ok) return;
        long had = line.Have;
        for (int round = 0; round < PlotRounds && !line.Ok; round++)
        {
            Refresh();
            int corner = BestPlot(PlotMask(int.MaxValue));
            if (corner < 0) break;
            foreach (int i in Square(corner))
                if (!Good(i)) MakeField(i);
            line = Line(Honesty.FarmPlots);
        }
        notes.Add($"места под клин: было {had} из {line.Need}, " + (line.Have > had ? $"сложено ещё {line.Have - had}" : "сложить негде"));
    }

    /// <summary>Клетки насчитанных мест под клин, которые держат норму (первые по обходу); пашня клетками — null.</summary>
    bool[]? KeptPlots()
    {
        var line = Honesty.Check(map, b).Lines.FirstOrDefault(l => l.What == Honesty.FarmPlots);
        return line is null ? null : PlotMask(line.Need);
    }

    static bool Kept(bool[]? kept, int i) => kept is not null && kept[i];

    /// <summary>Клетки первых keep мест под клин по обходу <see cref="Honesty.PlotCorners"/>.</summary>
    bool[] PlotMask(long keep)
    {
        var mask = new bool[n * n];
        foreach (int c in Honesty.PlotCorners(map, Honesty.Reach(map), radius2, goodSoil).Take((int)Math.Min(keep, int.MaxValue)))
            foreach (int i in Square(c)) mask[i] = true;
        return mask;
    }

    IEnumerable<int> Square(int corner)
    {
        for (int dy = 0; dy < Honesty.PlotSide; dy++)
            for (int dx = 0; dx < Honesty.PlotSide; dx++) yield return corner + dy * n + dx;
    }

    /// <summary>
    /// Левый верхний угол квадрата под новый клин; нет — −1. Сперва квадрат без леса; лес — как у пашни клетками, последним
    /// средством и только сверх норм: деревьев — сверх нормы деревьев, клеток большого леса — сверх нормы леса для дичи с запасом.
    /// Внутри — меньше переделывать, ближе к старту, потом по номеру клетки.
    /// </summary>
    int BestPlot(bool[] taken)
    {
        var trees = Line(Honesty.Trees);
        var main = Honesty.LargestWood(map, reach, radius2);
        var inMain = new bool[n * n];
        foreach (int i in main) inMain[i] = true;
        long treeSpare = trees.Have - trees.Need, gameSpare = main.Count - b.Map.Honest.GameForestCells.Value.Whole - GameMargin;
        int r = Noise.Sqrt(radius2), side = Honesty.PlotSide, best = -1;
        long bestKey = long.MaxValue;
        for (int y = Math.Max(0, sy - r); y <= Math.Min(n - side, sy + r); y++)
            for (int x = Math.Max(0, sx - r); x <= Math.Min(n - side, sx + r); x++)
            {
                int corner = y * n + x;
                var (work, felled, big) = PlotWork(corner, taken, inMain);
                // запас бывает и ниже нуля (деревьев мало — их досадят потом): квадрату без леса это не мешает
                if (work < 0 || (felled > 0 && felled > treeSpare) || (big > 0 && big > gameSpare)) continue;
                long key = ((long)felled << 50) | ((long)work << 40) | ((long)D2(corner + n + 1) << 20) | (uint)corner;
                if (key < bestKey) (bestKey, best) = (key, corner);
            }
        return best;
    }

    /// <summary>
    /// Квадрат под клин: сколько клеток переделать, сколько деревьев срубить и сколько из них — в большом лесу.
    /// Work −1 — не годится: вне радиуса, на площадке старта, недостижим, занят клином, не пашня, не луг и не лес или с предметом.
    /// </summary>
    (int Work, int Felled, int Big) PlotWork(int corner, bool[] taken, bool[] inMain)
    {
        int pad2 = MapBuilder.StartPadCells * MapBuilder.StartPadCells, work = 0, felled = 0, big = 0;
        foreach (int i in Square(corner))
        {
            if (D2(i) > radius2 || D2(i) <= pad2 || taken[i] || !reach[i]) return (-1, 0, 0);
            var land = LandOf(i);
            if (!(land == Land.Arable || (land is Land.Meadow or Land.Forest && Free(i)))) return (-1, 0, 0);
            if (!Good(i)) work++;
            if (map.TreeLayer[i] != 0) felled++;
            if (inMain[i]) big++;
        }
        return (work, felled, big);
    }

    /// <summary>Мало мест (глина, ягоды, борти) — поставить на свободные клетки кольца по рангу места, внутри ранга — вразброс.</summary>
    void Spots(string what, Func<int, int> rank, Func<int, Item> item)
    {
        var line = Line(what);
        if (line.Ok) return;
        Refresh();
        long want = line.Need - line.Have;
        var chosen = ring.Where(i => Free(i) && rank(i) >= 0)
            .OrderBy(rank).ThenBy(i => Roll(i, SaltOrder, 1 << 20)).ThenBy(i => i)
            .Take((int)Math.Min(want, int.MaxValue)).ToList();
        foreach (int i in chosen) map.ItemLayer[i] = (byte)item(i);
        // правдиво: сколько прибавилось на деле
        notes.Add($"{what}: поставлено {Line(what).Have - line.Have}");
    }

    int ClayRank(int i) => LandOf(i) switch
    {
        Land.Stone => 0,
        Land.Meadow or Land.Sand or Land.Forest when NearWater(i) => 1,
        Land.Meadow or Land.Sand or Land.Forest when Steep(i) => 2,
        Land.Meadow or Land.Sand => 3,
        _ => -1,
    };

    int ForageRank(int i) => LandOf(i) switch
    {
        Land.Forest when Rim(i) => 0,
        Land.Meadow or Land.Sand when NextToWood(i) => 1,
        Land.Forest => 2,
        Land.Meadow => 3,
        _ => -1,
    };

    int BeeRank(int i) => !Wooded(i) ? -1 : Rim(i) ? 1 : 0;

    bool NearWater(int i) => Any(i, j => LandOf(j) == Land.Water);
    bool NextToWood(int i) => Any(i, j => LandOf(j) == Land.Forest);
    bool Rim(int i) => LandOf(i) == Land.Forest && Any(i, j => LandOf(j) != Land.Forest);
    bool Steep(int i) => Any(i, j => Math.Abs(map.Height[j] - map.Height[i]) >= 60);

    bool Any(int i, Func<int, bool> test)
    {
        for (int k = 0; k < 4; k++)
        {
            int j = Grid.Side(n, i, k);
            if (j >= 0 && test(j)) return true;
        }
        return false;
    }

    long NearFirst(int i) => ((long)D2(i) << 20) | (uint)Roll(i, SaltOrder, 1 << 20);
    long FarFirst(int i) => ((long)(radius2 - D2(i)) << 20) | (uint)Roll(i, SaltOrder, 1 << 20);

    /// <summary>
    /// Растит пятно по 4 соседям внутри кольца от клеток seed, забирая клетки take по обходу в ширину.
    /// Семян нет или рост упёрся — новое семя: первая подходящая клетка кольца по order. Ответ — сколько взято.
    /// </summary>
    int Grow(Func<int, bool> seed, Func<int, bool> take, long want, Action<int> make, Func<int, long> order)
    {
        var inRing = new bool[n * n];
        foreach (int i in ring) inRing[i] = true;
        var seen = new bool[n * n];
        var queue = new List<int>();
        foreach (int i in ring)
            if (seed(i)) { seen[i] = true; queue.Add(i); }
        var fresh = ring.OrderBy(order).ThenBy(i => i).ToList();
        int head = 0, next = 0, made = 0;
        while (made < want)
        {
            if (head == queue.Count)
            {
                while (next < fresh.Count && (seen[fresh[next]] || !take(fresh[next]))) next++;
                if (next == fresh.Count) break;
                int s = fresh[next];
                seen[s] = true;
                make(s);
                made++;
                queue.Add(s);
                continue;
            }
            int c = queue[head++];
            for (int k = 0; k < 4 && made < want; k++)
            {
                int j = Grid.Side(n, c, k);
                if (j < 0 || seen[j] || !inRing[j] || !take(j)) continue;
                seen[j] = true;
                make(j);
                made++;
                queue.Add(j);
            }
        }
        return made;
    }
}
