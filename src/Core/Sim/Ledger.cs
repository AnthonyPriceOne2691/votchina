namespace Votchina.Core.Sim;

/// <summary>
/// Причина движения товара или кун — закрытый список (разведка 03, приложение Д). Причины «прочее» нет:
/// новая причина — новая строка здесь и в амбарной книге. В сохранении — по имени.
/// </summary>
public enum Why
{
    // товары, приход
    Start = 1, Cheat, Felled, Caught, Gathered, Harvested, Mined, Produced, Bought, Gift, Returned, Found,
    // товары, расход
    Eaten, Burned, Sown, Used, Built, Lost, Sold, Stolen, Ransom, Spoiled,
    // куны, приход
    Tax, Sale, Fine, LoanIn, PrinceAid, Smelted,
    // куны, расход
    Purchase, Wage, Hire, Retrain, Artel, Repay, Theft,
}

public static class Whys
{
    /// <summary>Знак движения: +1 — только приход, −1 — только расход, 0 — в обе стороны (чит).</summary>
    public static int Sign(this Why w) => w switch
    {
        Why.Cheat => 0,
        Why.Start or Why.Felled or Why.Caught or Why.Gathered or Why.Harvested or Why.Mined or Why.Produced or Why.Bought
            or Why.Gift or Why.Returned or Why.Found or Why.Tax or Why.Sale or Why.Fine or Why.LoanIn or Why.PrinceAid or Why.Smelted => 1,
        _ => -1,
    };

    public static string Ru(this Why w) => w switch
    {
        Why.Start => "стартовый запас", Why.Cheat => "чит", Why.Felled => "срублено", Why.Caught => "уловлено",
        Why.Gathered => "собрано", Why.Harvested => "урожай", Why.Mined => "добыто", Why.Produced => "произведено",
        Why.Bought => "куплено у гостей", Why.Gift => "дар князя", Why.Returned => "возвращено украденное", Why.Found => "клад",
        Why.Eaten => "съедено", Why.Burned => "сожжено", Why.Sown => "посеяно", Why.Used => "израсходовано рецептом",
        Why.Built => "встроено в постройку", Why.Lost => "потеряно при сносе", Why.Sold => "продано гостям", Why.Stolen => "украдено",
        Why.Ransom => "откуп", Why.Spoiled => "испорчено", Why.Tax => "подать", Why.Sale => "выручка от гостей", Why.Fine => "пеня",
        Why.LoanIn => "получена купа", Why.PrinceAid => "выручка князя", Why.Smelted => "отлиты гривны", Why.Purchase => "покупка у гостей",
        Why.Wage => "жалованье", Why.Hire => "призыв", Why.Retrain => "переучивание", Why.Artel => "артель", Why.Repay => "возврат купы и рез",
        _ => "кража",
    };

    public static readonly int Count = Enum.GetValues<Why>().Length;
}

/// <summary>
/// Потоки поселения за текущий час и текущие сутки: [товар, причина] в тысячных; последняя строка — куны.
/// Это учёт для амбарной книги и стенда: в хэш не входит, правила его не читают (разведка 03, «Stats отдельно»).
/// Начало часа — запасы на начало часа для закона 1.
/// </summary>
internal sealed class Flows(int goods)
{
    public readonly long[,] Hour = new long[goods + 1, Whys.Count + 1];
    public readonly long[,] Day = new long[goods + 1, Whys.Count + 1];
    public readonly long[,] Yesterday = new long[goods + 1, Whys.Count + 1];
    public readonly long[] HourStart = new long[goods + 1];
    public int Goods => goods;

    public void Add(int row, Why why, long delta)
    {
        Hour[row, (int)why] = checked(Hour[row, (int)why] + delta);
        Day[row, (int)why] = checked(Day[row, (int)why] + delta);
    }
}

