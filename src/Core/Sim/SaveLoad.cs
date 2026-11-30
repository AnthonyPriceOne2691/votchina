using System.Globalization;
using Votchina.Core.Balance;
using Votchina.Core.Maps;

namespace Votchina.Core.Sim;

internal static partial class SaveIO
{
    /// <summary>Состояние из сохранения. Каждое имя сверяется с таблицами, каждый номер — с порядком: ошибка — понятным текстом.</summary>
    static Game FromDto(BalanceData b, StateDto s)
    {
        var settings = new Settings(Seed(s.Settings.Seed), s.Settings.Size, SeasonOf(s.Settings.Season), s.Settings.Region,
            s.Settings.Hunger, s.Settings.Disease);
        if (b.Region(settings.Region) is null) throw new SaveException($"в сохранении край «{settings.Region}», которого нет в regions.json");
        Rng rng;
        try { rng = Rng.FromState(s.Rng); }
        catch (FormatException e) { throw new SaveException(e.Message); }
        var w = new World { Settings = settings, Rng = rng, Map = MapFromDto(s.Map, settings.Size) };
        if (s.Tick < 0) throw new SaveException($"тик {s.Tick} — время партии не бывает отрицательным");
        w.Tick = s.Tick;
        w.NextId = s.NextId;
        w.NextSeq = s.NextSeq;
        var g = new Game(b, w);
        for (int i = 0; i < s.Settlements.Length; i++)
        {
            var x = s.Settlements[i];
            if (x.Id != i + 1) throw new SaveException($"поселения не по порядку: на месте {i + 1} номер {x.Id}");
            if (x.Kuna.Raw < 0) throw new SaveException($"казна поселения {x.Id} в минусе");
            w.Settlements.Add(new Settlement { Id = x.Id, Kuna = x.Kuna, Flows = new Flows(g.GoodCount) });
        }
        foreach (var e in s.Events)
        {
            if (!Enum.IsDefined(e.Kind) || e.Seq >= w.NextSeq || e.Tick < w.Tick) throw new SaveException($"событие {e.Kind} №{e.Seq} на тике {e.Tick} не годится");
            w.Events.Push(new Ev(e.Tick, e.Seq, e.Kind, e.A, e.B));
        }
        int last = 0;
        foreach (var x in s.Buildings) w.Buildings.Add(BuildingFromDto(g, x, ref last));
        last = 0;
        foreach (var x in s.Residents) w.Residents.Add(ResidentFromDto(g, x, ref last));
        long seq = 0;
        foreach (var q in s.PathRequests)
        {
            if (q.Seq <= seq || q.Seq >= w.NextSeq) throw new SaveException($"запрос пути №{q.Seq} не по порядку или не меньше следующего ({w.NextSeq})");
            if (g.FindResident(q.Resident) is null) throw new SaveException($"запрос пути №{q.Seq}: нет жителя №{q.Resident}");
            if (q.To < 0 || q.To >= w.Map.Cells) throw new SaveException($"запрос пути №{q.Seq}: клетка {q.To} вне карты");
            if (q.Building < 0) throw new SaveException($"запрос пути №{q.Seq}: постройка №{q.Building}");
            seq = q.Seq;
            w.PathRequests.Add(new PathRequest(q.Seq, q.Resident, q.To, q.Free, q.Building));
        }
        return g;
    }

