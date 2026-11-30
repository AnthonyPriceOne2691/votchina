using Votchina.Core;
using Votchina.Core.Balance;

namespace Votchina.Tools.Stand;

/// <summary>Слой 0, семейство А: порядок в данных — ссылки, единицы, диапазоны, этапы, пометки.</summary>
public static class DataChecks
{
    /// <summary>
    /// Слова действий построек. Ядро ищет по «хранение» амбар, по «жильё» — избы (Start.cs): у построек без товара свои слова.
    /// Заявка геймдизайнера 30.11: ладьи — пристань; порядок — сторожевая изба, поруб; тушение — колодец; оборона — тын,
    /// ворота, вежа; снаряжение — оружейная клеть; дружина — гридница.
    /// </summary>
    public static readonly string[] Effects =
        ["хранение", "жильё", "лечение", "болезни", "условия", "праздник", "торг", "цель", "призыв", "ладьи", "порядок", "тушение", "оборона", "снаряжение", "дружина"];
    public static readonly string[] Pers = ["работник", "постройка"];
    public static readonly string[] GoodKinds = ["еда", "сырьё", "материал", "топливо", "товар", "скот", "снаряжение"];
    public static readonly string[] RoleKinds = ["строитель", "носильщик", "мастер", "воин"];

    /// <summary>lv — уровни находок из stand/checks.json; null — файл не прочитан, у таких находок «нет числа».</summary>
    public static List<Finding> Run(BalanceData b, Levels? lv)
    {
        var f = new List<Finding>();
        Steps.Run(f, "А", "ссылки", () => Refs(b, f));
        Steps.Run(f, "А", "единицы и виды", () => UnitsAndKinds(b, f));
        Steps.Run(f, "А", "диапазоны", () => Ranges(b, f));
        Steps.Run(f, "А", "этапы", () => StageOrder(b, lv, f));
        Steps.Run(f, "А", "пометки", () => Marks(b, lv, f));
        return f;
    }

    static Finding Miss(string check, string key, string stage, string title, string text, string? fix = null) =>
        new(check, key, Verdict.Miss, stage, title, text, fix);

    // ---------- А2. Ссылки ----------

    static void Refs(BalanceData b, List<Finding> f)
    {
        int before = f.Count;
        var goods = b.AllGoods.Select(g => g.Id).ToHashSet(StringComparer.Ordinal);
        var roles = b.AllRoles.Select(r => r.Id).ToHashSet(StringComparer.Ordinal);
        var blds = b.AllBuildings.Select(x => x.Id).ToHashSet(StringComparer.Ordinal);

        void Dupes(IEnumerable<string> ids, string what)
        {
            foreach (var g in ids.GroupBy(x => x).Where(g => g.Count() > 1))
                f.Add(Miss("А2", $"А2:dup:{what}:{g.Key}", "0а", $"повтор {what}: {g.Key}", $"id «{g.Key}» встречается {RuWords.Count(g.Count(), "раз", "раза", "раз")}"));
        }
        Dupes(b.AllGoods.Select(g => g.Id), "товара");
        Dupes(b.AllRoles.Select(r => r.Id), "роли");
        Dupes(b.AllBuildings.Select(x => x.Id), "постройки");

        void Need(HashSet<string> set, string id, string where, string what)
        {
            if (!set.Contains(id))
                f.Add(Miss("А2", $"А2:{where}:{id}", "0а", $"нет {what} «{id}»", $"{where} ссылается на «{id}», а такого {what} нет"));
        }

        foreach (var bl in b.AllBuildings)
        {
            foreach (string g in bl.Cost.Keys) Need(goods, g, $"buildings.{bl.Id}.cost", "товара");
            foreach (string g in bl.Upkeep.Keys) Need(goods, g, $"buildings.{bl.Id}.upkeep", "товара");
            foreach (var w in bl.Workers) Need(roles, w.Role, $"buildings.{bl.Id}.workers", "роли");
            if (bl.UpgradeOf is { } up) Need(blds, up, $"buildings.{bl.Id}.upgrade_of", "постройки");
            foreach (string e in bl.Effects.Where(e => !Effects.Contains(e)))
                f.Add(Miss("А2", $"А2:effect:{bl.Id}:{e}", "0а", $"неизвестное действие постройки «{e}»", $"{bl.Name}: можно {string.Join(", ", Effects)}"));
            foreach (var r in bl.Recipes)
            {
                foreach (string g in r.In.Keys) Need(goods, g, $"buildings.{bl.Id}.recipes.{r.Id}.in", "товара");
                foreach (string g in r.Out.Keys) Need(goods, g, $"buildings.{bl.Id}.recipes.{r.Id}.out", "товара");
                if (r.Season is { } s && b.Seasons.Yield(s) is null)
                    f.Add(Miss("А2", $"А2:season:{bl.Id}:{r.Id}", "0а", $"нет множителя сезона «{s}»", $"рецепт {bl.Name}/{r.Id}: такого ключа нет в seasons.json, раздел nature"));
            }
        }
        foreach (var p in b.Start.People) Need(roles, p.Role, "start.people", "роли");
        foreach (var x in b.Start.Buildings) Need(blds, x.Building, "start.buildings", "постройки");
        foreach (string g in b.Start.Stock.Goods.Keys) Need(goods, g, "start.stock.goods", "товара");
        foreach (var r in b.Start.Bootstrap) Need(goods, r.Good, "start.bootstrap", "товара");
        foreach (var s in Seasons.All)
            foreach (string g in b.Seasons.GardenSet[s]) Need(goods, g, $"seasons.garden_set.{s.Key()}", "товара");
        TradeRefs(b, goods, blds, Need);

        if (f.Count == before)
            f.Add(new("А2", "А2", Verdict.Ok, "0а", "ссылки целы", $"товаров {goods.Count}, ролей {roles.Count}, построек {blds.Count}; все имена найдены"));
    }

