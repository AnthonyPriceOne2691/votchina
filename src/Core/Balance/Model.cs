namespace Votchina.Core.Balance;

// Схема таблиц balance/*.json. Классы и есть схема: лишнее поле, пропущенное обязательное,
// пусто вместо значения, больше трёх знаков после запятой — ошибка загрузки (стенд, А1).
// Имена полей в JSON — snake_case от имён свойств. Ссылка «механика §N» — docs/механика ядра.md.

// ---------- time.json ----------

public sealed class TimeFile
{
    public required ClockSection Clock { get; init; }
    public required DaySection Day { get; init; }
    public required WalkSection Walk { get; init; }
}

public sealed class ClockSection : Section
{
    public required P TickSeconds { get; init; }
    [Whole]
    public required P HourTicks { get; init; }
    [Whole]
    public required P DayHours { get; init; }
    public required P DayMinutes { get; init; }
    public required P NeedsPeriodHours { get; init; }
}

public sealed class DaySection : Section
{
    public required PS LightFrom { get; init; }
    public required PS LightTo { get; init; }
    public required P SleepHours { get; init; }
    public required PS WorkHours { get; init; }
}

public sealed class WalkSection : Section
{
    public required P Speed { get; init; }
    public required P RoadMult { get; init; }
    public required P ForestMult { get; init; }
    /// <summary>По тропе (механика 13.4, ×1,2). Нет строки — тропа не быстрее травы: поле завело ядро, число вносит геймдизайнер.</summary>
    public P? PathMult { get; init; }
    /// <summary>Шаг вне сети троп при выборе пути (механика 13.7, ×4). Нет строки — ×1: сеть пока не предпочитается.</summary>
    public P? OffnetCost { get; init; }
}

// ---------- seasons.json ----------

public sealed class SeasonsFile
{
    public required SeasonNatureSection Nature { get; init; }
    public required SeasonList GardenSet { get; init; }
    public required SeasonPeopleSection People { get; init; }
    public required SeasonRoadsSection Roads { get; init; }
    public required SeasonGuestsSection Guests { get; init; }
    public required SeasonBeastsSection Beasts { get; init; }

    /// <summary>Множитель выхода по ключу рецепта (поле season у рецепта).</summary>
    public PS? Yield(string key) => key switch
    {
        "field_growth" => Nature.FieldGrowth,
        "fish" => Nature.Fish,
        "game" => Nature.Game,
        "forage" => Nature.Forage,
        "garden" => Nature.Garden,
        "honey" => Nature.Honey,
        "furs" => Nature.Furs,
        "herbs" => Nature.Herbs,
        _ => null,
    };
}

public sealed class SeasonNatureSection : Section
{
    public required PS FieldGrowth { get; init; }
    public required PS Fish { get; init; }
    public required PS Game { get; init; }
    public required PS Forage { get; init; }
    public required PS Garden { get; init; }
    public required PS Honey { get; init; }
    public required PS Furs { get; init; }
    public required PS Herbs { get; init; }
}

public sealed class SeasonPeopleSection : Section
{
    public required PS FullnessLoss { get; init; }
    public required PS DiseaseBase { get; init; }
    public required PS FirewoodPerHouse { get; init; }
}

public sealed class SeasonRoadsSection : Section
{
    public required PS Dirt { get; init; }
    public required PS Paved { get; init; }
    public required PS Offroad { get; init; }
    public required PS RiverIce { get; init; }
}

public sealed class SeasonGuestsSection : Section
{
    public required PS Freq { get; init; }
}

public sealed class SeasonBeastsSection : Section
{
    public required PS Freq { get; init; }
}

// ---------- start.json ----------

public sealed class StartFile
{
    public required RoleCount[] People { get; init; }
    public required BuildingCount[] Buildings { get; init; }
    public required StartMoneySection Money { get; init; }
    public required StockSection Stock { get; init; }
    public required StartFieldSection Field { get; init; }
    public required BootstrapRule[] Bootstrap { get; init; }
}

public sealed class RoleCount
{
    public required string Role { get; init; }
    public required int N { get; init; }
    public required St St { get; init; }
    public string? Ref { get; init; }
}

public sealed class BuildingCount
{
    public required string Building { get; init; }
    public required int N { get; init; }
    public required St St { get; init; }
    public string? Ref { get; init; }
}

public sealed class StartMoneySection : Section
{
    public required P Kuna { get; init; }
}

