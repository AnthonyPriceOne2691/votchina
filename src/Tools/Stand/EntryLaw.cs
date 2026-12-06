using Votchina.Core.Maps;
using Votchina.Core.Sim;

namespace Votchina.Tools.Stand;

/// <summary>
/// Закон 15 «вход достижим по суше» (механика §22; решения судьи stand/judge/decisions/2026-11-30-вход-достижим-по-суше.md,
/// 2026-11-30-вход-по-суше-лёд-и-старт.md и 2026-11-30-закон-15-тын-и-ворота.md) — на каждом снимке прогона: что верно о мире
/// в эту минуту, без кода закладки.
/// (а) Клетка входа каждой постройки и стройки — в карте, суша и не под постройкой: не вода, не лёд, не болото, не скала.
/// (б) Годные входы поселения — в одной области суши со входом амбара, а без амбара — со входом самой старой постройки:
///     от него по суше мимо клеток построек можно дойти до каждого. Амбар и «самая старая» — из готовых построек
///     (стройка — ещё не постройка); готовых нет — (б) проверять нечего. Годного входа нет ни у одной готовой — (б) судить
///     не от чего, «мимо» уже сказала (а).
/// «По суше» — как у закладки (13.7, 14.5): вода, болото, скала (камень для ломки — во всю клетку, решение 02.12) и клетки
/// построек — нельзя, тын тоже (его куски — постройки); ход между соседними клетками, закрытый у обвода постройки
/// (MapBuilding.Shut: отрезок между серединами ближе 0,3 м к обводу — физика, проход впускает тело), — нельзя, и закрыт
/// он в обе стороны, о какой бы стороне ни говорил код; деревья, клин, тропы, дороги, мостовая и площадь — можно; ворота —
/// проход в тыне, люди идут сквозь них (а под клетку входа они заняты, как любая постройка); лёд — можно для пути, когда по
/// нему ходят в сезоне партии (seasons.roads.river_ice больше нуля; что это только зима, как в словах закона, сверяет тест),
/// но скала на льду — всё равно скала.
/// Заливка своя, а не Reach ядра: закон ловит ошибку закладки и потому не делит с ней код.
/// </summary>
public static class EntryLaw
{
    public const string Check = "закон 15";
    public const int N = 15;
    public const string Stage = "1";

    /// <summary>Ворота (buildings.json, «ворота»): проход в тыне — по словам закона «по суше», люди идут сквозь них.</summary>
    public const string Gate = "gate";

    const string Fix = "ошибка кода, не игрока: закладка (14.5) должна была отказать";

    public static List<Finding> Run(Game g)
    {
        ArgumentNullException.ThrowIfNull(g);
        bool ice = g.B.Seasons.Roads.RiverIce[g.W.Settings.Season].Raw > 0;
        var owner = Owners(g, gates: true);
        var wall = Owners(g, gates: false); // для пути: ворота — проход
        var shut = Closed(g.W.Map, g.W.Buildings); // ходы у обводов: у всех построек, ворот и строек — обвод телом
        var f = new List<Finding>();
        var bad = new HashSet<int>();
        foreach (var b in g.W.Buildings)
            if (Unfit(g, owner, b.Entry, ice) is { } why)
            {
                bad.Add(b.Id);
                f.Add(Miss($"{Check}:вход:{b.Id}", $"вход {Who(g, b)} ({b.Entry.X}, {b.Entry.Y}) — {why}",
                    "клетка входа — суша, не занятая постройкой; лёд — для пути, но не под вход (14.5)"));
            }
        var froms = new List<string>();
        foreach (int s in g.W.Buildings.Select(b => b.Settlement).Distinct().Order())
            if (Region(g, s, wall, shut, ice, bad, f) is { } from) froms.Add(from);
        if (f.Count == 0)
            f.Add(new(Check, Check, Verdict.Ok, Stage, "входы по закону",
                g.W.Buildings.Count == 0 ? "построек нет — проверять нечего"
                    : $"построек и строек {g.W.Buildings.Count}: входы — суша, в одной области "
                      + (froms.Count == 0 ? "— не проверялось: готовых построек нет" : string.Join("; ", froms))));
        return f;
    }

