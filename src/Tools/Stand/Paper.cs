using Votchina.Core;
using Votchina.Core.Balance;
using Votchina.Core.Rules;

namespace Votchina.Tools.Stand;

static class FxD
{
    public static double D(this Fx x) => x.ToDouble();
}

/// <summary>
/// Бумажная модель (слой 0): числа игры, посчитанные по таблицам без запуска ядра.
/// Формулы правил берёт из Core.Rules — те же, что будут в игре. Чего нет в документах, берёт
/// из допущений стенда (stand/assumptions.json), пороги своих находок (Т2, Б5, Т14) — из stand/checks.json.
/// Нет числа — метрика не считается, а путь числа попадает в список недостающих.
/// </summary>
public sealed partial class Paper
{
    readonly BalanceData b;
    readonly Assumptions a;
    readonly ChecksFile rules;

    public Dictionary<string, Metric> Metrics { get; } = new(StringComparer.Ordinal);
    public List<(string Metric, string Param, string Stage)> Missing { get; } = [];
    public List<Finding> Findings { get; } = [];

    Paper(BalanceData b, Assumptions a, ChecksFile c)
    {
        this.b = b;
        this.a = a;
        this.rules = c;
    }

    public static Paper Compute(BalanceData b, Assumptions a, ChecksFile c)
    {
        var p = new Paper(b, a, c);
        p.Run();
        return p;
    }

    void Run()
    {
        Need();
        Clock();
        TracksM();
        MeetM();
        Start();
        FieldM();
        Feed();
        Chains();
        LogsM();
        City();
        Growth();
        HungerM();
        DiseaseM();
        FirewoodM();
        Cattle();
        Pantry();
        BuildHours();
        PricesM();
    }

    // ---------- помощники ----------

    void Put(string id, double lo, double hi, string unit, string title, string stage, string how) =>
        Metrics[id] = new Metric(id, lo, hi, unit, title, stage, how);

    void Put(string id, double v, string unit, string title, string stage, string how) => Put(id, v, v, unit, title, stage, how);

    void Try(string id, string stage, Action act)
    {
        try { act(); }
        catch (MissingNumberException e) { Missing.Add((id, e.ParamPath, stage)); }
        catch (Exception e) when (e is InvalidOperationException or KeyNotFoundException or NullReferenceException or ArgumentException or DivideByZeroException or OverflowException)
        {
            // Расчёт не должен падать молча и не должен ронять стенд: это находка с причиной.
            Findings.Add(new("Т0", $"Т0:{id}", Verdict.Miss, stage, $"бумажная модель не посчитала «{id}»", $"{e.GetType().Name}: {e.Message}"));
        }
    }

    double W(Season s) => b.Time.Day.WorkHours.D(s);
    double CellsPerHour => b.Time.Walk.Speed.D * b.Time.Clock.TickSeconds.D * b.Time.Clock.HourTicks.D;
    double RoadCellsPerHour => CellsPerHour * b.Time.Walk.RoadMult.D;

    // ---------- ходьба пахаря (механика 11.5) ----------

    /// <summary>11.5 Ходок со снопами за цикл: чистый урожай ÷ ноша снопов. Среднее: в игре последняя неполная ноша — тоже ходка.</summary>
    double SheafTrips => Field.NetYield(b, a.Fertility.Value).D() / b.Farming.Field.SheafLoad.D;

    /// <summary>11.5 Одна ходка «гумно — клин» туда и обратно, по полю (дороги на пашне нет); путь — допущение модели.</summary>
    double FieldTripHours => 2 * a.FieldWalkCells.D / CellsPerHour;

    /// <summary>11.5 Ходьба пахаря за цикл клина: раз на пахоту и сев и ходки со снопами.</summary>
    double WalkHours => (1 + SheafTrips) * FieldTripHours;

    /// <summary>Труд пахаря на клин за цикл: работа 11.2 и ходьба 11.5. Ядро ходьбу не считает — там пахарь ходит сам.</summary>
    double PlotLabor => Field.LaborHours(b).D() + WalkHours;

    string WalkHow => $"путь «гумно — клин» {Ru.Num(a.FieldWalkCells.D)} клеток (допущение), ноша снопов {Ru.Num(b.Farming.Field.SheafLoad.D)} меры";

    // ---------- ходьба лесорубов (механика 12.1) ----------

    /// <summary>
    /// 13.6 Сколько человек несут штуку от дерева: бревно — двое, вязанку — один; по штуке за ходку. На бревно работника пара
    /// ходит дважды — за своим и за бревном напарника, на вязанку лесоруб ходит раз.
    /// </summary>
    static int Carriers(string good) => good == "log" ? 2 : 1; // не из таблиц: механика 13.6 «бревно несут вдвоём»; поле в goods.json — заявка ядру

    /// <summary>12.1 Ходка «двор — дерево» туда и обратно, по полю; путь — допущение модели (решение судьи 30.11).</summary>
    double ForestTripHours => 2 * a.ForestWalkCells.D / CellsPerHour;

