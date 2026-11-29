using System.Text.Json.Nodes;
using Votchina.Tools.Stand;

namespace Votchina.Tests;

/// <summary>
/// Правила механики в бумажной модели. Числа сверяются соотношениями, а не сегодняшними значениями:
/// геймдизайнер двигает таблицы, а правило должно держаться при любых числах.
/// </summary>
public static class PaperTests
{
    static string Stand(string name) => File.ReadAllText(Path.Combine(Repo.Root, "stand", name + ".json"));

    static string Patch(string json, Action<JsonNode> act)
    {
        var root = JsonNode.Parse(json)!;
        act(root);
        return root.ToJsonString();
    }

    /// <summary>Слой 0 с другим путём «гумно — клин» и другой ношей снопов.</summary>
    static Layer0Result Run(double? walkCells = null, double? sheafLoad = null) => Layer0.Run(
        n => n == "farming" && sheafLoad is { } l ? Patch(Repo.ReadBalance(n), r => r["field"]!["sheaf_load"]!["v"] = l) : Repo.ReadBalance(n),
        n => n == "assumptions" && walkCells is { } c ? Patch(Stand(n), r => r["field_walk_cells"]!["v"] = c) : Stand(n));

    static double M(Layer0Result r, string id) => r.Paper!.Metrics[id].Lo;

    const string Plots = "field.plots_per_plowman.summer";

    [Test("11.5")]
    public static void Walk_11_5_adds_to_plot_labor()
    {
        var walk = Run();
        var none = Run(walkCells: 0);
        Assert.Near(0, M(none, "field.walk_hours"), 1e-9, "путь 0 — ходьбы нет");
        double work = M(walk, "field.labor_hours"), w = M(walk, "field.walk_hours");
        Assert.True(w > 0, "с путём из допущения пахарь ходит");
        // клиньев на пахаря = рабочие часы × цикл ÷ труд клина: без ходьбы больше ровно во столько, во сколько труд меньше
        Assert.Near((work + w) / work, M(none, Plots) / M(walk, Plots), 1e-9, "ходьба входит в труд клина");
        Assert.Near((work + w) / work, M(walk, "city.bread_only.100.summer.plowmen") / M(none, "city.bread_only.100.summer.plowmen"), 1e-9,
            "и в пахарей города на одном хлебе");
        Assert.True(M(walk, "feed.per_worker.bread_chain.summer") < M(none, "feed.per_worker.bread_chain.summer"), "хлебная цепочка кормит меньше, когда пахарь ходит");
        // первый клин: ходка на пахоту и сев и все ходки со снопами — в сутках рабочего дня;
        // рабочие часы дня — из тождества «клиньев на пахаря = часы × цикл ÷ труд клина»
        double day = M(walk, Plots) * (work + w) / M(walk, "field.cycle_days.summer");
        Assert.Near(w / day, M(walk, "start.first_bread_days.summer") - M(none, "start.first_bread_days.summer"), 1e-9,
            "первый хлеб позже ровно на ходьбу первого клина: туда на пахоту и все ходки со снопами");
    }

    [Test("11.5")]
    public static void Walk_11_5_goes_by_field_not_road()
    {
        // проверка ведущего 29.11: шаг по дороге вместо шага по полю проходил все тесты; клин — пашня, дороги на ней нет
        var r = Run();
        double path = JsonNode.Parse(Stand("assumptions"))!["field_walk_cells"]!["v"]!.GetValue<double>();
        double expect = 2 * path * (1 + M(r, "field.sheaf_trips")) / M(r, "walk.cells_per_hour");
        Assert.Near(expect, M(r, "field.walk_hours"), 1e-9, "ходьба = 2 × путь × (1 + ходки со снопами) ÷ шаг по полю в час");
    }

    [Test("11.5")]
    public static void Walk_11_5_trips_follow_sheaf_load()
    {
        var real = Run();
        var big = Run(sheafLoad: 2 * M(real, "field.net_per_plot") / M(real, "field.sheaf_trips"));
        Assert.Near(M(real, "field.sheaf_trips") / 2, M(big, "field.sheaf_trips"), 1e-9, "ноша вдвое больше — ходок со снопами вдвое меньше");
        double trip = M(real, "field.walk_hours") / (1 + M(real, "field.sheaf_trips"));
        Assert.Near((1 + M(big, "field.sheaf_trips")) * trip, M(big, "field.walk_hours"), 1e-9, "ходьба — раз на пахоту и сев плюс ходки со снопами");
        Assert.True(M(big, Plots) > M(real, Plots), "реже ходит — больше клиньев на пахаря");
    }

    [Test("11.5")]
    public static void Walk_11_5_grows_with_path()
    {
        var real = Run();
        double path = JsonNode.Parse(Stand("assumptions"))!["field_walk_cells"]!["v"]!.GetValue<double>();
        var far = Run(walkCells: 2 * path);
        Assert.Near(2 * M(real, "field.walk_hours"), M(far, "field.walk_hours"), 1e-9, "путь вдвое длиннее — ходьбы вдвое больше");
        Assert.True(M(far, Plots) < M(real, Plots), "дальше ходить — меньше клиньев на пахаря");
    }

    [Probe("В")]
    [Test("11.5")]
    public static void Walk_11_5_far_plots_break_the_plowman_claim()
    {
        var r = Run(walkCells: 60);
        Assert.Equal(Verdict.Miss, r.Findings.FirstOrDefault(f => f.Key == "В:11-plowman")?.Verdict, "клинья в 60 клетках от гумна — пахарь не ведёт 4–5 клиньев");
    }
}
