using Votchina.Core.Maps;

namespace Votchina.Core.Sim;

/// <summary>
/// Достижимость по суше: заливка от клетки по клеткам, где можно пройти (не вода, не болото — <see cref="MapData.Walkable"/>;
/// на зимней карте и лёд — механика 13.7, 14.5) и где нет постройки; деревья не мешают (лес замедляет, а не запирает).
/// Ход, закрытый у обвода постройки (ближе 0,3 м — физика: проход впускает тело), — не ход в обе стороны, с какой бы стороны ни
/// стоял код (<see cref="PathFinder.MarkShut"/>): та же связность, что у поиска пути.
/// Четыре соседа, очередь по порядку — одна карта и одни постройки дают один результат.
/// </summary>
internal static class Reach
{
    /// <summary>
    /// Какие клетки достижимы от start; extra — постройка, которую только собираются заложить (её клетки и закрытые ходы);
    /// ice — лёд проходим (зимняя карта).
    /// </summary>
    public static bool[] From(MapData map, IReadOnlyList<MapBuilding> buildings, (int X, int Y) start, MapBuilding? extra = null, bool ice = false)
    {
        var blocked = Blocked(map, buildings, extra?.Cells);
        var shut = new byte[map.Cells];
        foreach (var b in buildings)
            foreach (int code in b.Shut) PathFinder.MarkShut(shut, map.Size, code);
        if (extra is not null)
            foreach (int code in extra.Shut) PathFinder.MarkShut(shut, map.Size, code);
        var seen = new bool[map.Cells];
        if (!Open(map, blocked, start.X, start.Y, ice)) return seen;
        var queue = new int[map.Cells];
        int head = 0, tail = 0;
        seen[map.Index(start.X, start.Y)] = true;
        queue[tail++] = map.Index(start.X, start.Y);
        while (head < tail)
        {
            int i = queue[head++], x = i % map.Size, y = i / map.Size;
            for (int k = 0; k < 4; k++) // по сторонам, номера ходов — как у поиска (PathFinder.Dx)
                if ((shut[i] & (1 << k)) == 0) Visit(map, blocked, seen, queue, ref tail, x + PathFinder.Dx[k], y + PathFinder.Dy[k], ice);
        }
        return seen;
    }

    public static bool Has(MapData map, bool[] seen, (int X, int Y) c) => map.In(c.X, c.Y) && seen[map.Index(c.X, c.Y)];

    /// <summary>Клетки под постройками и под закладкой extra.</summary>
    public static bool[] Blocked(MapData map, IReadOnlyList<MapBuilding> buildings, int[]? extra)
    {
        var blocked = new bool[map.Cells];
        foreach (var b in buildings)
            foreach (int i in b.Cells) blocked[i] = true;
        if (extra is not null)
            foreach (int i in extra) blocked[i] = true;
        return blocked;
    }

    /// <summary>
    /// По клетке можно пройти: суша без болота и без скалы, а при ice — и лёд (вода зимней карты), но не скала на льду: скала во
    /// всю клетку — не ход и зимой (как в законе 15; генератор скалу на воду не кладёт, но ход решает клетка, а не генератор).
    /// </summary>
    public static bool Passable(MapData map, int x, int y, bool ice) =>
        map.In(x, y) && (map.Walkable(x, y) || (ice && map.LandAt(x, y) == Land.Water && map.ItemAt(x, y) != Item.StoneDeposit));

    static void Visit(MapData map, bool[] blocked, bool[] seen, int[] queue, ref int tail, int x, int y, bool ice)
    {
        if (!Open(map, blocked, x, y, ice)) return;
        int i = map.Index(x, y);
        if (seen[i]) return;
        seen[i] = true;
        queue[tail++] = i;
    }

    static bool Open(MapData map, bool[] blocked, int x, int y, bool ice) => Passable(map, x, y, ice) && !blocked[map.Index(x, y)];

}