    /// <summary>12.1 Работа у дерева: бревно или дрова из ничего. Ходьба с ними — сверх часов рецепта (выбор 30.11 — и для дров).</summary>
    static bool AtTree(Recipe r) => r.In.Count == 0 && r.Out.Keys.Any(g => g is "log" or "firewood");

    /// <summary>12.1 Валка — работа у дерева, что даёт брёвна.</summary>
    static bool Felling(Recipe r) => AtTree(r) && r.Out.ContainsKey("log");

    /// <summary>
    /// Часы работника на цикл рецепта — для выхода, не для цены: часы рецепта, а у работы у дерева ещё ходьба со штуками (12.1).
    /// Цена (§15) берёт только часы рецепта: ходьба легла бы в неё второй раз, поверх носки (решение судьи 30.11) — как у пахаря.
    /// </summary>
    double CycleHours(Recipe r) => r.Hours.D() + (AtTree(r) ? r.Out.Sum(o => Carriers(o.Key) * o.Value.D()) * ForestTripHours : 0);

    string ForestHow => $"путь «двор — дерево» {Ru.Num(a.ForestWalkCells.D)} клеток (допущение); бревно несут вдвоём, вязанку — один, по штуке за ходку";

    /// <summary>Расстояние из вывода механики 13.4 («20 клеток по дороге — около 1,2 часа», stand/claims.json, 13.4-road).</summary>
    const int ClaimRoadCells = 20;
    bool IsFood(string g) => b.Good(g)?.Nutrition is not null;
    double Nutr(string g) => b.Good(g)!.Nutrition!.Value.D();
    double Carry(string g) => b.Good(g)!.Carry.D();
    double Stock(string g, Season s) => b.Start.Stock.Goods.TryGetValue(g, out var ps) ? ps.D(s) : 0;
    int StartPeople => b.Start.People.Sum(p => p.N);
    int Builders => b.Start.People.Where(p => b.Role(p.Role)?.Kind == "строитель").Sum(p => p.N);

    double Food(Season s, bool heavy) => Hunger.MeasuresFor(b, Hunger.LossPerDay(b, s, heavy, false), Fx.One).D();

    double FoodAvg(Season s)
    {
        double h = a.HeavyShare.D;
        return h * Food(s, true) + (1 - h) * Food(s, false);
    }

    (Building Bl, Recipe R) Producer(string good) =>
        b.AllBuildings.SelectMany(bl => bl.Recipes.Select(r => (bl, r))).First(x => x.r.Out.ContainsKey(good) && x.r.In.Count > 0);

    double BreadPerGrain()
    {
        var (_, br) = Producer("bread");
        var (_, mr) = Producer("flour");
        return mr.Out["flour"].D() / mr.In["grain"].D() * br.Out["bread"].D() / br.In["flour"].D();
    }

    static string Rh(Season s) => s.Ru();

    /// <summary>Выход одного работника в сутки по товарам (у огорода — набор сезона по очереди).</summary>
    List<(string Good, double PerDay)> Outputs(Building bl, Season s)
    {
        var res = new List<(string, double)>();
        // Рецепты постройки — «или», а не «и»: работник делает основной рецепт сезона (первый, что даёт выход).
        // Рецепты с условием (в голод) в обычный расчёт не входят.
        foreach (var r in bl.Recipes.Where(r => r.In.Count == 0 && r.When is null && Yields(r, s)).Take(1))
        {
            double mult = r.Season is null ? 1 : b.Seasons.Yield(r.Season)!.D(s);
            double cycles = W(s) / CycleHours(r);
            if (r.Rotate)
            {
                var set = b.Seasons.GardenSet[s].Where(r.Out.ContainsKey).ToList();
                foreach (string g in set) res.Add((g, cycles * mult * r.Out[g].D() / set.Count));
            }
            else
            {
                foreach (var (g, amt) in r.Out) res.Add((g, cycles * mult * amt.D()));
            }
        }
        return res;
    }

    bool Yields(Recipe r, Season s) =>
        (r.Season is null || b.Seasons.Yield(r.Season)!.D(s) > 0) && (!r.Rotate || b.Seasons.GardenSet[s].Any(r.Out.ContainsKey));

    double BreadEqPerWorkerDay(Building bl, Season s) => Outputs(bl, s).Where(o => IsFood(o.Good)).Sum(o => o.PerDay * Nutr(o.Good));

    IEnumerable<Building> FoodProducers => b.AllBuildings.Where(bl => bl.Recipes.Any(r => r.In.Count == 0 && r.Out.Keys.Any(IsFood)));

    /// <summary>Работников хлебной цепочки (пахари, мукомолы, хлебники) на одну меру хлеба в сутки.</summary>
    double WorkersPerBread(Season s)
    {
        if (Field.GrowDays(b, s) is null) return double.PositiveInfinity;
        var (_, br) = Producer("bread");
        var (_, mr) = Producer("flour");
        double breadPerBaker = W(s) / br.Hours.D() * br.Out["bread"].D();
        double flourPerBread = br.In["flour"].D() / br.Out["bread"].D();
        double flourPerMiller = W(s) / mr.Hours.D() * mr.Out["flour"].D();
        double grainPerFlour = mr.In["grain"].D() / mr.Out["flour"].D();
        double grainPerPlowman = W(s) * Field.NetYield(b, a.Fertility.Value).D() / PlotLabor;
        return 1 / breadPerBaker + flourPerBread / flourPerMiller + flourPerBread * grainPerFlour / grainPerPlowman;
    }

