using Votchina.Core.Balance;
using Votchina.Core.Maps;

namespace Votchina.Core.Sim;

/// <summary>
/// Где можно строить (механика 14.1, 14.5, 14.9) — одна проверка для команды стройки и для старта.
/// Всё считается по занятым клеткам и по прямоугольнику постройки в сантиметрах, в целых.
/// </summary>
public sealed partial class Game
{
    /// <summary>Клетка в сантиметрах (map.size.cell_m).</summary>
    public int CellCm => (B.Map.Size.CellM.Value * 100L).Whole32;

    internal int NewIdPeek() => W.NextId;

    /// <summary>Постройка в месте — <see cref="Sites.Make"/>.</summary>
    internal MapBuilding MakeBuilding(int id, int settlement, Building def, int cx, int cy, int angle) => Sites.Make(this, id, settlement, def, cx, cy, angle);

    /// <summary>Годится ли место — <see cref="Sites.Check"/>.</summary>
    internal Outcome? CheckSite(int settlement, Building def, MapBuilding nb) => Sites.Check(this, settlement, def, nb);
}

/// <summary>
/// Закладка своим классом (связность Game, CA1506): постройка в месте и проверка места — для команды стройки, старта и
/// загрузки. Всё в целых: сантиметры, синусы × One.
/// </summary>
internal static class Sites
{
    static int Cm(P metres) => (metres.Value * 100L).Whole32;

    /// <summary>
    /// Постройка в месте (середина в см, угол) — по правилам 14.5 и физике (§12, 14.9): занятые клетки — участок по пяти
    /// точкам и, если есть обвод, середины ближе 0,3 м к нему; опора — клетки участка, перед ним — клетки под передней полосой
    /// обвода; под кучами стройки — свои клетки; перепад и основание — по кольцу вокруг обвода; закрытые ходы у обвода; клетка
    /// входа у двери — мимо занятых.
    /// </summary>
    public static MapBuilding Make(Game g, int id, int settlement, Building def, int cx, int cy, int angle)
    {
        var c = g.B.Buildings.Construction;
        var map = g.W.Map;
        int cell = g.CellCm;
        var shape = new Footprint(cx, cy, angle, def.Size[0], def.Size[1]);
        var boxes = Outline.Boxes(shape, def, cell);
        int[] cells = shape.Cells(map, cell);
        if (def.Outline is not null) cells = [.. cells.Union(Outline.Blocked(map, cell, boxes)).Order()];
        var (lo, hi) = Outline.Range(map, Outline.Ring(map, cell, boxes));
        int door = def.DoorOffset is { } off ? (off * 100L).Whole32 : 0;
        var entry = shape.Entry(cell, door, Cm(c.DoorAhead), Cm(c.DoorStep), cells, map.Size);
        return new MapBuilding
        {
            Id = id, Settlement = settlement, Type = def.Id, Shape = shape, Cells = cells, Support = shape.Touched(map, cell),
            Front = Outline.Touched(map, cell, Outline.Front(shape, def, cell)), Piles = Outline.Touched(map, cell, Outline.Piles(shape, def)),
            Under = Outline.Touched(map, cell, Outline.Standing(shape, def, cell)),
            BaseCm = lo + (hi - lo) / 2, SpreadCm = hi - lo, Shut = def.Outline is null ? [] : Outline.Shut(map, cell, boxes, cells), Entry = entry,
        };
    }

    /// <summary>
    /// Полосы зазора 14.9 в см. Переход (заявка «сдвиг двери», 30.11): есть side_margin — с боков и сзади он, иначе половина
    /// прежнего gap; есть front_margin — перед дверью он, иначе как с боков. Без новых чисел — gap / 2 со всех сторон, как было.
    /// </summary>
    public static Margins MarginsOf(Game g)
    {
        var c = g.B.Buildings.Construction;
        int side = c.SideMargin is { } s ? Cm(s)
            : c.Gap is { } gap ? Cm(gap) / 2 : throw new InvalidOperationException("нет полосы зазора: ни side_margin, ни gap (загрузка таблиц это ловит)");
        return new(c.FrontMargin is { } f ? Cm(f) : side, side);
    }

    static string M(long cm) => Ru.Num((decimal)cm / 100);

    /// <summary>Годится ли место: кусок линии, край, клетки и полосы зазора, перепад высот, вход, место постройки, достижимость от амбара.</summary>
    public static Outcome? Check(Game g, int settlement, Building def, MapBuilding nb) =>
        CheckLine(def) ?? CheckBounds(g, nb) ?? CheckCells(g, nb) ?? CheckEntry(g, nb) ?? CheckNear(g, def, nb) ?? CheckReach(g, settlement, nb);

