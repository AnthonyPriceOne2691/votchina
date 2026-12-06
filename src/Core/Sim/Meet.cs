using Votchina.Core.Balance;
using Votchina.Core.Maps;

namespace Votchina.Core.Sim;

/// <summary>
/// Встречные на тропе (механика 13.5, заявка «ширина и встречные»). Двое в соседних клетках идут лоб в лоб — следующая
/// клетка каждого — клетка другого; кто первым дошёл до шага, решает встречу за обоих. Как расходятся — по самой узкой из
/// двух клеток: узкая тропа — «уступил»: уступающий (пока нош нет — больший номер жителя) стоит yield_ticks тиков, его
/// клетке +yield_wear проходов, второй идёт не сбавляя шага; тропа от abreast_from — «встреча плечом», никто не ждёт;
/// земляная дорога, мостовая, площадь, лёд и всё вне сети — свободно, без события. Клетку никто не держит, пробки нет.
/// Встречному до уступающего бывает и целый шаг (двое вошли в соседние клетки в один тик) — тогда уступающий стоит, пока
/// тот не прошёл: не меньше yield_ticks и не меньше, чем нужно встречному, иначе он вернулся бы на тропу прямо перед ним.
/// Кто сам стоит в обочине, тот не встречный: мимо него проходят, его не ждут.
/// Сквозь друг друга не проходят (физика, производство §16): занятость клеток живая — шагнул, и сосед видит это в тот же
/// тик. Иначе двое, что в один тик входят в одну клетку с двух сторон, разошлись бы друг сквозь друга без встречи.
/// «Встреча скоро» — ровно за ForecastTicks тиков до встречи, с её тиком. Предсказание повторяет шаг тика для двоих; если
/// на пути одного из них стоит третий идущий, предсказания нет — лучше поздно, чем клип уступки впустую. О встрече, ставшей
/// видной позже (путь дали меньше чем за ForecastTicks, или третий ушёл с дороги), окно узнаёт в её тик — по «уступил»
/// или «встрече плечом».
/// Занятость и предсказание — не состояние; уступка (Hold у жителя) — состояние, в сохранении.
/// </summary>
internal sealed class Meetings
{
    /// <summary>«Встреча скоро» — за столько тиков до встречи: 1 с на ×1, аниматору хватает 0,83 с начать клип на ударе пятки.</summary>
    public const int ForecastTicks = 10;

    int[] head = [];   // первый идущий на клетке: номер в списке жителей + 1; 0 — никого
    int[] nextIn = []; // следующий на той же клетке: номер + 1; на клетке — по возрастанию номера
    int[] cellOf = []; // клетка, где житель записан; −1 — не записан (не шёл в начале тика)

    /// <summary>Есть ли раздел meet — без него встречи не считаются.</summary>
    public static bool On(Game g) => g.B.Map.Meet is not null;

    /// <summary>Дольше yield_ticks житель не уступает; без раздела meet — 0.</summary>
    public static int HoldMax(Game g) => g.B.Map.Meet is { } m ? m.YieldTicks.Value.Whole32 : 0;

    /// <summary>Занятость в начале шага: идущие по клеткам. Массивы растут редко — с картой и числом жителей, в тике не выделяют.</summary>
    public void MapWalkers(Game g)
    {
        var rs = g.W.Residents;
        int n = g.W.Map.Size, cells = g.W.Map.Cells;
        if (head.Length != cells) head = new int[cells];
        else Array.Clear(head);
        if (nextIn.Length < rs.Count)
        {
            nextIn = new int[rs.Count * 2];
            cellOf = new int[rs.Count * 2];
        }
        for (int k = rs.Count - 1; k >= 0; k--)
        {
            var r = rs[k];
            cellOf[k] = -1;
            if (r.PathAt >= r.Path.Count) continue;
            int c = r.Y * n + r.X;
            nextIn[k] = head[c];
            head[c] = k + 1;
            cellOf[k] = c;
        }
    }

    /// <summary>Житель k шагнул в клетку to — занятость знает это сразу.</summary>
    public void Moved(int k, int to)
    {
        if (cellOf[k] >= 0) Unlink(k, cellOf[k]);
        cellOf[k] = to;
        if (head[to] == 0 || head[to] - 1 > k)
        {
            nextIn[k] = head[to];
            head[to] = k + 1;
            return;
        }
        int p = head[to] - 1;
        while (nextIn[p] != 0 && nextIn[p] - 1 < k) p = nextIn[p] - 1;
        nextIn[k] = nextIn[p];
        nextIn[p] = k + 1;
    }