    // ---------- расход еды (механика §7) ----------

    void Need()
    {
        foreach (var s in Seasons.All)
        {
            string st = s.FirstStage(), k = s.Key();
            Try($"need.{k}", st, () =>
            {
                double light = Hunger.LossPerDay(b, s, false, false).D();
                double heavy = Hunger.LossPerDay(b, s, true, false).D();
                Put($"need.fullness_day.{k}", light, heavy, "сытость", $"{Rh(s)}: убыль сытости за сутки, лёгкая — тяжёлая работа", st,
                    "механика 7.1: сон × убыль во сне + бодрствование × убыль наяву, в рабочие часы × тяжёлая работа; всё × сезон; изба тёплая");
                Put($"need.food_day.{k}", Food(s, false), Food(s, true), "мера", $"{Rh(s)}: еды сытности 1,0 на человека в сутки", st,
                    "убыль ÷ порция × мера порции (механика §2, 7.2)");
                Put($"need.city100.food_day.{k}", 100 * FoodAvg(s), "мера", $"{Rh(s)}: город в 100 жителей ест за сутки, в мерах хлеба", st,
                    $"доля тяжёлых работ {a.HeavyShare.Value} (допущение)");
            });
        }
    }

    void Clock()
    {
        Try("day.real_minutes", "0б", () => Put("day.real_minutes",
            b.Time.Clock.DayHours.D * b.Time.Clock.HourTicks.D * b.Time.Clock.TickSeconds.D / 60, "мин", "сутки на ×1", "0б", "часы × тики × длина тика"));
        Try("walk", "1", () =>
        {
            Put("walk.cells_per_hour", CellsPerHour, "клетка", "шаг по полю за игровой час", "1", "шаг в секунду × длина тика × тиков в часе");
            Put("walk.road_20_hours", ClaimRoadCells / RoadCellsPerHour, "ч", $"{ClaimRoadCells} клеток по дороге", "1", $"{ClaimRoadCells} ÷ (шаг в час × дорога)");
        });
    }

    // ---------- старт (механика §5) ----------

    void Start()
    {
        double places = b.Start.Buildings.Sum(x => x.N * (b.Building(x.Building)?.Places?.D() ?? 0));
        Put("start.people", StartPeople, "чел", "жителей на старте", "1", "start.json");
        Put("start.places", places, "место", "мест в избах на старте", "1", "избы × места");
        var first = b.People.Arrival.FirstAfterHours;
        foreach (var s in Seasons.All)
        {
            string st = s.FirstStage(), k = s.Key();
            Try($"start.bread_days.{k}", st, () =>
            {
                double daily = b.Start.People.Sum(p => p.N * Food(s, b.Role(p.Role)?.Heavy ?? false));
                double bread = Stock("bread", s), grain = Stock("grain", s), bpg = BreadPerGrain();
                Put($"start.bread_days.{k}", bread / daily, "сутки", $"{Rh(s)}: стартового хлеба хватит жителям старта ({StartPeople})", st,
                    "хлеб ÷ суточный расход стартовых жителей (у строителей и носильщиков работа тяжёлая)");
                Put($"start.food_days.{k}", bread / daily, (bread + grain * bpg) / daily, "сутки",
                    $"{Rh(s)}: еды на старте — только хлеб и если всё зерно смолоть и испечь", st, $"зерно в хлеб ×{Ru.Num(bpg)}");
            });
            Try($"start.first_own_food_days.{k}", st, () =>
            {
                double At(double arrival)
                {
                    double best = double.PositiveInfinity;
                    foreach (var bl in FoodProducers.Where(x => Stages.AtMost(x.Stage, st) && x.BuildHours is not null))
                        foreach (var r in bl.Recipes.Where(r => r.In.Count == 0 && r.When is null && r.Out.Keys.Any(IsFood)))
                        {
                            double mult = r.Season is null ? 1 : b.Seasons.Yield(r.Season)!.D(s);
                            if (mult <= 0 || (r.Rotate && b.Seasons.GardenSet[s].Length == 0)) continue;
                            double t = Math.Max(bl.BuildHours!.Value.D() / Math.Max(1, Builders), arrival) + r.Hours.D();
                            best = Math.Min(best, t);
                        }
                    return best / 24;
                }
                Put($"start.first_own_food_days.{k}", At(first.DLo), At(first.DHi), "сутки", $"{Rh(s)}: первая своя еда (лучший случай)", st,
                    $"строители старта ({Builders}) первым ставят ближайший источник еды; его работником становится первый пришедший (через {Ru.Range(first.DLo, first.DHi, 0)} ч); плюс одна ходка. Призыв за деньги — с этапа 4");
            });
            Try($"start.first_bread_days.{k}", st, () =>
            {
                var gumno = b.AllBuildings.First(x => x.Field);
                var f = b.Farming.Field;
                double w = W(s);
                double ripe = b.Start.Field.RipePlots.Get(s)?.D() ?? 0;
                var (_, mr) = Producer("flour");
                var (_, br) = Producer("bread");
                double millBake = (mr.Hours.D() + br.Hours.D()) / w;
                double built = gumno.BuildHours!.Value.D() / Math.Max(1, Builders);
                bool seedsAlways = b.Start.Bootstrap.Any(rule => rule.Good == "grain"); // решено 29.11: сев не берёт зерно из амбара
                double Calc(double arrival)
                {
                    double t0 = Math.Max(built, arrival) / 24;
                    double harvest = (f.ReapHours.D + SheafTrips * FieldTripHours + f.ThreshHours.D) / w; // жатва, ходки со снопами, молотьба
                    if (ripe > 0) return t0 + harvest + millBake;
                    var grow = Field.GrowDays(b, s);
                    if (grow is null || (!seedsAlways && Stock("grain", s) < f.Seeds.D)) return double.PositiveInfinity;
                    return t0 + (f.PlowHours.D + f.SowHours.D + FieldTripHours) / w + grow.Value.D() + harvest + millBake;
                }
                Put($"start.first_bread_days.{k}", Calc(first.DLo), Calc(first.DHi), "сутки", $"{Rh(s)}: первый свой хлеб с поля (лучший случай)", st,
                    $"гумно ставят строители старта ({Builders}); пахарь — первый пришедший (через {Ru.Range(first.DLo, first.DHi, 0)} ч); первый клин: пахота и сев, рост, жатва, ходки со снопами и молотьба, помол и выпечка (мукомольня и хлебня готовы к сроку); {WalkHow}");
            });
        }
    }

