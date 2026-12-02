using Votchina.Core.Balance;
using Votchina.Core.Maps;

namespace Votchina.Core.Sim;

/// <summary>
/// Тропы и дороги протаптываются сами (механика 13.10). Натоптанность — в слое карты Wear, в тысячных прохода
/// (в сохранении и хэше); ступень — в слое покрытия Surface: трава, тропа, земляная дорога. Вошёл в клетку — +1 проход;
/// раз в игровой час — × decay и ступени: встаёт на пороге, уходит ниже keep × порога, чтобы тропа не мигала.
/// Ступени — только раз в час: смена ступени поднимает версию покрытия, а по ней пересчитываются все поля к входам
/// построек; ступени с каждого шага давали до 130 пересчётов в сутки и p99 тика в 2–3 мс (проверка core/tracks 30.11).
/// На клетке с деревом — не выше тропы. Мостовую, площадь, воду (и лёд — он сам дорога) и болото не топчут: натоптанности
/// там нет (13.10, 14.7). К готовой постройке тропа ложится сама (14.6, <see cref="Ready"/>). Нет раздела tracks — не топчут.
/// </summary>
internal static class Trails
{
    /// <summary>Житель вошёл в клетку: +1 проход, не больше cap. Ступень — не здесь, а в часовом <see cref="Decay"/>.</summary>
    public static void Tread(Game g, int cell) => Add(g, cell, Fx.Scale);

    /// <summary>
    /// Клетке +raw тысячных прохода, не больше cap: шаг (<see cref="Tread"/>) или шаг в обочину при уступке (13.5). Мостовую,
    /// площадь, воду и лёд, болото не топчут — ни шагом, ни уступкой (проверка core/physics 30.11).
    /// </summary>
    public static void Add(Game g, int cell, long raw)
    {
        if (g.B.Map.Tracks is not { } t || Bare(g.W.Map, cell)) return;
        var wear = g.W.Map.Wear;
        // натоптанность — в тысячных прохода, как и числа таблиц: 600 проходов — 600 000
        wear[cell] = (int)Math.Min(t.Cap.Value.Raw, wear[cell] + raw);
    }

    /// <summary>
    /// Раз в час: натоптанность всех клеток × decay, ступени — по новой натоптанности. На мостовой, площади, воде и болоте
    /// натоптанность — в ноль: под мостовой она пропадает (14.7).
    /// </summary>
    public static void Decay(Game g)
    {
        if (g.B.Map.Tracks is not { } t) return;
        var map = g.W.Map;
        var wear = map.Wear;
        long decay = t.Decay.Value.Raw;
        for (int i = 0; i < wear.Length; i++)
        {
            if (wear[i] == 0 && map.SurfaceLayer[i] is not ((byte)Surface.Path or (byte)Surface.Road)) continue;
            if (Bare(map, i))
            {
                wear[i] = 0;
                continue;
            }
            wear[i] = (int)(wear[i] * decay / Fx.Scale);
            Restage(map, i, t);
        }
    }

    /// <summary>
    /// Постройка готова (14.6) — одна точка для построек старта и для будущей достройки. От клетки перед входом ложится узкая
    /// тропа: самый быстрый путь (13.7) до ближайшей тропы, дороги, мостовой, площади или до входа ближайшей другой готовой
    /// постройки своего поселения. Натоптанность на клетках пути — не меньше new_path, ступень встаёт сразу, не ждёт часа.
    /// Возвращает узлы поиска: в тике это плата из бюджета путей (<see cref="Game.PathNodesPerTick"/>); старт тиком не считается.
    /// Нет раздела tracks — ничего и ноль узлов.
    /// </summary>
    public static int Ready(Game g, MapBuilding b)
    {
        if (g.B.Map.Tracks is not { } t) return 0;
        var map = g.W.Map;
        var cells = g.Finder.Trail(g, b, out int nodes);
        int least = (int)t.NewPath.Value.Raw; // не больше cap, а cap в тысячных — int (проверка при загрузке)
        for (int k = 0; k < cells.Count; k++)
        {
            int c = cells[k];
            if (Bare(map, c)) continue;
            map.Wear[c] = Math.Max(map.Wear[c], least);
            Restage(map, c, t);
        }
        return nodes;
    }

    /// <summary>Ступень клетки по натоптанности: встаёт на пороге, уходит ниже keep × порога; дерево — не выше тропы.</summary>
    static void Restage(MapData map, int i, TracksSection t)
    {
        var now = (Surface)map.SurfaceLayer[i];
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
        map.SetSurface(i, want); // версия покрытия поднимется — поля к входам построек пересчитаются сами
    }

    /// <summary>Клетка, где натоптанности нет: мостовая и площадь (14.7), вода — и лёд, он сам дорога (13.10), — болото.</summary>
    static bool Bare(MapData map, int i) =>
        (Surface)map.SurfaceLayer[i] is Surface.Paved or Surface.Square || (Land)map.LandLayer[i] is Land.Water or Land.Bog;

    /// <summary>
    /// Ширина тропы в клетке, см — для клиента (рисует полосой через соседние натоптанные клетки). Растёт и убывает вместе
    /// с натоптанностью, по прямой между точками (path_from; width_path), (road_from; width_road), (cap; width_max) —
    /// и в пределах своей ступени: «тропа» — от width_path до width_road, «дорога» — от width_road до width_max. Так тропа
    /// под деревом при 496 проходах не шире дороги, а дорога, что сходит, не уже её (проверка core/tracks 30.11).
    /// </summary>
    public static int WidthCm(Game g, int x, int y)
    {
        if (g.B.Map.Tracks is not { } t || !g.W.Map.In(x, y)) return 0;
        var map = g.W.Map;
        int i = map.Index(x, y);
        long w = map.Wear[i];
        long p0 = t.PathFrom.Value.Raw, p1 = t.RoadFrom.Value.Raw, p2 = t.Cap.Value.Raw;
        long c0 = Cm(t.WidthPath), c1 = Cm(t.WidthRoad), c2 = Cm(t.WidthMax);
        // пороги по возрастанию — проверка при загрузке: p0 < p1 ≤ p2; при p1 = p2 средний отрезок пуст
        long line = w >= p2 ? c2 : w <= p1 ? c0 + (c1 - c0) * (w - p0) / (p1 - p0) : c1 + (c2 - c1) * (w - p1) / (p2 - p1);
        return (Surface)map.SurfaceLayer[i] switch
        {
            Surface.Path => (int)Math.Clamp(line, c0, c1),
            Surface.Road => (int)Math.Clamp(line, c1, c2),
            _ => 0,
        };
    }

    static long Cm(P metres) => (metres.Value * 100L).Whole32;
}

public sealed partial class Game
{
    /// <summary>Ширина тропы в клетке, см — для клиента (механика 13.10).</summary>
    public int TrackWidthCm(int x, int y) => Trails.WidthCm(this, x, y);
}