public sealed class StockSection : Section
{
    public required Dictionary<string, PS> Goods { get; init; }
}

public sealed class StartFieldSection : Section
{
    public required PS RipePlots { get; init; }
}

/// <summary>Правило выхода из нуля для цепочки, которая нужна сама себе (стенд, Б2).</summary>
public sealed class BootstrapRule
{
    public required string Good { get; init; }
    public required string Text { get; init; }
    public required St St { get; init; }
    public string? Ref { get; init; }
}

// ---------- people.json ----------

public sealed class PeopleFile
{
    public required ArrivalSection Arrival { get; init; }
    public required HireSection Hire { get; init; }
    public required HouseSection House { get; init; }
    public required NeedsSection Needs { get; init; }
    public required HungerSection Hunger { get; init; }
    public required DiseaseSection Disease { get; init; }
    public required HealerSection Healer { get; init; }
    public required WoundsSection Wounds { get; init; }
    public required ConditionsSection Conditions { get; init; }
    public required DefeatSection Defeat { get; init; }
}

public sealed class ArrivalSection : Section
{
    /// <summary>Первый человек приходит не раньше (механика §6.4: «слух о поселении идёт не сразу», решено 29.11).</summary>
    public required PR FirstAfterHours { get; init; }
    public required PR IntervalHours { get; init; }
    public required P MinFoodDays { get; init; }
    public required P MaxBadHousesShare { get; init; }
    public required P CarrierWaitHours { get; init; }
    public required P BringsFoodDays { get; init; }
}

public sealed class HireSection : Section
{
    public required PR CallKuna { get; init; }
    public required P CallHours { get; init; }
    public required P RetrainKuna { get; init; }
    public required P RetrainHours { get; init; }
}

public sealed class HouseSection : Section
{
    public required P Roomy { get; init; }
    public required P PantryFoodDays { get; init; }
    public required P PantryFirewoodDays { get; init; }
    public required P UrgentDays { get; init; }
}

public sealed class NeedsSection : Section
{
    public required P EatBelow { get; init; }
    public required P EatBeforeSleepBelow { get; init; }
}

public sealed class HungerSection : Section
{
    public required P LossAwake { get; init; }
    public required P LossAsleep { get; init; }
    public required P HeavyMult { get; init; }
    public required P ColdMult { get; init; }
    public required P MultCap { get; init; }
    public required P Max { get; init; }
    public required P PortionGain { get; init; }
    public required P PortionMeasure { get; init; }
    public required P VarietyKinds { get; init; }
    public required P FullSpeedFrom { get; init; }
    public required P SpeedFloor { get; init; }
    public required P DeathAfterHours { get; init; }
    public required P QuietWarningBelow { get; init; }
    public required P LoudWarningDays { get; init; }
    public required P OffFloor { get; init; }
}

public sealed class DiseaseSection : Section
{
    public required P ColdMult { get; init; }
    public required P WeakBelow { get; init; }
    public required P WeakMult { get; init; }
    public required P CrowdMult { get; init; }
    public required P FamineMult { get; init; }
    public required P BathMult { get; init; }
    public required P VarietyMult { get; init; }
    public required P MultCap { get; init; }
    public required P BarDays { get; init; }
    public required P WarmBarMult { get; init; }
    public required P ColdBarMult { get; init; }
}

public sealed class HealerSection : Section
{
    public required P TreatHours { get; init; }
    public required P HerbsPerTreat { get; init; }
    public required P RecoverHours { get; init; }
    public required P HerbsCap { get; init; }
}

public sealed class WoundsSection : Section
{
    public required P Wolf { get; init; }
    public required P Bear { get; init; }
    public required PR Battle { get; init; }
}

public sealed class ConditionsSection : Section
{
    public required P Warm { get; init; }
    public required P Cold { get; init; }
    public required P Fed { get; init; }
    public required P FedFrom { get; init; }
    public required P Hungry { get; init; }
    public required P HungryBelow { get; init; }
    public required P Variety { get; init; }
    public required P VegSet { get; init; }
    public required P VegSetKinds { get; init; }
    public required P Bath { get; init; }
    public required P Church { get; init; }
    public required P Crowd { get; init; }
    public required P GoodFrom { get; init; }
    public required P OkFrom { get; init; }
}

public sealed class DefeatSection : Section
{
    public required P Below { get; init; }
}

// ---------- farming.json ----------