    void Unlink(int k, int c)
    {
        if (head[c] == k + 1)
        {
            head[c] = nextIn[k];
            return;
        }
        for (int p = head[c] - 1; p >= 0; p = nextIn[p] - 1)
            if (nextIn[p] == k + 1)
            {
                nextIn[p] = nextIn[k];
                return;
            }
    }

    /// <summary>
    /// Встречный лоб в лоб: в следующей клетке r идёт тот, чья следующая клетка — клетка r, и сам не уступает. Уступивший
    /// стоит в обочине — он сошёл с хода, мимо него проходят. Прежде его считали встречным: двое уступивших лицом к лицу
    /// ждали друг друга вечно (проверка core/physics 30.11: в толпе карты 128 так вставала четверть идущих), а первый
    /// уступивший в списке клетки заслонял идущего за ним — тот проходил сквозь, без встречи.
    /// </summary>
    Resident? Oncoming(Game g, Resident r)
    {
        int n = g.W.Map.Size, here = r.Y * n + r.X, next = r.Path[r.PathAt];
        for (int k = head[next] - 1; k >= 0; k = nextIn[k] - 1)
            if (Toward(g.W.Residents[k], r, here)) return g.W.Residents[k];
        return null;
    }

    /// <summary>o идёт навстречу r: не r, не уступает, в пути, и его следующая клетка — клетка r (here).</summary>
    static bool Toward(Resident o, Resident r, int here) => o != r && o.Hold == 0 && o.PathAt < o.Path.Count && o.Path[o.PathAt] == here;

    /// <summary>Уступивший ещё ждёт: встречный (или следующий за ним), что сам не уступает, всё ещё перед ним, лицом к лицу.</summary>
    public bool Waiting(Game g, Resident r) => r.PathAt < r.Path.Count && Oncoming(g, r) is not null;

    /// <summary>
    /// Встреча при шаге r (r готов войти в клетку встречного). Возвращает true, если r уступает и стоит. Встречу решает тот,
    /// кто первым по порядку обхода дошёл до шага, — сразу за обоих: второй потом встречного перед собой уже не видит.
    /// Встречных в клетке бывает и двое (идут в ногу): встреча — с каждым, по порядку в клетке; уступил встречный — следующий.
    /// Прежде встреча шла только с первым, а сквозь второго r проходил (физика, §16). Цикл конечен: уступивший больше не
    /// встречный, а уступка — от 1 тика (проверка при загрузке).
    /// </summary>
    public bool Meet(Game g, Resident r)
    {
        if (g.B.Map.Meet is not { } m) return false;
        var map = g.W.Map;
        int here = map.Index(r.X, r.Y), next = r.Path[r.PathAt];
        var pass = PassAt(g, m, here, next);
        if (pass == Pass.Free) return false;
        for (int k = head[next] - 1; k >= 0; k = nextIn[k] - 1)
        {
            var o = g.W.Residents[k];
            if (!Toward(o, r, here)) continue;
            var (yielder, passer) = r.Id > o.Id ? (r, o) : (o, r);
            if (pass == Pass.Abreast)
            {
                g.Emit(new GameEvent("встреча плечом", yielder.Id, r.X, r.Y, "", passer.Id, g.W.Tick));
                continue;
            }
            yielder.Hold = m.YieldTicks.Value.Whole32;
            Trails.Add(g, map.Index(yielder.X, yielder.Y), m.YieldWear.Value.Raw);
            g.Emit(new GameEvent("уступил", yielder.Id, yielder.X, yielder.Y, Side(g, yielder), passer.Id, g.W.Tick));
            if (yielder == r) return true;
        }
        return false;
    }

    /// <summary>Как расходятся двое (13.5): свободно — ни уступки, ни события; плечом — событие, никто не ждёт; узко — уступка.</summary>
    enum Pass { Free, Abreast, Narrow }

    /// <summary>
    /// Как расходятся на стыке клеток a и b — по самой узкой из двух: узкая тропа или тело хоть в одной — узко (встретились
    /// в устье тропы — тоже на узком); иначе тропа от abreast_from — плечом; земляная дорога, мостовая, площадь, лёд и всё вне
    /// сети — свободно (механика 13.5, выбор 01.12, поправка 02.12 про тело; проверка core/physics 30.11: мостовая, площадь,
    /// лёд и луг были «узкими»).
    /// </summary>
    static Pass PassAt(Game g, MeetSection m, int a, int b)
    {
        if (Body(g.W.Map, a) || Body(g.W.Map, b)) return Pass.Narrow;
        int narrowest = Math.Min(TrailCm(g, a), TrailCm(g, b));
        if (narrowest == int.MaxValue) return Pass.Free;
        return narrowest >= (m.AbreastFrom.Value * 100L).Whole32 ? Pass.Abreast : Pass.Narrow;
    }