/// <summary>
/// Учёт (механика §22, законы 1 и 2): запасы и куны меняются только здесь и только с причиной.
/// Из него сразу выходят закон сохранения, амбарная книга и показатели стенда.
/// </summary>
public static class Ledger
{
    /// <summary>Приход товара в место (амбар): причина — из прихода или чит.</summary>
    public static void Add(Game g, MapBuilding place, int good, Fx amount, Why why)
    {
        Check(amount, why, +1);
        var inv = place.Stock ?? throw new InvalidOperationException($"у постройки №{place.Id} ({place.Type}) нет запаса");
        inv.Change(good, amount.Raw, $"{place.Type} №{place.Id}, {g.B.Goods.Goods[good].Id}");
        g.Settlement(place.Settlement).Flows.Add(good, why, amount.Raw);
    }

    /// <summary>Расход товара из места: причина — из расхода или чит. Не хватает — закон 2, а не тихий ноль.</summary>
    public static void Take(Game g, MapBuilding place, int good, Fx amount, Why why)
    {
        Check(amount, why, -1);
        var inv = place.Stock ?? throw new InvalidOperationException($"у постройки №{place.Id} ({place.Type}) нет запаса");
        inv.Change(good, -amount.Raw, $"{place.Type} №{place.Id}, {g.B.Goods.Goods[good].Id}");
        g.Settlement(place.Settlement).Flows.Add(good, why, -amount.Raw);
    }

    /// <summary>Казна: приход (delta больше нуля) или расход.</summary>
    public static void Kuna(Game g, Settlement s, Fx delta, Why why)
    {
        Check(delta.Raw > 0 ? delta : -delta, why, delta.Raw > 0 ? 1 : -1);
        long v = checked(s.Kuna.Raw + delta.Raw);
        if (v < 0) throw new LawBrokenException(2, $"казна поселения {s.Id} ушла бы в минус ({s.Kuna} {delta})");
        s.Kuna = new Fx(v);
        s.Flows.Add(s.Flows.Goods, why, delta.Raw);
    }

    static void Check(Fx amount, Why why, int sign)
    {
        if (amount.Raw <= 0) throw new ArgumentOutOfRangeException(nameof(amount), amount, "движение учёта — больше нуля");
        int s = why.Sign();
        if (s != 0 && s != sign)
            throw new LawBrokenException(1, $"причина «{why.Ru()}» — {(s > 0 ? "приход" : "расход")}, а движение — {(sign > 0 ? "приход" : "расход")}");
    }

    /// <summary>Итог товара по поселению: сумма по всем местам (пока — амбары).</summary>
    public static long Total(Game g, int settlement, int good)
    {
        long sum = 0;
        foreach (var b in g.W.Buildings)
            if (b.Settlement == settlement && b.Stock is { } inv) sum = checked(sum + inv[good].Raw);
        return sum;
    }

    /// <summary>
    /// Закон 1: за час приход минус расход равен изменению запаса — по каждому товару и по кунам.
    /// Зовётся на границе часа; после сверки начинается новый час.
    /// </summary>
    internal static void CloseHour(Game g, bool check)
    {
        foreach (var s in g.W.Settlements)
        {
            var f = s.Flows;
            for (int row = 0; row <= f.Goods; row++)
            {
                long now = row < f.Goods ? Total(g, s.Id, row) : s.Kuna.Raw;
                if (check)
                {
                    long net = 0;
                    for (int w = 0; w <= Whys.Count; w++) net = checked(net + f.Hour[row, w]);
                    if (now - f.HourStart[row] != net)
                        throw new LawBrokenException(1, $"поселение {s.Id}, {(row < f.Goods ? g.B.Goods.Goods[row].Id : "куны")}: " +
                            $"запас изменился на {new Fx(now - f.HourStart[row])}, а учёт за час — на {new Fx(net)}");
                }
                f.HourStart[row] = now;
                for (int w = 0; w <= Whys.Count; w++) f.Hour[row, w] = 0;
            }
        }
    }

    /// <summary>Конец суток: сутки становятся «вчера», новые — с нуля.</summary>
    internal static void CloseDay(Game g)
    {
        foreach (var s in g.W.Settlements)
        {
            var f = s.Flows;
            Array.Copy(f.Day, f.Yesterday, f.Day.Length);
            Array.Clear(f.Day);
        }
    }
}