public sealed class FarmingFile
{
    public required FieldSection Field { get; init; }
    public required WeatherSection Weather { get; init; }
}

public sealed class FieldSection : Section
{
    public required P PlotSide { get; init; }
    public required P PlotsPerGumno { get; init; }
    public required P GumnoRadius { get; init; }
    public required P PlowHours { get; init; }
    public required P SowHours { get; init; }
    public required P ReapHours { get; init; }
    public required P ThreshHours { get; init; }
    public required P GrowDays { get; init; }
    public required P Yield { get; init; }
    public required P Seeds { get; init; }
    /// <summary>11.5 Ноша снопов: зерна в одной ходке пахаря с клина на гумно.</summary>
    public required P SheafLoad { get; init; }
}

public sealed class WeatherSection : Section
{
    public required PR Days { get; init; }
    public required P FieldMult { get; init; }
    public required P OmenDays { get; init; }
    public required P MinGapDays { get; init; }
    public required P CalmStartDays { get; init; }
}

// ---------- goods.json, roles.json, buildings.json ----------

public sealed class GoodsFile
{
    public required Good[] Goods { get; init; }
}

public sealed class Good
{
    public required string Id { get; init; }
    public required string Name { get; init; }
    /// <summary>еда, сырьё, материал, топливо, товар, скот, снаряжение.</summary>
    public required string Kind { get; init; }
    public required string Unit { get; init; }
    /// <summary>Сколько единиц в одной ноше носильщика.</summary>
    public required Fx Carry { get; init; }
    /// <summary>Длина ноши, м — только у длинных (бревно, тёс): пара носильщиков (13.6), анимация, проверка стенда «длинная ноша».</summary>
    [Whole(100)]
    public Fx? Length { get; init; }
    public Fx? Nutrition { get; init; }
    /// <summary>Вид еды для разнообразия: четыре овоща — один вид «овощи».</summary>
    public string? FoodKind { get; init; }
    public bool Equipment { get; init; }
    /// <summary>Голодная еда (механика §7.8): её отличает этот признак, а не вид еды — ответ ядра геймдизайнеру 29.11.</summary>
    public bool Famine { get; init; }
    public required string Stage { get; init; }
    public required St St { get; init; }
    public string? Ref { get; init; }
    public string? Note { get; init; }
}

public sealed class RolesFile
{
    public required Role[] Roles { get; init; }
}

public sealed class Role
{
    public required string Id { get; init; }
    public required string Name { get; init; }
    /// <summary>строитель, носильщик, мастер, воин.</summary>
    public required string Kind { get; init; }
    /// <summary>Тяжёлая работа: убыль сытости ×heavy_mult в рабочие часы (механика §7.1).</summary>
    public bool Heavy { get; init; }
    public required string Stage { get; init; }
    public required St St { get; init; }
    public string? Ref { get; init; }
    public string? Note { get; init; }
}

public sealed class BuildingsFile
{
    public required ConstructionSection Construction { get; init; }
    public required Building[] Buildings { get; init; }
}

public sealed class ConstructionSection : Section
{
    public required P HoursPerLoad { get; init; }
    public required P RoadPavedHours { get; init; }
    public required P RoadPavedPlanks { get; init; }
    public required P DemolishReturn { get; init; }
    /// <summary>«У леса»: деревьев в радиусе работы постройки не меньше (заявка «край и карта», 29.11).</summary>
    [Whole]
    public required P ForestPlaceTrees { get; init; }
    /// <summary>14.5 Точка входа — столько метров перед дверью (серединой передней стороны, если дверь не сдвинута, — <see cref="Building.DoorOffset"/>).</summary>
    [Whole(100)]
    public required P DoorAhead { get; init; }
    /// <summary>14.5 Клетку входа заняла сама постройка — точку ещё на столько метров дальше.</summary>
    [Whole(100)]
    public required P DoorStep { get; init; }
    /// <summary>14.9 Прежний зазор: от стены до стены и до края карты не меньше, метров, — полоса gap / 2 со всех сторон. Не нужен, если есть <see cref="SideMargin"/>.</summary>
    [Whole(100)]
    public P? Gap { get; init; }
    /// <summary>14.9 Полоса перед дверью, метров; нет — как с боков (заявка «сдвиг двери», 30.11).</summary>
    [Whole(100)]
    public P? FrontMargin { get; init; }
    /// <summary>14.9 Полоса с боков и сзади, метров; нет — половина <see cref="Gap"/>. Нет ни её, ни gap — ошибка загрузки.</summary>
    [Whole(100)]
    public P? SideMargin { get; init; }
    /// <summary>14.9 Срезать и подсыпать под постройкой не больше, м: основание — середина высшей и низшей земли; нет поля — только slope_max.</summary>
    [Whole(100)]
    public P? LevelMax { get; init; }
    /// <summary>У каждого конца длинной ноши — на работу и проход, метров (физика: проход впускает тело с ношей; §12).</summary>
    [Whole(100)]
    public P? WorkRoom { get; init; }
    /// <summary>14.9 Перепад высот по занятым клеткам не больше, метров.</summary>
    [Whole(100)]
    public required P SlopeMax { get; init; }
}