    /// <summary>
    /// В клетке стоит тело, которое обходят (13.5, решение геймдизайнера 02.12): ствол. Рядом с ним проход 0,8 м — двое там
    /// не расходятся ни свободно, ни плечом: уступающий встаёт в стороне от тела, встречный обходит. Прежде клетка с деревом
    /// на лугу была «свободно», а широкая тропа под деревом — «плечом». Камень для ломки — скала во всю клетку: клетка закрыта
    /// (<see cref="MapData.WalkableAt"/>), там не ходят и не встречаются. Глина, руда, ягодник, грибы, пепелище — плоские,
    /// борть — в самом дереве.
    /// </summary>
    static bool Body(MapData map, int cell) => map.TreeLayer[cell] != (byte)TreeKind.None;

    /// <summary>
    /// Ширина тропы в клетке, см; где края нет — земляная дорога, мостовая, площадь, лёд и всё вне сети, — int.MaxValue.
    /// Тропы на воде не бывает: воду не топчут (13.10).
    /// </summary>
    static int TrailCm(Game g, int cell)
    {
        var map = g.W.Map;
        if ((Surface)map.SurfaceLayer[cell] != Surface.Path) return int.MaxValue;
        return g.TrackWidthCm(cell % map.Size, cell / map.Size);
    }

    /// <summary>
    /// Сторона уступки (13.5): вправо от своего хода, если там можно встать (суша, без постройки и дерева); иначе влево, если
    /// там можно; закрыты обе — «на месте»: встаёт боком в своей клетке, в воду, в стену и в ствол не шагает (проверка
    /// core/physics 30.11: «влево» шло без проверки левой стороны). Клетка — 3 м: двое расходятся в ней и так.
    /// </summary>
    static string Side(Game g, Resident r)
    {
        int n = g.W.Map.Size, next = r.Path[r.PathAt];
        int dx = next % n - r.X, dy = next / n - r.Y;
        if (Standable(g, r.X - dy, r.Y + dx)) return "вправо";
        if (Standable(g, r.X + dy, r.Y - dx)) return "влево";
        return "на месте";
    }

    /// <summary>В клетке можно встать: суша, без постройки и дерева.</summary>
    static bool Standable(Game g, int x, int y)
    {
        var map = g.W.Map;
        return map.In(x, y) && map.Walkable(x, y) && !map.HasTree(x, y) && !g.Finder.Blocked(g, map.Index(x, y));
    }

    /// <summary>
    /// После шагов тика: двое, чья встреча — ровно через ForecastTicks тиков, получают «встреча скоро»: номер уступающего,
    /// его клетка в тик встречи, «узко» или «плечом», номер второго и тик встречи. Ищем рядом: за ForecastTicks тиков
    /// каждый проходит не больше far клеток навстречу другому.
    /// </summary>
    public void Forecast(Game g)
    {
        if (g.B.Map.Meet is not { } m) return;
        var rs = g.W.Residents;
        int n = g.W.Map.Size;
        int fastest = Math.Max(1, g.Steps.FastestOn(g.W.Map, free: true));
        int far = 1 + 2 * (int)((ForecastTicks * 1000L + fastest - 1) / fastest);
        for (int a = 0; a < rs.Count; a++)
        {
            var r = rs[a];
            if (r.PathAt >= r.Path.Count) continue;
            int x0 = Math.Max(0, r.X - far), x1 = Math.Min(n - 1, r.X + far), y1 = Math.Min(n - 1, r.Y + far);
            for (int y = Math.Max(0, r.Y - far); y <= y1; y++)
                for (int x = x0; x <= x1; x++)
                    for (int b = head[y * n + x] - 1; b >= 0; b = nextIn[b] - 1)
                        if (b > a && Predict(g, a, b) is { Tick: ForecastTicks } meet)
                            Announce(g, m, rs[a], rs[b], meet);
        }
    }

    /// <summary>Сказать о встрече через ForecastTicks тиков; где расходятся свободно, встречи для окна нет — и сказать нечего.</summary>
    static void Announce(Game g, MeetSection m, Resident a, Resident b, Foresight meet)
    {
        var pass = PassAt(g, m, meet.CellA, meet.CellB);
        if (pass == Pass.Free) return;
        int n = g.W.Map.Size;
        var (yielder, passer, at) = a.Id > b.Id ? (a, b, meet.CellA) : (b, a, meet.CellB);
        string how = pass == Pass.Abreast ? "плечом" : "узко";
        g.Emit(new GameEvent("встреча скоро", yielder.Id, at % n, at / n, how, passer.Id, g.W.Tick + meet.Tick));
    }

