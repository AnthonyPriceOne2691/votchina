using Votchina.Core.Balance;
using Votchina.Core.Maps;

namespace Votchina.Core.Sim;

/// <summary>
/// Партия: состояние (<see cref="World"/>) и таблицы. Вход один для окна, ботов и агентов стенда (разведка 03, приложение Е):
/// <see cref="Submit(Command)"/> — команда, выполнена или отказ с причиной; <see cref="Tick"/> и <see cref="Advance"/> — время;
/// <see cref="Observe"/> — сводка; <see cref="Hash"/>, <see cref="Save"/>, <see cref="Load"/>; <see cref="DrainEvents"/> — события для показа.
/// Порядок внутри тика: команды применяются сразу при подаче (перед тиком), потом события тика по (тик, номер), потом системы.
/// </summary>
public sealed partial class Game
{
    public BalanceData B { get; }
    public World W { get; }
    public Clock Clock { get; }
    /// <summary>Сверять законы на каждом часе (тесты, стенд). На ход игры и хэш не влияет.</summary>
    public bool Checks { get; set; } = true;

    readonly Dictionary<string, int> goodIndex = new(StringComparer.Ordinal);
    readonly List<GameEvent> outbox = [];

    internal Game(BalanceData b, World w)
    {
        B = b;
        W = w;
        Clock = Clock.From(b);
        for (int i = 0; i < b.Goods.Goods.Length; i++) goodIndex[b.Goods.Goods[i].Id] = i;
    }

    /// <summary>
    /// Новая партия: карта по зерну, размеру и краю настроек (механика §3), старт на её поляне. Честной карты генератор
    /// не дал и за все попытки — партию не начинаем (<see cref="DishonestMapException"/>): нечестный старт не прячем.
    /// </summary>
    public static Game New(BalanceData b, Settings s)
    {
        ArgumentNullException.ThrowIfNull(b);
        ArgumentNullException.ThrowIfNull(s);
        var (map, report) = MapGen.Generate(b, s.Seed, s.Size, s.Region);
        if (!report.Honest)
            throw new DishonestMapException(report,
                $"карта {s.Size} по зерну {s.Seed}, край «{s.Region}», нечестна и после {report.Attempts} попыток (механика 3.5) — "
                + "партию на ней не начинаем, нужно другое зерно: " + string.Join("; ", report.Repairs));
        return On(b, s, map); // карта генератора — только этой партии, копия не нужна
    }

    /// <summary>
    /// Новая партия на готовой карте — для тестов и стенда с картой, собранной руками. Партия берёт карту копией: правила
    /// меняют её слои (натоптанность, покрытие, рыба), и две партии на одной карте мешали бы друг другу — так тест поля
    /// к амбару мерил 1019 тиков против 781 (находка геймдизайнера 02.12). Карта того, кто позвал, остаётся как была; правки
    /// после старта — через <c>g.W.Map</c>. Сохранения сюда не идут — их грузит <see cref="Load"/> (SaveLoad). Честность карты
    /// (3.5) здесь не проверяется — за неё отвечает тот, кто дал карту. Обычная партия — <see cref="New(BalanceData, Settings)"/>:
    /// карта из генератора по зерну, нечестную он не пускает.
    /// </summary>
    public static Game New(BalanceData b, Settings s, MapData map)
    {
        ArgumentNullException.ThrowIfNull(map);
        return On(b, s, map.Clone());
    }

    /// <summary>Партия на карте, которая принадлежит только ей.</summary>
    static Game On(BalanceData b, Settings s, MapData map)
    {
        b.RegionOrThrow(s.Region);
        if (map.Size != s.Size) throw new ArgumentException($"карта {map.Size}, а в настройках {s.Size}", nameof(map));
        var g = new Game(b, new World { Settings = s, Rng = Rng.Create(s.Seed, "world"), Map = map });
        var c = g.Clock;
        g.W.Tick = c.At(1, b.Time.Day.LightFrom[s.Season]); // партия начинается на рассвете первых суток
        var home = new Settlement { Id = 1 };
        home.Flows = new Flows(b.Goods.Goods.Length);
        g.W.Settlements.Add(home);
        Start.Place(g, home);
        g.Schedule(g.W.Tick - g.W.Tick % c.HourTicks + c.HourTicks, EvKind.Hour);
        return g;
    }

