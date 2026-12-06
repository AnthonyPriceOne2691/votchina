namespace Votchina.Core.Balance;

// Схема goods.json, roles.json и buildings.json — вынесена из Model.cs (предел 700 строк); классы и есть схема, как там.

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
    /// <summary>
    /// Обвод основания (физика, §12, 14.9): прямоугольники в осях постройки, м от середины участка; x — вдоль передней стены,
    /// плюс вправо, если смотреть на дверь снаружи (как door_offset), z — плюс наружу, к двери. Непроходимые куски — стены с
    /// концами брёвен, свес ниже 1,8 м, навес, кадь, предметы двора: по ним перепад, занятые клетки (+0,3 м на тело) и закрытые
    /// ходы. Ходовые (walk) — крыльцо, вымостка, пол сеней: тело по ним проходит, а стоят они на земле — только опора. Опора
    /// перед участком — по непроходимым и ходовым кускам (решение геймдизайнера 02.12). Кучи стройки (pile) — брёвна и тёс у
    /// участка, пока идёт стройка: под ними суша (14.9), в обвод готовой постройки они не входят. Нет поля — участок size.
    /// Числа — с моделей техарта (game/art/models/bld_*_stages.json): непроходимые части без куч — одной рамкой, ходовые за
    /// участком и за рамкой — своими кусками, каждая куча — своим; сверка — SiteTests.
    /// </summary>
    public OutlinePart[]? Outline { get; init; }
    /// <summary>Высота конька, м (техарт): выше ridge_max_for_pine — сосна у стены не ближе кроны (map.trees); нет — считаем высоким.</summary>
    [Whole(100)]
    public Fx? Ridge { get; init; }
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

/// <summary>Кусок обвода основания: прямоугольник x [от, до] × z [от, до], м в целых сантиметрах, в осях постройки.</summary>
public sealed class OutlinePart
{
    public required Fx[] X { get; init; }
    public required Fx[] Z { get; init; }
    /// <summary>
    /// Ходовой кусок — крыльцо, ступени, вымостка, пол сеней (поправка геймдизайнера 02.12): клетку не занимает, ход не
    /// закрывает, в кольцо перепада и в выступ не входит; стоит на земле — перед участком под ним нужна суша.
    /// </summary>
    public bool Walk { get; init; }
    /// <summary>
    /// Куча стройки — брёвна или тёс у участка, пока идёт стройка (механика 14.9, выбор 02.12; места куч — у техарта): лежит на
    /// земле, поэтому все клетки под ней — суша, не вода, не болото и не скала. В обвод готовой постройки не входит: клеток не
    /// занимает, ходов не закрывает, в кольцо перепада, в опору перед участком и в выступ не идёт. Клетку ближе 0,8 м к куче с
    /// материалом (§12) куча пока не закрывает — это следующий кусок физики.
    /// </summary>
    public bool Pile { get; init; }
}