    /// <summary>Имена в торге: ступени, что покупают и продают гости, списки поправок цены (механика §15).</summary>
    static void TradeRefs(BalanceData b, HashSet<string> goods, HashSet<string> blds, Action<HashSet<string>, string, string, string> need)
    {
        foreach (var lv in b.Trade.Levels)
        {
            need(blds, lv.Building, "trade.levels", "постройки");
            foreach (string g in lv.Sells) need(goods, g, $"trade.levels.{lv.Building}.sells", "товара");
        }
        foreach (string g in b.Trade.GuestsBuy.Goods) need(goods, g, "trade.guests_buy", "товара");
        foreach (string g in b.Trade.Always.Goods) need(goods, g, "trade.always", "товара");
        var pr = b.Trade.Prices;
        foreach (string id in pr.NaturalFrom.Ids) need(blds, id, "trade.prices.natural_from", "постройки");
        foreach (var (list, key) in new[] { (pr.WoodGoods, "wood_goods"), (pr.ExportGoods, "export_goods"), (pr.ValuedVeg, "valued_veg") })
            foreach (string id in list.Ids) need(goods, id, $"trade.prices.{key}", "товара");
    }

    // ---------- А3. Единицы и виды ----------

    static void UnitsAndKinds(BalanceData b, List<Finding> f)
    {
        int before = f.Count;
        foreach (var p in b.Entries.OfType<Param>().Where(p => !Units.Known.Contains(p.Unit)))
            f.Add(Miss("А3", $"А3:unit:{p.Path}", "0а", $"неизвестная единица «{p.Unit}»", $"{p.Path}: единицы нет в списке Core/Balance/Units.cs"));
        foreach (var g in b.AllGoods)
        {
            if (!Units.GoodUnits.Contains(g.Unit))
                f.Add(Miss("А3", $"А3:goodunit:{g.Id}", "0а", $"неизвестная единица товара «{g.Unit}»", $"{g.Name}: единица счёта не из списка"));
            if (g.Carry.Raw <= 0)
                f.Add(Miss("А3", $"А3:carry:{g.Id}", "0а", $"ноша товара не больше нуля", $"{g.Name}: carry = {g.Carry}"));
            if (!GoodKinds.Contains(g.Kind))
                f.Add(Miss("А3", $"А3:kind:{g.Id}", "0а", $"неизвестный вид товара «{g.Kind}»", $"{g.Name}: можно {string.Join(", ", GoodKinds)}"));
            bool food = g.Kind == "еда";
            if (food && (g.Nutrition is not { Raw: > 0 } || string.IsNullOrEmpty(g.FoodKind)))
                f.Add(Miss("А3", $"А3:food:{g.Id}", "0а", "у еды нет сытности или вида еды", g.Name));
            if (!food && (g.Nutrition is not null || g.FoodKind is not null))
                f.Add(Miss("А3", $"А3:nonfood:{g.Id}", "0а", "у не-еды стоит сытность", g.Name));
        }
        foreach (var r in b.AllRoles.Where(r => !RoleKinds.Contains(r.Kind)))
            f.Add(Miss("А3", $"А3:rolekind:{r.Id}", "0а", $"неизвестный вид роли «{r.Kind}»", r.Name));
        foreach (var bl in b.AllBuildings)
            foreach (var r in bl.Recipes)
            {
                if (!Pers.Contains(r.Per))
                    f.Add(Miss("А3", $"А3:per:{bl.Id}:{r.Id}", "0а", $"рецепт не говорит, за кого часы: «{r.Per}»", $"{bl.Name}/{r.Id}: per — работник или постройка"));
                if (r.Hours.Raw <= 0)
                    f.Add(Miss("А3", $"А3:hours:{bl.Id}:{r.Id}", "0а", "у рецепта нет часов", $"{bl.Name}/{r.Id}"));
                if (r.Out.Count == 0 && r.Kuna is null)
                    f.Add(Miss("А3", $"А3:out:{bl.Id}:{r.Id}", "0а", "рецепт ничего не даёт", $"{bl.Name}/{r.Id}"));
            }
        if (f.Count == before)
            f.Add(new("А3", "А3", Verdict.Ok, "0а", "единицы названы", $"чисел {b.Entries.OfType<Param>().Count()}, у каждого единица из списка; у еды есть сытность"));
    }

