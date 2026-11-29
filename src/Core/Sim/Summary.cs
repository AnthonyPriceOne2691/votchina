using System.Text;
using Votchina.Core.Balance;
using Votchina.Core.Rules;

namespace Votchina.Core.Sim;

public sealed record PeopleLine(string Role, string Name, int N);

public sealed record BuildingLine(string Type, string Name, int Built, int Sites);

public sealed record StockLine(string Good, string Name, Fx Amount);

/// <summary>
/// Сводка поселения для ботов и агентов стенда (план, «Стенд»: боты видят только сводку и действуют только командами).
/// Числа — те же, что увидит игрок в амбарной книге: время, люди, постройки, запас, казна, дни еды.
/// </summary>
public sealed record Summary(
    int Settlement, long Tick, string Time, bool Light, string Season,
    IReadOnlyList<PeopleLine> People, int Places, int Housed,
    IReadOnlyList<BuildingLine> Buildings, IReadOnlyList<StockLine> Stock, Fx Kuna, Fx? FoodDays)
{
    /// <summary>Сводка текстом — для агента и для глаз.</summary>
    public string ToText()
    {
        var sb = new StringBuilder();
        sb.Append(Time).Append(Light ? ", светло" : ", темно").Append(", ").Append(Season).Append('\n');
        sb.Append("люди: ").Append(string.Join(", ", People.Select(p => $"{p.Name} {p.N}")))
          .Append($"; в избах {Housed} из {Places} мест\n");
        sb.Append("постройки: ").Append(string.Join(", ", Buildings.Select(b => b.Sites > 0 ? $"{b.Name} {b.Built} (+{b.Sites} стройка)" : $"{b.Name} {b.Built}")))
          .Append('\n');
        sb.Append("запас: ").Append(string.Join(", ", Stock.Select(s => $"{s.Name} {s.Amount}"))).Append('\n');
        sb.Append($"казна: {Kuna} кун; еды на {(FoodDays is { } d ? d.ToString() : "—")} суток");
        return sb.ToString();
    }
}

public sealed partial class Game
{
    /// <summary>Сводка поселения (по умолчанию — игрока).</summary>
    public Summary Observe(int settlement = 1)
    {
        var s = Settlement(settlement);
        var people = B.Roles.Roles
            .Select(r => new PeopleLine(r.Id, r.Name, W.Residents.Count(x => x.Settlement == settlement && x.Role == r.Id)))
            .Where(p => p.N > 0).ToList();
        var mine = W.Buildings.Where(x => x.Settlement == settlement).ToList();
        int places = mine.Where(x => x.Built && B.BuildingOrThrow(x.Type).Effects.Contains(Effects.Housing))
            .Sum(x => B.BuildingOrThrow(x.Type).Places?.Whole32 ?? 0);
        var buildings = B.Buildings.Buildings
            .Select(d => new BuildingLine(d.Id, d.Name, mine.Count(x => x.Type == d.Id && x.Built), mine.Count(x => x.Type == d.Id && !x.Built)))
            .Where(x => x.Built + x.Sites > 0).ToList();
        var stock = new List<StockLine>();
        for (int i = 0; i < GoodCount; i++)
        {
            long n = Ledger.Total(this, settlement, i);
            if (n != 0) stock.Add(new StockLine(B.Goods.Goods[i].Id, B.Goods.Goods[i].Name, new Fx(n)));
        }
        return new Summary(settlement, W.Tick, Clock.Show(W.Tick), Clock.Light(B, W.Settings.Season, W.Tick), W.Settings.Season.Ru(),
            people, places, W.Residents.Count(x => x.Settlement == settlement && x.House != 0), buildings, stock, s.Kuna, FoodDays(settlement));
    }

    /// <summary>
    /// Дни еды (план, «Амбарная книга»: наверху всегда дни еды): еда в запасе по сытности ÷ суточная нужда всех жителей
    /// по правилам 7.1–7.2. Голодная еда в дни еды не входит (выбор геймдизайнера 29.11, §7.8). Числа голода открыты — «—», а не догадка.
    /// </summary>
    Fx? FoodDays(int settlement)
    {
        try
        {
            Fx need = Fx.Zero;
            foreach (var r in W.Residents)
            {
                if (r.Settlement != settlement) continue;
                bool heavy = B.Role(r.Role)?.Heavy ?? false;
                need += Hunger.MeasuresFor(B, Hunger.LossPerDay(B, W.Settings.Season, heavy, coldHouse: false), Fx.One);
            }
            if (need.Raw <= 0) return null;
            Fx food = Fx.Zero;
            for (int i = 0; i < GoodCount; i++)
                if (B.Goods.Goods[i] is { Nutrition: { } nut, Famine: false }) food += new Fx(Ledger.Total(this, settlement, i)) * nut;
            return food / need;
        }
        catch (MissingNumberException)
        {
            return null;
        }
    }
}