    public int GoodCount => B.Goods.Goods.Length;

    /// <summary>Номер товара в порядке goods.json; нет такого — −1.</summary>
    public int Good(string id) => goodIndex.TryGetValue(id, out int i) ? i : -1;

    public Settlement Settlement(int id) =>
        id >= 1 && id <= W.Settlements.Count ? W.Settlements[id - 1] : throw new KeyNotFoundException($"нет поселения {id}");

    public MapBuilding? FindBuilding(int id) => Find(W.Buildings, id, b => b.Id);

    public Resident? FindResident(int id) => Find(W.Residents, id, r => r.Id);

    static T? Find<T>(IReadOnlyList<T> sorted, int id, Func<T, int> key) where T : class
    {
        int lo = 0, hi = sorted.Count - 1;
        while (lo <= hi)
        {
            int mid = (lo + hi) / 2;
            int k = key(sorted[mid]);
            if (k == id) return sorted[mid];
            if (k < id) lo = mid + 1;
            else hi = mid - 1;
        }
        return null;
    }

    internal int NewId() => W.NextId++;

    internal void Schedule(long tick, EvKind kind, long a = 0, long b = 0)
    {
        if (tick < W.Tick) throw new ArgumentOutOfRangeException(nameof(tick), tick, $"событие в прошлом: сейчас тик {W.Tick}");
        W.Events.Push(new Ev(tick, W.NextSeq++, kind, a, b));
    }

    internal void Emit(GameEvent e) => outbox.Add(e);

    /// <summary>Хэш состояния (закон 5): SHA-256 по каноническому сохранению состояния, первые 16 знаков.</summary>
    public string Hash() => SaveIO.Hash(this);

    /// <summary>Сохранение — JSON; первое поле — номер формата.</summary>
    public string Save() => SaveIO.Save(this);

    /// <summary>Загрузить партию; старый формат, другие таблицы или порча — <see cref="SaveException"/> с текстом для человека.</summary>
    public static Game Load(BalanceData b, string json, bool otherTables = false) => SaveIO.Load(b, json, otherTables);

    /// <summary>События для показа с прошлого вызова. Без слушателя копятся, в хэш не входят.</summary>
    public IReadOnlyList<GameEvent> DrainEvents()
    {
        var list = outbox.ToArray();
        outbox.Clear();
        return list;
    }

    /// <summary>Один тик: события этого тика по номеру, потом системы: пути из очереди, шаг жителей.</summary>
    public void Tick()
    {
        while (W.Events.TryPopDue(W.Tick, out var e)) Handle(e);
        ProcessPaths();
        StepWalkers();
        W.Tick++;
    }

    /// <summary>Время по команде: прогнать столько тиков.</summary>
    public void Advance(long ticks)
    {
        if (ticks < 0) throw new ArgumentOutOfRangeException(nameof(ticks), ticks, "время назад не идёт");
        for (long i = 0; i < ticks; i++) Tick();
    }

    /// <summary>Прогнать до тика (если он впереди).</summary>
    public void RunTo(long tick)
    {
        while (W.Tick < tick) Tick();
    }

    void Handle(Ev e)
    {
        switch (e.Kind)
        {
            case EvKind.Hour:
                Ledger.CloseHour(this, Checks);
                Trails.Decay(this);
                if (e.Tick % Clock.DayTicks == 0) Ledger.CloseDay(this);
                Schedule(e.Tick + Clock.HourTicks, EvKind.Hour);
                break;
            default:
                throw new InvalidOperationException($"неизвестное событие {e.Kind}");
        }
    }
}
