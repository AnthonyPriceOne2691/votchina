using Votchina.Core.Balance;
using Votchina.Core.Maps;

namespace Votchina.Core.Sim;

/// <summary>
/// Старт партии (механика §5): постройки старта на поляне, тропы между ними (14.6), запас по сезону карты, казна, люди по избам.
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
                var bl = FindSpot(g, home.Id, def)
                    ?? throw new InvalidOperationException($"на поляне старта не нашлось места под «{def.Name}» {def.Size[0]}×{def.Size[1]}");
                g.NewId();
                bl.Built = true;
                if (def.Effects.Contains(Effects.Storage)) bl.Stock = new Inventory(g.GoodCount);
                store ??= bl.Stock is not null ? bl : null;
                g.W.Buildings.Add(bl);
            }
        }
        FirstTrails(g);
        Stock(g, home, store);
        People(g, home);
    }

    /// <summary>
    /// Тропы старта (14.6: «на старте от изб к амбару тропы уже лежат»): постройки старта «достраиваются» по одной, в порядке
    /// постановки, через ту же точку, что будущая достройка, — тропа каждой ложится к уже готовым, и сеть от изб до амбара
    /// выходит одна. Тропы — после всех построек: постройка старта тропу не перекроет. Готовность снимается и ставится заново
    /// только здесь, до первого тика, — её между этими строками ничто не читает. Нет раздела tracks — старт прежний.
    /// </summary>
    static void FirstTrails(Game g)
    {
        foreach (var bl in g.W.Buildings) bl.Built = false;
        foreach (var bl in g.W.Buildings)
        {
            bl.Built = true;
            Trails.Ready(g, bl);
        }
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
                    X = house?.Entry.X ?? g.W.Map.StartX, Y = house?.Entry.Y ?? g.W.Map.StartY,
                });
            }
        }
    }

    static int Places(Game g, MapBuilding house) => g.B.BuildingOrThrow(house.Type).Places?.Whole32 ?? 0;

    /// <summary>
    /// Место под постройку старта: прямо, без поворота, клетками по сетке — ближе к середине старта (ближе, выше, левее);
    /// годится по тем же правилам, что команда стройки (14.1, 14.5, 14.9). Кандидаты — по порядку, проверка до первого годного.
    /// </summary>
    static MapBuilding? FindSpot(Game g, int settlement, Building def)
    {
        var map = g.W.Map;
        int w = def.Size[0], h = def.Size[1], cell = g.CellCm;
        int r = g.B.Map.Honest.StartClearingCells.Value.Whole32;
        int cx2 = 2 * map.StartX + 1, cy2 = 2 * map.StartY + 1;
        var cands = new List<(long Key, int X, int Y)>();
        for (int y = map.StartY - r; y <= map.StartY + r; y++)
            for (int x = map.StartX - r; x <= map.StartX + r; x++)
            {
                if (!map.In(x, y) || !map.In(x + w - 1, y + h - 1)) continue;
                long d2 = MapData.Dist2(2 * x + w, 2 * y + h, cx2, cy2);
                cands.Add(((d2 * map.Size + y) * map.Size + x, x, y)); // ключ без равных
            }
        cands.Sort((p, q) => p.Key.CompareTo(q.Key));
        foreach (var (_, x, y) in cands)
        {
            var bl = g.MakeBuilding(g.NewIdPeek(), settlement, def, x * cell + w * cell / 2, y * cell + h * cell / 2, 0);
            if (g.CheckSite(settlement, def, bl) is null) return bl;
        }
        return null;
    }
}

/// <summary>Действия построек из buildings.json (поле effects), которые читает ядро.</summary>
public static class Effects
{
    public const string Storage = "хранение";
    public const string Housing = "жильё";
}