    static MapBuilding BuildingFromDto(Game g, BuildingDto x, ref int last)
    {
        CheckId(g, x.Id, ref last, "постройки");
        var def = g.B.Building(x.Type) ?? throw new SaveException($"в сохранении постройка «{x.Type}», которой нет в buildings.json");
        if (x.Settlement < 1 || x.Settlement > g.W.Settlements.Count) throw new SaveException($"постройка №{x.Id}: нет поселения {x.Settlement}");
        if (x.Angle is < 0 or > 359) throw new SaveException($"постройка №{x.Id}: угол {x.Angle}");
        var bl = g.MakeBuilding(x.Id, x.Settlement, def, x.Cx, x.Cy, x.Angle);
        if (bl.Cells.Length == 0) throw new SaveException($"постройка №{x.Id}: середина ({x.Cx}, {x.Cy}) см — вне карты");
        if (!bl.Shape.InsideMap(g.CellCm, g.W.Map.Size * g.CellCm, default, 0))
            throw new SaveException($"постройка №{x.Id}: стены выходят за край карты");
        if (x.Base != bl.BaseCm) throw new SaveException($"постройка №{x.Id}: основание {x.Base} см, а самая высокая земля под следом — {bl.BaseCm} см");
        bl.Built = x.Built;
        if (x.Stock is { } stock)
        {
            bl.Stock = new Inventory(g.GoodCount);
            foreach (var (id, v) in stock)
            {
                int good = g.Good(id);
                if (good < 0) throw new SaveException($"постройка №{x.Id}: товар «{id}», которого нет в goods.json");
                if (v.Raw < 0) throw new SaveException($"постройка №{x.Id}: {id} в минусе");
                bl.Stock.Restore(good, v.Raw);
            }
        }
        return bl;
    }

    static Resident ResidentFromDto(Game g, ResidentDto x, ref int last)
    {
        CheckId(g, x.Id, ref last, "жители");
        if (g.B.Role(x.Role) is null) throw new SaveException($"житель №{x.Id}: роль «{x.Role}», которой нет в roles.json");
        if (x.Settlement < 1 || x.Settlement > g.W.Settlements.Count) throw new SaveException($"житель №{x.Id}: нет поселения {x.Settlement}");
        if (x.House != 0 && g.FindBuilding(x.House) is null) throw new SaveException($"житель №{x.Id}: нет избы №{x.House}");
        if (!g.W.Map.In(x.X, x.Y)) throw new SaveException($"житель №{x.Id}: клетка ({x.X}, {x.Y}) вне карты");
        if (x.Training < 0) throw new SaveException($"житель №{x.Id}: выучка {x.Training} — в минусе");
        CheckWalk(g, x);
        var r = new Resident
        {
            Id = x.Id, Settlement = x.Settlement, Role = x.Role, House = x.House, X = x.X, Y = x.Y, Training = x.Training, Service = x.Service,
        };
        r.Gear.AddRange(x.Gear);
        r.Path.AddRange(x.Path);
        r.PathAt = x.PathAt;
        r.Progress = x.Progress;
        r.Target = x.Target;
        r.TargetBuilding = x.TargetBuilding;
        r.Free = x.Free;
        r.PathSeq = x.PathSeq;
        r.Hold = x.Hold;
        return r;
    }

    /// <summary>Путь жителя: клетки на карте, каждая — шаг к соседней (по стороне или диагонали), номер шага и время в пределах.</summary>
    static void CheckWalk(Game g, ResidentDto x)
    {
        var map = g.W.Map;
        int cells = map.Cells, n = map.Size;
        if (x.PathAt < 0 || x.PathAt > x.Path.Length || x.Progress < 0 || x.PathSeq < 0 || x.PathSeq >= g.W.NextSeq)
            throw new SaveException($"житель №{x.Id}: путь — шаг {x.PathAt} из {x.Path.Length}, время {x.Progress}, запрос №{x.PathSeq}");
        if (x.Target < -1 || x.Target >= cells || (x.Target < 0 && x.PathAt < x.Path.Length))
            throw new SaveException($"житель №{x.Id}: цель {x.Target} вне карты{(x.Target < 0 ? ", а путь есть" : "")}");
        if (x.TargetBuilding < 0) throw new SaveException($"житель №{x.Id}: цель — постройка №{x.TargetBuilding}");
        int hold = g.HoldMax;
        if (x.Hold < 0 || x.Hold > hold || (x.Hold > 0 && x.PathAt >= x.Path.Length))
            throw new SaveException($"житель №{x.Id}: уступка {x.Hold} тиков — бывает от 0 до {hold} (yield_ticks), и только в пути");
        int px = x.X, py = x.Y;
        for (int k = x.PathAt; k < x.Path.Length; k++)
        {
            int c = x.Path[k];
            if (c < 0 || c >= cells || Math.Abs(c % n - px) > 1 || Math.Abs(c / n - py) > 1 || (c % n == px && c / n == py))
                throw new SaveException($"житель №{x.Id}: путь рвётся у клетки {c}");
            (px, py) = (c % n, c / n);
        }
    }

