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
    /// Изба для места под город под одним из прямых углов (механика 3.5, 14.9; решения геймдизайнера 06.12: место под город
    /// проверяет то же, что закладка избы, и с поворотом — игрок избу поворачивает, у воды ставит задом к ней). Участок W × H
    /// клеток от угла (x, y), клетки (dx, dy) — от того же угла. Ring — кольцо, по нему перепад: середина клетки ближе клетки
    /// (включительно) к рамке непроходимых частей, как Outline.Ring у закладки; NoRock — клетки под обводом готовой избы
    /// (непроходимые и ходовые куски): скалы там нет; Ground — клетки перед участком под передней полосой обвода и под кучами
    /// стройки: там суша. Клетки участка проверяет <see cref="Buildable(MapData, int)"/>. У закладки «глубже 1 мм»; при целых
    /// сантиметрах и прямых углах это перекрытие площадью — совпадение с закладкой держит тест (MapTownTests). Без обвода в
    /// таблицах рамка — сам участок.
    /// </summary>
    internal sealed record HouseShape(int W, int H, IReadOnlyList<(int Dx, int Dy)> Ring, IReadOnlyList<(int Dx, int Dy)> NoRock,
        IReadOnlyList<(int Dx, int Dy)> Ground);

    /// <summary>Изба под углами 0, 90, 180 и 270° — из её обвода в buildings.json (<see cref="HouseShape"/>).</summary>
    internal static HouseShape[] House(BalanceData b)
    {
        var def = b.BuildingOrThrow("house");
        var parts = def.Outline ?? [];
        long cell = (b.Map.Size.CellM.Value * 100L).Whole32, hw = def.Size[0] * cell / 2, hh = def.Size[1] * cell / 2;
        return [.. Enumerable.Range(0, 4).Select(Turned)];

        HouseShape Turned(int k)
        {
            // участок под углом k · 90°: на 90 и 270 ширина и глубина меняются местами; его середина от угла, см
            int w = k % 2 == 0 ? def.Size[0] : def.Size[1], h = k % 2 == 0 ? def.Size[1] : def.Size[0];
            long cx = w * cell / 2, cy = h * cell / 2;
            var ring = new SortedSet<(int Dx, int Dy)>();
            var noRock = new SortedSet<(int Dx, int Dy)>();
            var ground = new SortedSet<(int Dx, int Dy)>();
            if (parts.Length == 0) Ring(-hw, hw, -hh, hh);
            foreach (var p in parts)
            {
                // в осях постройки, см от середины участка: x — вправо от двери снаружи, z — к двери (механика 14.5)
                long x0 = Cm(p.X[0]), x1 = Cm(p.X[1]), z0 = Cm(p.Z[0]), z1 = Cm(p.Z[1]);
                if (p.Pile)
                {
                    Add(ground, x0, x1, z0, z1);
                    continue;
                }
                if (!p.Walk) Ring(x0, x1, z0, z1);
                Add(noRock, x0, x1, z0, z1);
                long fx0 = Math.Max(x0, -hw), fx1 = Math.Min(x1, hw), fz0 = Math.Max(z0, hh); // передняя полоса: перед участком, в его ширину
                if (fx0 < fx1 && fz0 < z1) Add(ground, fx0, fx1, fz0, z1);
            }
            return new(w, h, [.. ring], [.. noRock], [.. ground]);

            // прямоугольник [x0, x1] × [z0, z1] в осях постройки — на карте, см от угла участка; поворот — как у Box (Outline):
            // точка (x, z) ложится в x · (cos, sin) + z · (−sin, cos), под 0° x — на восток, z — на юг
            (long X0, long X1, long Y0, long Y1) Turn(long x0, long x1, long z0, long z1)
            {
                var (ax0, ax1, ay0, ay1) = k switch
                {
                    0 => (x0, x1, z0, z1),
                    1 => (-z1, -z0, x0, x1),
                    2 => (-x1, -x0, -z1, -z0),
                    _ => (z0, z1, -x1, -x0),
                };
                return (cx + ax0, cx + ax1, cy + ay0, cy + ay1);
            }

            // клетки, с которыми прямоугольник перекрывается площадью
            void Add(SortedSet<(int Dx, int Dy)> to, long x0, long x1, long z0, long z1)
            {
                var (X0, X1, Y0, Y1) = Turn(x0, x1, z0, z1);
                for (long gy = Floor(Y0, cell); gy <= Floor(Y1 - 1, cell); gy++)
                    for (long gx = Floor(X0, cell); gx <= Floor(X1 - 1, cell); gx++)
                        to.Add(((int)gx, (int)gy));
            }

            // клетки, чья середина ближе клетки к прямоугольнику по обеим осям, включительно (удвоенные см: середина — нечётная)
            void Ring(long x0, long x1, long z0, long z1)
            {
                var (X0, X1, Y0, Y1) = Turn(x0, x1, z0, z1);
                for (long gy = Floor(Y0, cell) - 2; gy <= Floor(Y1, cell) + 2; gy++)
                    for (long gx = Floor(X0, cell) - 2; gx <= Floor(X1, cell) + 2; gx++)
                    {
                        long mx = 2 * gx * cell + cell, my = 2 * gy * cell + cell;
                        if (mx >= 2 * (X0 - cell) && mx <= 2 * (X1 + cell) && my >= 2 * (Y0 - cell) && my <= 2 * (Y1 + cell))
                            ring.Add(((int)gx, (int)gy));
                    }
            }
        }
    }

    static long Cm(Fx metres) => (metres * 100L).Whole32;

    static long Floor(long a, long b) => a >= 0 ? a / b : -((-a + b - 1) / b);
}
