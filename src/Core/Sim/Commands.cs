using System.Globalization;
using Votchina.Core.Balance;
using Votchina.Core.Maps;

namespace Votchina.Core.Sim;

/// <summary>Команда игрока, бота или агента: одна и та же. Поселение — от чьего имени (1 — игрок).</summary>
public abstract record Command
{
    public int Settlement { get; init; } = 1;

    /// <summary>Заложить стройку: левый верхний угол (x, y), поворот — четверти оборота по часовой (0–3).</summary>
    public sealed record Build(string Type, int X, int Y, int Rot = 0) : Command;

    /// <summary>Снять стройку, которую ещё не построили.</summary>
    public sealed record Cancel(int Id) : Command;

    /// <summary>Чит (производство §7): добавить товар в амбар.</summary>
    public sealed record CheatGive(string Good, Fx Amount) : Command;

    /// <summary>Чит: забрать товар из амбара.</summary>
    public sealed record CheatTake(string Good, Fx Amount) : Command;
}

/// <summary>Итог команды: выполнена или отказ. Code — для ботов (не меняется), Text — для человека.</summary>
public sealed record Outcome(bool Ok, string Code, string Text, int Id = 0)
{
    public static Outcome Done(string text, int id = 0) => new(true, "ok", text, id);
    public static Outcome No(string code, string text) => new(false, code, text);
}

/// <summary>Текст команды: «build house 30 31», «cancel 12», «cheat give log 10», «cheat take bread 2,5».</summary>
public static class CommandText
{
    public static Command Parse(string line)
    {
        string[] w = line.Split(' ', StringSplitOptions.RemoveEmptyEntries | StringSplitOptions.TrimEntries);
        if (w.Length == 0) throw new FormatException("пустая команда");
        return (w[0], w.Length) switch
        {
            ("build", 4) => new Command.Build(w[1], Int(w[2]), Int(w[3])),
            ("build", 5) => new Command.Build(w[1], Int(w[2]), Int(w[3]), Int(w[4])),
            ("cancel", 2) => new Command.Cancel(Int(w[1])),
            ("cheat", 4) when w[1] == "give" => new Command.CheatGive(w[2], Amount(w[3])),
            ("cheat", 4) when w[1] == "take" => new Command.CheatTake(w[2], Amount(w[3])),
            _ => throw new FormatException($"не понимаю команду «{line.Trim()}»: build <постройка> <x> <y> [поворот 0–3] · cancel <номер> · cheat give|take <товар> <сколько>"),
        };
    }

    public static string Show(Command c) => c switch
    {
        Command.Build x => x.Rot == 0 ? $"build {x.Type} {x.X} {x.Y}" : $"build {x.Type} {x.X} {x.Y} {x.Rot}",
        Command.Cancel x => $"cancel {x.Id}",
        Command.CheatGive x => $"cheat give {x.Good} {x.Amount.ToInvariant()}",
        Command.CheatTake x => $"cheat take {x.Good} {x.Amount.ToInvariant()}",
        _ => c.ToString(),
    };

    static int Int(string s) =>
        int.TryParse(s, NumberStyles.AllowLeadingSign, CultureInfo.InvariantCulture, out int v) ? v : throw new FormatException($"ждали целое, а не «{s}»");

    static Fx Amount(string s) =>
        decimal.TryParse(s.Replace(',', '.'), NumberStyles.AllowDecimalPoint, CultureInfo.InvariantCulture, out decimal d)
            ? Fx.FromDecimal(d) : throw new FormatException($"ждали число, а не «{s}»");
}

public sealed partial class Game
{
    /// <summary>
    /// Подать команду сейчас, перед следующим тиком. Отказ ничего не меняет в состоянии (закон 6), а только объясняет почему.
    /// </summary>
    public Outcome Submit(Command c)
    {
        if (c.Settlement < 1 || c.Settlement > W.Settlements.Count) return Outcome.No("no_settlement", $"нет поселения {c.Settlement}");
        var o = c switch
        {
            Command.Build x => Build(x),
            Command.Cancel x => Cancel(x),
            Command.CheatGive x => Cheat(x.Settlement, x.Good, x.Amount, give: true),
            Command.CheatTake x => Cheat(x.Settlement, x.Good, x.Amount, give: false),
            _ => Outcome.No("unknown_command", $"неизвестная команда {c.GetType().Name}"),
        };
        if (!o.Ok) Emit(new GameEvent("refused", 0, 0, 0, $"{CommandText.Show(c)}: {o.Text}"));
        return o;
    }