    static void CheckId(Game g, int id, ref int last, string what)
    {
        if (id <= last || id >= g.W.NextId) throw new SaveException($"{what}: номер {id} не по порядку или не меньше следующего ({g.W.NextId})");
        last = id;
    }

    static ulong Seed(string hex) =>
        ulong.TryParse(hex, NumberStyles.AllowHexSpecifier, CultureInfo.InvariantCulture, out ulong v) ? v : throw new SaveException($"зерно «{hex}» не hex");

    static Season SeasonOf(string key)
    {
        foreach (var s in Seasons.All)
            if (s.Key() == key) return s;
        throw new SaveException($"сезон «{key}» не знаю");
    }

    static MapData MapFromDto(MapDto d, int size)
    {
        if (d.Size != size) throw new SaveException($"карта {d.Size}, а в настройках {size}");
        if (d.Size is < MapGen.MinSize or > MapGen.MaxSize) throw new SaveException($"карта {d.Size} клеток — бывает от {MapGen.MinSize} до {MapGen.MaxSize}");
        var m = new MapData(d.Size) { StartX = d.StartX, StartY = d.StartY };
        int n = m.Cells;
        FromB64(d.Height, m.Height, "высота");
        FromB64(d.Fertility, m.Fertility, "плодородие");
        Bytes(d.Land, n, "земля").CopyTo(m.LandLayer, 0);
        Bytes(d.Trees, n, "деревья").CopyTo(m.TreeLayer, 0);
        Bytes(d.Growth, n, "рост").CopyTo(m.Growth, 0);
        Bytes(d.Items, n, "предметы").CopyTo(m.ItemLayer, 0);
        Bytes(d.Water, n, "вода").CopyTo(m.WaterLayer, 0);
        Bytes(d.Surface, n, "покрытие").CopyTo(m.SurfaceLayer, 0);
        FromB64(d.Wear, m.Wear, "хождение");
        for (int i = 0; i < d.Waters.Length; i++)
        {
            var x = d.Waters[i];
            if (x.Id != i + 1) throw new SaveException($"водоёмы не по порядку: на месте {i + 1} номер {x.Id}");
            if (x.Fish.Raw < 0) throw new SaveException($"водоём {x.Id}: рыбы {x.Fish} — в минусе");
            m.Waters.Add(new WaterBody { Id = x.Id, River = x.River, Cells = x.Cells, Fish = x.Fish });
        }
        for (int i = 0; i < n; i++)
        {
            if (!Enum.IsDefined((Land)m.LandLayer[i]) || !Enum.IsDefined((TreeKind)m.TreeLayer[i]) || !Enum.IsDefined((Item)m.ItemLayer[i])
                || !Enum.IsDefined((Surface)m.SurfaceLayer[i]) || m.WaterLayer[i] > m.Waters.Count)
                throw new SaveException($"клетка {i % m.Size}, {i / m.Size}: неизвестный вид земли, дерева, предмета или водоёма");
        }
        if (!m.In(m.StartX, m.StartY)) throw new SaveException("середина старта вне карты");
        var cells = new int[m.Waters.Count + 1];
        for (int i = 0; i < n; i++) cells[m.WaterLayer[i]]++;
        foreach (var x in m.Waters)
            if (x.Cells != cells[x.Id]) throw new SaveException($"водоём {x.Id}: записано клеток {x.Cells}, а в слое воды {cells[x.Id]}");
        return m;
    }
}
