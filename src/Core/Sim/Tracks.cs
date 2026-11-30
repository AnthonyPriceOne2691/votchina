using Votchina.Core.Maps;

namespace Votchina.Core.Sim;

/// <summary>
/// Тропы и дороги протаптываются сами (механика 13.10). Натоптанность — в слое карты Wear, в тысячных прохода
/// (в сохранении и хэше); ступень — в слое покрытия Surface: трава, тропа, земляная дорога. Вошёл в клетку — +1 проход;
/// раз в игровой час — × decay; ступень встаёт на пороге и уходит ниже keep × порога, чтобы тропа не мигала.
/// На клетке с деревом — не выше тропы; на воде и льду, у мостовой и площади ступени нет. Нет раздела tracks — не топчут.
/// </summary>
public sealed partial class Game
{
    /// <summary>Житель вошёл в клетку: +1 проход и, если перешёл порог, ступень выше.</summary>
    void Tread(int cell)
    {
        if (B.Map.Tracks is not { } t) return;
        var map = W.Map;
        // натоптанность — в тысячных прохода, как и числа таблиц: 600 проходов — 600 000
        map.Wear[cell] = (int)Math.Min(t.Cap.Value.Raw, map.Wear[cell] + (long)Fx.Scale);
        Restage(cell, t);
    }

    /// <summary>Раз в час: натоптанность всех клеток × decay, ступени — по новой натоптанности.</summary>
    void DecayTracks()
    {
        if (B.Map.Tracks is not { } t) return;
        var wear = W.Map.Wear;
        long decay = t.Decay.Value.Raw;
        for (int i = 0; i < wear.Length; i++)
        {
            if (wear[i] == 0) continue;
            wear[i] = (int)(wear[i] * decay / Fx.Scale);
            Restage(i, t);
        }
    }

    /// <summary>Ступень клетки по натоптанности: встаёт на пороге, уходит ниже keep × порога; дерево — не выше тропы.</summary>
    void Restage(int i, Balance.TracksSection t)
    {
        var map = W.Map;
        var now = (Surface)map.SurfaceLayer[i];
        if (now is Surface.Paved or Surface.Square || (Land)map.LandLayer[i] is Land.Water or Land.Bog) return;
        long w = map.Wear[i], path = t.PathFrom.Value.Raw, road = t.RoadFrom.Value.Raw, keep = t.Keep.Value.Raw;
        bool tree = map.TreeLayer[i] != 0;
        var want = now switch
        {
            Surface.Road when tree || w * Fx.Scale < road * keep => w >= path ? Surface.Path : Surface.Grass,
            Surface.Road => Surface.Road,
            Surface.Path when !tree && w >= road => Surface.Road,
            Surface.Path when w * Fx.Scale < path * keep => Surface.Grass,
            Surface.Path => Surface.Path,
            _ when w >= road && !tree => Surface.Road,
            _ when w >= path => Surface.Path,
            _ => Surface.Grass,
        };
        if (want == now) return;
        map.SurfaceLayer[i] = (byte)want;
        NetworkChanged();
    }

    /// <summary>Сеть поменялась (тропа встала или заросла): поля к входам построек пересчитаются.</summary>
    void NetworkChanged() => fieldVersion++;

    /// <summary>
    /// Ширина тропы в клетке, см — для клиента (рисует полосой через соседние натоптанные клетки). Растёт и убывает
    /// вместе с натоптанностью, по прямой между точками; пока ступень «тропа», не уже тропы «в одну ногу».
    /// </summary>
    public int TrackWidthCm(int x, int y)
    {
        if (B.Map.Tracks is not { } t || !W.Map.In(x, y)) return 0;
        var map = W.Map;
        int i = map.Index(x, y);
        var surface = (Surface)map.SurfaceLayer[i];
        if (surface is not (Surface.Path or Surface.Road)) return 0;
        long w = map.Wear[i];
        long p0 = t.PathFrom.Value.Raw, p1 = t.RoadFrom.Value.Raw, p2 = t.Cap.Value.Raw;
        long c0 = Cm(t.WidthPath), c1 = Cm(t.WidthRoad), c2 = Cm(t.WidthFull);
        if (w <= p0) return (int)c0;
        if (w <= p1) return (int)(c0 + (c1 - c0) * (w - p0) / (p1 - p0));
        if (w <= p2) return (int)(c1 + (c2 - c1) * (w - p1) / (p2 - p1));
        return (int)c2;
    }
}
