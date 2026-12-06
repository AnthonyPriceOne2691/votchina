using Votchina.Core.Maps;

namespace Votchina.Core.Sim;

/// <summary>
/// Поиск пути по сетке клеток (механика 13.7): A*, восемь соседей, по диагонали — только если обе соседние клетки
/// проходимы (углы построек и берегов не срезают). Цена — время шага (<see cref="Steps"/>), а при выборе пути вход
/// в клетку вне сети — ×offnet_cost: житель держится троп, пока крюк меньше чем вчетверо. «Свободный» путь (воины,
/// бегущие, звери) — без множителя. Цены — в миллионных тика, чтобы диагональ ×1,414 считалась без округлений.
/// Ничьи — у большей пройденной цены (ближе к цели — меньше узлов на ровном лугу), потом по номеру клетки:
/// одна карта и одни постройки дают один путь. Житель внутри постройки (её поставили на него) сначала выходит
/// к ближней открытой клетке. Это кэш, а не состояние: буферы и номера областей суши пересобираются и на ход игры не влияют.
/// </summary>
internal sealed class PathFinder
{
    /// <summary>Цена шага по диагонали к шагу по стороне — ×1414/1000 (одна константа для поиска, поля и шага).</summary>
    internal const int Diagonal = 1414, Straight = 1000;
    /// <summary>Восемь соседей: 0–3 по сторонам, 4–7 наискось; ход k назад — <see cref="Back"/>. Номера — биты закрытых ходов.</summary>
    internal static ReadOnlySpan<int> Dx => [1, -1, 0, 0, 1, -1, 1, -1];
    internal static ReadOnlySpan<int> Dy => [0, 0, 1, -1, 1, 1, -1, -1];

    /// <summary>Ход, обратный ходу k.</summary>
    internal static int Back(int k) => k switch { 0 => 1, 1 => 0, 2 => 3, 3 => 2, 4 => 7, 7 => 4, 5 => 6, _ => 5 };

    /// <summary>
    /// Закрытый ход по коду <see cref="MapBuilding.Shut"/> (клетка × 8 + номер соседа) — в таблицу ходов карты n × n с обеих
    /// сторон: обвод один на двоих, и ход, закрытый с одной стороны, закрыт и с другой. Ядро пишет коды парами (Outline.Shut), но
    /// читает не мягче закона 15: код, записанный с одной стороны, путь и достижимость не наследуют. Сосед за краем карты — только
    /// своя сторона. Одна функция на поиск пути и на достижимость (<see cref="Reach"/>).
    /// </summary>
    internal static void MarkShut(byte[] shut, int n, int code)
    {
        int c = code >> 3, k = code & 7, x = c % n + Dx[k], y = c / n + Dy[k];
        shut[c] |= (byte)(1 << k);
        if (x >= 0 && y >= 0 && x < n && y < n) shut[y * n + x] |= (byte)(1 << Back(k));
    }