    /// <summary>
    /// (б) для поселения s: заливка от входа амбара или самой старой готовой постройки, у которой вход годен; wall — клетки
    /// построек без ворот, shut — закрытые ходы у обводов. Возвращает, от чего считали («со входом амбара №1»), или null —
    /// судить не от чего.
    /// </summary>
    static string? Region(Game g, int s, MapBuilding?[] wall, Ways shut, bool ice, HashSet<int> bad, List<Finding> f)
    {
        var built = g.W.Buildings.Where(b => b.Settlement == s && b.Built).ToList();
        var start = built.Where(b => Store(g, b)).Concat(built).FirstOrDefault(b => !bad.Contains(b.Id));
        if (start is null) return null;
        string from = Store(g, start) ? $"со входом амбара №{start.Id}" : $"со входом самой старой постройки {Who(g, start)} (амбара нет)";
        var map = g.W.Map;
        var seen = Flood(map, wall, shut, start.Entry, ice);
        foreach (var b in g.W.Buildings)
            if (b.Settlement == s && !bad.Contains(b.Id) && !seen[map.Index(b.Entry.X, b.Entry.Y)])
                f.Add(Miss($"{Check}:область:{b.Id}", $"вход {Who(g, b)} ({b.Entry.X}, {b.Entry.Y}) отрезан: не в одной области {from}",
                    "все входы поселения — в одной области суши: от любого до любого можно дойти по суше мимо построек (14.5)"));
        return from;
    }

    /// <summary>Чем не годна клетка входа; null — годна: в карте, суша (не вода, не лёд, не болото, не скала), не под постройкой.</summary>
    static string? Unfit(Game g, MapBuilding?[] owner, (int X, int Y) e, bool ice)
    {
        var map = g.W.Map;
        if (!map.In(e.X, e.Y)) return "вне карты";
        var land = map.LandAt(e.X, e.Y);
        if (land == Land.Water) return ice ? "на льду" : "в воде";
        if (land == Land.Bog) return "на болоте";
        if (map.ItemAt(e.X, e.Y) == Item.StoneDeposit) return "на скале";
        return owner[map.Index(e.X, e.Y)] is { } o ? $"под постройкой {Who(g, o)}" : null;
    }

    /// <summary>
    /// Постройка на каждой клетке, null — свободна; клетки вне карты пропускаются. gates: false — ворота свободны (проход).
    /// Постройка — та самая, что заняла клетку, а не поиск по номеру: номера вне порядка не дают «нет постройки» (проверка 30.11).
    /// </summary>
    static MapBuilding?[] Owners(Game g, bool gates)
    {
        var owner = new MapBuilding?[g.W.Map.Cells];
        foreach (var b in g.W.Buildings.Where(b => gates || b.Type != Gate))
            foreach (int i in b.Cells)
                if ((uint)i < (uint)owner.Length) owner[i] ??= b;
        return owner;
    }

    /// <summary>
    /// Клетки, куда от start можно дойти по суше мимо построек (wall — без ворот) и мимо закрытых ходов (shut): четыре соседа,
    /// угол не срезается — между двумя занятыми клетками, что касаются углами, не пройти; лёд — при ice.
    /// </summary>
    static bool[] Flood(MapData map, MapBuilding?[] wall, Ways shut, (int X, int Y) start, bool ice)
    {
        var seen = new bool[map.Cells];
        var queue = new Queue<(int X, int Y)>();
        seen[map.Index(start.X, start.Y)] = true;
        queue.Enqueue(start);
        void Step(int x, int y)
        {
            if (!map.In(x, y)) return;
            int i = map.Index(x, y);
            if (seen[i] || wall[i] is not null || !Walk(map, i, ice)) return;
            seen[i] = true;
            queue.Enqueue((x, y));
        }
        while (queue.TryDequeue(out var c))
        {
            int i = map.Index(c.X, c.Y);
            if (!shut.Right[i]) Step(c.X + 1, c.Y);
            if (c.X > 0 && !shut.Right[i - 1]) Step(c.X - 1, c.Y);
            if (!shut.Down[i]) Step(c.X, c.Y + 1);
            if (c.Y > 0 && !shut.Down[i - map.Size]) Step(c.X, c.Y - 1);
        }
        return seen;
    }