    /// <summary>Встреча в предсказании: через сколько тиков и где тогда стоят оба.</summary>
    readonly record struct Foresight(int Tick, int CellA, int CellB);

    /// <summary>Ход одного из двоих в предсказании — копия того, что меняет шаг тика.</summary>
    struct Walk
    {
        public int Cell, At, Hold;
        public long Progress;
    }

    /// <summary>Шаг одного в предсказании: шёл дальше, встретил другого или упёрся в третьего идущего.</summary>
    enum Sim { Walk, Meet, Third }

    /// <summary>
    /// Через сколько тиков встретятся a и b, если их пути и уступки других не изменятся: тот же шаг, что в тике (стоит, пока
    /// Hold; копит по 1000; шагает, пока хватает), в том же порядке — меньший номер в списке первым. null — не в ForecastTicks
    /// или на пути одного из них стоит третий идущий: тогда двоих не предсказать.
    /// </summary>
    Foresight? Predict(Game g, int a, int b)
    {
        var ra = g.W.Residents[a];
        var rb = g.W.Residents[b];
        if (rb.PathAt >= rb.Path.Count) return null;
        int n = g.W.Map.Size;
        var wa = new Walk { Cell = ra.Y * n + ra.X, At = ra.PathAt, Hold = ra.Hold, Progress = ra.Progress };
        var wb = new Walk { Cell = rb.Y * n + rb.X, At = rb.PathAt, Hold = rb.Hold, Progress = rb.Progress };
        for (int t = 1; t <= ForecastTicks; t++)
        {
            var sa = Step(g, ra, ref wa, rb, wb);
            var sb = sa == Sim.Walk ? Step(g, rb, ref wb, ra, wa) : Sim.Walk;
            if (sa == Sim.Third || sb == Sim.Third) return null;
            if (sa == Sim.Meet || sb == Sim.Meet) return new Foresight(t, wa.Cell, wb.Cell);
        }
        return null;
    }

    /// <summary>Шаг тика за одного в предсказании.</summary>
    Sim Step(Game g, Resident r, ref Walk w, Resident other, Walk o)
    {
        if (w.Hold > 0)
        {
            if (w.Hold > 1 || !Faces(r, w, other, o)) w.Hold--;
            return Sim.Walk;
        }
        w.Progress += 1000;
        while (w.At < r.Path.Count)
        {
            int next = r.Path[w.At];
            long cost = StepCost(g, w.Cell, next);
            if (w.Progress < cost) return Sim.Walk;
            if (next == o.Cell && o.Hold == 0 && o.At < other.Path.Count && other.Path[o.At] == w.Cell) return Sim.Meet;
            if (ThirdIn(g, next, r, other)) return Sim.Third;
            w.Progress -= cost;
            w.Cell = next;
            w.At++;
        }
        return Sim.Walk;
    }

    /// <summary>В клетке идёт кто-то третий — не r и не other.</summary>
    bool ThirdIn(Game g, int cell, Resident r, Resident other)
    {
        for (int k = head[cell] - 1; k >= 0; k = nextIn[k] - 1)
        {
            var x = g.W.Residents[k];
            if (x != r && x != other && x.PathAt < x.Path.Count) return true;
        }
        return false;
    }

    /// <summary>В предсказании двое лицом к лицу: другой в следующей клетке первого, идёт в его клетку и сам не уступает — как <see cref="Waiting"/>.</summary>
    static bool Faces(Resident r, Walk w, Resident other, Walk o) =>
        o.Hold == 0 && w.At < r.Path.Count && r.Path[w.At] == o.Cell && o.At < other.Path.Count && other.Path[o.At] == w.Cell;

    /// <summary>Цена шага из клетки from в соседнюю next, тысячные тика: по покрытию, по диагонали — × 1,414 (13.4).</summary>
    public static long StepCost(Game g, int from, int next)
    {
        int n = g.W.Map.Size;
        long cost = g.Steps.Of(g.W.Map, next);
        return next % n != from % n && next / n != from / n ? cost * PathFinder.Diagonal / PathFinder.Straight : cost;
    }
}

public sealed partial class Game
{
    /// <summary>Потолок уступки в тиках — для проверки сохранения (механика 13.5).</summary>
    internal int HoldMax => Meetings.HoldMax(this);
}
