using Votchina.Core.Maps;

namespace Votchina.Core.Sim;

/// <summary>
/// Встречные на тропе (механика 13.5, заявка «ширина и встречные»). Двое в соседних клетках идут лоб в лоб — следующая
/// клетка каждого — клетка другого. Тропа от abreast_from — «встреча плечом», никто не ждёт. Уже — «уступил»: уступающий
/// (пока нош нет — больший номер жителя) стоит yield_ticks тиков, его клетке +yield_wear проходов, второй идёт не сбавляя
/// шага. Клетку никто не держит, пробки нет. Заранее, как только двое встали лицом к лицу, — «встреча скоро» с тиком t0,
/// когда начнётся уступка: окну нужно начать клип до 0,83 с раньше, на ударе пятки.
/// Кэш занятости клеток — не состояние; уступка (Hold у жителя) — состояние, в сохранении.
/// </summary>
internal sealed class Meetings
{
    int[] occupant = [];

    /// <summary>Есть ли раздел meet — без него встречи не считаются.</summary>
    public static bool On(Game g) => g.B.Map.Meet is not null;

    /// <summary>Дольше yield_ticks житель не уступает; без раздела meet — 0.</summary>
    public static int HoldMax(Game g) => g.B.Map.Meet is { } m ? m.YieldTicks.Value.Whole32 : 0;

    /// <summary>Кто где стоит из идущих — номер в списке жителей + 1; на клетке с несколькими — первый по номеру.</summary>
    public void MapWalkers(Game g)
    {
        int cells = g.W.Map.Cells;
        if (occupant.Length != cells) occupant = new int[cells];
        else Array.Clear(occupant);
        for (int k = g.W.Residents.Count - 1; k >= 0; k--)
        {
            var r = g.W.Residents[k];
            if (r.PathAt < r.Path.Count) occupant[r.Y * g.W.Map.Size + r.X] = k + 1;
        }
    }

    /// <summary>Встречный лоб в лоб: в следующей клетке r стоит идущий, чья следующая клетка — клетка r.</summary>
    Resident? Oncoming(Game g, Resident r)
    {
        int n = g.W.Map.Size, here = r.Y * n + r.X, next = r.Path[r.PathAt];
        int k = occupant[next] - 1;
        if (k < 0) return null;
        var o = g.W.Residents[k];
        return o != r && o.PathAt < o.Path.Count && o.Path[o.PathAt] == here ? o : null;
    }

    /// <summary>
    /// Встреча при шаге r (r готов войти в клетку встречного). Возвращает true, если r уступает и стоит. Уступку решает
    /// тот, кто первым по порядку обхода дошёл до шага, — сразу за обоих, иначе встречные прошли бы друг сквозь друга.
    /// </summary>
    public bool Meet(Game g, Resident r)
    {
        if (g.B.Map.Meet is not { } m || Oncoming(g, r) is not { } o || o.Hold > 0) return false;
        var map = g.W.Map;
        int n = map.Size;
        long width = Math.Min(g.TrackWidthCm(r.X, r.Y), g.TrackWidthCm(o.X, o.Y));
        if (width >= (m.AbreastFrom.Value * 100L).Whole32)
        {
            if (r.Id < o.Id) g.Emit(new GameEvent("встреча плечом", r.Id, r.X, r.Y, "", o.Id, g.W.Tick));
            return false;
        }
        var (yielder, passer) = r.Id > o.Id ? (r, o) : (o, r);
        yielder.Hold = m.YieldTicks.Value.Whole32;
        int cell = yielder.Y * n + yielder.X;
        map.Wear[cell] = (int)Math.Min(g.B.Map.Tracks?.Cap.Value.Raw ?? int.MaxValue, map.Wear[cell] + m.YieldWear.Value.Raw);
        g.Emit(new GameEvent("уступил", yielder.Id, yielder.X, yielder.Y, Side(g, yielder), passer.Id, g.W.Tick));
        return yielder == r;
    }

    /// <summary>Сторона уступки: вправо от своего хода, если там можно встать (суша, без постройки и дерева), иначе влево.</summary>
    static string Side(Game g, Resident r)
    {
        var map = g.W.Map;
        int n = map.Size, next = r.Path[r.PathAt];
        int dx = next % n - r.X, dy = next / n - r.Y;
        int x = r.X - dy, y = r.Y + dx;
        bool ok = map.In(x, y) && map.Walkable(x, y) && !map.HasTree(x, y) && !g.Finder.Blocked(g, map.Index(x, y));
        return ok ? "вправо" : "влево";
    }

    /// <summary>
    /// Предсказать встречу: двое стали лицом к лицу — событие «встреча скоро» один раз, с тиком, когда первый из них дойдёт
    /// до края своей клетки (тогда и начнётся уступка, если тропа узкая).
    /// </summary>
    public void Forecast(Game g, Resident r)
    {
        if (r.PathAt >= r.Path.Count || Oncoming(g, r) is not { } o || r.Id > o.Id || r.MeetForecast == o.Id) return;
        r.MeetForecast = o.Id;
        long at = g.W.Tick + Math.Min(TicksToEdge(g, r), TicksToEdge(g, o));
        g.Emit(new GameEvent("встреча скоро", Math.Max(r.Id, o.Id), r.X, r.Y, "", Math.Min(r.Id, o.Id), at));
    }

    /// <summary>Сколько тиков жителю до входа в следующую клетку (шаг копится по 1000 тысячных тика за тик).</summary>
    static long TicksToEdge(Game g, Resident r)
    {
        int n = g.W.Map.Size, next = r.Path[r.PathAt];
        long cost = g.Steps.Of(g.W.Map, next);
        if (next % n != r.X && next / n != r.Y) cost = cost * PathFinder.Diagonal / PathFinder.Straight;
        return Math.Max(0, (cost - r.Progress + 999) / 1000);
    }
}

public sealed partial class Game
{
    /// <summary>Потолок уступки в тиках — для проверки сохранения (механика 13.5).</summary>
    internal int HoldMax => Meetings.HoldMax(this);
}