    // ---------- А4. Диапазоны и согласие чисел ----------

    static void Ranges(BalanceData b, List<Finding> f)
    {
        int before = f.Count;
        Guard(() => ClockRange(b, f));
        foreach (var s in Seasons.All) Guard(() => DayRange(b, s, f));
        Guard(() => HungerRange(b, f));
        foreach (var e in b.Entries) EntryRange(e, f);
        Amounts(b, f);
        if (f.Count == before)
            f.Add(new("А4", "А4", Verdict.Ok, "0а", "диапазоны в порядке", "сутки сходятся с тиком, пороги по порядку, множители и доли в границах, количества больше нуля"));
    }

    /// <summary>
    /// Количества в таблицах построек — выход и вход рецепта, цена, расход — больше нуля; стартовый запас не меньше нуля.
    /// Просьба программиста ядра 29.11: нулевой выход ловился только делением на ноль в бумажной модели (Т0).
    /// </summary>
    static void Amounts(BalanceData b, List<Finding> f)
    {
        void Need(string path, Fx n, string stage, string what)
        {
            if (n.Raw <= 0) Bad(f, $"amount.{path}", stage, $"{what} не больше нуля", $"{path} = {n}");
        }
        foreach (var bl in b.AllBuildings)
        {
            foreach (var (g, n) in bl.Cost) Need($"buildings.{bl.Id}.cost.{g}", n, bl.Stage, "цена постройки");
            if (bl.Kuna is { } k) Need($"buildings.{bl.Id}.kuna", k, bl.Stage, "цена постройки в кунах");
            foreach (var (g, n) in bl.Upkeep) Need($"buildings.{bl.Id}.upkeep.{g}", n, bl.Stage, "расход постройки");
            foreach (var r in bl.Recipes)
            {
                string st = r.Stage ?? bl.Stage;
                foreach (var (g, n) in r.In) Need($"buildings.{bl.Id}.recipes.{r.Id}.in.{g}", n, st, "вход рецепта");
                foreach (var (g, n) in r.Out) Need($"buildings.{bl.Id}.recipes.{r.Id}.out.{g}", n, st, "выход рецепта");
                if (r.Kuna is { } rk) Need($"buildings.{bl.Id}.recipes.{r.Id}.kuna", rk, st, "выход рецепта в кунах");
            }
        }
        foreach (var (g, ps) in b.Start.Stock.Goods)
            foreach (var s in Seasons.All)
                if (ps.Get(s) is { Raw: < 0 } v)
                    Bad(f, $"amount.start.stock.goods.{g}.{s.Key()}", s.FirstStage(), "стартовый запас меньше нуля", $"{g}: {v}");
    }

    static void Bad(List<Finding> f, string key, string stage, string title, string text) => f.Add(Miss("А4", "А4:" + key, stage, title, text));

    /// <summary>Открытые числа ловит А7, здесь их пропускаем.</summary>
    static void Guard(Action a)
    {
        try { a(); }
        catch (MissingNumberException) { }
    }

