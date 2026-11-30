namespace Votchina.Core.Sim;

/// <summary>
/// Поля к входам построек (13.7): от каждой клетки — следующий шаг к входу, по полю идут к постройке без поиска. Кэш, не
/// состояние: строится заново, когда поменялись постройки или покрытие (сеть троп), и после загрузки; плата из бюджета
/// тика от этого не зависит (закон 5). Своим классом — чтобы не раздувать Game (связность, CA1506).
/// </summary>
internal sealed class EntryFields
{
    readonly Dictionary<int, Field> fields = [];
    int prunedFor = -1;

    /// <summary>Поле к входу одной постройки: следующая клетка к входу от каждой клетки; Version — каких построек и сети.</summary>
    sealed class Field(int cells)
    {
        public int[] Next { get; } = new int[cells];
        public long Version { get; set; } = -1;
    }

    /// <summary>Версия того, от чего зависит поле: список построек и слой покрытия (сеть троп).</summary>
    static long VersionOf(Game g) => (long)g.W.Buildings.Version << 32 | (uint)g.W.Map.SurfaceVersion;

    /// <summary>Поля снесённых построек — вон (раз на версию списка построек; выделяет только тогда).</summary>
    public void Prune(Game g)
    {
        if (prunedFor == g.W.Buildings.Version) return;
        prunedFor = g.W.Buildings.Version;
        if (fields.Count > 0) RemoveGone(g);
    }

    /// <summary>Своим методом: лямбда ловит g, и замыкание заводится на входе в метод — в Prune оно выделялось бы каждый тик.</summary>
    void RemoveGone(Game g)
    {
        foreach (int id in fields.Keys.Where(id => g.FindBuilding(id) is null).ToList()) fields.Remove(id);
    }

    /// <summary>Поле к входу постройки b — из кэша или посчитанное заново по нынешним постройкам и сети.</summary>
    public int[] Of(Game g, MapBuilding b)
    {
        if (!fields.TryGetValue(b.Id, out var f))
        {
            f = new Field(g.W.Map.Cells);
            fields[b.Id] = f;
        }
        long version = VersionOf(g);
        if (f.Version != version)
        {
            g.Finder.Field(g, g.W.Map.Index(b.Entry.X, b.Entry.Y), f.Next);
            f.Version = version;
        }
        return f.Next;
    }
}
