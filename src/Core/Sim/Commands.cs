using System.Globalization;
using Votchina.Core.Balance;
using Votchina.Core.Maps;

namespace Votchina.Core.Sim;

/// <summary>Команда игрока, бота или агента: одна и та же. Поселение — от чьего имени (1 — игрок).</summary>
public abstract record Command
{
    public int Settlement { get; init; } = 1;

    /// <summary>Заложить стройку: середина (x, y) в сантиметрах от угла карты, угол — целые градусы 0–359 (механика 14.5).</summary>
    public sealed record Build(string Type, int X, int Y, int Angle = 0) : Command;

    /// <summary>Снять стройку, которую ещё не построили.</summary>
    public sealed record Cancel(int Id) : Command;

    /// <summary>Чит (производство §7): добавить товар в амбар.</summary>
    public sealed record CheatGive(string Good, Fx Amount) : Command;

    /// <summary>Чит: забрать товар из амбара.</summary>
    public sealed record CheatTake(string Good, Fx Amount) : Command;
    /// <summary>Чит для тестов и ботов: послать жителя к клетке (x, y); Free — без ×offnet, как воин (механика 13.7).</summary>
    public sealed record CheatWalk(int Resident, int X, int Y, bool Free = false) : Command;
    /// <summary>Чит для тестов и ботов: послать жителя к входу постройки (путь — по полю).</summary>
    public sealed record CheatGo(int Resident, int Building) : Command;
}

/// <summary>Итог команды: выполнена или отказ. Code — для ботов (не меняется), Text — для человека.</summary>
public sealed record Outcome(bool Ok, string Code, string Text, int Id = 0)
{
    public static Outcome Done(string text, int id = 0) => new(true, "ok", text, id);
    public static Outcome No(string code, string text) => new(false, code, text);
}

/// <summary>Текст команды: «build house 9300 9300 30» (середина в см, угол), «cancel 12», «cheat give log 10», «cheat take bread 2,5».</summary>
public static class CommandText
{
    public static Command Parse(string line)
    {
        string[] w = line.Split(' ', StringSplitOptions.RemoveEmptyEntries | StringSplitOptions.TrimEntries);
        if (w.Length == 0) throw new FormatException("пустая команда");
        if (w[0] == "wait" || w[0].StartsWith('@'))
            throw new FormatException($"«{w[0]}» — строка сценария (файл команд или вход play: wait <число>[h|d], @<тик> <команда>), а не команда игры: командой игре время не задают");
        return (w[0], w.Length) switch
        {
            ("build", 4) => new Command.Build(w[1], Int(w[2]), Int(w[3])),
            ("build", 5) => new Command.Build(w[1], Int(w[2]), Int(w[3]), Int(w[4])),
            ("cancel", 2) => new Command.Cancel(Int(w[1])),
            ("cheat", 4) when w[1] == "give" => new Command.CheatGive(w[2], Amount(w[3])),
            ("cheat", 4) when w[1] == "take" => new Command.CheatTake(w[2], Amount(w[3])),
            ("cheat", 5) when w[1] == "walk" => new Command.CheatWalk(Int(w[2]), Int(w[3]), Int(w[4])),
            ("cheat", 6) when w[1] == "walk" && w[5] == "free" => new Command.CheatWalk(Int(w[2]), Int(w[3]), Int(w[4]), Free: true),
            ("cheat", 4) when w[1] == "go" => new Command.CheatGo(Int(w[2]), Int(w[3])),
            _ => throw new FormatException($"не понимаю команду «{line.Trim()}»: build <постройка> <x см> <y см> [угол 0–359] · cancel <номер> · cheat give|take <товар> <сколько> · cheat walk <житель> <x> <y> [free] · cheat go <житель> <постройка>; wait и @ — строки сценария (файл команд, вход play), а не команды игры"),
        };
    }

    public static string Show(Command c) => c switch
    {
        Command.Build x => x.Angle == 0 ? $"build {x.Type} {x.X} {x.Y}" : $"build {x.Type} {x.X} {x.Y} {x.Angle}",
        Command.Cancel x => $"cancel {x.Id}",
        Command.CheatGive x => $"cheat give {x.Good} {x.Amount.ToInvariant()}",
        Command.CheatTake x => $"cheat take {x.Good} {x.Amount.ToInvariant()}",
        Command.CheatWalk x => x.Free ? $"cheat walk {x.Resident} {x.X} {x.Y} free" : $"cheat walk {x.Resident} {x.X} {x.Y}",
        Command.CheatGo x => $"cheat go {x.Resident} {x.Building}",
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
            Command.CheatWalk x => CheatWalk(x),
            Command.CheatGo x => CheatGo(x),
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
        if (c.Angle is < 0 or > 359) return Outcome.No("bad_angle", $"угол — целые градусы от 0 до 359, а не {c.Angle}");
        var site = MakeBuilding(NewIdPeek(), c.Settlement, def, c.X, c.Y, c.Angle);
        var place = CheckSite(c.Settlement, def, site);
        if (place is not null) return place;
        NewId();
        W.Buildings.Add(site);
        BuildingsChanged();
        Emit(new GameEvent("site_placed", site.Id, site.Entry.X, site.Entry.Y, def.Name));
        return Outcome.Done($"заложена стройка «{def.Name}» №{site.Id}", site.Id);
    }

    Outcome Cancel(Command.Cancel c)
    {
        var bl = FindBuilding(c.Id);
        if (bl is null) return Outcome.No("unknown_id", $"нет постройки №{c.Id}");
        if (bl.Settlement != c.Settlement) return Outcome.No("not_yours", $"№{c.Id} — постройка чужого поселения");
        if (bl.Built) return Outcome.No("built", $"№{c.Id} уже построена — снос появится на этапе 1");
        W.Buildings.Remove(bl);
        BuildingsChanged();
        Emit(new GameEvent("site_cancelled", bl.Id, bl.Entry.X, bl.Entry.Y, B.BuildingOrThrow(bl.Type).Name));
        return Outcome.Done($"стройка №{c.Id} снята", bl.Id);
    }

    /// <summary>Чит берёт не больше стольких единиц за раз: дальше учёт в тысячных переполнился бы (проверка ядра 30.11).</summary>
    const long CheatMax = 1_000_000;

    Outcome Cheat(int settlement, string goodId, Fx amount, bool give)
    {
        int good = Good(goodId);
        if (good < 0) return Outcome.No("unknown_good", $"нет такого товара «{goodId}»");
        if (amount.Raw <= 0) return Outcome.No("bad_amount", "сколько — больше нуля");
        if (amount > Fx.Of(CheatMax)) return Outcome.No("too_much", $"чит — не больше {Ru.Num(CheatMax)} за раз");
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
