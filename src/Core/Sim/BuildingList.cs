using System.Collections;

namespace Votchina.Core.Sim;

/// <summary>
/// Постройки и стройки мира по возрастанию номера — со счётчиком версии: любая правка списка его поднимает, и кэши
/// путей (занятые клетки, области суши, поля к входам) пересобираются сами, без ручного сброса (проверка core/path 30.11).
/// foreach — без выделений (перечислитель списка).
/// </summary>
public sealed class BuildingList : IReadOnlyList<MapBuilding>
{
    readonly List<MapBuilding> items = [];

    /// <summary>Растёт при каждой правке списка. В состояние не входит — по нему сверяются кэши.</summary>
    public int Version { get; private set; }

    public int Count => items.Count;

    public MapBuilding this[int index] => items[index];

    public void Add(MapBuilding b)
    {
        items.Add(b);
        Version++;
    }

    public bool Remove(MapBuilding b)
    {
        bool done = items.Remove(b);
        if (done) Version++;
        return done;
    }

    public int RemoveAll(Predicate<MapBuilding> match)
    {
        int n = items.RemoveAll(match);
        if (n > 0) Version++;
        return n;
    }

    public void Clear()
    {
        items.Clear();
        Version++;
    }

    public MapBuilding? Find(Predicate<MapBuilding> match) => items.Find(match);

    public MapBuilding? FindLast(Predicate<MapBuilding> match) => items.FindLast(match);

    public bool Exists(Predicate<MapBuilding> match) => items.Exists(match);

    public List<MapBuilding>.Enumerator GetEnumerator() => items.GetEnumerator();

    IEnumerator<MapBuilding> IEnumerable<MapBuilding>.GetEnumerator() => items.GetEnumerator();

    IEnumerator IEnumerable.GetEnumerator() => items.GetEnumerator();
}
