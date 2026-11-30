using Votchina.Core.Maps;

namespace Votchina.Core.Sim;

/// <summary>
/// Поиск пути по сетке клеток (механика 13.7): A*, восемь соседей, по диагонали — только если обе соседние клетки
/// проходимы (углы построек и берегов не срезают). Цена — время шага (<see cref="Steps"/>), а при выборе пути вход
/// в клетку вне сети — ×offnet_cost: житель держится троп, пока крюк меньше чем вчетверо. «Свободный» путь (воины,
/// бегущие, звери) — без множителя. Цены — в миллионных тика, чтобы диагональ ×1,414 считалась без округлений.
/// Ничьи — по номеру клетки: одна карта и одни постройки дают один путь.
/// Это кэш, а не состояние: буферы и номера областей суши пересобираются и на ход игры не влияют.
/// </summary>
internal sealed class PathFinder
{
    const int Diagonal = 1414, Straight = 1000;
    static ReadOnlySpan<int> Dx => [1, -1, 0, 0, 1, -1, 1, -1];
    static ReadOnlySpan<int> Dy => [0, 0, 1, -1, 1, 1, -1, -1];

    int n;
    long[] g = [];
    int[] parent = [], seen = [], done = [], area = [], queue = [];
    bool[] blocked = [];
    long[] heap = [];
    int count, stamp;
    bool dirty = true;

    /// <summary>Постройки поменялись — номера областей и занятые клетки пересчитать при следующем поиске.</summary>
    public void Invalidate() => dirty = true;

    void Ensure(Game game)
    {
        int size = game.W.Map.Size;
        if (n != size)
        {
            n = size;
            int cells = size * size;
            g = new long[cells];
            parent = new int[cells];
            seen = new int[cells];
            done = new int[cells];
            area = new int[cells];
            queue = new int[cells];
            blocked = new bool[cells];
            heap = new long[cells * 8 + 1];
            stamp = 0;
            dirty = true;
        }
        if (dirty) Rebuild(game);
    }

    /// <summary>Занятые постройками клетки и области суши по четырём соседям (без среза углов это та же связность, что у поиска).</summary>
    void Rebuild(Game game)
    {
        var map = game.W.Map;
        bool ice = game.Steps.IceWalkable;
        Array.Clear(blocked);
        foreach (var b in game.W.Buildings)
            foreach (int i in b.Cells) blocked[i] = true;
        Array.Clear(area);
        int id = 0;
        for (int s = 0; s < area.Length; s++)
        {
            if (area[s] != 0 || !Open(map, s, ice)) continue;
            id++;
            int head = 0, tail = 0;
            area[s] = id;
            queue[tail++] = s;
            while (head < tail)
            {
                int c = queue[head++], x = c % n, y = c / n;
                for (int k = 0; k < 4; k++)
                {
                    int nx = x + Dx[k], ny = y + Dy[k];
                    if (!map.In(nx, ny)) continue;
                    int j = ny * n + nx;
                    if (area[j] != 0 || !Open(map, j, ice)) continue;
                    area[j] = id;
                    queue[tail++] = j;
                }
            }
        }
        dirty = false;
    }

    bool Open(MapData map, int i, bool ice) => !blocked[i] && Reach.Passable(map, i % n, i / n, ice);

    /// <summary>В клетке можно стоять и идти: суша без болота (зимой и лёд), без постройки.</summary>
    public bool Open(Game game, int i)
    {
        Ensure(game);
        return Open(game.W.Map, i, game.Steps.IceWalkable);
    }

    /// <summary>Под клеткой постройка (для шага: путь перегородили — искать заново).</summary>
    public bool Blocked(Game game, int i)
    {
        Ensure(game);
        return blocked[i];
    }

    /// <summary>Из from в to можно дойти: обе открыты и в одной области суши. Клетка, где житель стоит, считается открытой.</summary>
    public bool Reachable(Game game, int from, int to)
    {
        Ensure(game);
        if (!Open(game.W.Map, to, game.Steps.IceWalkable)) return false;
        if (area[from] != 0) return area[from] == area[to];
        var map = game.W.Map;
        for (int k = 0; k < 4; k++)
        {
            int nx = from % n + Dx[k], ny = from / n + Dy[k];
            if (map.In(nx, ny) && area[ny * n + nx] == area[to]) return true;
        }
        return false;
    }