public sealed class Building
{
    public required string Id { get; init; }
    public required string Name { get; init; }
    public required int[] Size { get; init; }
    public required Dictionary<string, Fx> Cost { get; init; }
    public Fx? Kuna { get; init; }
    /// <summary>Часы стройки; нет — открыто.</summary>
    public Fx? BuildHours { get; init; }
    public Worker[] Workers { get; init; } = [];
    public Recipe[] Recipes { get; init; } = [];
    /// <summary>Что даёт помимо товаров: жильё, хранение, лечение, болезни, условия, праздник, торг, цель.</summary>
    public string[] Effects { get; init; } = [];
    /// <summary>Расход в сутки сам по себе (баня жжёт дрова).</summary>
    public Dictionary<string, Fx> Upkeep { get; init; } = new();
    /// <summary>Ведёт клинья (farming.json) и даёт зерно.</summary>
    public bool Field { get; init; }
    /// <summary>14.5 Дверь сдвинута от середины передней стены, м, в целых сантиметрах: плюс — вправо, если смотреть на дверь снаружи (при 0° — на восток); нет — посередине.</summary>
    [Whole(100)]
    public Fx? DoorOffset { get; init; }
    /// <summary>Где ставится: одно из <see cref="KnownPlaces"/>; нет — где угодно.</summary>
    public string? Place { get; init; }
    /// <summary>«У воды»: хоть одна клетка постройки граничит с водой, где есть рыба.</summary>
    public const string PlaceWater = "у воды";
    /// <summary>«У леса»: в радиусе работы не меньше construction.forest_place_trees деревьев.</summary>
    public const string PlaceForest = "у леса";
    /// <summary>«У болота»: хоть одна занятая клетка граничит с болотом (рудокопы).</summary>
    public const string PlaceBog = "у болота";
    /// <summary>«У камня»: в радиусе работы есть клетка «камень» или предмет «камень для ломки» (каменоломня).</summary>
    public const string PlaceStone = "у камня";
    /// <summary>«У глины»: в радиусе работы есть предмет «глина» (плинфотворня).</summary>
    public const string PlaceClay = "у глины";
    /// <summary>«На берегу»: задом к воде, связанной с краем карты (пристань, механика 15.2) — правило с этапа 4.</summary>
    public const string PlaceShore = "на берегу";
    /// <summary>«На тыне»: в линии тына, вместо её куска (ворота, вежа) — правило с этапа 6.</summary>
    public const string PlaceWall = "на тыне";
    /// <summary>Все места, что знает ядро; другое в buildings.json — ошибка загрузки.</summary>
    public static readonly System.Collections.Immutable.ImmutableArray<string> KnownPlaces =
        [PlaceWater, PlaceForest, PlaceBog, PlaceStone, PlaceClay, PlaceShore, PlaceWall];
    /// <summary>Места, что ищут в радиусе работы от середины: у такой постройки <see cref="Radius"/> — целое число клеток от 1 до <see cref="RadiusMax"/>.</summary>
    public static readonly System.Collections.Immutable.ImmutableArray<string> RadiusPlaces = [PlaceForest, PlaceStone, PlaceClay];
    /// <summary>Радиус работы больше стороны самой большой карты ничего не добавит.</summary>
    public const int RadiusMax = Maps.MapGen.MaxSize;
    /// <summary>
    /// Кто открывает постройку (дерево построек, docs/постройки.md): ключ постройки-родителя, этапом не позже её самой.
    /// Открывает первая готовая постройка-родитель, открытое не закрывается (как в «ВиМ»). Нет поля — родителя не ждут:
    /// открыта со старта, а с <see cref="NeedHouses"/> — как только изб хватит. Правило — с меню стройки, этап 1.
    /// </summary>
    public string? UnlockedBy { get; init; }
    /// <summary>Кусок линии (тын): постройка 1×1, ставится ломаной, кусок — 3 м (заявка «дерево построек»). Правило ломаной — этап 5 (тын в плане и данных — этап 5), до него стройка — отказ line_not_ready.</summary>
    public bool Line { get; init; }
    [Whole]
    public Fx? Places { get; init; }
    public Fx? Storage { get; init; }
    public Fx? Herd { get; init; }
    /// <summary>Радиус работы или действия, клеток от середины; у мест из <see cref="RadiusPlaces"/> — обязателен.</summary>
    public Fx? Radius { get; init; }
    /// <summary>
    /// Ступени торга: строить можно от стольких готовых изб. С <see cref="UnlockedBy"/> постройка открыта, когда готов родитель
    /// и изб не меньше (заявка «дерево построек»: «открывается ещё и по числу изб»).
    /// </summary>
    [Whole]
    public Fx? NeedHouses { get; init; }
    public string? UpgradeOf { get; init; }
    public required string Stage { get; init; }
    public required St St { get; init; }
    public string? Ref { get; init; }
    public string? Note { get; init; }
}