    // ---------- поле (механика §11) ----------

    void FieldM()
    {
        Try("field", "2", () =>
        {
            var f = b.Farming.Field;
            var gumno = b.AllBuildings.First(x => x.Field);
            double net = Field.NetYield(b, a.Fertility.Value).D();
            double labor = PlotLabor;
            Put("field.net_per_plot", net, "мера", "урожай клина за цикл за вычетом семян", "2", $"урожай × плодородие {a.Fertility.Value} (допущение) − семена");
            Put("field.labor_hours", Field.LaborHours(b).D(), "человеко-час", "работа пахаря на клин за цикл, без ходьбы", "2", "пахота + сев + жатва + молотьба (механика 11.2)");
            Put("field.sheaf_trips", SheafTrips, "раз", "ходок со снопами с клина за цикл", "2", "чистый урожай ÷ ноша снопов (механика 11.5)");
            Put("field.walk_hours", WalkHours, "ч", "ходьба пахаря за цикл клина", "2",
                $"(1 + ходки со снопами) × туда и обратно по полю ÷ шаг в игровой час (механика 11.5); {WalkHow}");
            foreach (var s in Seasons.All)
            {
                string st = s.FirstStage(), k = s.Key();
                var grow = Field.GrowDays(b, s);
                if (grow is null)
                {
                    Put($"field.grain_per_plot_day.{k}", 0, "мера", $"{Rh(s)}: зерна с клина в сутки", st, "поле не растёт");
                    continue;
                }
                double cycle = grow.Value.D() + a.FieldLaborDays.D;
                double maxPlow = gumno.Workers.Max(x => x.Max ?? x.N);
                Put($"field.cycle_days.{k}", cycle, "сутки", $"{Rh(s)}: цикл клина", st, $"рост + {a.FieldLaborDays.Value} сут. полевых работ (допущение)");
                Put($"field.grain_per_plot_day.{k}", net / cycle, "мера", $"{Rh(s)}: зерна с клина в сутки", st, "урожай ÷ цикл");
                Put($"field.plots_per_plowman.{k}", W(s) * cycle / labor, "клин", $"{Rh(s)}: клиньев на пахаря", st,
                    $"рабочие часы × цикл ÷ (работа клина + ходьба); {WalkHow}");
                Put($"field.gumno_grain_day.{k}", Math.Min(f.PlotsPerGumno.D * net / cycle, maxPlow * W(s) * net / labor), "мера",
                    $"{Rh(s)}: зерна с одного гумна в сутки", st, "меньшее из «все клинья гумна» и «все пахари гумна»");
            }
        });
    }

    // ---------- сколько людей кормит работник ----------

