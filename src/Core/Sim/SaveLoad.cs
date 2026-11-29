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
        return g;
    }

    static MapBuilding BuildingFromDto(Game g, BuildingDto x, ref int last)
    {
        CheckId(g, x.Id, ref last, "постройки");
        var def = g.B.Building(x.Type) ?? throw new SaveException($"в сохранении постройка «{x.Type}», которой нет в buildings.json");
        if (x.Settlement < 1 || x.Settlement > g.W.Settlements.Count) throw new SaveException($"постройка №{x.Id}: нет поселения {x.Settlement}");
        if (x.Rot is < 0 or > 3) throw new SaveException($"постройка №{x.Id}: поворот {x.Rot}");
        int w = x.Rot % 2 == 0 ? def.Size[0] : def.Size[1], h = x.Rot % 2 == 0 ? def.Size[1] : def.Size[0];
        if (x.W != w || x.H != h) throw new SaveException($"постройка №{x.Id}: размер {x.W}×{x.H}, а в таблицах с поворотом {w}×{h}");
        var bl = new MapBuilding { Id = x.Id, Settlement = x.Settlement, Type = x.Type, X = x.X, Y = x.Y, W = x.W, H = x.H, Rot = x.Rot, Built = x.Built };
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
        var r = new Resident
        {
            Id = x.Id, Settlement = x.Settlement, Role = x.Role, House = x.House, X = x.X, Y = x.Y, Training = x.Training, Service = x.Service,
        };
        r.Gear.AddRange(x.Gear);
        return r;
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
            m.Waters.Add(new WaterBody { Id = x.Id, River = x.River, Cells = x.Cells, Fish = x.Fish });
        }
        for (int i = 0; i < n; i++)
        {
            if (!Enum.IsDefined((Land)m.LandLayer[i]) || !Enum.IsDefined((TreeKind)m.TreeLayer[i]) || !Enum.IsDefined((Item)m.ItemLayer[i])
                || !Enum.IsDefined((Surface)m.SurfaceLayer[i]) || m.WaterLayer[i] > m.Waters.Count)
                throw new SaveException($"клетка {i % m.Size}, {i / m.Size}: неизвестный вид земли, дерева, предмета или водоёма");
        }
        if (!m.In(m.StartX, m.StartY)) throw new SaveException("середина старта вне карты");
        return m;
    }
}