public sealed class Worker
{
    public required string Role { get; init; }
    public required int N { get; init; }
    public int? Max { get; init; }
}

public sealed class Recipe
{
    public required string Id { get; init; }
    public Dictionary<string, Fx> In { get; init; } = new();
    public Dictionary<string, Fx> Out { get; init; } = new();
    /// <summary>Выход в кунах (гривна-слиток в казну).</summary>
    public Fx? Kuna { get; init; }
    public required Fx Hours { get; init; }
    /// <summary>работник или постройка: за кого считаются часы.</summary>
    public required string Per { get; init; }
    /// <summary>Часы рецепта — за работника (<see cref="Per"/>).</summary>
    public const string PerWorker = "работник";
    /// <summary>Часы рецепта — за постройку (<see cref="Per"/>).</summary>
    public const string PerBuilding = "постройка";
    [System.Text.Json.Serialization.JsonIgnore] public bool ByWorker => Per == PerWorker;
    /// <summary>Множитель сезона из seasons.json, раздел nature (fish, game, …).</summary>
    public string? Season { get; init; }
    /// <summary>Выход по очереди из набора сезона (огород), а не всё сразу.</summary>
    public bool Rotate { get; init; }
    /// <summary>Когда рецепт работает, если не всегда: «голод» — только при громком предупреждении о голоде.</summary>
    public string? When { get; init; }
    public string? Stage { get; init; }
    public string? Note { get; init; }
}

// ---------- logistics.json ----------

public sealed class LogisticsFile
{
    public required CarrySection Carry { get; init; }
    public required BidSection Bid { get; init; }
}

public sealed class CarrySection : Section
{
    public required P BufferLoads { get; init; }
    public required P HungryDropCells { get; init; }
}

public sealed class BidSection : Section
{
    public required P WUrgent { get; init; }
    public required P WStar { get; init; }
    public required P WInput { get; init; }
    public required P WBuild { get; init; }
    public required P WFood { get; init; }
    public required P WSurplus { get; init; }
    public required P KToItem { get; init; }
    public required P KToTarget { get; init; }
    public required P KWait { get; init; }
    public required P AgeStepHours { get; init; }
    public required P AgeCapClass { get; init; }
    public required P DirectBonus { get; init; }
}

// ---------- trade.json ----------

public sealed class TradeFile
{
    public required PricesSection Prices { get; init; }
    public required TradeLevel[] Levels { get; init; }
    public required GoodsListSection GuestsBuy { get; init; }
    public required GoodsListSection Always { get; init; }
    public required VegTradeSection Veg { get; init; }
}

