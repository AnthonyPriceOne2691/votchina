namespace Votchina.Core.Balance;

// Схема map.json и regions.json: карта, честность, край (механика §3). Классы и есть схема — как в Model.cs.

// ---------- map.json ----------

public sealed class MapFile
{
    public required MapSizeSection Size { get; init; }
    public required LandSection Land { get; init; }
    public required HonestSection Honest { get; init; }
    public required NatureSection Nature { get; init; }
    /// <summary>Натоптанность и тропы (механика 13.10). Нет раздела — ноги ничего не протаптывают: раздел завело ядро, числа вносит геймдизайнер.</summary>
    public TracksSection? Tracks { get; init; }
    /// <summary>Встречные на тропе (механика 13.5). Нет раздела — встречи не считаются: раздел завело ядро, числа вносит геймдизайнер.</summary>
    public MeetSection? Meet { get; init; }
    /// <summary>Деревья у построек (14.3, 14.9; физика): дистанции пород. Нет раздела — правила нет: раздел завело ядро, числа вносит геймдизайнер.</summary>
    public TreesSection? Trees { get; init; }
}

/// <summary>
/// Деревья у построек (механика 14.3, 14.9; физика: ветви не проходят сквозь стены): от ствола до обвода постройки — не ближе
/// дистанции породы, иначе закладка ждёт рубки. Посадка и подрост — не ближе тех же дистанций, берёза — birch_young. Сосна
/// у стены — pine_low, если конёк постройки не выше ridge_max_for_pine (крона выше крыши), иначе pine.
/// </summary>
public sealed class TreesSection : Section
{
    [Whole(100)]
    public required P Spruce { get; init; }
    [Whole(100)]
    public required P Birch { get; init; }
    [Whole(100)]
    public required P BirchYoung { get; init; }
    [Whole(100)]
    public required P Oak { get; init; }
    [Whole(100)]
    public required P Pine { get; init; }
    [Whole(100)]
    public required P PineLow { get; init; }
    [Whole(100)]
    public required P RidgeMaxForPine { get; init; }
}

/// <summary>
/// Встречные (механика 13.5, заявка «ширина и встречные»): тропа от abreast_from — двое проходят плечом; уже — уступающий
/// стоит yield_ticks тиков, а его клетке +yield_wear проходов (шаг в обочину); с ношей перед ношей — yield_loaded_ticks.
/// </summary>
public sealed class MeetSection : Section
{
    /// <summary>Двое проходят плечом, если тропа не уже, м; ядро берёт в сантиметрах.</summary>
    [Whole(100)]
    public required P AbreastFrom { get; init; }
    /// <summary>Уступка — столько тиков: шаг в обочину, ждёт, шаг назад.</summary>
    [Whole]
    public required P YieldTicks { get; init; }
    /// <summary>
    /// Уступка с ношей перед ношей — столько тиков: отходит к краю и ждёт, пока встречный пройдёт весь (13.5; заявка
    /// геймдизайнера 06.12). Правила по полю пока нет — ядро возьмёт его вместе с ношами; число в таблицах, чтобы аниматор
    /// сверял с ним клип. Не меньше yield_ticks: с ношей уступающий стоит дольше.
    /// </summary>
    [Whole]
    public required P YieldLoadedTicks { get; init; }
    /// <summary>Шаг в обочину — столько лишних проходов клетке уступающего (тысячные прохода — можно).</summary>
    public required P YieldWear { get; init; }
}

/// <summary>
/// Тропы протаптываются сами (механика 13.10): вошёл в клетку — +1 проход; раз в час натоптанность × decay; не больше cap.
/// Ступени: трава → тропа от path_from → земляная дорога от road_from; ступень уходит ниже keep × её порога.
/// Ширина для клиента — по прямой между точками (path_from; width_path), (road_from; width_road), (cap; width_max) и в пределах ступени:
/// тропа — от width_path до width_road, дорога — от width_road до width_max; ширины ядро берёт в сантиметрах.
/// Числа проверяются при загрузке (LoadChecks.Tracks): пороги и ширины — по возрастанию, доли — от 0 до 1, cap в тысячных — в int.
/// </summary>
public sealed class TracksSection : Section
{
    public required P Decay { get; init; }
    public required P Cap { get; init; }
    public required P PathFrom { get; init; }
    public required P RoadFrom { get; init; }
    public required P Keep { get; init; }
    [Whole(100)]
    public required P WidthPath { get; init; }
    [Whole(100)]
    public required P WidthRoad { get; init; }
    [Whole(100)]
    public required P WidthMax { get; init; }
    /// <summary>Тропа к готовой постройке рождается такой натоптанности (14.6).</summary>
    public required P NewPath { get; init; }
}

public sealed class MapSizeSection : Section
{
    [Whole(100)]
    public required P CellM { get; init; }
    [Whole]
    public required P Small { get; init; }
    [Whole]
    public required P Normal { get; init; }
    [Whole]
    public required P War { get; init; }
}

