using Votchina.Core.Balance;

namespace Votchina.Core.Maps;

/// <summary>Вид земли клетки (механика 3.3). Номера — в сохранении: новый вид — только в конец.</summary>
public enum Land : byte
{
    Meadow = 0,
    Forest = 1,
    Arable = 2,
    Sand = 3,
    Bog = 4,
    Stone = 5,
    Water = 6,
}

/// <summary>Порода дерева (механика 3.3). None — дерева нет. Номера — в сохранении.</summary>
public enum TreeKind : byte
{
    None = 0,
    Spruce = 1,
    Pine = 2,
    Birch = 3,
    Oak = 4,
}

/// <summary>Предмет на клетке (механика 3.3): одно на клетку. Номера — в сохранении.</summary>
public enum Item : byte
{
    None = 0,
    /// <summary>Ягодник (на болоте — клюква).</summary>
    Berries = 1,
    /// <summary>Грибное место.</summary>
    Mushrooms = 2,
    /// <summary>Борть — дупло с пчёлами в дереве; на клетке с деревом.</summary>
    BeeTree = 3,
    /// <summary>Глина: у берегов и на склонах.</summary>
    Clay = 4,
    /// <summary>Болотная руда: на болоте.</summary>
    Ore = 5,
    /// <summary>Камень для ломки: на каменистой земле и холмах.</summary>
    StoneDeposit = 6,
    /// <summary>«Старое пепелище» для кладов (механика §16).</summary>
    AshSite = 7,
}

/// <summary>
/// Покрытие клетки (слово владельца 29.11: тропы и дороги протаптываются сами, мостовую и площади строят по клетке).
/// Номера — в сохранении. Правила и пороги перехода — у геймдизайнера (этап 1).
/// </summary>
public enum Surface : byte
{
    Grass = 0,
    Path = 1,
    Road = 2,
    Paved = 3,
    Square = 4,
}

/// <summary>Водоём: река или озеро. Запас рыбы — состояние (рыбаки его тратят, он восстанавливается — 3.8).</summary>
public sealed class WaterBody
{
    public required int Id { get; init; }
    public required bool River { get; init; }
    public required int Cells { get; init; }
    public required Fx Fish { get; set; }
}

/// <summary>
/// Карта партии — слои массивами (разведка 03, «Раскладка данных»): клетка (x, y) — индекс y × Size + x.
/// Высота — в сантиметрах; вода — одна плоскость на высоте 0, суша выше, дно ниже.
/// Плодородие — в тысячных (как Fx), только у пашенной земли, у остальной — 0.
/// Рост дерева — 0…100 (100 — взрослое); у клетки без дерева — 0.
/// Номер водоёма — 0 у суши, иначе Id из <see cref="Waters"/>.
/// </summary>
public sealed class MapData
{
    public int Size { get; }
    /// <summary>Середина старта: от неё считаются поляна (3.6) и честность (3.5).</summary>
    public int StartX { get; set; }
    public int StartY { get; set; }

    public short[] Height { get; }
    public byte[] LandLayer { get; }
    public short[] Fertility { get; }
    public byte[] TreeLayer { get; }
    public byte[] Growth { get; }
    public byte[] ItemLayer { get; }
    public byte[] WaterLayer { get; }
    /// <summary>Покрытие клетки (<see cref="Surface"/>).</summary>
    public byte[] SurfaceLayer { get; }
    /// <summary>Счёт хождения по клетке в тысячных прохода: вход человека — +1000, раз в час — доля из данных (правила троп, этап 1).</summary>
    public int[] Wear { get; }
    public List<WaterBody> Waters { get; } = [];

    public MapData(int size)
    {
        if (size is < 16 or > 512) throw new ArgumentOutOfRangeException(nameof(size), size, "карта от 16 до 512 клеток");
        Size = size;
        int n = size * size;
        Height = new short[n];
        LandLayer = new byte[n];
        Fertility = new short[n];
        TreeLayer = new byte[n];
        Growth = new byte[n];
        ItemLayer = new byte[n];
        WaterLayer = new byte[n];
        SurfaceLayer = new byte[n];
        Wear = new int[n];
    }