    void Feed()
    {
        foreach (var s in Seasons.All)
        {
            string st = s.FirstStage(), k = s.Key();
            Try($"feed.{k}", st, () =>
            {
                double avg = FoodAvg(s);
                foreach (var bl in FoodProducers)
                    Put($"feed.per_worker.{bl.Id}.{k}", BreadEqPerWorkerDay(bl, s) / avg, "чел",
                        $"{Rh(s)}: {bl.Name} — жителей на одного работника", Stages.Later(bl.Stage, st), "выход за рабочий день × сытость ÷ расход жителя");
                double wpb = WorkersPerBread(s);
                Put($"feed.per_worker.bread_chain.{k}", double.IsPositiveInfinity(wpb) ? 0 : 1 / (wpb * avg), "чел",
                    $"{Rh(s)}: хлебная цепочка — жителей на одного работника (пахари, мукомолы, хлебники)", st,
                    "1 ÷ (работников на меру хлеба × расход жителя); поле — без ходьбы");
            });
        }

        // Б5: одна постройка решает всё? Летом сравниваем с хлебной цепочкой.
        Try("Б5", "2", () =>
        {
            var s = Season.Summer;
            double bread = 1 / (WorkersPerBread(s) * FoodAvg(s));
            var limits = new Dictionary<string, P[]>
            {
                ["fishery"] = [b.Map.Nature.FishStock, b.Map.Nature.FishRegen],
                ["hunters"] = [b.Map.Nature.GameStock, b.Map.Nature.GameRegen],
            };
            double from = rules.OneBuilding.D;
            foreach (var bl in FoodProducers.Where(x => Stages.AtMost(x.Stage, "2")))
            {
                double v = BreadEqPerWorkerDay(bl, s) / FoodAvg(s);
                bool open = limits.TryGetValue(bl.Id, out var ps) && ps.Any(p => p.IsOpen);
                if (v >= bread * from && open)
                    Findings.Add(new("Б5", $"Б5:{bl.Id}", rules.Levels.Of(l => l.OneBuilding), "2", $"{bl.Name} кормят не хуже хлебной цепочки, а предела в таблицах нет",
                        $"летом один работник кормит {Ru.Num(v, 1)} жителей против {Ru.Num(bread, 1)} у хлеба, и постройка одна вместо трёх. " +
                        "Запас и восстановление в водоёме или лесу открыты — пока их нет, рыба или дичь могут «решать всё» (план, «Каждая постройка нужна»)"));
            }
        });
    }

    // ---------- соотношения цепочек (Т2) ----------

    void Chains()
    {
        var s = Season.Summer;
        Try("chain", "2", () =>
        {
            void Ratio(string id, string upId, string upGood, string downId, string title)
            {
                var up = b.BuildingOrThrow(upId);
                var down = b.BuildingOrThrow(downId);
                var ru = up.Recipes.First(r => r.Out.ContainsKey(upGood) && (r.Stage is null || Stages.AtMost(r.Stage, "2")));
                var rd = down.Recipes.First(r => r.In.ContainsKey(upGood));
                double make = up.Workers.Sum(x => x.N) * W(s) / CycleHours(ru) * ru.Out[upGood].D();
                double need = down.Workers.Sum(x => x.N) * W(s) / rd.Hours.D() * rd.In[upGood].D();
                double ratio = make / need;
                Put(id, ratio, "раз", title, "2", "выход верхней постройки ÷ потребность нижней, при полном штате, летом" + (Felling(ru) ? $"; валка — с ходьбой: {ForestHow}" : ""));
                var band = rules.ChainRatio;
                var v = BandChecks.Judge(ratio, ratio, band.Norm, band.Edge, EdgeRule.Whole);
                string bands = $"норма {band.Norm.Show()}{(band.Edge is null ? "" : $", на грани {band.Edge.Show()}")} (stand/checks.json, chain_ratio)";
                Findings.Add(new("Т2", $"Т2:{upId}:{downId}", v, "2", $"{title}: {Ru.Num(ratio, 2)}",
                    v == Verdict.Ok ? $"соотношение в норме: {bands}" : $"одна постройка кормит слишком много или слишком мало других; {bands}"));
            }
            Ratio("chain.woodcutters_per_carpentry", "woodcutters", "log", "carpentry", "один двор лесорубов даёт брёвен на плотницких дворов");
            Ratio("chain.mill_per_bakery", "mill", "flour", "bakery", "одна мукомольня даёт муки на хлебен");
        });
    }

    // ---------- брёвна двора лесорубов по сезонам (механика 12.1) ----------

    void LogsM()
    {
        foreach (var s in Seasons.All)
        {
            string k = s.Key(), st = s.FirstStage();
            Try($"woodcutters.logs_day.{k}", st, () =>
            {
                var bl = b.AllBuildings.First(x => x.Recipes.Any(Felling));
                double day = bl.Workers.Sum(x => x.N) * Outputs(bl, s).Where(o => o.Good == "log").Sum(o => o.PerDay);
                Put($"woodcutters.logs_day.{k}", day, "бревно", $"{Rh(s)}: брёвен в сутки на двор лесорубов, с ходьбой", Stages.Later(bl.Stage, st),
                    $"работники × рабочий день ÷ (часы у дерева + ходьба с брёвнами) × бревно; {ForestHow}");
            });
        }
    }

    // ---------- эталонный город (лето): работники на еду и носильщики (Т3, Т5, Т7) ----------