    /// <summary>Команда текстом; непонятная строка — отказ с кодом bad_command, а не исключение.</summary>
    public Outcome Submit(string line)
    {
        Command c;
        try { c = CommandText.Parse(line); }
        catch (FormatException e)
        {
            Emit(new GameEvent("refused", 0, 0, 0, e.Message));
            return Outcome.No("bad_command", e.Message);
        }
        return Submit(c);
    }

    Outcome Build(Command.Build c)
    {
        var def = B.Building(c.Type);
        if (def is null) return Outcome.No("unknown_building", $"нет такой постройки «{c.Type}»");
        if (def.BuildHours is null) return Outcome.No("not_buildable", $"«{def.Name}»: часы стройки открыты — строить пока нельзя");
        if (def.UpgradeOf is { } from) return Outcome.No("upgrade_only", $"«{def.Name}» ставится только на место «{B.BuildingOrThrow(from).Name}»");
        if (def.NeedHouses is { } need)
        {
            int have = W.Buildings.Count(x => x.Settlement == c.Settlement && x.Built && B.BuildingOrThrow(x.Type).Effects.Contains(Effects.Housing));
            if (have < need.Whole32) return Outcome.No("needs_houses", $"«{def.Name}» можно строить от {need.Whole32} изб, а их {have}");
        }
        if (c.Rot is < 0 or > 3) return Outcome.No("bad_rotation", $"поворот — 0, 1, 2 или 3 четверти, а не {c.Rot}");
        int w = c.Rot % 2 == 0 ? def.Size[0] : def.Size[1], h = c.Rot % 2 == 0 ? def.Size[1] : def.Size[0];
        var place = CheckPlace(def, c.X, c.Y, w, h, c.Rot) ?? CheckReach(c.Settlement, c.X, c.Y, w, h, c.Rot);
        if (place is not null) return place;
        var site = new MapBuilding { Id = NewId(), Settlement = c.Settlement, Type = def.Id, X = c.X, Y = c.Y, W = w, H = h, Rot = c.Rot };
        W.Buildings.Add(site);
        Emit(new GameEvent("site_placed", site.Id, site.X, site.Y, def.Name));
        return Outcome.Done($"заложена стройка «{def.Name}» №{site.Id}", site.Id);
    }

    /// <summary>Где можно строить: в карте, по виду земли, не на дереве (14.1), не поверх постройки, «у воды», «у леса».</summary>
    Outcome? CheckPlace(Building def, int x, int y, int w, int h, int rot)
    {
        var map = W.Map;
        if (!map.In(x, y) || !map.In(x + w - 1, y + h - 1))
            return Outcome.No("out_of_map", $"«{def.Name}» {w}×{h} от ({x}, {y}) не помещается в карту {map.Size}×{map.Size}");
        for (int yy = y; yy < y + h; yy++)
            for (int xx = x; xx < x + w; xx++)
            {
                var land = map.LandAt(xx, yy);
                if (!map.BuildableLand(xx, yy)) return Outcome.No(LandCode(land), $"клетка ({xx}, {yy}): {LandRu(land)} — здесь не строят");
                if (map.HasTree(xx, yy)) return Outcome.No("tree", $"клетка ({xx}, {yy}): дерево — место сначала расчистят лесорубы (14.1)");
            }
        foreach (var o in W.Buildings)
        {
            if (o.Overlaps(x, y, w, h)) return Outcome.No("occupied", $"место занято: «{B.BuildingOrThrow(o.Type).Name}» №{o.Id}");
            var (ex, ey) = o.Entry;
            if (ex >= x && ex < x + w && ey >= y && ey < y + h)
                return Outcome.No("blocks_entry", $"постройка закрыла бы вход «{B.BuildingOrThrow(o.Type).Name}» №{o.Id}");
        }
        var entry = EntryOf(x, y, w, h, rot);
        if (!map.In(entry.X, entry.Y) || !map.Walkable(entry.X, entry.Y) || map.HasTree(entry.X, entry.Y)
            || W.Buildings.Exists(o => o.Covers(entry.X, entry.Y)))
            return Outcome.No("entry_blocked", $"перед входом ({entry.X}, {entry.Y}) должна быть суша без постройки и без дерева");
        if (def.Place == Building.PlaceWater && !NearFishWater(x, y, w, h))
            return Outcome.No("not_near_water", $"«{def.Name}» ставят у воды: хоть одна клетка должна граничить с водой, где есть рыба");
        if (def.Place == Building.PlaceForest)
        {
            int need = B.Buildings.Construction.ForestPlaceTrees.Value.Whole32;
            int have = TreesAround(x, y, w, h, def.Radius?.Whole32 ?? 0);
            if (have < need) return Outcome.No("not_near_forest", $"«{def.Name}» ставят у леса: в радиусе работы деревьев {have}, нужно {need}");
        }
        return null;
    }