    /// <summary>Кусок линии (тын) ставят ломаной — правило этапа 5; до него честный отказ, а не одиночный столб. Проверка общая для команды и старта.</summary>
    static Outcome? CheckLine(Building def) =>
        def.Line ? Outcome.No("line_not_ready", $"«{def.Name}» ставят ломаной линией — это правило в ядре ещё не сделано (этап 5)") : null;

    /// <summary>Край 14.9: постройка, раздутая на свои полосы, — внутри карты, ужатой на полосу с боков.</summary>
    static Outcome? CheckBounds(Game g, MapBuilding nb)
    {
        var m = MarginsOf(g);
        if (nb.Cells.Length == 0 || !nb.Shape.InsideMap(g.CellCm, g.W.Map.Size * g.CellCm, m, m.Side))
            return Outcome.No("edge", m.Front == m.Side ? $"до края карты меньше {M(2 * m.Side)} м (14.9)"
                : $"до края карты меньше {M(2 * m.Side)} м от стены или {M(m.Front + m.Side)} м от двери (14.9)");
        return null;
    }

    /// <summary>
    /// Клетки под постройкой: правило места (вид земли и перепад — <see cref="BuildGround"/>, как у честности карты) и дерево —
    /// по всем клеткам участка, которых он касается (физика: всё стоит на опоре; опора — участок, решение геймдизайнера 02.12);
    /// перед участком, под передней полосой обвода, — суша; под кучами стройки — суша (14.9, выбор 02.12); под обводом — не скала
    /// (решение геймдизайнера 06.12: ничто от постройки не заходит на клетку скалы глубже 1 мм); занято — по занятым клеткам; зазор.
    /// </summary>
    static Outcome? CheckCells(Game g, MapBuilding nb)
    {
        var map = g.W.Map;
        foreach (int i in nb.Support)
        {
            int x = i % map.Size, y = i / map.Size;
            var land = map.LandAt(x, y);
            if (!BuildGround.Buildable(land)) return Outcome.No(LandCode(land), $"клетка ({x}, {y}): {LandRu(land)} — здесь не строят");
            if (!map.BuildableLand(x, y)) return Outcome.No("rock", $"клетка ({x}, {y}): скала — здесь не строят, её ломают камнетёсы с соседней клетки");
            if (map.HasTree(x, y)) return Outcome.No("tree", $"клетка ({x}, {y}): дерево — место сначала расчистят лесорубы (14.1)");
        }
        foreach (int i in nb.Front)
        {
            int x = i % map.Size, y = i / map.Size;
            var land = map.LandAt(x, y);
            if (!map.Walkable(x, y))
                return land is Land.Water or Land.Bog ? Outcome.No(LandCode(land), $"клетка ({x}, {y}) перед постройкой: {LandRu(land)} — крыльцу и ступеням нужна суша")
                    : Outcome.No("rock", $"клетка ({x}, {y}) перед постройкой: скала — крыльцу и ступеням нужно место");
        }
        foreach (int i in nb.Piles)
        {
            int x = i % map.Size, y = i / map.Size;
            var land = map.LandAt(x, y);
            if (!map.Walkable(x, y))
                return land is Land.Water or Land.Bog ? Outcome.No(LandCode(land), $"клетка ({x}, {y}) под кучей стройки: {LandRu(land)} — брёвна и тёс кладут на сушу (14.9)")
                    : Outcome.No("rock", $"клетка ({x}, {y}) под кучей стройки: скала — брёвнам и тёсу нужно место на земле (14.9)");
        }
        foreach (int i in nb.Under)
            if (map.ItemLayer[i] == (byte)Item.StoneDeposit)
                return Outcome.No("rock", $"клетка ({i % map.Size}, {i / map.Size}): скала — на неё заходят стены, свес или крыльцо, а скала во всю клетку (14.9)");
        foreach (int i in nb.Cells)
            foreach (var o in g.W.Buildings)
                if (o.Covers(i)) return Outcome.No("occupied", $"клетка ({i % map.Size}, {i / map.Size}) занята: «{g.B.BuildingOrThrow(o.Type).Name}» №{o.Id}");
        var m = MarginsOf(g);
        foreach (var o in g.W.Buildings)
            if (Footprint.Overlap(nb.Shape, o.Shape, g.CellCm, m))
                return Outcome.No("too_close", m.Front == m.Side
                    ? $"до «{g.B.BuildingOrThrow(o.Type).Name}» №{o.Id} меньше {M(2 * m.Side)} м от стены до стены (14.9)"
                    : $"тесно с «{g.B.BuildingOrThrow(o.Type).Name}» №{o.Id}: у каждой постройки своя полоса — {M(m.Front)} м перед дверью "
                        + $"и {M(m.Side)} м с боков и сзади, а тут полосы заходят друг на друга (14.9)");
        int spread = nb.SpreadCm; // по кольцу вокруг обвода — правило места одно с честностью карты (BuildGround)
        if (!BuildGround.SpreadFits(g.B, spread))
            return Outcome.No("slope", $"перепад высот под постройкой {Ru.Num((decimal)spread / 100)} м, можно не больше {g.B.Buildings.Construction.SlopeMax.Value} (14.9)");
        return CheckLevel(g, nb, spread);
    }