    /// <summary>
    /// Путь из from в to: клетки по порядку, без своей, с целью; пусто — уже на месте или не дойти.
    /// Возвращает число узлов — это и есть плата из бюджета тика (недостижимое отсекается за один узел).
    /// </summary>
    public int Find(Game game, int from, int to, bool free, List<int> path)
    {
        path.Clear();
        if (from == to) return 1;
        if (!Reachable(game, from, to)) return 1;
        var map = game.W.Map;
        var steps = game.Steps;
        bool ice = steps.IceWalkable;
        int off = free ? Straight : steps.OffnetRaw;
        if (++stamp == int.MaxValue)
        {
            Array.Clear(seen);
            Array.Clear(done);
            stamp = 1;
        }
        int tx = to % n, ty = to / n, nodes = 0;
        count = 0;
        g[from] = 0;
        seen[from] = stamp;
        Push(Estimate(from, tx, ty, steps.Fastest) << 16 | (uint)from);
        while (count > 0)
        {
            int c = (int)(Pop() & 0xFFFF);
            if (done[c] == stamp) continue;
            done[c] = stamp;
            nodes++;
            if (c == to)
            {
                for (int i = to; i != from; i = parent[i]) path.Add(i);
                path.Reverse();
                return nodes;
            }
            int cx = c % n, cy = c / n;
            for (int k = 0; k < 8; k++)
            {
                int nx = cx + Dx[k], ny = cy + Dy[k];
                if (!map.In(nx, ny)) continue;
                int j = ny * n + nx;
                if (done[j] == stamp || !Open(map, j, ice)) continue;
                bool diag = k >= 4;
                if (diag && (!Open(map, cy * n + nx, ice) || !Open(map, ny * n + cx, ice))) continue;
                long cost = (long)steps.Of(map, j) * (diag ? Diagonal : Straight) * (steps.Network(map, j) ? Straight : off) / Straight;
                long next = g[c] + cost;
                if (seen[j] == stamp && next >= g[j]) continue;
                seen[j] = stamp;
                g[j] = next;
                parent[j] = c;
                Push((next + Estimate(j, tx, ty, steps.Fastest)) << 16 | (uint)j);
            }
        }
        return nodes;
    }

    /// <summary>
    /// Поле к входу постройки: Дейкстра от входа назад, с теми же ценами, что у поиска (вход в клетку — её время,
    /// вне сети ×offnet). next[c] — следующая клетка к входу, −1 — от c не дойти, у самого входа — он сам.
    /// Один обход области — как два поиска, а дальше путь к постройке от любой клетки — по полю, без поиска.
    /// </summary>
    public void Field(Game game, int entry, int[] next)
    {
        Ensure(game);
        Array.Fill(next, -1);
        var map = game.W.Map;
        var steps = game.Steps;
        bool ice = steps.IceWalkable;
        if (!Open(map, entry, ice)) return;
        if (++stamp == int.MaxValue)
        {
            Array.Clear(seen);
            Array.Clear(done);
            stamp = 1;
        }
        count = 0;
        g[entry] = 0;
        seen[entry] = stamp;
        next[entry] = entry;
        Push(entry);
        while (count > 0)
        {
            int v = (int)(Pop() & 0xFFFF);
            if (done[v] == stamp) continue;
            done[v] = stamp;
            int vx = v % n, vy = v / n;
            long into = steps.Of(map, v) * (long)(steps.Network(map, v) ? Straight : steps.OffnetRaw);
            for (int k = 0; k < 8; k++)
            {
                int ux = vx + Dx[k], uy = vy + Dy[k];
                if (!map.In(ux, uy)) continue;
                int u = uy * n + ux;
                if (done[u] == stamp || !Open(map, u, ice)) continue;
                bool diag = k >= 4;
                if (diag && (!Open(map, vy * n + ux, ice) || !Open(map, uy * n + vx, ice))) continue;
                long cost = into * (diag ? Diagonal : Straight) / Straight;
                long d = g[v] + cost;
                if (seen[u] == stamp && d >= g[u]) continue;
                seen[u] = stamp;
                g[u] = d;
                next[u] = v;
                Push(d << 16 | (uint)u);
            }
        }
    }

    /// <summary>Нижняя граница остатка: восьмисторонняя длина × самый быстрый шаг сезона, без ×offnet.</summary>
    long Estimate(int i, int tx, int ty, int fastest)
    {
        long dx = Math.Abs(i % n - tx), dy = Math.Abs(i / n - ty);
        return fastest * (Straight * Math.Max(dx, dy) + (Diagonal - Straight) * Math.Min(dx, dy));
    }

    void Push(long key)
    {
        int i = count++;
        heap[i] = key;
        while (i > 0)
        {
            int p = (i - 1) / 2;
            if (heap[p] <= heap[i]) break;
            (heap[p], heap[i]) = (heap[i], heap[p]);
            i = p;
        }
    }

    long Pop()
    {
        long top = heap[0];
        heap[0] = heap[--count];
        int i = 0;
        while (true)
        {
            int l = 2 * i + 1, r = l + 1, m = i;
            if (l < count && heap[l] < heap[m]) m = l;
            if (r < count && heap[r] < heap[m]) m = r;
            if (m == i) break;
            (heap[m], heap[i]) = (heap[i], heap[m]);
            i = m;
        }
        return top;
    }
}