    void City()
    {
        var s = Season.Summer;
        Try("city", "2", () =>
        {
            double sum = a.FoodMixSummer.Values.Sum(p => p.D);
            if (Math.Abs(sum - 1) > 0.001)
                Findings.Add(new("Т3", "Т3:mix", Verdict.Miss, "0а", "доли еды в допущении не дают 1", $"сумма {Ru.Num(sum, 3)} (stand/assumptions.json, food_mix_summer)"));
            var arr = b.People.Arrival.IntervalHours;
            double arrivalsPerDay = 24 / ((arr.DLo + arr.DHi) / 2);
            double gpb = 1 / BreadPerGrain();
            var (_, br) = Producer("bread");
            double fpb = br.In["flour"].D() / br.Out["bread"].D();
            double grainPerPlotDay = Field.NetYield(b, a.Fertility.Value).D() / (Field.GrowDays(b, s)!.Value.D() + a.FieldLaborDays.D);
            foreach (int n in a.CitySizes)
            {
                double food = n * FoodAvg(s);
                double workers = 0, loads = 0, loadsSack = 0, plots = 0;
                foreach (var (bid, share) in a.FoodMixSummer.OrderBy(x => x.Key, StringComparer.Ordinal))
                {
                    double e = food * share.D;
                    if (bid == "bakery")
                    {
                        workers += e * WorkersPerBread(s);
                        double grain = e * gpb, flour = e * fpb;
                        double toHouses = e / Carry("bread");
                        loads += toHouses + grain / Carry("grain") + flour / Carry("flour");
                        loadsSack += toHouses + grain / Carry("bread") + flour / Carry("bread");
                        plots += grain / grainPerPlotDay;
                        continue;
                    }
                    var bl = b.BuildingOrThrow(bid);
                    var outs = Outputs(bl, s);
                    double eqPerWorker = outs.Where(o => IsFood(o.Good)).Sum(o => o.PerDay * Nutr(o.Good));
                    double w = e / eqPerWorker;
                    workers += w;
                    double l = outs.Sum(o => w * o.PerDay / Carry(o.Good));
                    loads += l;
                    loadsSack += l;
                }
                double build = arrivalsPerDay * a.MaterialsPerNewResident.D;
                loads += build;
                loadsSack += build;
                double d = a.HaulBaseCells.D + a.HaulPerResidentCells.D * n;
                double trip = 2 * d / RoadCellsPerHour + a.HaulOverheadHours.D;
                double perCarrier = W(s) / trip;
                // Носильщик занят ношами только часть дня: чем меньше доля, тем больше носильщиков (Hi — при нижней доле).
                double busyLo = a.CarrierBusy.DLo, busyHi = a.CarrierBusy.DHi;
                string busy = $"занят ношами {Ru.Range(busyLo * 100, busyHi * 100, 0)} % дня (допущение carrier_busy)";
                string st = "2";
                Put($"city.food_workers_share.{n}.summer", workers / n * 100, "%", $"лето, город {n}: доля жителей на добыче еды", st,
                    "смесь еды — допущение (хлеб, рыба, мясо, овощи); работники по выходу из таблиц");
                Put($"city.plots.{n}.summer", plots, "клин", $"лето, город {n}: клиньев под хлеб", st, "зерно на хлеб ÷ зерно с клина в сутки");
                Put($"haul.loads_day.city{n}.summer", loads, "ноша", $"лето, город {n}: нош в сутки", st,
                    "еда избам, зерно на мельницу и мука в хлебню (ноша по таблице товаров), шкуры в амбар, стройка для пришедших");
                Put($"haul.carriers_share.city{n}.summer", loads / (perCarrier * busyHi) / n * 100, loads / (perCarrier * busyLo) / n * 100, "%",
                    $"лето, город {n}: носильщиков от жителей", st,
                    $"ноши ÷ ходок носильщика за день; ходка — туда и обратно по {Ru.Num(d, 0)} клеток по дороге (допущение); носильщик {busy}");
                Put($"haul.carriers_share_sack.city{n}.summer", loadsSack / (perCarrier * busyHi) / n * 100, loadsSack / (perCarrier * busyLo) / n * 100, "%",
                    $"лето, город {n}: носильщиков от жителей, если зерно и мука — мешком, как еда", st, "то же, ноша зерна и муки = ноше хлеба");
            }
            double food100 = 100 * FoodAvg(s);
            Put("city.bread_only.100.summer.plots", food100 * gpb / grainPerPlotDay, "клин", "лето, город 100 на одном хлебе: клиньев", "2", "весь расход хлебом");
            var (_, mr) = Producer("flour");
            Put("city.bread_only.100.summer.bakers", food100 / (W(s) / br.Hours.D() * br.Out["bread"].D()), "чел", "лето, город 100 на одном хлебе: хлебников", "2", "хлеб ÷ выход хлебника");
            Put("city.bread_only.100.summer.millers", food100 * fpb / (W(s) / mr.Hours.D() * mr.Out["flour"].D()), "чел", "лето, город 100 на одном хлебе: мукомолов", "2", "мука ÷ выход мукомола");
            Put("city.bread_only.100.summer.plowmen", food100 * gpb / (W(s) * Field.NetYield(b, a.Fertility.Value).D() / PlotLabor), "чел",
                "лето, город 100 на одном хлебе: пахарей", "2", $"зерно ÷ выход пахаря с ходьбой; {WalkHow}");
        });
    }

    // ---------- рост (Т11, С8) ----------

