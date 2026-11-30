using System.Text.Json.Nodes;
using Votchina.Core;
using Votchina.Tools.Stand;

namespace Votchina.Tests;

/// <summary>
/// Ходьба лесорубов (механика 12.1; решение судьи 2026-11-30-допущение-клеток-до-леса): часы рецепта — работа у дерева,
/// ходьба с брёвнами — сверх них, бревно несут вдвоём (13.6), по бревну за ходку. Ходьба — в выходе двора и в соотношении
/// цепочки, но не в цене бревна (§15: часы рецепта плюс носка). Путь — допущение forest_walk_cells, оно читается строго.
/// Чисел вывода механики («0,9 плотницкого двора») тест не держит: это вывод для stand/claims.json, через судью.
/// </summary>
public static class ForestWalkTests
{
    static string Stand(string name) => File.ReadAllText(Path.Combine(Repo.Root, "stand", name + ".json"));

    /// <summary>Слой 0 с путём «двор — дерево» в cells клеток; null — ключа нет вовсе.</summary>
    static Layer0Result Run(double? cells) => Layer0.Run(Repo.ReadBalance, StandWith(cells));

    /// <summary>Данные стенда с путём «двор — дерево» в cells клеток; null — ключа нет вовсе. Запись — по образцу пути пахаря.</summary>
    static Func<string, string> StandWith(double? cells) => n =>
    {
        if (n != "assumptions") return Stand(n);
        var root = JsonNode.Parse(Stand(n))!.AsObject();
        root.Remove("forest_walk_cells");
        if (cells is { } c)
        {
            var walk = root["field_walk_cells"]!.DeepClone();
            walk["name"] = "путь лесорубов «двор — дерево», проба";
            walk["v"] = c;
            walk["ref"] = "механика 12.1";
            root["forest_walk_cells"] = walk;
        }
        return root.ToJsonString();
    };

    static double M(Layer0Result r, string id) =>
        r.Paper?.Metrics.TryGetValue(id, out var m) == true ? m.Lo : throw new KeyNotFoundException($"нет метрики {id}: " + string.Join(" | ", r.Findings.Where(f => f.Verdict == Verdict.Miss).Select(f => f.Key)));

    /// <summary>Рецепт валки лесорубов и число работников — из таблиц.</summary>
    static (double Workers, double Hours, double Logs) Felling()
    {
        var bl = TestWorld.B.BuildingOrThrow("woodcutters");
        var r = bl.Recipes.First(x => x.In.Count == 0 && x.Out.ContainsKey("log"));
        return (bl.Workers.Sum(x => x.N), r.Hours.ToDouble(), r.Out["log"].ToDouble());
    }

    [Test("12.1")]
    public static void Logs_12_1_walk_is_beyond_recipe_hours()
    {
        var (n, h, o) = Felling();
        foreach (double cells in new[] { 4.0, 6.0, 8.0 })
        {
            var r = Run(cells);
            double v = M(r, "walk.cells_per_hour");
            foreach (var s in Seasons.All)
            {
                double work = TestWorld.B.Time.Day.WorkHours[s].ToDouble();
                // на цикл работника: часы у дерева и по две ходки туда и обратно на каждое его бревно — пара несёт и своё, и напарника
                double expect = n * work / (h + 2 * o * (2 * cells / v)) * o;
                Assert.Near(expect, M(r, $"woodcutters.logs_day.{s.Key()}"), 1e-9, $"лес в {cells} клетках, {s.Ru()}: работники × день ÷ (часы + ходьба)");
            }
        }
    }

    [Test("12.1")]
    public static void Logs_12_1_no_walk_gives_the_recipe_rate()
    {
        var (n, h, o) = Felling();
        var r = Run(0);
        double work = TestWorld.B.Time.Day.WorkHours[Season.Summer].ToDouble();
        Assert.Near(n * work / h * o, M(r, "woodcutters.logs_day.summer"), 1e-9, "путь 0 — двор даёт по рецепту, без ходьбы");
        Assert.True(M(Run(12), "woodcutters.logs_day.summer") < M(Run(6), "woodcutters.logs_day.summer"), "дальше лес — меньше брёвен");
        Assert.True(M(Run(6), "woodcutters.logs_day.winter") < M(Run(6), "woodcutters.logs_day.summer"), "зимой день короче — брёвен меньше");
        string stage = TestWorld.B.BuildingOrThrow("woodcutters").Stage;
        foreach (var s in Seasons.All)
            Assert.Equal(Stages.Later(stage, s.FirstStage()), r.Paper!.Metrics[$"woodcutters.logs_day.{s.Key()}"].Stage, $"{s.Ru()}: этап — позднейший из этапа двора и сезона");
        // двор с этапа 3 (плотницкий двор перевешен на избу, чтобы загрузчик пустил): летний этап — двора, а не сезона
        var late = Layer0.Run(n =>
        {
            if (n != "buildings") return Repo.ReadBalance(n);
            var root = JsonNode.Parse(Repo.ReadBalance(n))!;
            foreach (var x in root["buildings"]!.AsArray().OfType<JsonObject>())
            {
                if ((string?)x["id"] == "woodcutters") x["stage"] = "3";
                if ((string?)x["unlocked_by"] == "woodcutters" && (string?)x["stage"] == "2") x["unlocked_by"] = "house";
            }
            return root.ToJsonString();
        }, StandWith(6));
        Assert.Equal("3", late.Paper!.Metrics["woodcutters.logs_day.summer"].Stage, "двор с этапа 3 — и летняя метрика с этапа 3");
    }