    /// <summary>
    /// Срезать и подсыпать под постройкой не больше level_max (14.9): основание — середина высшей и низшей земли, так что
    /// срезают и подсыпают поровну, по половине перепада. Нет поля — правила нет, есть только slope_max.
    /// </summary>
    static Outcome? CheckLevel(Game g, MapBuilding nb, int spread)
    {
        if (g.B.Buildings.Construction.LevelMax is not { } level) return null;
        int cut = spread - spread / 2; // выше основания — срезать (основание — середина, вниз до сантиметра)
        if (cut > Cm(level))
            return Outcome.No("level", $"под постройкой срезать и подсыпать по {Ru.Num((decimal)cut / 100)} м, можно не больше {level.Value} (14.9)");
        return null;
    }

    static Outcome? CheckEntry(Game g, MapBuilding nb)
    {
        var map = g.W.Map;
        var (ex, ey) = nb.Entry;
        // своей клетки вход не получает (Footprint.Entry), чужую — проверяем
        if (!map.In(ex, ey) || !map.Walkable(ex, ey) || map.HasTree(ex, ey) || g.W.Buildings.Exists(o => o.Covers(map.Index(ex, ey))))
            return Outcome.No("entry_blocked", $"перед входом ({ex}, {ey}) должна быть суша без постройки и без дерева (14.5)");
        foreach (var o in g.W.Buildings)
            if (map.In(o.Entry.X, o.Entry.Y) && nb.Covers(map.Index(o.Entry.X, o.Entry.Y)))
                return Outcome.No("blocks_entry", $"постройка закрыла бы вход «{g.B.BuildingOrThrow(o.Type).Name}» №{o.Id}");
        return null;
    }

    /// <summary>
    /// Место постройки (заявки «край и карта», «дерево построек»): «у воды», «у болота» — по занятым клеткам; «у леса», «у камня»,
    /// «у глины» — в радиусе работы от середины. «На берегу» и «на тыне» — правила этапов 4 и 6: пока отказ, а не молчаливое «можно».
    /// </summary>
    static Outcome? CheckNear(Game g, Building def, MapBuilding nb)
    {
        var map = g.W.Map;
        return def.Place switch
        {
            null => null,
            Building.PlaceWater => Touches(g, nb, (x, y) => map.WaterAt(x, y) is { Fish.Raw: > 0 }) ? null
                : Outcome.No("not_near_water", $"«{def.Name}» ставят у воды: хоть одна клетка постройки должна граничить с водой, где есть рыба"),
            Building.PlaceBog => Touches(g, nb, (x, y) => map.LandAt(x, y) == Land.Bog) ? null
                : Outcome.No("not_near_bog", $"«{def.Name}» ставят у болота: хоть одна клетка постройки должна граничить с болотом"),
            Building.PlaceForest => NearForest(g, def, nb),
            Building.PlaceStone => NearAny(g, def, nb, "not_near_stone", "камня", (x, y) => map.LandAt(x, y) == Land.Stone || map.ItemAt(x, y) == Item.StoneDeposit),
            Building.PlaceClay => NearAny(g, def, nb, "not_near_clay", "глины", (x, y) => map.ItemAt(x, y) == Item.Clay),
            _ => Outcome.No("place_not_ready", $"«{def.Name}» ставят «{def.Place}» — это правило в ядре ещё не сделано"),
        };
    }

    /// <summary>Радиус работы в клетках — только у мест из <see cref="Building.RadiusPlaces"/>: там загрузка ручается, что он целый, от 1 до <see cref="Building.RadiusMax"/>.</summary>
    static int WorkRadius(Building def) => def.Radius?.Whole32 ?? 0;

    static Outcome? NearForest(Game g, Building def, MapBuilding nb)
    {
        int need = g.B.Buildings.Construction.ForestPlaceTrees.Value.Whole32;
        int have = CountAround(g, nb.Cx, nb.Cy, WorkRadius(def), g.W.Map.HasTree);
        return have >= need ? null : Outcome.No("not_near_forest", $"«{def.Name}» ставят у леса: в радиусе работы деревьев {have}, нужно {need}");
    }

