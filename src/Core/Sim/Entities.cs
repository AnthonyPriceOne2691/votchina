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

/// <summary>
/// Постройка на карте или стройка (определение — Balance.Building). Номер поселения — с первого дня (производство §6).
/// Место — повёрнутый прямоугольник (механика 14.5): середина в сантиметрах, любой целый угол. Занятые клетки и клетка входа
/// считаются из места при закладке и при загрузке — в сохранение идут только середина и угол.
/// </summary>
public sealed class MapBuilding
{
    public required int Id { get; init; }
    public required int Settlement { get; init; }
    /// <summary>Ключ постройки из buildings.json.</summary>
    public required string Type { get; init; }
    /// <summary>Середина (см), угол (градусы 0–359), размер в клетках до поворота.</summary>
    public required Footprint Shape { get; init; }
    /// <summary>
    /// Занятые клетки — индексы карты по возрастанию: по ним не ходят, тропы на них не встают. Участок по пяти точкам (14.5)
    /// и, если в таблицах есть обвод, клетки, чьи середины ближе 0,3 м к нему (физика: проход впускает тело).
    /// </summary>
    public required int[] Cells { get; init; }
    /// <summary>Клетка входа (14.5): суша без постройки и дерева, до неё можно дойти от амбара.</summary>
    public required (int X, int Y) Entry { get; init; }
    /// <summary>
    /// Клетки опоры — все клетки, которых участок касается площадью (физика: всё стоит на опоре; решение геймдизайнера 02.12:
    /// опора — участок, как в «Войне и мире»): суша под стройку, без дерева. Концам брёвен и свесам за участком опора не нужна;
    /// перед участком — <see cref="Front"/>. Не то же, что занятые <see cref="Cells"/>: по клетке опоры, чья середина дальше
    /// 0,3 м от обвода, ходить можно.
    /// </summary>
    public required int[] Support { get; init; }
    /// <summary>
    /// Клетки перед участком под передней полосой обвода (решение геймдизайнера 02.12): там крыльцо, ступени, изгородь, грядка —
    /// нужна суша, не вода и не болото. Без обвода в таблицах — пусто.
    /// </summary>
    public int[] Front { get; init; } = [];
    /// <summary>
    /// Клетки под кучами стройки (механика 14.9, выбор 02.12): брёвна и тёс лежат на земле — суша, не вода, не болото и не
    /// скала. Куски обвода с пометкой pile; без них — пусто. Считаются при закладке и загрузке, в сохранение не идут.
    /// </summary>
    public int[] Piles { get; init; } = [];
    /// <summary>
    /// Клетки под обводом готовой постройки — непроходимыми и ходовыми кусками, куда они заходят глубже 1 мм (решение
    /// геймдизайнера 06.12): скале здесь не место, она во всю клетку. Стык по краю клетки — не в счёт; свесы от 1,8 м в обвод не
    /// входят. Без обвода в таблицах — клетки участка. Считаются при закладке и загрузке, в сохранение не идут.
    /// </summary>
    public int[] Under { get; init; } = [];
    /// <summary>
    /// Высота основания, см: середина низшей и высшей суши по кольцу вокруг обвода при закладке (механика 14.9). Под обводом
    /// выше неё срезают, ниже — подсыпают, не больше level_max; окно ровняет площадку по этой высоте. В сохранении.
    /// </summary>
    public required int BaseCm { get; init; }
    /// <summary>Перепад суши по кольцу вокруг обвода, см (клетки, чьи середины ближе клетки к обводу): не больше slope_max.</summary>
    public int SpreadCm { get; init; }
    /// <summary>
    /// Закрытые ходы у обвода (физика: проход впускает тело): клетка × 8 + номер соседа — отрезок между серединами ближе
    /// 0,3 м к обводу; закрыты в обе стороны. Без обвода в таблицах — пусто.
    /// </summary>
    public int[] Shut { get; init; } = [];
    /// <summary>Готова (иначе — стройка).</summary>
    public bool Built { get; internal set; }
    /// <summary>Запас в постройке (амбар); у остальных — null. Меняется только через <see cref="Ledger"/>.</summary>
    public Inventory? Stock { get; internal set; }

    public int Cx => Shape.Cx;
    public int Cy => Shape.Cy;
    public int Angle => Shape.Angle;

    public bool Covers(int cellIndex) => Array.BinarySearch(Cells, cellIndex) >= 0;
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
    /// <summary>Путь: клетки по порядку до цели, без своей; пусто — стоит.</summary>
    public List<int> Path { get; } = [];
    /// <summary>Номер клетки пути, в которую шагает.</summary>
    public int PathAt { get; internal set; }
    /// <summary>Тысячные тика, накопленные к шагу в следующую клетку.</summary>
    public long Progress { get; internal set; }
    /// <summary>Клетка цели последнего запроса пути; −1 — не посылали.</summary>
    public int Target { get; internal set; } = -1;
    /// <summary>Постройка, к входу которой идёт; 0 — цель клетка.</summary>
    public int TargetBuilding { get; internal set; }
    /// <summary>Путь без ×offnet (воин, бегущий, зверь).</summary>
    public bool Free { get; internal set; }
    /// <summary>Номер последнего запроса пути: старые запросы в очереди пропускаются.</summary>
    public long PathSeq { get; internal set; }
    /// <summary>Сколько тиков ещё стоит, уступив встречному на узкой тропе (13.5): шаг не копится.</summary>
    public int Hold { get; internal set; }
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
