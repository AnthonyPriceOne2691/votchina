namespace Votchina.Core.Sim;

/// <summary>
/// Запрос пути в очереди: житель, клетка цели, «свободно» (без ×offnet), постройка (0 — цель клетка; иначе путь — по полю
/// к её входу). Очередь — в состоянии: сохранение и хэш.
/// </summary>
public readonly record struct PathRequest(long Seq, int Resident, int To, bool Free, int Building = 0);

/// <summary>
/// Пути и шаг (механика 13.4, 13.7; производство §9). Поиск — внутри тика, по очереди и с бюджетом в узлах: фоновый
/// поиск с непредсказуемым временем ответа ломал бы «одно зерно — одна игра». Первый запрос тика считается целиком,
/// следующие — пока бюджет не кончился; один запрос на два тика не режется. Очередь в сохранении, поэтому после
/// загрузки те же пути считаются в те же тики (закон 5). Шаг — по клетке пути: время копится, пока не хватит на клетку.
/// </summary>
public sealed partial class Game
{
    /// <summary>
    /// Узлов поиска пути на тик (производство §9). Первый запрос тика считается целиком, какой бы длины ни был: обычный путь
    /// на карте 128 — 3–4 тыс. узлов, до 0,4 мс, худший (через всю область) — около 15 тыс., 4,6 мс; на 256 — до 60 тыс.
    /// Пересчёт поля к входу (Дейкстра по области, около 5 мс на 128) в бюджет не входит: плата — длина пути, чтобы ход
    /// игры не зависел от тёплого или холодного кэша; поле пересчитывается раз на правку построек или сети (проверка 30.11).
    /// </summary>
    public const int PathNodesPerTick = 4000;

    Steps? steps;
    PathFinder? finder;
    Meetings? meets;

    Meetings Meets => meets ??= new Meetings();
    readonly Dictionary<int, Field> fields = [];
    int fieldsPrunedFor = -1;

    /// <summary>Поле к входу постройки (кэш): следующая клетка к входу от каждой клетки; Version — каких построек и сети.</summary>
    sealed class Field(int cells)
    {
        public int[] Next { get; } = new int[cells];
        public long Version { get; set; } = -1;
    }

    /// <summary>Версия того, от чего зависит поле: список построек и слой покрытия (сеть троп).</summary>
    long FieldVersion => (long)W.Buildings.Version << 32 | (uint)W.Map.SurfaceVersion;

    internal Steps Steps => steps ??= new Steps(B, W.Settings.Season);

    /// <summary>Узлов поиска пути за прошлый тик — для стенда и тестов; в состояние и хэш не входит.</summary>
    public int PathNodesLastTick { get; private set; }

    /// <summary>
    /// Цена пути при выборе, в миллионных тика: время шагов (по диагонали ×1,414), вне сети ×offnet, если путь не
    /// «свободный». Та же, что у поиска, — для тестов и стенда: лучший ли путь нашёлся.
    /// </summary>
    public long PathChoiceCost(int fromX, int fromY, IReadOnlyList<int> path, bool free)
    {
        ArgumentNullException.ThrowIfNull(path);
        var map = W.Map;
        long sum = 0;
        int px = fromX, py = fromY;
        foreach (int c in path)
        {
            int x = c % map.Size, y = c / map.Size;
            bool diag = x != px && y != py;
            sum += (long)Steps.Of(map, c) * (diag ? PathFinder.Diagonal : PathFinder.Straight)
                * (free || Steps.Network(map, c) ? PathFinder.Straight : Steps.OffnetRaw) / PathFinder.Straight;
            (px, py) = (x, y);
        }
        return sum;
    }

    internal PathFinder Finder => finder ??= new PathFinder();

    /// <summary>Поля снесённых построек — вон (раз на версию списка построек; выделяет только тогда).</summary>
    void PruneFields()
    {
        if (fieldsPrunedFor == W.Buildings.Version) return;
        fieldsPrunedFor = W.Buildings.Version;
        if (fields.Count == 0) return;
        foreach (int id in fields.Keys.Where(id => FindBuilding(id) is null).ToList()) fields.Remove(id);
    }