public sealed class LandSection : Section
{
    public required PR Fertility { get; init; }
    public required P ForestDensity { get; init; }
    [Whole]
    public required PR AshSites { get; init; }
}

/// <summary>Честность карты (механика 3.5, 3.6): всё — в радиусе radius от середины старта, по достижимой суше.</summary>
public sealed class HonestSection : Section
{
    [Whole]
    public required P Radius { get; init; }
    [Whole]
    public required P Trees { get; init; }
    /// <summary>
    /// Клеток пашни с плодородием от farm_fertility не меньше — прежняя строка пашни. Когда есть <see cref="FarmPlots"/>,
    /// её место занимает строка клиньев, и это поле можно убрать; нет ни одного из двух — таблицы не грузятся.
    /// </summary>
    [Whole]
    public P? FarmCells { get; init; }
    /// <summary>
    /// Мест под клин (3.5, 11.1) не меньше: квадратов 4×4 целиком на пашне со средним плодородием от farm_fertility.
    /// Поле необязательное: пока его нет в map.json, честность считает пашню клетками (<see cref="FarmCells"/>).
    /// </summary>
    [Whole]
    public P? FarmPlots { get; init; }
    public required P FarmFertility { get; init; }
    /// <summary>3.6 Поляна старта: высоких деревьев нет ближе стольких клеток от середины старта.</summary>
    [Whole]
    public required P StartClearingCells { get; init; }
    /// <summary>Воды с рыбой не меньше.</summary>
    [Whole]
    public required P FishWaterCells { get; init; }
    /// <summary>Мест глины или камня не меньше.</summary>
    [Whole]
    public required P ClayStoneSpots { get; init; }
    /// <summary>Мест ягод и грибов не меньше.</summary>
    [Whole]
    public required P ForageSpots { get; init; }
    /// <summary>Бортей не меньше.</summary>
    [Whole]
    public required P BeeTrees { get; init; }
    /// <summary>Сплошного леса для дичи не меньше (лес у охотничьей избы).</summary>
    [Whole]
    public required P GameForestCells { get; init; }
    /// <summary>
    /// Место под город (3.5): клеток-углов, от которых встала бы изба 2×2, не меньше. Поле необязательное:
    /// пока его нет в map.json, строки честности «место под город» нет и карта строится как прежде.
    /// </summary>
    public P? BuildCells { get; init; }
}

public sealed class NatureSection : Section
{
    public required P FishStock { get; init; }
    public required P FishRegen { get; init; }
    public required P GameStock { get; init; }
    public required P GameRegen { get; init; }
    public required P TreeRegrowDays { get; init; }
}

// ---------- regions.json ----------

/// <summary>Края (механика 3.1): ключ края выбирается при создании партии; другой край — ещё одна запись, без кода.</summary>
public sealed class RegionsFile
{
    public required Region[] Regions { get; init; }
}

public sealed class Region
{
    public required string Id { get; init; }
    public required string Name { get; init; }
    public required string Stage { get; init; }
    public required St St { get; init; }
    public string? Ref { get; init; }
    public string? Note { get; init; }
    /// <summary>Доли пород в лесу карты, сумма — 1.</summary>
    public required ForestMix Forest { get; init; }
    /// <summary>Порода, что встаёт на вырубке у города (этап 2).</summary>
    public required IdList Regrowth { get; init; }
    /// <summary>Вид камня — имена для текста и вида.</summary>
    public required NameList Stone { get; init; }
    /// <summary>Что даёт болото — ключи товаров.</summary>
    public required IdList Bog { get; init; }
    public required Beast[] Beasts { get; init; }
    public required Raider[] Raiders { get; init; }
    public required BadYear[] BadYears { get; init; }
}

/// <summary>Породы леса (механика 3.3): ель, сосна, берёза, дуб.</summary>
public sealed class ForestMix
{
    public required P Spruce { get; init; }
    public required P Pine { get; init; }
    public required P Birch { get; init; }
    public required P Oak { get; init; }
}

/// <summary>Зверь края: kind — «опасный», «дичь», «пушной», можно несколько.</summary>
public sealed class Beast
{
    public required string Id { get; init; }
    public required string Name { get; init; }
    public required string[] Kind { get; init; }
    public required St St { get; init; }
    public string? Note { get; init; }
}

/// <summary>Налётчики края (§17): путь «суша» или «вода», сезоны карты, что берут, доля набегов.</summary>
public sealed class Raider
{
    public required string Id { get; init; }
    public required string Name { get; init; }
    public required string Way { get; init; }
    public required string[] Seasons { get; init; }
    public required string[] Takes { get; init; }
    public required P Share { get; init; }
    public required St St { get; init; }
    public string? Note { get; init; }
}

/// <summary>Причина плохого года (погода внутри сезона, §4): в каких сезонах и доля среди плохих лет.</summary>
public sealed class BadYear
{
    public required string Id { get; init; }
    public required string Name { get; init; }
    public required string[] Seasons { get; init; }
    public required P Share { get; init; }
    public required St St { get; init; }
    public string? Note { get; init; }
}