    int n;
    long[] g = [];
    int[] parent = [], seen = [], done = [], goal = [], area = [], queue = [];
    bool[] blocked = [];
    /// <summary>
    /// Закрытые ходы у обводов (физика: проход впускает тело): бит k — ход к соседу k (<see cref="Dx"/>); отметка — с обеих
    /// сторон хода (<see cref="MarkShut"/>).
    /// </summary>
    byte[] shut = [];
    long[] heapF = [], heapG = [];
    int[] heapCell = [];
    int count, stamp;
    readonly List<int> trail = [];
    /// <summary>Каких построек кэш: занятые клетки и области суши пересобираются, когда версия списка построек другая.</summary>
    int builtFor = -1;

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
            goal = new int[cells];
            area = new int[cells];
            queue = new int[cells];
            blocked = new bool[cells];
            shut = new byte[cells];
            heapF = new long[cells * 8 + 1];
            heapG = new long[cells * 8 + 1];
            heapCell = new int[cells * 8 + 1];
            stamp = 0;
            builtFor = -1;
        }
        if (builtFor != game.W.Buildings.Version) Rebuild(game);
    }

    /// <summary>Занятые постройками клетки и области суши по четырём соседям (без среза углов это та же связность, что у поиска).</summary>
    void Rebuild(Game game)
    {
        var map = game.W.Map;
        bool ice = game.Steps.IceWalkable;
        Array.Clear(blocked);
        Array.Clear(shut);
        foreach (var b in game.W.Buildings)
        {
            foreach (int i in b.Cells) blocked[i] = true;
            foreach (int code in b.Shut) MarkShut(shut, n, code);
        }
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
                    if (!map.In(nx, ny) || (shut[c] & (1 << k)) != 0) continue;
                    int j = ny * n + nx;
                    if (area[j] != 0 || !Open(map, j, ice)) continue;
                    area[j] = id;
                    queue[tail++] = j;
                }
            }
        }
        builtFor = game.W.Buildings.Version;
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

    /// <summary>Из from в to можно дойти: to открыта, и они в одной области суши. Житель в постройке — от клетки, куда он выйдет.</summary>
    public bool Reachable(Game game, int from, int to)
    {
        Ensure(game);
        var map = game.W.Map;
        bool ice = game.Steps.IceWalkable;
        if (!Open(map, to, ice)) return false;
        int start = blocked[from] ? Escape(map, from, ice, null, out _) : from;
        return start >= 0 && area[start] == area[to];
    }

    /// <summary>
    /// Выход из постройки: обход в ширину по суше (через клетки построек) до ближней открытой клетки. prefix — шаги
    /// выхода, без своей клетки, с открытой. −1 — выйти некуда. visited — узлы обхода, это плата из бюджета.
    /// </summary>
    int Escape(MapData map, int from, bool ice, List<int>? prefix, out int visited)
    {
        NextStamp();
        int head = 0, tail = 0;
        seen[from] = stamp;
        queue[tail++] = from;
        while (head < tail)
        {
            int c = queue[head++], x = c % n, y = c / n;
            if (!blocked[c])
            {
                visited = tail;
                if (prefix is not null)
                {
                    int at = prefix.Count;
                    for (int i = c; i != from; i = parent[i]) prefix.Add(i);
                    prefix.Reverse(at, prefix.Count - at);
                }
                return c;
            }
            for (int k = 0; k < 4; k++)
            {
                int nx = x + Dx[k], ny = y + Dy[k];
                if (!map.In(nx, ny)) continue;
                int j = ny * n + nx;
                if (seen[j] == stamp || !Reach.Passable(map, nx, ny, ice)) continue;
                seen[j] = stamp;
                parent[j] = c;
                queue[tail++] = j;
            }
        }
        visited = tail;
        return -1;
    }

    /// <summary>
    /// Путь из from в to: клетки по порядку, без своей, с целью; пусто — уже на месте или не дойти.
    /// Возвращает число узлов — это и есть плата из бюджета тика (недостижимое отсекается за один узел).
    /// </summary>
    public int Find(Game game, int from, int to, bool free, List<int> path)
    {
        path.Clear();
        if (from == to) return 1;
        Ensure(game);
        var map = game.W.Map;
        var steps = game.Steps;
        bool ice = steps.IceWalkable;
        if (!Open(map, to, ice)) return 1;
        int nodes = 0;
        if (blocked[from])
        {
            from = Escape(map, from, ice, path, out nodes);
            if (from < 0 || area[from] != area[to])
            {
                path.Clear();
                return nodes + 1;
            }
            if (from == to) return nodes;
        }
        else if (area[from] != area[to]) return 1;
        int off = free ? Straight : steps.OffnetRaw, fastest = steps.FastestOn(map, free);
        NextStamp();
        int tx = to % n, ty = to / n, at = path.Count;
        count = 0;
        g[from] = 0;
        seen[from] = stamp;
        Push(Estimate(from, tx, ty, fastest), 0, from);
        while (count > 0)
        {
            int c = Pop();
            if (done[c] == stamp) continue;
            done[c] = stamp;
            nodes++;
            if (c == to)
            {
                for (int i = to; i != from; i = parent[i]) path.Add(i);
                path.Reverse(at, path.Count - at);
                return nodes;
            }
            Expand(map, steps, ice, c, off, tx, ty, fastest);
        }
        return nodes;
    }

    /// <summary>
    /// Ход из c к соседу k открыт: не закрыт у обвода, а наискось — без среза углов и с открытым обходом по сторонам хоть с
    /// одной стороны. Так связность по четырём соседям (области суши) та же, что у поиска по восьми.
    /// </summary>
    bool Free(MapData map, bool ice, int c, int k)
    {
        if ((shut[c] & (1 << k)) != 0) return false;
        if (k < 4) return true;
        int cx = c % n, cy = c / n, a = cy * n + cx + Dx[k], b = (cy + Dy[k]) * n + cx; // соседи по сторонам: по x и по y
        if (!Open(map, a, ice) || !Open(map, b, ice)) return false;
        int ka = Dx[k] > 0 ? 0 : 1, kb = Dy[k] > 0 ? 2 : 3; // ход вдоль x и вдоль y
        bool viaA = (shut[c] & (1 << ka)) == 0 && (shut[a] & (1 << kb)) == 0;
        bool viaB = (shut[c] & (1 << kb)) == 0 && (shut[b] & (1 << ka)) == 0;
        return viaA || viaB;
    }

    /// <summary>Шаг из клетки from в соседнюю to закрыт: занята, закрыт ход у обвода или срез угла (для шага жителей).</summary>
    public bool Closed(Game game, int from, int to)
    {
        Ensure(game);
        var map = game.W.Map;
        int k = 0, dx = to % n - from % n, dy = to / n - from / n;
        while (k < 8 && (Dx[k] != dx || Dy[k] != dy)) k++;
        return k == 8 || blocked[to] || !Free(map, game.Steps.IceWalkable, from, k);
    }

    /// <summary>
    /// Соседи клетки c — в кучу с ценой поиска: вход в клетку — её время, по диагонали ×1,414 и без среза углов, вне сети ×off.
    /// Оценка остатка — fastest × восьмисторонняя длина до (tx, ty); fastest 0 — без оценки, это Дейкстра.
    /// </summary>
    void Expand(MapData map, Steps steps, bool ice, int c, int off, int tx, int ty, int fastest)
    {
        int cx = c % n, cy = c / n;
        for (int k = 0; k < 8; k++)
        {
            int nx = cx + Dx[k], ny = cy + Dy[k];
            if (!map.In(nx, ny)) continue;
            int j = ny * n + nx;
            if (done[j] == stamp || !Open(map, j, ice) || !Free(map, ice, c, k)) continue;
            bool diag = k >= 4;
            long cost = (long)steps.Of(map, j) * (diag ? Diagonal : Straight) * (steps.Network(map, j) ? Straight : off) / Straight;
            long next = g[c] + cost;
            if (seen[j] == stamp && next >= g[j]) continue;
            seen[j] = stamp;
            g[j] = next;
            parent[j] = c;
            Push(next + Estimate(j, tx, ty, fastest), next, j);
        }
    }

    /// <summary>
    /// Тропа к готовой постройке b (14.6): Дейкстра от клетки перед входом с ценами поиска (13.7, не «свободный») до первой
    /// клетки с тропой, дорогой, мостовой или площадью — лёд не в счёт: тропа на нём не ложится и к амбару по нему не ведёт, —
    /// или до входа другой готовой постройки того же поселения. Клетки тропы — от входа до цели, обе включительно; буфер
    /// живёт до следующего вызова, пусто — идти некуда. nodes — узлы поиска.
    /// </summary>
    public List<int> Trail(Game game, MapBuilding b, out int nodes)
    {
        trail.Clear();
        nodes = 1;
        Ensure(game);
        var map = game.W.Map;
        var steps = game.Steps;
        bool ice = steps.IceWalkable;
        if (!map.In(b.Entry.X, b.Entry.Y)) return trail;
        int from = map.Index(b.Entry.X, b.Entry.Y);
        if (!Open(map, from, ice)) return trail;
        NextStamp();
        bool any = map.SurfaceLayer.AsSpan().IndexOfAnyExcept((byte)Surface.Grass) >= 0;
        foreach (var o in game.W.Buildings)
            if (o != b && o.Built && o.Settlement == b.Settlement && map.In(o.Entry.X, o.Entry.Y))
            {
                goal[map.Index(o.Entry.X, o.Entry.Y)] = stamp;
                any = true;
            }
        if (!any) return trail; // ни сети, ни другой готовой постройки: обходить всю область незачем
        nodes = 0;
        count = 0;
        g[from] = 0;
        seen[from] = stamp;
        Push(0, 0, from);
        while (count > 0)
        {
            int c = Pop();
            if (done[c] == stamp) continue;
            done[c] = stamp;
            nodes++;
            if (goal[c] == stamp || (Surface)map.SurfaceLayer[c] >= Surface.Path)
            {
                for (int i = c; i != from; i = parent[i]) trail.Add(i);
                trail.Add(from);
                trail.Reverse();
                return trail;
            }
            Expand(map, steps, ice, c, steps.OffnetRaw, 0, 0, 0);
        }
        return trail;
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
        NextStamp();
        count = 0;
        g[entry] = 0;
        seen[entry] = stamp;
        next[entry] = entry;
        Push(0, 0, entry);
        while (count > 0)
        {
            int v = Pop();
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
                Push(d, 0, u);
            }
        }
    }

    /// <summary>Новая отметка обхода (seen, done, goal); на переполнении — всё с нуля.</summary>
    void NextStamp()
    {
        if (++stamp != int.MaxValue) return;
        Array.Clear(seen);
        Array.Clear(done);
        Array.Clear(goal);
        stamp = 1;
    }

    /// <summary>Нижняя граница остатка: восьмисторонняя длина × самый быстрый шаг сезона, без ×offnet.</summary>
    long Estimate(int i, int tx, int ty, int fastest)
    {
        long dx = Math.Abs(i % n - tx), dy = Math.Abs(i / n - ty);
        return fastest * (Straight * Math.Max(dx, dy) + (Diagonal - Straight) * Math.Min(dx, dy));
    }

    /// <summary>Порядок кучи: меньше цена, при равной — больше пройденная, потом меньший номер клетки.</summary>
    bool Less(int a, int b) =>
        heapF[a] != heapF[b] ? heapF[a] < heapF[b] : heapG[a] != heapG[b] ? heapG[a] > heapG[b] : heapCell[a] < heapCell[b];

    void Swap(int a, int b)
    {
        (heapF[a], heapF[b]) = (heapF[b], heapF[a]);
        (heapG[a], heapG[b]) = (heapG[b], heapG[a]);
        (heapCell[a], heapCell[b]) = (heapCell[b], heapCell[a]);
    }

    void Push(long f, long g, int cell)
    {
        int i = count++;
        heapF[i] = f;
        heapG[i] = g;
        heapCell[i] = cell;
        while (i > 0)
        {
            int p = (i - 1) / 2;
            if (!Less(i, p)) break;
            Swap(i, p);
            i = p;
        }
    }

    int Pop()
    {
        int top = heapCell[0];
        count--;
        heapF[0] = heapF[count];
        heapG[0] = heapG[count];
        heapCell[0] = heapCell[count];
        int i = 0;
        while (true)
        {
            int l = 2 * i + 1, r = l + 1, m = i;
            if (l < count && Less(l, m)) m = l;
            if (r < count && Less(r, m)) m = r;
            if (m == i) break;
            Swap(m, i);
            i = m;
        }
        return top;
    }
}