public sealed class PricesSection : Section
{
    public required P HourKuna { get; init; }
    public required P CarryHoursPerLoad { get; init; }
    public required P NaturalMult { get; init; }
    public required P WoodMult { get; init; }
    public required P ExportMult { get; init; }
    public required P Markup { get; init; }
    public required P MarkupTrusted { get; init; }
    public required P TrustedFrom { get; init; }
    public required P Lot { get; init; }
    public required P LotDrop { get; init; }
    public required P PriceFloor { get; init; }
    public required P MaxLots { get; init; }
    public required P StayDays { get; init; }
    public required PR FamineBreadMult { get; init; }
    public required P TrustMax { get; init; }
    public required P TrustPerDeal { get; init; }
    public required P VegValuedMult { get; init; }
    public required P AnchorPig { get; init; }
    public required P AnchorFirewoodCart { get; init; }
    /// <summary>15.1 Природное ×natural_mult: постройки, чей выход берут у природы.</summary>
    public required IdList NaturalFrom { get; init; }
    /// <summary>15.1 Брёвна и дрова ×wood_mult.</summary>
    public required IdList WoodGoods { get; init; }
    /// <summary>15.1 Вывозная надбавка ×export_mult — у гостей.</summary>
    public required IdList ExportGoods { get; init; }
    /// <summary>15.1 Овощи, что ценятся выше, ×veg_valued_mult.</summary>
    public required IdList ValuedVeg { get; init; }
    /// <summary>Вязанок в возе — для «урока» Правды anchor_firewood_cart.</summary>
    public required P CartBundles { get; init; }
}

public sealed class TradeLevel
{
    public required string Building { get; init; }
    public required PR VisitDays { get; init; }
    public required P Toll { get; init; }
    public required string[] Sells { get; init; }
    public string? Stage { get; init; }
    public required St St { get; init; }
    public string? Ref { get; init; }
    public string? Note { get; init; }
}

public sealed class GoodsListSection : Section
{
    public required string[] Goods { get; init; }
    /// <summary>Гости покупают и любые излишки еды.</summary>
    public bool FoodSurplus { get; init; }
    public required St St { get; init; }
    public string? Note { get; init; }
}

public sealed class VegTradeSection : Section
{
    /// <summary>Гости продают овощи, которых нет в наборе сезона карты (решено: набор).</summary>
    public required bool SellsMissing { get; init; }
    public required St St { get; init; }
    public string? Note { get; init; }
}

// ---------- money.json ----------

public sealed class MoneyFile
{
    public required CoinSection Coin { get; init; }
    public required TaxSection Tax { get; init; }
    public required TreasureSection Treasure { get; init; }
    public required WagesSection Wages { get; init; }
    public required LoansSection Loans { get; init; }
    public required PrinceSection Prince { get; init; }
}

public sealed class CoinSection : Section
{
    public required P GrivnaKuna { get; init; }
    public required P NogataKuna { get; init; }
}

public sealed class TaxSection : Section
{
    public required P PerHouse { get; init; }
}

public sealed class TreasureSection : Section
{
    public required P DigChance { get; init; }
    public required P AshDigHours { get; init; }
    public required P AshChance { get; init; }
    public required PR Value { get; init; }
}

public sealed class WagesSection : Section
{
    public required P Guard { get; init; }
    public required P Warrior { get; init; }
    public required P DesertDays { get; init; }
}

public sealed class LoansSection : Section
{
    public required P LongMax { get; init; }
    public required P LongDays { get; init; }
    public required P LongRate { get; init; }
    public required P ShortDays { get; init; }
    public required P ShortRate { get; init; }
    public required P ShortMaxCuts { get; init; }
    public required P RatePeriodDays { get; init; }
    public required P DefaultTrust { get; init; }
    public required P DefaultPriceUp { get; init; }
    public required P DefaultDays { get; init; }
    public required P BanDays { get; init; }
}

public sealed class PrinceSection : Section
{
    public required P TreasuryBelow { get; init; }
    public required P TroubleDays { get; init; }
    public required P EveryDays { get; init; }
    public required P FoodDays { get; init; }
    public required P RepayDays { get; init; }
    public required P TrustLoss { get; init; }
}

// ---------- threats.json ----------

public sealed class ThreatsFile
{
    public required RaidsSection Raids { get; init; }
    public required ArmySection Army { get; init; }
}

public sealed class RaidsSection : Section
{
    public required P Base { get; init; }
    public required P DayScale { get; init; }
    public required P PopRef { get; init; }
    public required P StockRef { get; init; }
    public required P StockPow { get; init; }
    public required P StockFloor { get; init; }
    public required P Cap { get; init; }
    public required P RespiteDays { get; init; }
    public required P TakeShare { get; init; }
}

public sealed class ArmySection : Section
{
    public required P FieldRatio { get; init; }
    public required P GateRatio { get; init; }
}