    void Growth()
    {
        Try("grow", "2", () =>
        {
            var arr = b.People.Arrival.IntervalHours;
            var first = b.People.Arrival.FirstAfterHours;
            double realHoursPerDay = b.Time.Clock.DayMinutes.D / 60;
            double Days(int target, double firstAfter, double interval) => (firstAfter + (target - StartPeople - 1) * interval) / 24;
            double Lo(int target) => Days(target, first.DLo, arr.DLo);
            double Hi(int target) => Days(target, first.DHi, arr.DHi);
            Put("grow.days_to_100", Lo(100), Hi(100), "сутки", $"от {StartPeople} до 100 жителей", "2",
                $"первый — через {Ru.Range(first.DLo, first.DHi, 0)} ч, дальше (100 − {StartPeople} − 1) × промежуток прихода; приток не растёт с городом");
            Put("grow.hours_to_100", Lo(100) * realHoursPerDay, Hi(100) * realHoursPerDay, "ч игры",
                $"от {StartPeople} до 100 жителей — часов игры на ×1 без призыва", "2", $"сутки × {Ru.Num(b.Time.Clock.DayMinutes.D)} мин; избы и еда успевают");
            Put("grow.hours_to_50", Lo(50) * realHoursPerDay, Hi(50) * realHoursPerDay, "ч игры",
                $"от {StartPeople} до 50 жителей — часов игры на ×1", "2", "то же");
        });
    }

    // ---------- голод (П1, П3) ----------

    void HungerM()
    {
        Try("hunger.speed", "2", () =>
            Put("hunger.speed_at_zero", Hunger.WorkSpeed(b, Fx.Zero).D(), "×", "скорость работы при нуле сытости", "2", "механика 7.4; закон 10 — не ниже 0,7"));
        foreach (var s in new[] { Season.Summer, Season.Winter })
        {
            string st = s.FirstStage(), k = s.Key();
            Try($"hunger.{k}", st, () =>
            {
                var h = b.People.Hunger;
                double perHour = Hunger.LossPerDay(b, s, true, false).D() / 24;
                double toZero = a.FullnessAtEmpty.D / perHour / 24;
                double death = h.DeathAfterHours.D / 24;
                Put($"hunger.warn_to_death_days.{k}", h.LoudWarningDays.D + toZero + death, "сутки", $"{Rh(s)}: от громкого предупреждения до первой смерти", st,
                    "дни еды при тревоге + сытость падает до нуля + «изнемог» до смерти; рычаги не тронуты");
                Put($"hunger.empty_to_death_days.{k}", toZero + death, "сутки", $"{Rh(s)}: от пустых кладовых до первой смерти", st, "сытость до нуля + «изнемог»");
                Put($"hunger.loud_warning_lead_days.{k}", h.LoudWarningDays.D, "сутки", $"{Rh(s)}: громкое предупреждение — за столько суток до пустых амбаров", st,
                    "механика 7.7: дней еды в амбарах меньше порога при нынешнем расходе; кладовые изб — сверх, приход людей к этому времени уже стоит");
            });
        }
    }

    // ---------- болезни и лечец (механика §8) ----------

    void DiseaseM()
    {
        foreach (var s in Seasons.All)
        {
            string st = s.FirstStage(), k = s.Key();
            Try($"disease.{k}", st, () =>
            {
                var fed = new Disease.Risk(Cold: false, Weak: false, Crowded: false, Famine: false, Bath: false, Variety: true);
                double c = Disease.DailyChancePct(b, s, fed).D() / 100;
                double dur = (a.HealerResponseHours.D + b.People.Healer.RecoverHours.D) / 24;
                Put($"disease.sick_share.fed.{k}", c * dur * 100, "%", $"{Rh(s)}: больных в сытом тёплом городе с лечцом", st,
                    $"шанс в сутки × дни болезни (лечец приходит за {a.HealerResponseHours.Value} ч — допущение, плюс выздоровление)");
                Put($"disease.deaths_no_healer.city100.{k}", c * 100, "чел/сутки", $"{Rh(s)}: умирает в сутки в сытом городе на 100 без лечца", st,
                    $"каждый заболевший без лечца умирает за {Ru.Num(b.People.Disease.BarDays.D)} сут. (полоска болезни до 100)");
                double walk = a.HealerWalkCells.D / RoadCellsPerHour;
                double treats = W(s) / (b.People.Healer.TreatHours.D + walk);
                Put($"healer.treats_per_day.{k}", treats, "чел", $"{Rh(s)}: лечений за рабочий день", st, "рабочие часы ÷ (лечение + дорога к больному)");
                Put($"healer.covers.{k}", treats / c, "чел", $"{Rh(s)}: скольких жителей сытого города держит один лечец", st, "лечений в сутки ÷ шанс заболеть");
                var healer = b.AllBuildings.First(x => x.Effects.Contains("лечение"));
                var hr = healer.Recipes.First(r => r.Out.ContainsKey("herbs"));
                double gather = W(s) / hr.Hours.D() * (hr.Season is null ? 1 : b.Seasons.Yield(hr.Season)!.D(s)) * hr.Out["herbs"].D();
                double need = a.HerbsCity.D * c * b.People.Healer.HerbsPerTreat.D;
                Put($"herbs.need_day.{k}", need, "мера", $"{Rh(s)}: трав в сутки городу в {a.HerbsCity.Value} жителей", st, "шанс × жители × трав на лечение");
                if (gather <= 0)
                    Put($"herbs.start_days.{k}", need > 0 ? Stock("herbs", s) / need : double.PositiveInfinity, "сутки",
                        $"{Rh(s)}: стартовых трав хватит городу в {a.HerbsCity.Value} жителей — лечец их не собирает", st, "запас ÷ расход");
                else
                    Put($"herbs.gather_hours_share.{k}", need / gather * 100, "%", $"{Rh(s)}: доля дня лечца на сбор трав", st, "расход ÷ сбор за день");
            });
        }
        Try("disease.worst", "3", () =>
            Put("disease.worst_pct.winter", Disease.DailyChancePct(b, Season.Winter, new(Cold: true, Weak: true, Crowded: true, Famine: true, Bath: false, Variety: false)).D(),
                "%/сутки", "зима: шанс заболеть в холодной тесной избе впроголодь", "3", "база × все множители, не больше потолка"));
    }