    /// <summary>Послать жителя к клетке: запрос встаёт в очередь, путь посчитает тик. Новый запрос отменяет прежний.</summary>
    internal void Send(Resident r, int to, bool free) => Enqueue(r, to, free, 0);

    /// <summary>
    /// Послать жителя к постройке: путь к её входу — по полю, без поиска (частые ходки: изба → амбар, амбар → стройка).
    /// «Свободный» путь (воин) сети не держится — ему поле с ×offnet не годится, он идёт обычным поиском.
    /// </summary>
    internal void SendTo(Resident r, MapBuilding b, bool free = false) =>
        Enqueue(r, W.Map.Index(b.Entry.X, b.Entry.Y), free, free ? 0 : b.Id);

    /// <summary>
    /// Запрос в очередь. У жителя в очереди не больше одного запроса: новый встаёт на место прежнего (очередь не растёт
    /// без предела, житель не теряет своё место).
    /// </summary>
    void Enqueue(Resident r, int to, bool free, int building)
    {
        r.Target = to;
        r.Free = free;
        r.TargetBuilding = building;
        r.PathSeq = W.NextSeq++;
        var q = new PathRequest(r.PathSeq, r.Id, to, free, building);
        int at = W.PathRequests.FindIndex(x => x.Resident == r.Id);
        if (at >= 0) W.PathRequests[at] = q;
        else W.PathRequests.Add(q);
    }

    /// <summary>
    /// Путь к входу постройки по полю. Плата из бюджета — длина пути, а не работа над полем: поле — кэш, после загрузки
    /// его пересчитают, а бюджет тика от этого меняться не должен (закон 5). Житель стоит в постройке — обычный поиск.
    /// </summary>
    int FieldPath(Resident r, int buildingId)
    {
        r.Path.Clear();
        var b = FindBuilding(buildingId);
        if (b is null) return 1;
        int from = W.Map.Index(r.X, r.Y), entry = W.Map.Index(b.Entry.X, b.Entry.Y);
        if (Finder.Blocked(this, from)) return Finder.Find(this, from, entry, false, r.Path);
        var next = FieldOf(b);
        if (next[from] < 0) return 1;
        for (int c = from; c != entry; c = next[c]) r.Path.Add(next[c]);
        return r.Path.Count + 1;
    }

    int[] FieldOf(MapBuilding b)
    {
        if (!fields.TryGetValue(b.Id, out var f))
        {
            f = new Field(W.Map.Cells);
            fields[b.Id] = f;
        }
        if (f.Version != FieldVersion)
        {
            Finder.Field(this, W.Map.Index(b.Entry.X, b.Entry.Y), f.Next);
            f.Version = FieldVersion;
        }
        return f.Next;
    }

    void ProcessPaths()
    {
        // бюджет в начале тика больше нуля, поэтому первый запрос тика считается всегда — и целиком
        PruneFields();
        int budget = PathNodesPerTick;
        while (W.PathRequests.Count > 0 && budget > 0)
        {
            var q = W.PathRequests[0];
            W.PathRequests.RemoveAt(0);
            var r = FindResident(q.Resident);
            if (r is null || r.PathSeq != q.Seq) continue; // запрос устарел: житель ушёл или послан заново — бюджет не тратит
            budget -= q.Building != 0 ? FieldPath(r, q.Building) : Finder.Find(this, r.Y * W.Map.Size + r.X, q.To, q.Free, r.Path);
            r.PathAt = 0;
            r.Progress = 0;
        }
        PathNodesLastTick = PathNodesPerTick - budget;
    }