    static void ClockRange(BalanceData b, List<Finding> f)
    {
        var c = b.Time.Clock;
        double minutes = c.DayHours.D * c.HourTicks.D * c.TickSeconds.D / 60;
        if (Math.Abs(minutes - c.DayMinutes.D) > 1e-6)
            Bad(f, "day", "0б", "сутки не сходятся", $"24 ч × {c.HourTicks.Value} тиков × {c.TickSeconds.Value} с = {Ru.Num(minutes)} мин, а записано {c.DayMinutes.Value}"); // не из таблиц: в сутках 24 часа
    }

    static void DayRange(BalanceData b, Season s, List<Finding> f)
    {
        var d = b.Time.Day;
        if (d.LightFrom[s] >= d.LightTo[s])
            Bad(f, $"light.{s.Key()}", s.FirstStage(), $"{s.Ru()}: светает позже, чем темнеет", $"{d.LightFrom[s]} и {d.LightTo[s]}");
        if (d.SleepHours.Value + d.WorkHours[s] > b.Time.Clock.DayHours.Value)
            Bad(f, $"workday.{s.Key()}", s.FirstStage(), $"{s.Ru()}: сон и работа не влезают в сутки", $"сон {d.SleepHours.Value} + работа {d.WorkHours[s]}");
    }

    static void HungerRange(BalanceData b, List<Finding> f)
    {
        var h = b.People.Hunger;
        var n = b.People.Needs;
        if (h.SpeedFloor.Value <= Fx.Zero || h.SpeedFloor.Value > Fx.One)
            Bad(f, "speed_floor", "2", "скорость при нуле сытости вне (0; 1]", h.SpeedFloor.Value.ToString());
        if (!(n.EatBelow.Value < n.EatBeforeSleepBelow.Value && n.EatBeforeSleepBelow.Value <= h.Max.Value))
            Bad(f, "eat", "2", "пороги еды не по порядку", $"идёт есть ниже {n.EatBelow.Value}, перед сном ниже {n.EatBeforeSleepBelow.Value}, полоска {h.Max.Value}");
        if (h.FullSpeedFrom.Value > h.Max.Value || h.OffFloor.Value > h.Max.Value)
            Bad(f, "hunger_max", "2", "порог сытости выше полоски", "");
        if (h.MultCap.Value < Fx.One || b.People.Disease.MultCap.Value < Fx.One)
            Bad(f, "caps", "2", "потолок множителей меньше 1", "");
        var c = b.People.Conditions;
        if (c.GoodFrom.Value <= c.OkFrom.Value)
            Bad(f, "conditions", "2", "ступени условий не по порядку", $"хорошие от {c.GoodFrom.Value}, сносные от {c.OkFrom.Value}");
    }

    /// <summary>Единицы времени: отрицательными не бывают (свежая проверка 29.11: heavy_mult −1,25 проходил).</summary>
    static bool IsTime(string? unit) => unit is "ч" or "сутки" or "мин" or "с";

    static void EntryRange(Entry e, List<Finding> f)
    {
        switch (e)
        {
            case PS ps:
                SeasonRange(ps, f);
                break;
            case PR pr when pr.Lo is { } lo && pr.Hi is { } hi && lo > hi:
                Bad(f, $"range.{pr.Path}", pr.EffectiveStage, "«от» больше «до»", $"{pr.Path}: {lo} > {hi}");
                break;
            case P p when p.V is { } v && v < Fx.Zero && (p.Unit == "×" || IsTime(p.Unit)):
                Bad(f, $"sign.{p.Path}", p.EffectiveStage, p.Unit == "×" ? "отрицательный множитель" : "отрицательное время", $"{p.Path} = {v} {p.Unit}");
                break;
            case PR pr when pr.Lo is { } lo2 && lo2 < Fx.Zero && (pr.Unit == "×" || IsTime(pr.Unit)):
                Bad(f, $"sign.{pr.Path}", pr.EffectiveStage, pr.Unit == "×" ? "отрицательный множитель" : "отрицательное время", $"{pr.Path}: от {lo2} {pr.Unit}");
                break;
            case P p when p.V is { } v && p.Unit == "%" && (v < Fx.Zero || v > Fx.Of(100)):
                Bad(f, $"pct.{p.Path}", p.EffectiveStage, "процент вне 0–100", $"{p.Path} = {v}");
                break;
            case P p when p.V is { } v && p.Unit == "доля" && (v < Fx.Zero || v > Fx.One):
                Bad(f, $"share.{p.Path}", p.EffectiveStage, "доля вне 0–1", $"{p.Path} = {v}");
                break;
        }
    }

