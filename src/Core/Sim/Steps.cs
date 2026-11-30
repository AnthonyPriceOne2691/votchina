using Votchina.Core.Balance;
using Votchina.Core.Maps;

namespace Votchina.Core.Sim;

/// <summary>
/// Время шага по клетке (механика 13.4) — в тысячных тика, на весь сезон партии (сезон в партии не меняется):
/// трава, лес, тропа, земляная дорога, мостовая и площадь, лёд. Тропа и дорога в распутицу вязнут, но не медленнее травы —
/// идут обочиной. На сети (13.7) лес не замедляет. Шаг по диагонали — ×1414/1000.
/// </summary>
internal sealed class Steps
{
    public int Grass { get; }
    public int Forest { get; }
    public int Path { get; }
    public int Road { get; }
    public int Paved { get; }
    /// <summary>Лёд зимней карты; в другие сезоны по воде не ходят (seasons.roads.river_ice = 0).</summary>
    public int Ice { get; }
    public bool IceWalkable { get; }
    /// <summary>Самый быстрый шаг сезона — нижняя граница для оценки остатка пути.</summary>
    public int Fastest { get; }
    /// <summary>Цена шага вне сети при выборе пути, ×1000 (walk.offnet_cost; нет числа — ×1).</summary>
    public int OffnetRaw { get; }

    public Steps(BalanceData b, Season s)
    {
        var walk = b.Time.Walk;
        var roads = b.Seasons.Roads;
        long speed = walk.Speed.Value.Raw, tick = b.Time.Clock.TickSeconds.Value.Raw, off = roads.Offroad[s].Raw;
        Grass = Milli(speed, tick, Fx.Scale, off);
        Forest = Milli(speed, tick, walk.ForestMult.Value.Raw, off);
        Path = Math.Min(Grass, Milli(speed, tick, walk.PathMult?.Value.Raw ?? Fx.Scale, roads.Dirt[s].Raw));
        Road = Math.Min(Grass, Milli(speed, tick, walk.RoadMult.Value.Raw, roads.Dirt[s].Raw));
        Paved = Milli(speed, tick, walk.RoadMult.Value.Raw, roads.Paved[s].Raw);
        long ice = roads.RiverIce[s].Raw;
        IceWalkable = ice > 0;
        Ice = IceWalkable ? Milli(speed, tick, Fx.Scale, ice) : int.MaxValue;
        Fastest = Math.Min(Math.Min(Math.Min(Grass, Forest), Math.Min(Path, Road)), Math.Min(Paved, Ice));
        OffnetRaw = checked((int)(walk.OffnetCost?.Value.Raw ?? Fx.Scale));
        if (OffnetRaw < Fx.Scale) throw new InvalidOperationException($"walk.offnet_cost {walk.OffnetCost?.Value}: шаг вне сети не дешевле шага по сети");
    }

    /// <summary>
    /// Тысячные тика на клетку: 1000 / (шаг, клеток в секунду × множитель × множитель сезона × секунд в тике).
    /// Всё в тысячных, поэтому сверху 10^15.
    /// </summary>
    static int Milli(long speedRaw, long tickRaw, long multRaw, long seasonRaw)
    {
        long den = speedRaw * multRaw * seasonRaw * tickRaw;
        if (den <= 0) return int.MaxValue;
        return checked((int)((1_000_000_000_000_000L + den / 2) / den));
    }

    /// <summary>Время шага в клетку i, тысячные тика. Проходимость здесь не проверяется — её смотрит поиск.</summary>
    public int Of(MapData map, int i)
    {
        var surface = (Surface)map.SurfaceLayer[i];
        if (surface is Surface.Paved or Surface.Square) return Paved;
        if (surface == Surface.Road) return Road;
        if (surface == Surface.Path) return Path;
        var land = (Land)map.LandLayer[i];
        if (land == Land.Water) return Ice;
        return land == Land.Forest ? Forest : Grass;
    }

    int fastestFor = -1, fastestNet = int.MaxValue, fastestOff = int.MaxValue;

    /// <summary>
    /// Нижняя граница цены шага для оценки остатка — по клеткам этой карты, а не по мостовой, которой на ней нет: самый
    /// быстрый шаг по сети и самый быстрый вне её (у не «свободного» — ×offnet). На лугу без троп оценка точная, и узлов
    /// в разы меньше (проверка core/path 30.11: прямая в 20 клеток — 21 узел вместо 201). Пересчёт — когда меняется покрытие.
    /// </summary>
    public int FastestOn(MapData map, bool free)
    {
        if (fastestFor != map.SurfaceVersion)
        {
            fastestNet = fastestOff = int.MaxValue;
            for (int i = 0; i < map.Cells; i++)
            {
                var land = (Land)map.LandLayer[i];
                if (land == Land.Bog || (land == Land.Water && !IceWalkable)) continue;
                int step = Of(map, i);
                if (Network(map, i)) fastestNet = Math.Min(fastestNet, step);
                else fastestOff = Math.Min(fastestOff, step);
            }
            fastestFor = map.SurfaceVersion;
        }
        long off = fastestOff == int.MaxValue ? int.MaxValue : free ? fastestOff : (long)fastestOff * OffnetRaw / Fx.Scale;
        long best = Math.Min(fastestNet, off);
        return best >= int.MaxValue ? Fastest : (int)best;
    }

    /// <summary>Сеть 13.7: покрытие от тропы и выше, а на зимней карте и лёд — он сам дорога.</summary>
    public bool Network(MapData map, int i) =>
        (Surface)map.SurfaceLayer[i] >= Surface.Path || (IceWalkable && (Land)map.LandLayer[i] == Land.Water);
}