    bool NearFishWater(int x, int y, int w, int h)
    {
        var map = W.Map;
        for (int yy = y - 1; yy <= y + h; yy++)
            for (int xx = x - 1; xx <= x + w; xx++)
            {
                bool side = (xx >= x && xx < x + w) != (yy >= y && yy < y + h); // граница — по стороне, не по углу
                if (side && map.In(xx, yy) && map.WaterAt(xx, yy) is { Fish.Raw: > 0 }) return true;
            }
        return false;
    }

    /// <summary>Деревья в радиусе работы от середины постройки (в полуклетках, без дробей).</summary>
    int TreesAround(int x, int y, int w, int h, int r)
    {
        var map = W.Map;
        int cx2 = 2 * x + w, cy2 = 2 * y + h, r2 = 4 * r * r, n = 0;
        for (int yy = y - r - 1; yy <= y + h + r; yy++)
            for (int xx = x - r - 1; xx <= x + w + r; xx++)
                if (map.In(xx, yy) && map.HasTree(xx, yy) && MapData.Dist2(2 * xx + 1, 2 * yy + 1, cx2, cy2) <= r2) n++;
        return n;
    }

    /// <summary>
    /// До входа новой постройки можно дойти по суше от амбара, и закладка не запирает вход ни одной другой (заявка «тропы и дороги», 14.5).
    /// Заливка от входа амбара — с новой постройкой на месте.
    /// </summary>
    Outcome? CheckReach(int settlement, int x, int y, int w, int h, int rot)
    {
        var barn = W.Buildings.Find(o => o.Settlement == settlement && o.Built && o.Stock is not null);
        if (barn is null) return null;
        var seen = Reach.From(W.Map, W.Buildings, barn.Entry, (x, y, w, h));
        if (!Reach.Has(W.Map, seen, EntryOf(x, y, w, h, rot)))
            return Outcome.No("unreachable", "до входа не дойти по суше от амбара");
        foreach (var o in W.Buildings)
            if (o.Settlement == settlement && !Reach.Has(W.Map, seen, o.Entry))
                return Outcome.No("locks_entry", $"закладка заперла бы «{B.BuildingOrThrow(o.Type).Name}» №{o.Id}: к его входу не дойти от амбара");
        return null;
    }

    static (int X, int Y) EntryOf(int x, int y, int w, int h, int rot) =>
        new MapBuilding { Id = 0, Settlement = 0, Type = "", X = x, Y = y, W = w, H = h, Rot = rot }.Entry;

    static string LandCode(Land l) => l switch { Land.Water => "water", Land.Bog => "bog", Land.Stone => "stone", _ => "land" };

    static string LandRu(Land l) => l switch { Land.Water => "вода", Land.Bog => "болото", Land.Stone => "камень", _ => "земля" };

    Outcome Cancel(Command.Cancel c)
    {
        var bl = FindBuilding(c.Id);
        if (bl is null) return Outcome.No("unknown_id", $"нет постройки №{c.Id}");
        if (bl.Settlement != c.Settlement) return Outcome.No("not_yours", $"№{c.Id} — постройка чужого поселения");
        if (bl.Built) return Outcome.No("built", $"№{c.Id} уже построена — снос появится на этапе 1");
        W.Buildings.Remove(bl);
        Emit(new GameEvent("site_cancelled", bl.Id, bl.X, bl.Y, B.BuildingOrThrow(bl.Type).Name));
        return Outcome.Done($"стройка №{c.Id} снята", bl.Id);
    }

    Outcome Cheat(int settlement, string goodId, Fx amount, bool give)
    {
        int good = Good(goodId);
        if (good < 0) return Outcome.No("unknown_good", $"нет такого товара «{goodId}»");
        if (amount.Raw <= 0) return Outcome.No("bad_amount", "сколько — больше нуля");
        var store = W.Buildings.Find(x => x.Settlement == settlement && x.Built && x.Stock is not null);
        if (store is null) return Outcome.No("no_store", "нет амбара");
        string name = B.Goods.Goods[good].Name;
        if (give)
        {
            Ledger.Add(this, store, good, amount, Why.Cheat);
            return Outcome.Done($"чит: +{amount} {name} в амбар №{store.Id}", store.Id);
        }
        if (store.Stock![good] < amount) return Outcome.No("not_enough", $"в амбаре №{store.Id} {name}: {store.Stock[good]}, а забрать {amount}");
        Ledger.Take(this, store, good, amount, Why.Cheat);
        return Outcome.Done($"чит: −{amount} {name} из амбара №{store.Id}", store.Id);
    }
}