    /// <summary>По суше: не вода, не болото и не скала; вода — только льдом, когда по нему ходят, а скала — нигде.</summary>
    static bool Walk(MapData map, int i, bool ice) => map.ItemLayer[i] != (byte)Item.StoneDeposit && (Land)map.LandLayer[i] switch
    {
        Land.Bog => false,
        Land.Water => ice,
        _ => true,
    };

    /// <summary>
    /// Закрытые ходы по сторонам: Right[i] — ход между клеткой i и соседом по +x, Down[i] — по +y. Одна отметка на ход —
    /// закрыт в обе стороны.
    /// </summary>
    readonly record struct Ways(bool[] Right, bool[] Down);

    /// <summary>
    /// Ходы, закрытые у обводов построек (MapBuilding.Shut), — по своей таблице номеров (<see cref="Edge"/>). Ход, закрытый с
    /// любой стороны, закрыт в обе: обвод один на двоих, а код, записанный с одной стороны, — ошибка ядра, которую заливка
    /// не должна унаследовать. Ходы наискось заливке не нужны: она идёт по четырём соседям.
    /// </summary>
    static Ways Closed(MapData map, IEnumerable<MapBuilding> buildings)
    {
        var ways = new Ways(new bool[map.Cells], new bool[map.Cells]);
        foreach (var b in buildings)
            foreach (int code in b.Shut)
                if (Edge(map, code) is { } e)
                {
                    int lo = Math.Min(e.From, e.To), d = Math.Abs(e.To - e.From);
                    if (d == 1) ways.Right[lo] = true; // сосед по x: Edge не выпускает за край карты, ряд тот же
                    else if (d == map.Size) ways.Down[lo] = true;
                }
        return ways;
    }

    /// <summary>
    /// Номер хода к соседу — своя таблица закона, а не PathFinder ядра: 0–3 по сторонам (+x, −x, +y, −y), 4–7 наискось
    /// (+x+y, −x+y, +x−y, −x−y). Что номера те же, что у кодов MapBuilding.Shut, сверяет тест-договор с ядром.
    /// </summary>
    static ReadOnlySpan<int> Dx => [1, -1, 0, 0, 1, -1, 1, -1];
    static ReadOnlySpan<int> Dy => [0, 0, 1, -1, 1, 1, -1, -1];

    /// <summary>
    /// Ход по коду закрытого хода (MapBuilding.Shut: клетка × 8 + номер соседа): из клетки From в соседнюю To; null — код не о
    /// ходе внутри карты (клетка или сосед вне карты, код меньше нуля).
    /// </summary>
    public static (int From, int To)? Edge(MapData map, int code)
    {
        ArgumentNullException.ThrowIfNull(map);
        int c = code >> 3, k = code & 7;
        if (code < 0 || c >= map.Cells) return null;
        int x = c % map.Size + Dx[k], y = c / map.Size + Dy[k];
        return map.In(x, y) ? (c, map.Index(x, y)) : null;
    }

    /// <summary>Амбар — постройка с действием «хранение» (buildings.json, effects).</summary>
    static bool Store(Game g, MapBuilding b) => g.B.Building(b.Type)?.Effects.Contains(Effects.Storage) == true;

    static string Who(Game g, MapBuilding b) => $"«{g.B.Building(b.Type)?.Name ?? b.Type}» №{b.Id}";

    static Finding Miss(string key, string title, string text) => new(Check, key, Verdict.Miss, Stage, title, text, Fix);
}
