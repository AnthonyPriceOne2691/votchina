using Votchina.Core.Balance;
using Votchina.Core.Maps;

namespace Votchina.Core.Sim;

/// <summary>
/// Старт партии (механика §5): постройки старта на поляне, запас по сезону карты, казна, люди по избам.
/// Всё — из start.json; движения учёта — с причиной «стартовый запас».
/// </summary>
internal static class Start
{
    public static void Place(Game g, Settlement home)
    {
        var b = g.B;
        MapBuilding? store = null;
        foreach (var sb in b.Start.Buildings)
        {
            var def = b.BuildingOrThrow(sb.Building);
            for (int i = 0; i < sb.N; i++)
            {
                var (x, y) = FindSpot(g, def)
                    ?? throw new InvalidOperationException($"на поляне старта не нашлось места под «{def.Name}» {def.Size[0]}×{def.Size[1]}");
                var bl = new MapBuilding { Id = g.NewId(), Settlement = home.Id, Type = def.Id, X = x, Y = y, W = def.Size[0], H = def.Size[1] };
                bl.Built = true;
                if (def.Effects.Contains(Effects.Storage)) bl.Stock = new Inventory(g.GoodCount);
                store ??= bl.Stock is not null ? bl : null;
                g.W.Buildings.Add(bl);
            }
        }
        Stock(g, home, store);
        People(g, home);
    }

    static void Stock(Game g, Settlement home, MapBuilding? store)
    {
        var b = g.B;
        var season = g.W.Settings.Season;
        foreach (var (id, ps) in b.Start.Stock.Goods.OrderBy(kv => g.Good(kv.Key)))
        {
            Fx n = ps[season];
            if (n.Raw == 0) continue;
            int good = g.Good(id);
            if (good < 0) throw new KeyNotFoundException($"в стартовом запасе товар «{id}», которого нет в goods.json");
            Ledger.Add(g, store ?? throw new InvalidOperationException("на старте нет амбара — некуда положить запас"), good, n, Why.Start);
        }
        if (b.Start.Money.Kuna.Value.Raw > 0) Ledger.Kuna(g, home, b.Start.Money.Kuna.Value, Why.Start);
    }

    static void People(Game g, Settlement home)
    {
        var houses = g.W.Buildings.Where(x => x.Settlement == home.Id && g.B.BuildingOrThrow(x.Type).Effects.Contains(Effects.Housing)).ToList();
        int hi = 0, used = 0;
        foreach (var rc in g.B.Start.People)
        {
            if (g.B.Role(rc.Role) is null) throw new KeyNotFoundException($"на старте роль «{rc.Role}», которой нет в roles.json");
            for (int i = 0; i < rc.N; i++)
            {
                while (hi < houses.Count && used >= Places(g, houses[hi])) { hi++; used = 0; }
                var house = hi < houses.Count ? houses[hi] : null;
                used++;
                g.W.Residents.Add(new Resident
                {
                    Id = g.NewId(), Settlement = home.Id, Role = rc.Role, House = house?.Id ?? 0,
                    X = house?.X ?? g.W.Map.StartX, Y = house?.Y ?? g.W.Map.StartY,
                });
            }
        }
    }

    static int Places(Game g, MapBuilding house) => g.B.BuildingOrThrow(house.Type).Places?.Whole32 ?? 0;

    /// <summary>
    /// Место под постройку старта: ближе к середине старта, на годной земле, без деревьев, с клеткой прохода вокруг,
    /// перед входом суша, все входы достижимы от амбара (14.5). Кандидаты — по порядку (ближе, выше, левее), заливка — только
    /// для того, кто прошёл дешёвые проверки.
    /// </summary>
    static (int X, int Y)? FindSpot(Game g, Building def)
    {
        var map = g.W.Map;
        int w = def.Size[0], h = def.Size[1];
        int r = g.B.Map.Honest.StartClearingCells.Value.Whole32;
        int cx2 = 2 * map.StartX + 1, cy2 = 2 * map.StartY + 1;
        var cands = new List<(long Key, int X, int Y)>();
        for (int y = map.StartY - r; y <= map.StartY + r; y++)
            for (int x = map.StartX - r; x <= map.StartX + r; x++)
            {
                if (!Fits(g, map, x, y, w, h)) continue;
                long d2 = MapData.Dist2(2 * x + w, 2 * y + h, cx2, cy2);
                cands.Add(((d2 * map.Size + y) * map.Size + x, x, y)); // ключ без равных
            }
        cands.Sort((p, q) => p.Key.CompareTo(q.Key));
        foreach (var (_, x, y) in cands)
            if (Reachable(g, map, x, y, w, h)) return (x, y);
        return null;
    }

    static bool Fits(Game g, MapData map, int x, int y, int w, int h)
    {
        for (int yy = y; yy < y + h; yy++)
            for (int xx = x; xx < x + w; xx++)
                if (!map.In(xx, yy) || !map.BuildableLand(xx, yy) || map.HasTree(xx, yy)) return false;
        foreach (var o in g.W.Buildings)
            if (o.Overlaps(x - 1, y - 1, w + 2, h + 2)) return false;
        var e = new MapBuilding { Id = 0, Settlement = 0, Type = "", X = x, Y = y, W = w, H = h }.Entry;
        return map.In(e.X, e.Y) && map.Walkable(e.X, e.Y) && !map.HasTree(e.X, e.Y); // перед входом — суша (14.5)
    }

    static bool Reachable(Game g, MapData map, int x, int y, int w, int h)
    {
        var barn = g.W.Buildings.Find(o => o.Stock is not null);
        if (barn is null) return true;
        var e = new MapBuilding { Id = 0, Settlement = 0, Type = "", X = x, Y = y, W = w, H = h }.Entry;
        var seen = Reach.From(map, g.W.Buildings, barn.Entry, (x, y, w, h));
        return Reach.Has(map, seen, e) && g.W.Buildings.TrueForAll(o => Reach.Has(map, seen, o.Entry));
    }
}

/// <summary>Действия построек из buildings.json (поле effects), которые читает ядро.</summary>
public static class Effects
{
    public const string Storage = "хранение";
    public const string Housing = "жильё";
}