    /// <summary>«У камня», «у глины»: в радиусе работы хоть одна клетка, где верно test; what — чего ищем («камня»).</summary>
    static Outcome? NearAny(Game g, Building def, MapBuilding nb, string code, string what, Func<int, int, bool> test)
    {
        int r = WorkRadius(def);
        return CountAround(g, nb.Cx, nb.Cy, r, test) > 0 ? null : Outcome.No(code, $"«{def.Name}» ставят у {what}: в радиусе работы ({r} {Ru.Plural(r, "клетка", "клетки", "клеток")}) нет {what}");
    }

    /// <summary>Хоть одна занятая клетка граничит стороной с клеткой, где верно test.</summary>
    static bool Touches(Game g, MapBuilding nb, Func<int, int, bool> test)
    {
        var map = g.W.Map;
        foreach (int i in nb.Cells)
        {
            int x = i % map.Size, y = i / map.Size;
            if (Is(x + 1, y) || Is(x - 1, y) || Is(x, y + 1) || Is(x, y - 1)) return true;
        }
        return false;
        bool Is(int x, int y) => map.In(x, y) && test(x, y);
    }

    /// <summary>Клетки, где верно test, — серединой в радиусе r клеток от точки (cx, cy) в см.</summary>
    static int CountAround(Game g, int cx, int cy, int r, Func<int, int, bool> test)
    {
        var map = g.W.Map;
        int cell = g.CellCm, n = 0;
        long r2 = (long)r * cell * r * cell;
        int x0 = Math.Max(0, Footprint.FloorDiv(cx - (long)r * cell, cell)), x1 = Math.Min(map.Size - 1, Footprint.FloorDiv(cx + (long)r * cell, cell));
        int y0 = Math.Max(0, Footprint.FloorDiv(cy - (long)r * cell, cell)), y1 = Math.Min(map.Size - 1, Footprint.FloorDiv(cy + (long)r * cell, cell));
        for (int y = y0; y <= y1; y++)
            for (int x = x0; x <= x1; x++)
            {
                long dx = (long)x * cell + cell / 2 - cx, dy = (long)y * cell + cell / 2 - cy;
                if (dx * dx + dy * dy <= r2 && test(x, y)) n++;
            }
        return n;
    }

    /// <summary>
    /// До входа новой постройки можно дойти по суше от амбара, и закладка не отрезает вход ни одной другой (14.5).
    /// Заливка — от входа амбара, с новой постройкой на месте. Амбара нет (сгорел) — от входа самой старой готовой
    /// постройки поселения, то есть с меньшим номером (выбор геймдизайнера 30.11, механика 14.5; заявка судье «лёд и старт»).
    /// Готовых построек нет (первая постройка старта) — проверять нечего. «По суше» — как у пути (13.7): зимой и по льду.
    /// </summary>
    static Outcome? CheckReach(Game g, int settlement, MapBuilding nb)
    {
        var from = g.W.Buildings.Find(o => o.Settlement == settlement && o.Built && o.Stock is not null)
            ?? g.W.Buildings.Find(o => o.Settlement == settlement && o.Built);
        if (from is null) return null;
        string name = from.Stock is not null ? "от амбара" : $"от «{g.B.BuildingOrThrow(from.Type).Name}» №{from.Id}";
        var seen = Reach.From(g.W.Map, g.W.Buildings, from.Entry, nb, Ice(g));
        if (!Reach.Has(g.W.Map, seen, nb.Entry))
            return Outcome.No("unreachable", $"до входа не дойти по суше {name}");
        foreach (var o in g.W.Buildings)
            if (o.Settlement == settlement && !Reach.Has(g.W.Map, seen, o.Entry))
                return Outcome.No("locks_entry", $"закладка отрезала бы «{g.B.BuildingOrThrow(o.Type).Name}» №{o.Id}: к его входу не дойти {name}");
        return null;
    }

    /// <summary>Лёд проходим, если по льду в сезоне партии ходят (seasons.roads.river_ice больше нуля; сезон в партии не меняется).</summary>
    static bool Ice(Game g) => g.B.Seasons.Roads.RiverIce[g.W.Settings.Season].Raw > 0;

    static string LandCode(Land l) => l switch { Land.Water => "water", Land.Bog => "bog", Land.Stone => "stone", _ => "land" };

    static string LandRu(Land l) => l switch { Land.Water => "вода", Land.Bog => "болото", Land.Stone => "камень", _ => "земля" };
}
