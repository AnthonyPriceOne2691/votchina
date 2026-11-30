namespace Votchina.Core.Sim;

/// <summary>Запрос пути в очереди: житель, клетка цели, «свободно» (без ×offnet). Очередь — в состоянии: сохранение и хэш.</summary>
public readonly record struct PathRequest(long Seq, int Resident, int To, bool Free);

/// <summary>
/// Пути и шаг (механика 13.4, 13.7; производство §9). Поиск — внутри тика, по очереди и с бюджетом в узлах: фоновый
/// поиск с непредсказуемым временем ответа ломал бы «одно зерно — одна игра». Первый запрос тика считается целиком,
/// следующие — пока бюджет не кончился; один запрос на два тика не режется. Очередь в сохранении, поэтому после
/// загрузки те же пути считаются в те же тики (закон 5). Шаг — по клетке пути: время копится, пока не хватит на клетку.
/// </summary>
public sealed partial class Game
{
    /// <summary>Узлов поиска пути на тик (производство §9; замер 30.11: путь на карте 128 — 3–4 тыс. узлов, до 0,4 мс).</summary>
    public const int PathNodesPerTick = 4000;

    Steps? steps;
    PathFinder? finder;

    internal Steps Steps => steps ??= new Steps(B, W.Settings.Season);

    internal PathFinder Finder => finder ??= new PathFinder();

    /// <summary>Постройки поменялись: кэш путей пересоберётся.</summary>
    internal void BuildingsChanged() => finder?.Invalidate();

    /// <summary>Послать жителя к клетке: запрос встаёт в очередь, путь посчитает тик. Новый запрос отменяет прежний.</summary>
    internal void Send(Resident r, int to, bool free)
    {
        r.Target = to;
        r.Free = free;
        r.PathSeq = W.NextSeq++;
        W.PathRequests.Add(new PathRequest(r.PathSeq, r.Id, to, free));
    }

    void ProcessPaths()
    {
        // бюджет в начале тика больше нуля, поэтому первый запрос тика считается всегда — и целиком
        int budget = PathNodesPerTick;
        while (W.PathRequests.Count > 0 && budget > 0)
        {
            var q = W.PathRequests[0];
            W.PathRequests.RemoveAt(0);
            var r = FindResident(q.Resident);
            if (r is null || r.PathSeq != q.Seq) continue; // запрос устарел: житель ушёл или послан заново — бюджет не тратит
            budget -= Finder.Find(this, r.Y * W.Map.Size + r.X, q.To, q.Free, r.Path);
            r.PathAt = 0;
            r.Progress = 0;
        }
    }

    void StepWalkers()
    {
        int n = W.Map.Size;
        foreach (var r in W.Residents)
        {
            if (r.PathAt >= r.Path.Count) continue;
            r.Progress += 1000;
            while (r.PathAt < r.Path.Count)
            {
                int next = r.Path[r.PathAt];
                if (Finder.Blocked(this, next))
                {
                    // путь перегородила новая постройка — искать заново от того места, где стоит
                    r.Path.Clear();
                    r.PathAt = 0;
                    r.Progress = 0;
                    Send(r, r.Target, r.Free);
                    break;
                }
                long cost = Steps.Of(W.Map, next);
                if (next % n != r.X && next / n != r.Y) cost = cost * 1414 / 1000;
                if (r.Progress < cost) break;
                r.Progress -= cost;
                r.X = next % n;
                r.Y = next / n;
                r.PathAt++;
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
}