    /// <summary>
    /// Копия: все слои и водоёмы — свои, с этой картой у неё ничего общего. Её берёт партия (Game.New): две партии на одной
    /// карте делили бы натоптанность, покрытие и рыбу. Тест сверяет копию отражением — новый слой без копии не пройдёт.
    /// </summary>
    public MapData Clone()
    {
        var c = new MapData(Size) { StartX = StartX, StartY = StartY, SurfaceVersion = SurfaceVersion };
        Height.CopyTo(c.Height, 0);
        LandLayer.CopyTo(c.LandLayer, 0);
        Fertility.CopyTo(c.Fertility, 0);
        TreeLayer.CopyTo(c.TreeLayer, 0);
        Growth.CopyTo(c.Growth, 0);
        ItemLayer.CopyTo(c.ItemLayer, 0);
        WaterLayer.CopyTo(c.WaterLayer, 0);
        SurfaceLayer.CopyTo(c.SurfaceLayer, 0);
        Wear.CopyTo(c.Wear, 0);
        foreach (var w in Waters) c.Waters.Add(new WaterBody { Id = w.Id, River = w.River, Cells = w.Cells, Fish = w.Fish });
        return c;
    }

    public int Cells => Size * Size;
    public bool In(int x, int y) => (uint)x < (uint)Size && (uint)y < (uint)Size;
    public int Index(int x, int y) => In(x, y) ? y * Size + x : throw new ArgumentOutOfRangeException(nameof(x), $"клетка ({x}, {y}) вне карты {Size}×{Size}");

    public Land LandAt(int x, int y) => (Land)LandLayer[Index(x, y)];
    public TreeKind TreeAt(int x, int y) => (TreeKind)TreeLayer[Index(x, y)];
    public Item ItemAt(int x, int y) => (Item)ItemLayer[Index(x, y)];
    public int HeightAt(int x, int y) => Height[Index(x, y)];
    public Fx FertilityAt(int x, int y) => new(Fertility[Index(x, y)]);
    public int GrowthAt(int x, int y) => Growth[Index(x, y)];
    public Surface SurfaceAt(int x, int y) => (Surface)SurfaceLayer[Index(x, y)];

    /// <summary>Растёт, когда правило меняет слой покрытия (тропа встала или заросла): по нему сверяются поля к входам построек.</summary>
    public int SurfaceVersion { get; private set; }

    /// <summary>Поставить покрытие клетке и поднять версию покрытия.</summary>
    public void SetSurface(int i, Surface s)
    {
        if (SurfaceLayer[i] == (byte)s) return;
        SurfaceLayer[i] = (byte)s;
        SurfaceVersion++;
    }
    /// <summary>Водоём клетки; номера водоёмов идут подряд с 1: Waters[i].Id == i + 1.</summary>
    public WaterBody? WaterAt(int x, int y)
    {
        int id = WaterLayer[Index(x, y)];
        return id == 0 ? null : Waters[id - 1];
    }

    public bool HasTree(int x, int y) => TreeLayer[Index(x, y)] != 0;

    /// <summary>Квадрат расстояния между клетками: «в радиусе R» — это dx² + dy² ≤ R², без корней и дробей.</summary>
    public static int Dist2(int x1, int y1, int x2, int y2) => (x1 - x2) * (x1 - x2) + (y1 - y2) * (y1 - y2);

    /// <summary>По суше можно пройти: не вода и не болото (заявка «край и карта», 29.11).</summary>
    public bool Walkable(int x, int y) => WalkableAt(Index(x, y));