    // ---------- дрова (механика §10) ----------

    void FirewoodM()
    {
        Try("firewood", "3", () =>
        {
            var s = Season.Winter;
            var wc = b.AllBuildings.First(x => x.Recipes.Any(r => r.Out.ContainsKey("firewood")));
            var fr = wc.Recipes.First(r => r.Out.ContainsKey("firewood"));
            double perWorker = W(s) / CycleHours(fr) * fr.Out["firewood"].D();
            double perHouse = b.Seasons.People.FirewoodPerHouse.D(s);
            double houses = b.Start.Buildings.Where(x => b.Building(x.Building)?.Places is not null).Sum(x => x.N);
            Put("firewood.houses_per_woodcutter.winter", perWorker / perHouse, "изба", "зима: изб на одного лесоруба", "3", $"вязанок за день с ходьбой ÷ расход избы; {ForestHow}");
            Put("firewood.start_days.winter", Stock("firewood", s) / (houses * perHouse), "сутки", "зима: стартовых дров хватит двум избам", "3", "запас ÷ расход");
        });
    }

    // ---------- скот (механика §12) ----------

    void Cattle()
    {
        Try("cattle", "3", () =>
        {
            var (_, raise) = Producer("livestock");
            var butcher = b.AllBuildings.SelectMany(x => x.Recipes).First(r => r.In.ContainsKey("livestock"));
            double grain = raise.In["grain"].D();
            double meat = raise.Out["livestock"].D() / butcher.In["livestock"].D() * butcher.Out["meat"].D();
            Put("cattle.meat_eq", meat * Nutr("meat"), "мера", $"из {Ru.Num(grain)} мер зерна через скот — мяса в мерах хлеба", "3", "голова → мясо × сытность мяса");
            Put("cattle.bread_eq", grain * BreadPerGrain(), "мера", $"из тех же {Ru.Num(grain)} мер зерна — хлеба", "3", "зерно → мука → хлеб");
        });
    }

    // ---------- кладовая избы (механика §10) ----------

    void Pantry()
    {
        Try("pantry", "2", () =>
        {
            double days = b.People.House.PantryFoodDays.D;
            double roomy = b.People.House.Roomy.D;
            double places = b.AllBuildings.First(x => x.Effects.Contains("жильё")).Places!.Value.D();
            foreach (var s in new[] { Season.Summer, Season.Winter })
                Put($"pantry.food.{s.Key()}", roomy * Food(s, false) * days, places * Food(s, true) * days, "мера",
                    $"{Rh(s)}: кладовая избы — еда на {Ru.Num(days)} суток жильцов", s.FirstStage(), "от трёх жильцов на лёгкой работе до четырёх на тяжёлой");
        });
        Try("pantry.firewood", "3", () =>
            Put("pantry.firewood.winter", b.Seasons.People.FirewoodPerHouse.D(Season.Winter) * b.People.House.PantryFirewoodDays.D, "вязанка",
                "зима: дрова в кладовой избы", "3", "расход избы × дни кладовой"));
    }

    // ---------- часы стройки против правила «около часа на ношу» ----------

    void BuildHours()
    {
        Try("build.hours", "1", () =>
        {
            double perLoad = b.Buildings.Construction.HoursPerLoad.D;
            var band = rules.BuildHoursPerLoad;
            double lo = band.DLo, hi = band.DHi;
            foreach (var bl in b.AllBuildings.Where(x => x.BuildHours is not null && x.Cost.Count > 0))
            {
                double loads = bl.Cost.Sum(x => x.Value.D() / Carry(x.Key));
                double ratio = bl.BuildHours!.Value.D() / (loads * perLoad);
                if (ratio < lo || ratio > hi)
                    Findings.Add(new("Т14", $"Т14:{bl.Id}", rules.Levels.Of(l => l.T14BuildHours), bl.Stage, $"{bl.Name}: {Ru.Num(bl.BuildHours.Value.D(), 0)} ч стройки на {Ru.Num(loads, 0)} нош",
                        $"правило «около часа на ношу» даёт {Ru.Num(loads * perLoad, 0)} ч"));
            }
        });
    }
}