    static void SeasonRange(PS ps, List<Finding> f)
    {
        foreach (var s in Seasons.All)
        {
            if (ps.Get(s) is not { } v) continue;
            if (v.Raw < 0 && ps.Unit is "×" or "%/сутки" or "вязанка/сутки")
                Bad(f, $"neg.{ps.Path}.{s.Key()}", ps.EffectiveStage, "отрицательный множитель", $"{ps.Path}.{s.Key()} = {v}");
            if (ps.Unit == "%/сутки" && v > Fx.Of(100))
                Bad(f, $"pct.{ps.Path}.{s.Key()}", ps.EffectiveStage, "процент больше 100", $"{ps.Path}.{s.Key()} = {v}");
        }
    }

    // ---------- А5. Этап: ничто не опирается на более поздний этап ----------

    static void StageOrder(BalanceData b, Levels? levels, List<Finding> f)
    {
        int before = f.Count;
        UnknownStages(b, f);
        if (f.Count > before) return; // без известных этапов дальше не сравнить
        foreach (var bl in b.AllBuildings) BuildingOrder(b, bl, f);
        foreach (var p in b.Start.People)
            Later(f, b.Role(p.Role)?.Stage ?? "0а", "1", $"А5:start:{p.Role}", $"на старте роль {p.Role} более позднего этапа", "");
        foreach (var lv in b.Trade.Levels) TradeOrder(b, lv, levels, f);
        if (f.Count == before)
            f.Add(new("А5", "А5", Verdict.Ok, "0а", "этапы по порядку", "ничто не опирается на более поздний этап"));
    }

    static void UnknownStages(BalanceData b, List<Finding> f)
    {
        void Unknown(string? stage, string where)
        {
            if (!Stages.IsKnown(stage))
                f.Add(Miss("А5", $"А5:unknown:{where}", "0а", $"неизвестный этап «{stage}»", $"{where}: этапы — {string.Join(", ", Stages.Order)}"));
        }
        foreach (var g in b.AllGoods) Unknown(g.Stage, $"goods.{g.Id}");
        foreach (var r in b.AllRoles) Unknown(r.Stage, $"roles.{r.Id}");
        foreach (var bl in b.AllBuildings) Unknown(bl.Stage, $"buildings.{bl.Id}");
        foreach (var (bl, r) in b.AllBuildings.SelectMany(bl => bl.Recipes.Where(r => r.Stage is not null).Select(r => (bl, r))))
            Unknown(r.Stage, $"buildings.{bl.Id}.recipes.{r.Id}");
        foreach (var e in b.Entries) Unknown(e.EffectiveStage, e.Path);
        foreach (var lv in b.Trade.Levels.Where(l => l.Stage is not null)) Unknown(lv.Stage, $"trade.levels.{lv.Building}");
    }

    static string GoodStage(BalanceData b, string id) => b.Good(id)?.Stage ?? "0а";

    static void Later(List<Finding> f, string needStage, string itemStage, string key, string title, string text)
    {
        if (Stages.Index(needStage) > Stages.Index(itemStage))
            f.Add(Miss("А5", key, itemStage, title, text));
    }

    static void BuildingOrder(BalanceData b, Building bl, List<Finding> f)
    {
        foreach (string g in bl.Cost.Keys)
            Later(f, GoodStage(b, g), bl.Stage, $"А5:cost:{bl.Id}:{g}", $"{bl.Name} (этап {bl.Stage}) стоит «{b.Good(g)?.Name}» (этап {GoodStage(b, g)})", "материал появится позже постройки");
        foreach (var w in bl.Workers)
            Later(f, b.Role(w.Role)?.Stage ?? "0а", bl.Stage, $"А5:role:{bl.Id}:{w.Role}", $"{bl.Name} (этап {bl.Stage}) ждёт роль «{b.Role(w.Role)?.Name}» (этап {b.Role(w.Role)?.Stage})", "работник появится позже постройки");
        if (bl.UpgradeOf is { } up && b.Building(up) is { } prev)
            Later(f, prev.Stage, bl.Stage, $"А5:upgrade:{bl.Id}", $"{bl.Name} растёт из «{prev.Name}» более позднего этапа", "");
        foreach (var r in bl.Recipes)
        {
            string rs = r.Stage ?? bl.Stage;
            Later(f, bl.Stage, rs, $"А5:recipe:{bl.Id}:{r.Id}", $"рецепт {bl.Name}/{r.Id} раньше самой постройки", "");
            foreach (string g in r.In.Keys.Concat(r.Out.Keys))
                Later(f, GoodStage(b, g), rs, $"А5:recipegood:{bl.Id}:{r.Id}:{g}", $"{bl.Name}/{r.Id} (этап {rs}) работает с товаром «{b.Good(g)?.Name}» этапа {GoodStage(b, g)}", "");
        }
    }

