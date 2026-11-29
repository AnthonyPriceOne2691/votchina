namespace Votchina.Core.Sim;

/// <summary>
/// Поселение (разведка 03, «Несколько поселений»): всё, что «одно на город», лежит здесь, а не в мире.
/// Номер 0 — ничей (природа, гости, тати); поселение игрока — 1, сосед-князь (этап 7) — 2.
/// </summary>
public sealed class Settlement
{
    public required int Id { get; init; }
    /// <summary>Казна. Меняется только через <see cref="Ledger"/>.</summary>
    public Fx Kuna { get; internal set; }
    /// <summary>Потоки товаров и кун по причинам — для амбарной книги и стенда; в хэш не входят.</summary>
    internal Flows Flows { get; set; } = null!;
}

/// <summary>Постройка на карте или стройка (определение — Building). Номер поселения — с первого дня (производство §6).</summary>
public sealed class MapBuilding
{
    public required int Id { get; init; }
    public required int Settlement { get; init; }
    /// <summary>Ключ постройки из buildings.json.</summary>
    public required string Type { get; init; }
    /// <summary>Левый верхний угол и размер в клетках.</summary>
    public required int X { get; init; }
    public required int Y { get; init; }
    public required int W { get; init; }
    public required int H { get; init; }
    /// <summary>Поворот при закладке — четверти оборота по часовой (слово владельца 29.11); W и H — уже повёрнутые.</summary>
    public int Rot { get; init; }
    /// <summary>Готова (иначе — стройка).</summary>
    public bool Built { get; internal set; }
    /// <summary>Запас в постройке (амбар); у остальных — null. Меняется только через <see cref="Ledger"/>.</summary>
    public Inventory? Stock { get; internal set; }

    public bool Covers(int x, int y) => x >= X && x < X + W && y >= Y && y < Y + H;

    /// <summary>
    /// Клетка входа — посередине передней стороны, снаружи: без поворота — снизу (юг), дальше по часовой — запад, север, восток.
    /// Где вход у каждой постройки на самом деле — данные вида и геймдизайнера (этап 1); пока середина стороны.
    /// </summary>
    public (int X, int Y) Entry => Rot switch
    {
        1 => (X - 1, Y + H / 2),
        2 => (X + W / 2, Y - 1),
        3 => (X + W, Y + H / 2),
        _ => (X + W / 2, Y + H),
    };

    public bool Overlaps(int x, int y, int w, int h) => x < X + W && X < x + w && y < Y + H && Y < y + h;
}

/// <summary>
/// Житель. Возраста нет (решено 29.11). Поля «выучка», «служба» и снаряжение — пустые с этапа 0б,
/// чтобы воины этапа 6 не перестраивали сохранения (механика §18).
/// </summary>
public sealed class Resident
{
    public required int Id { get; init; }
    public required int Settlement { get; init; }
    /// <summary>Роль из roles.json. Меняется только явной командой (закон 7).</summary>
    public required string Role { get; set; }
    /// <summary>Номер избы, 0 — без избы.</summary>
    public int House { get; set; }
    /// <summary>Клетка, где житель сейчас.</summary>
    public int X { get; set; }
    public int Y { get; set; }
    /// <summary>Выучка воина (этап 6), пока 0.</summary>
    public int Training { get; set; }
    /// <summary>Служба (стража, дружина — этап 5–6), пока пусто.</summary>
    public string? Service { get; set; }
    /// <summary>Снаряжение — ключи товаров с признаком «снаряжение» (этап 6), пока пусто.</summary>
    public List<string> Gear { get; } = [];
}

/// <summary>Запас места (амбар, позже изба, мастерская, ноша): по товару в порядке goods.json, в тысячных.</summary>
public sealed class Inventory
{
    readonly long[] raw;

    public Inventory(int goods) => raw = new long[goods];

    public int Goods => raw.Length;

    public Fx this[int good] => new(raw[good]);

    public bool IsEmpty => Array.TrueForAll(raw, v => v == 0);

    /// <summary>Только для загрузки сохранения: запас как был, без движения учёта.</summary>
    internal void Restore(int good, long value) => raw[good] = value;

    /// <summary>Только для <see cref="Ledger"/>: закон 2 — нигде нет отрицательных запасов.</summary>
    internal void Change(int good, long delta, string what)
    {
        long v = checked(raw[good] + delta);
        if (v < 0) throw new LawBrokenException(2, $"{what}: запас ушёл бы в минус ({new Fx(raw[good])} − {new Fx(-delta)})");
        raw[good] = v;
    }
}

/// <summary>Закон механики §22 нарушен — ошибка кода, а не игрока: игрок получает отказ команды, а не это.</summary>
public sealed class LawBrokenException(int law, string text) : Exception($"закон {law} нарушен: {text}")
{
    public int Law { get; } = law;
}