    /// <summary>
    /// По клетке можно пройти: не вода, не болото и не скала. Камень для ломки — скала во всю клетку: клетка закрыта, камнетёс
    /// бьёт её с соседней, как в «Войне и мире» (решение геймдизайнера 02.12); для достижимости по суше (3.5) это препятствие.
    /// </summary>
    public bool WalkableAt(int i) => LandLayer[i] is not ((byte)Land.Water or (byte)Land.Bog) && ItemLayer[i] != (byte)Item.StoneDeposit;

    /// <summary>Под постройку годится по виду земли (<see cref="BuildGround.Buildable"/>).</summary>
    public bool BuildableLand(int x, int y) => BuildGround.Buildable(this, Index(x, y));

    /// <summary>
    /// Высота суши в клетке, см: у воды — средняя соседней суши (как у окна, NearLand), нет соседней суши — своя. По ней кольцо
    /// вокруг обвода меряет перепад и основание: под обводом окно рисует сушу, а не дно (механика 14.9).
    /// </summary>
    public int LandCm(int i)
    {
        int x = i % Size, y = i / Size;
        if (LandAt(x, y) != Land.Water) return Height[i];
        long sum = 0;
        int count = 0;
        for (int b = -1; b <= 1; b++)
            for (int a = -1; a <= 1; a++)
                if (In(x + a, y + b) && LandAt(x + a, y + b) != Land.Water)
                {
                    sum += Height[Index(x + a, y + b)];
                    count++;
                }
        return count > 0 ? (int)Math.Floor((decimal)sum / count) : Height[i];
    }
}

/// <summary>
/// Правило места под постройку (механика 14.1, 14.9) — одно для стройки (Game.CheckSite) и для честности карты
/// (место под город, 3.5): вид земли и перепад высот по занятым клеткам.
/// </summary>
public static class BuildGround
{
    /// <summary>Под постройку годится по виду земли: не вода, не болото, не камень (заявка «край и карта», 29.11).</summary>
    public static bool Buildable(Land land) => land is not (Land.Water or Land.Bog or Land.Stone);

    /// <summary>Клетка карты под постройку: земля годится (<see cref="Buildable(Land)"/>) и на ней нет скалы — она во всю клетку.</summary>
    public static bool Buildable(MapData map, int i)
    {
        ArgumentNullException.ThrowIfNull(map);
        return Buildable((Land)map.LandLayer[i]) && map.ItemLayer[i] != (byte)Item.StoneDeposit;
    }

    /// <summary>Перепад высот под постройкой не больше (buildings.json, construction.slope_max), в сантиметрах — порог в одном месте.</summary>
    public static int SlopeCm(BalanceData b)
    {
        ArgumentNullException.ThrowIfNull(b);
        return (b.Buildings.Construction.SlopeMax.Value * 100L).Whole32;
    }

    /// <summary>Перепад суши по кольцу вокруг постройки годится (14.9) — одна мера для закладки и для честности «место под город».</summary>
    public static bool SpreadFits(BalanceData b, int spreadCm) => spreadCm <= SlopeCm(b);

    /// <summary>
    /// Перепад суши по кольцу вокруг постройки w × h клеток без поворота с углом в клетке (x, y), см: клетки x−1…x+w,
    /// y−1…y+h — их середины ближе клетки к стенам (механика 14.9: земля окна под стенами лежит между их высотами). То же
    /// правило, что у закладки (Sites, кольцо обвода), — для честности «место под город».
    /// </summary>
    public static int RingSpread(MapData map, int x, int y, int w, int h)
    {
        ArgumentNullException.ThrowIfNull(map);
        int lo = int.MaxValue, hi = int.MinValue;
        for (int j = Math.Max(0, y - 1); j <= Math.Min(map.Size - 1, y + h); j++)
            for (int i = Math.Max(0, x - 1); i <= Math.Min(map.Size - 1, x + w); i++)
            {
                int v = map.LandCm(j * map.Size + i);
                lo = Math.Min(lo, v);
                hi = Math.Max(hi, v);
            }
        return hi - lo;
    }
}