    [Test("12.1")]
    public static void Logs_12_1_walk_reaches_the_chain_but_not_the_price()
    {
        var none = Run(0);
        var walk = Run(6);
        var far = Run(60);
        // соотношение цепочки — выход двора с ходьбой ÷ потребность плотницкого двора: потребность от пути не зависит
        Assert.Near(M(walk, "woodcutters.logs_day.summer") / M(none, "woodcutters.logs_day.summer"),
            M(walk, "chain.woodcutters_per_carpentry") / M(none, "chain.woodcutters_per_carpentry"), 1e-9, "ходьба входит в соотношение лесорубов и плотников");
        Assert.Contains("с ходьбой", walk.Paper!.Metrics["chain.woodcutters_per_carpentry"].How, "в расчёте сказано, что валка — с ходьбой");
        Assert.Near(M(none, "chain.mill_per_bakery"), M(far, "chain.mill_per_bakery"), 1e-9, "мукомольни ходьба лесорубов не касается");
        Assert.Near(M(none, "price.log"), M(far, "price.log"), 1e-9, "цена бревна — от часов рецепта и носки, ходьба в неё не ложится второй раз");
        Assert.Near(M(none, "price.plank"), M(far, "price.plank"), 1e-9, "и цена тёса из бревна");
        Assert.True(far.Findings.Any(f => f.Key == "Т2:woodcutters:carpentry" && f.Verdict != Verdict.Ok),
            "лес в 60 клетках — двор не кормит и четверти плотницкого: Т2 видит ходьбу");
    }

    [Test("12.1, выбор 30.11: дрова — ходьба сверх часов, вязанку несёт один")]
    public static void Firewood_12_1_walk_is_beyond_recipe_hours()
    {
        var fr = TestWorld.B.BuildingOrThrow("woodcutters").Recipes.First(x => x.In.Count == 0 && x.Out.ContainsKey("firewood"));
        double h = fr.Hours.ToDouble(), o = fr.Out["firewood"].ToDouble();
        double work = TestWorld.B.Time.Day.WorkHours[Season.Winter].ToDouble();
        double perHouse = TestWorld.B.Seasons.People.FirewoodPerHouse[Season.Winter].ToDouble();
        foreach (double cells in new[] { 0.0, 6.0, 12.0 })
        {
            var r = Run(cells);
            double v = M(r, "walk.cells_per_hour");
            // на цикл лесоруба: часы у дерева и по ходке туда и обратно на каждую вязанку
            double perWorker = work / (h + o * (2 * cells / v)) * o;
            Assert.Near(perWorker / perHouse, M(r, "firewood.houses_per_woodcutter.winter"), 1e-9, $"лес в {cells} клетках: вязанок за день с ходьбой ÷ расход избы");
        }
        Assert.Near(M(Run(0), "price.firewood"), M(Run(60), "price.firewood"), 1e-9, "цена дров — без ходьбы");
    }

    [Test("решение судьи 30.11: допущение «клеток до леса» читается строго")]
    public static void Forest_walk_cells_is_required()
    {
        var none = Run(null);
        var miss = none.Findings.Where(f => f.Verdict == Verdict.Miss && f.Key.StartsWith("А1:stand/assumptions.json", StringComparison.Ordinal)).ToList();
        Assert.True(miss.Count > 0, "ключа нет — ошибка схемы stand/assumptions.json, а не расчёт без ходьбы");
        Assert.Contains("forest_walk_cells", string.Join(" ", miss.Select(f => f.Text + f.Title + f.Key)), "в находке — имя ключа");
    }
}
