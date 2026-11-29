using Votchina.Core.Maps;

namespace Votchina.Core.Sim;

/// <summary>
/// Достижимость по суше: заливка от клетки по клеткам, где можно пройти (не вода, не болото — <see cref="MapData.Walkable"/>)
/// и где нет постройки; деревья не мешают (лес замедляет, а не запирает). Четыре соседа, очередь по порядку —
/// одна карта и одни постройки дают один результат.
/// </summary>
internal static class Reach
{
    /// <summary>Какие клетки достижимы от start; extra — постройка, которую только собираются заложить.</summary>
    public static bool[] From(MapData map, List<MapBuilding> buildings, (int X, int Y) start, (int X, int Y, int W, int H)? extra = null)
    {
        var blocked = new bool[map.Cells];
        foreach (var b in buildings) Mark(map, blocked, b.X, b.Y, b.W, b.H);
        if (extra is { } e) Mark(map, blocked, e.X, e.Y, e.W, e.H);
        var seen = new bool[map.Cells];
        if (!Open(map, blocked, start.X, start.Y)) return seen;
        var queue = new int[map.Cells];
        int head = 0, tail = 0;
        seen[map.Index(start.X, start.Y)] = true;
        queue[tail++] = map.Index(start.X, start.Y);
        while (head < tail)
        {
            int i = queue[head++], x = i % map.Size, y = i / map.Size;
            Visit(map, blocked, seen, queue, ref tail, x + 1, y);
            Visit(map, blocked, seen, queue, ref tail, x - 1, y);
            Visit(map, blocked, seen, queue, ref tail, x, y + 1);
            Visit(map, blocked, seen, queue, ref tail, x, y - 1);
        }
        return seen;
    }

    public static bool Has(MapData map, bool[] seen, (int X, int Y) c) => map.In(c.X, c.Y) && seen[map.Index(c.X, c.Y)];

    static void Visit(MapData map, bool[] blocked, bool[] seen, int[] queue, ref int tail, int x, int y)
    {
        if (!Open(map, blocked, x, y)) return;
        int i = map.Index(x, y);
        if (seen[i]) return;
        seen[i] = true;
        queue[tail++] = i;
    }

    static bool Open(MapData map, bool[] blocked, int x, int y) => map.In(x, y) && map.Walkable(x, y) && !blocked[map.Index(x, y)];

    static void Mark(MapData map, bool[] blocked, int x0, int y0, int w, int h)
    {
        for (int y = y0; y < y0 + h; y++)
            for (int x = x0; x < x0 + w; x++)
                if (map.In(x, y)) blocked[map.Index(x, y)] = true;
    }
}