    /// <summary>
    /// Ступень торга продаёт товар позднего этапа. По правилу 15.1 (выбор 30.11) так можно: гости повезут его с этапа товара.
    /// Это уже не закон, а находка с уровнем из stand/checks.json (А5:sells; решение судьи 2026-11-30-товар-у-гостей-не-раньше-этапа).
    /// </summary>
    static void TradeOrder(BalanceData b, TradeLevel lv, Levels? levels, List<Finding> f)
    {
        string ls = lv.Stage ?? b.Building(lv.Building)?.Stage ?? "4";
        foreach (string g in lv.Sells.Where(g => Stages.Index(GoodStage(b, g)) > Stages.Index(ls)))
            f.Add(new("А5", $"А5:sells:{lv.Building}:{g}", levels.Of(l => l.A5Sells), ls,
                $"{b.Building(lv.Building)?.Name} (этап {ls}) продаёт «{b.Good(g)?.Name}» — товар этапа {GoodStage(b, g)}",
                $"по правилу 15.1 гости повезут его с этапа {GoodStage(b, g)}; уровень — stand/checks.json, А5:sells"));
    }

    // ---------- А7. Пометки: открытые числа, толкования ----------

    static bool IsGuess(St? st, string? note) =>
        st == St.Interpretation || (note?.Contains("толкование", StringComparison.Ordinal) ?? false);

    static void Marks(BalanceData b, Levels? lv, List<Finding> f)
    {
        foreach (var e in b.Entries) MarkEntry(e, lv, f);
        foreach (var g in b.AllGoods.Where(g => IsGuess(g.St, g.Note)))
            f.Add(new("А7", $"А7:guess:goods.{g.Id}", Verdict.Info, g.Stage, $"толкование — подтвердить: {g.Name}", g.Note ?? ""));
        foreach (var bl in b.AllBuildings)
        {
            if (IsGuess(null, bl.Note))
                f.Add(new("А7", $"А7:guess:buildings.{bl.Id}", Verdict.Info, bl.Stage, $"толкование — подтвердить: {bl.Name}", bl.Note ?? ""));
            if (bl.BuildHours is null)
                f.Add(new("А7", $"А7:open:buildings.{bl.Id}.build_hours", Verdict.NoNumber, bl.Stage, $"нет часов стройки: {bl.Name}", bl.Note ?? ""));
        }
    }

    static void MarkEntry(Entry e, Levels? lv, List<Finding> f)
    {
        switch (e)
        {
            case P { V: null } p:
                Open(f, p, p.EffectiveStage, p.Path);
                break;
            case P { St: St.Open } p:
                f.Add(new("А7", $"А7:openmark:{p.Path}", lv.Of(l => l.OpenMark), p.EffectiveStage, $"пометка «открыто», а число стоит: {p.Title}", p.Path));
                break;
            case PS ps:
                foreach (var s in Seasons.All.Where(s => ps.Get(s) is null))
                    Open(f, ps, Stages.Later(ps.EffectiveStage, s.FirstStage()), $"{ps.Path}.{s.Key()}");
                break;
            case PR pr when pr.Lo is null || pr.Hi is null:
                Open(f, pr, pr.EffectiveStage, pr.Path);
                break;
        }
        if (IsGuess(e.St, e.Note))
            f.Add(new("А7", $"А7:guess:{e.Path}", Verdict.Info, e.EffectiveStage, $"толкование — подтвердить: {e.Title}", e.Note ?? e.Path));
    }

    static void Open(List<Finding> f, Entry e, string stage, string path)
    {
        if (e.St != St.Open)
            f.Add(new("А7", $"А7:nomark:{path}", Verdict.Miss, stage, $"числа нет, а пометка не «открыто»: {e.Title}", path));
        else
            f.Add(new("А7", $"А7:open:{path}", Verdict.NoNumber, stage, $"нет числа: {e.Title}", e.Note is null ? path : $"{path} — {e.Note}"));
    }
}