    void StepWalkers()
    {
        int n = W.Map.Size;
        bool meet = Meetings.On(this);
        if (meet) Meets.MapWalkers(this);
        foreach (var r in W.Residents)
        {
            if (r.PathAt >= r.Path.Count) continue;
            if (r.Hold > 0)
            {
                r.Hold--; // уступил встречному: стоит, шаг не копится
                continue;
            }
            if (meet) Meets.Forecast(this, r);
            r.Progress += 1000;
            while (r.PathAt < r.Path.Count)
            {
                int next = r.Path[r.PathAt];
                bool diag = next % n != r.X && next / n != r.Y;
                // путь перегородили: клетка впереди или, на шаге по диагонали, одна из боковых — под постройкой;
                // кто стоит в постройке (её поставили на него), выходит из неё через её клетки
                bool inside = Finder.Blocked(this, r.Y * n + r.X);
                bool cut = diag && (Finder.Blocked(this, r.Y * n + next % n) || Finder.Blocked(this, next / n * n + r.X));
                if (!inside && (Finder.Blocked(this, next) || cut))
                {
                    // путь перегородила новая постройка — искать заново от того места, где стоит
                    r.Path.Clear();
                    r.PathAt = 0;
                    r.Progress = 0;
                    if (r.TargetBuilding != 0 && FindBuilding(r.TargetBuilding) is { } b) SendTo(r, b);
                    else Send(r, r.Target, r.Free);
                    break;
                }
                long cost = Steps.Of(W.Map, next);
                if (diag) cost = cost * PathFinder.Diagonal / PathFinder.Straight;
                if (r.Progress < cost) break;
                if (meet && Meets.Meet(this, r)) break;
                r.Progress -= cost;
                r.X = next % n;
                r.Y = next / n;
                r.PathAt++;
                Trails.Tread(this, next);
            }
            if (r.Path.Count > 0 && r.PathAt >= r.Path.Count)
            {
                r.Path.Clear();
                r.PathAt = 0;
                r.Progress = 0;
            }
        }
    }

    /// <summary>Чит для тестов и ботов: послать жителя к клетке; «free» — без ×offnet (как воин).</summary>
    Outcome CheatWalk(Command.CheatWalk c)
    {
        var r = FindResident(c.Resident);
        if (r is null) return Outcome.No("unknown_id", $"нет жителя №{c.Resident}");
        if (r.Settlement != c.Settlement) return Outcome.No("not_yours", $"№{c.Resident} — житель чужого поселения");
        var map = W.Map;
        if (!map.In(c.X, c.Y)) return Outcome.No("edge", $"клетка ({c.X}, {c.Y}) вне карты");
        int to = map.Index(c.X, c.Y);
        if (!Finder.Open(this, to)) return Outcome.No("blocked", $"на клетку ({c.X}, {c.Y}) не встать: вода, болото или постройка");
        if (!Finder.Reachable(this, map.Index(r.X, r.Y), to)) return Outcome.No("unreachable", $"до клетки ({c.X}, {c.Y}) не дойти по суше");
        Send(r, to, c.Free);
        return Outcome.Done($"житель №{r.Id} пойдёт к ({c.X}, {c.Y})", r.Id);
    }

    /// <summary>Чит для тестов и ботов: послать жителя к входу постройки — путь по полю.</summary>
    Outcome CheatGo(Command.CheatGo c)
    {
        var r = FindResident(c.Resident);
        if (r is null) return Outcome.No("unknown_id", $"нет жителя №{c.Resident}");
        if (r.Settlement != c.Settlement) return Outcome.No("not_yours", $"№{c.Resident} — житель чужого поселения");
        var b = FindBuilding(c.Building);
        if (b is null) return Outcome.No("unknown_id", $"нет постройки №{c.Building}");
        if (!W.Map.In(b.Entry.X, b.Entry.Y) || !Finder.Reachable(this, W.Map.Index(r.X, r.Y), W.Map.Index(b.Entry.X, b.Entry.Y)))
            return Outcome.No("unreachable", $"до входа «{B.BuildingOrThrow(b.Type).Name}» №{b.Id} не дойти по суше");
        SendTo(r, b);
        return Outcome.Done($"житель №{r.Id} пойдёт к «{B.BuildingOrThrow(b.Type).Name}» №{b.Id}", r.Id);
    }
}
