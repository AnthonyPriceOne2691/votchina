namespace Votchina.Core.Sim;

/// <summary>Виды событий мира. В сохранении — по имени, поэтому переименование ломает старые сохранения.</summary>
public enum EvKind
{
    /// <summary>Начался игровой час: закрыть учёт часа и сверить законы, поставить следующий час.</summary>
    Hour = 1,
}

/// <summary>
/// Событие мира в очереди: когда (тик), порядковый номер (кто раньше поставлен — раньше и сработает),
/// вид и два целых аргумента (номера сущностей, значения).
/// </summary>
public readonly record struct Ev(long Tick, long Seq, EvKind Kind, long A, long B)
{
    public bool Before(Ev o) => Tick != o.Tick ? Tick < o.Tick : Seq < o.Seq;
}

/// <summary>
/// Очередь событий мира по (тик, номер) — разведка 03: «события обрабатываются по номеру».
/// Двоичная куча; наружу (сохранение, хэш) — всегда в порядке (тик, номер), а не в порядке кучи.
/// </summary>
public sealed class Agenda
{
    readonly List<Ev> heap = [];

    public int Count => heap.Count;

    public void Push(Ev e)
    {
        heap.Add(e);
        int i = heap.Count - 1;
        while (i > 0)
        {
            int parent = (i - 1) / 2;
            if (!heap[i].Before(heap[parent])) break;
            (heap[i], heap[parent]) = (heap[parent], heap[i]);
            i = parent;
        }
    }

    /// <summary>Достать самое раннее событие, если оно не позже tick.</summary>
    public bool TryPopDue(long tick, out Ev e)
    {
        if (heap.Count == 0 || heap[0].Tick > tick)
        {
            e = default;
            return false;
        }
        e = heap[0];
        int last = heap.Count - 1;
        heap[0] = heap[last];
        heap.RemoveAt(last);
        SiftDown(0);
        return true;
    }

    void SiftDown(int i)
    {
        int n = heap.Count;
        while (true)
        {
            int l = 2 * i + 1, r = l + 1, m = i;
            if (l < n && heap[l].Before(heap[m])) m = l;
            if (r < n && heap[r].Before(heap[m])) m = r;
            if (m == i) return;
            (heap[i], heap[m]) = (heap[m], heap[i]);
            i = m;
        }
    }

    /// <summary>Все события по порядку (тик, номер) — для сохранения и хэша.</summary>
    public List<Ev> InOrder()
    {
        var list = new List<Ev>(heap);
        list.Sort((a, b) => a.Tick != b.Tick ? a.Tick.CompareTo(b.Tick) : a.Seq.CompareTo(b.Seq));
        return list;
    }
}
