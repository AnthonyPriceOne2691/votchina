using Votchina.Core.Maps;
using Votchina.Core.Sim;

namespace Votchina.Tools.Stand;

/// <summary>
/// Закон 15 «вход достижим по суше» (механика §22; решения судьи stand/judge/decisions/2026-11-30-вход-достижим-по-суше.md,
/// 2026-11-30-вход-по-суше-лёд-и-старт.md и 2026-11-30-закон-15-тын-и-ворота.md) — на каждом снимке прогона: что верно о мире
/// в эту минуту, без кода закладки.
/// (а) Клетка входа каждой постройки и стройки — в карте, суша и не под постройкой: не вода, не лёд, не болото.
/// (б) Годные входы поселения — в одной области суши со входом амбара, а без амбара — со входом самой старой постройки:
///     от него по суше мимо клеток построек можно дойти до каждого. Амбар и «самая старая» — из готовых построек
///     (стройка — ещё не постройка); готовых нет — (б) проверять нечего. Годного входа нет ни у одной готовой — (б) судить
///     не от чего, «мимо» уже сказала (а).
/// «По суше» — как у закладки (13.7, 14.5): вода, болото и клетки построек — нельзя, тын тоже (его куски — постройки);
/// деревья, клин, тропы, дороги, мостовая и площадь — можно; ворота — проход в тыне, люди идут сквозь них (а под клетку
/// входа они заняты, как любая постройка); лёд — можно для пути, когда по нему ходят в сезоне партии
/// (seasons.roads.river_ice больше нуля; что это только зима, как в словах закона, сверяет тест).
/// Заливка своя, а не Reach ядра: закон ловит ошибку закладки и потому не делит с ней код.
/// </summary>
public static class EntryLaw
{
    public const string Check = "закон 15";
    public const int N = 15;
    public const string Stage = "1";

    /// <summary>Ворота (buildings.json, «ворота»): проход в тыне — по словам закона «по суше», люди идут сквозь них.</summary>
    public const string Gate = "gate";

    const string Fix = "ошибка кода, не игрока: закладка (14.5) должна была отказать";

    public static List<Finding> Run(Game g)
    {
        ArgumentNullException.ThrowIfNull(g);
        bool ice = g.B.Seasons.Roads.RiverIce[g.W.Settings.Season].Raw > 0;
        var owner = Owners(g, gates: true);
        var f = new List<Finding>();
        var bad = new HashSet<int>();
        foreach (var b in g.W.Buildings)
            if (Unfit(g, owner, b.Entry, ice) is { } why)
            {
                bad.Add(b.Id);
                f.Add(Miss($"{Check}:вход:{b.Id}", $"вход {Who(g, b)} ({b.Entry.X}, {b.Entry.Y}) — {why}",
                    "клетка входа — суша, не занятая постройкой; лёд — для пути, но не под вход (14.5)"));
            }
        var froms = new List<string>();
        foreach (int s in g.W.Buildings.Select(b => b.Settlement).Distinct().Order())
            if (Region(g, s, owner, ice, bad, f) is { } from) froms.Add(from);
        if (f.Count == 0)
            f.Add(new(Check, Check, Verdict.Ok, Stage, "входы по закону",
                g.W.Buildings.Count == 0 ? "построек нет — проверять нечего"
                    : $"построек и строек {g.W.Buildings.Count}: входы — суша, в одной области "
                      + (froms.Count == 0 ? "— не проверялось: готовых построек нет" : string.Join("; ", froms))));
        return f;
    }

    /// <summary>
    /// (б) для поселения s: заливка от входа амбара или самой старой готовой постройки, у которой вход годен.
    /// Возвращает, от чего считали («со входом амбара №1»), или null — судить не от чего.
    /// </summary>
    static string? Region(Game g, int s, int[] owner, bool ice, HashSet<int> bad, List<Finding> f)
    {
        var built = g.W.Buildings.Where(b => b.Settlement == s && b.Built).ToList();
        var start = built.Where(b => Store(g, b)).Concat(built).FirstOrDefault(b => !bad.Contains(b.Id));
        if (start is null) return null;
        string from = Store(g, start) ? $"со входом амбара №{start.Id}" : $"со входом самой старой постройки {Who(g, start)} (амбара нет)";
        var map = g.W.Map;
        var seen = Flood(map, Owners(g, gates: false), start.Entry, ice);
        foreach (var b in g.W.Buildings)
            if (b.Settlement == s && !bad.Contains(b.Id) && !seen[map.Index(b.Entry.X, b.Entry.Y)])
                f.Add(Miss($"{Check}:область:{b.Id}", $"вход {Who(g, b)} ({b.Entry.X}, {b.Entry.Y}) отрезан: не в одной области {from}",
                    "все входы поселения — в одной области суши: от любого до любого можно дойти по суше мимо построек (14.5)"));
        return from;
    }

    /// <summary>Чем не годна клетка входа; null — годна: в карте, суша, не под постройкой.</summary>
    static string? Unfit(Game g, int[] owner, (int X, int Y) e, bool ice)
    {
        var map = g.W.Map;
        if (!map.In(e.X, e.Y)) return "вне карты";
        var land = map.LandAt(e.X, e.Y);
        if (land == Land.Water) return ice ? "на льду" : "в воде";
        if (land == Land.Bog) return "на болоте";
        int id = owner[map.Index(e.X, e.Y)];
        return id == 0 ? null : $"под постройкой {Who(g, g.FindBuilding(id)!)}";
    }

    /// <summary>Номер постройки на каждой клетке, 0 — свободна; клетки вне карты пропускаются. gates: false — ворота свободны (проход).</summary>
    static int[] Owners(Game g, bool gates)
    {
        var owner = new int[g.W.Map.Cells];
        foreach (var b in g.W.Buildings.Where(b => gates || b.Type != Gate))
            foreach (int i in b.Cells)
                if ((uint)i < (uint)owner.Length && owner[i] == 0) owner[i] = b.Id;
        return owner;
    }

    /// <summary>Клетки, куда от start можно дойти по суше мимо построек (owner — без ворот): четыре соседа; лёд — при ice.</summary>
    static bool[] Flood(MapData map, int[] owner, (int X, int Y) start, bool ice)
    {
        var seen = new bool[map.Cells];
        var queue = new Queue<(int X, int Y)>();
        seen[map.Index(start.X, start.Y)] = true;
        queue.Enqueue(start);
        while (queue.TryDequeue(out var c))
            foreach (var (x, y) in new[] { (c.X + 1, c.Y), (c.X - 1, c.Y), (c.X, c.Y + 1), (c.X, c.Y - 1) })
                if (map.In(x, y) && !seen[map.Index(x, y)] && owner[map.Index(x, y)] == 0 && Walk(map.LandAt(x, y), ice))
                {
                    seen[map.Index(x, y)] = true;
                    queue.Enqueue((x, y));
                }
        return seen;
    }

    /// <summary>По суше: не вода и не болото; вода — только льдом, когда по нему ходят.</summary>
    static bool Walk(Land land, bool ice) => land switch
    {
        Land.Bog => false,
        Land.Water => ice,
        _ => true,
    };

    /// <summary>Амбар — постройка с действием «хранение» (buildings.json, effects).</summary>
    static bool Store(Game g, MapBuilding b) => g.B.Building(b.Type)?.Effects.Contains(Effects.Storage) == true;

    static string Who(Game g, MapBuilding b) => $"«{g.B.Building(b.Type)?.Name ?? b.Type}» №{b.Id}";

    static Finding Miss(string key, string title, string text) => new(Check, key, Verdict.Miss, Stage, title, text, Fix);
}
