using System.Text.Json.Nodes;
using Votchina.Core.Balance;
using Votchina.Core.Maps;
using Votchina.Tools.Stand;

namespace Votchina.Tests;

/// <summary>
/// ./stand.sh maps — честность карт на зёрнах × 3 размера (механика 3.5; заявка ядра «карты, скорость, вход»). Подсадка —
/// честная карта с деревом в 5 клетках от старта (как у ядра в MapTests) и копия таблиц с недостижимым порогом честности.
/// </summary>
public static class MapsCommandTests
{
    static BalanceData B { get; } = BalanceLoader.Load(Repo.ReadBalance).Data ?? throw new InvalidOperationException("таблицы не загрузились");

    static (int Code, string Out, string Err) Maps(string root, string? dir, params string[] args)
    {
        using var o = new StringWriter();
        using var e = new StringWriter();
        int code = MapsCommand.Run(root, args, o, e, dir);
        return (code, o.ToString(), e.ToString());
    }

    [Probe("maps")]
    [Test("заявка ядра 29.11: maps — у старта дерево в 5 клетках — «мимо»")]
    public static void Maps_judge_catches_a_tree_at_the_start()
    {
        var (map, report) = MapGen.Generate(B, 3, B.Map.Size.Normal.Value.Whole32, MapsCommand.Region);
        Assert.Equal(null, MapsCommand.Judge(map, report, B), "честная карта — в норме");
        Assert.Contains("генератор назвал её нечестной", MapsCommand.Judge(map, report with { Honest = false }, B) ?? "", "признак генератора расходится с честностью — тоже «мимо»");
        int i = map.Index(map.StartX + 5, map.StartY);
        map.LandLayer[i] = (byte)Land.Forest;
        map.TreeLayer[i] = (byte)TreeKind.Spruce;
        map.Growth[i] = 100;
        string? why = MapsCommand.Judge(map, report, B);
        Assert.Contains(Honesty.Clearing, why ?? "", "дерево у старта — «мимо» со строкой честности");
        Assert.Contains("генератор назвал её честной", why!, "и сказано, что генератор её пропустил");
    }

    [Test("заявка ядра 29.11: maps — каждый размер, попытки генератора, итог и файл")]
    public static void Maps_run_reports_every_size()
    {
        string dir = Path.Combine(Path.GetTempPath(), "votchina maps " + Guid.NewGuid().ToString("N"));
        try
        {
            var r = Maps(Repo.Root, dir, "2");
            Assert.Equal(0, r.Code, r.Err + r.Out);
            foreach (var (name, cells) in CoreArgs.Sizes(B))
                Assert.Contains($"  {name} {cells}×{cells}: честных 2 из 2; попыток в среднем ", r.Out, $"размер {name}");
            Assert.Contains("итог: карт 6, нечестных 0 — в норме", r.Out, "итог");
            Assert.Equal(r.Out, File.ReadAllText(Path.Combine(dir, "maps.txt")), "итог — и в maps.txt");
        }
        finally
        {
            if (Directory.Exists(dir)) Directory.Delete(dir, recursive: true);
        }
        foreach (string[] bad in new[] { new[] { "0" }, ["x"], ["1", "2"] })
            Assert.Equal(2, Maps(Repo.Root, null, bad).Code, "плохие аргументы — 2: " + string.Join(' ', bad));
    }

    [Test("заявка ядра 29.11: maps — попытки генератора: среднее, худшее, не с первой")]
    public static void Maps_attempts_line() =>
        Assert.Equal("попыток в среднем 1,75, худшее 3, не с первой — 2", MapsCommand.Attempts([1, 2, 1, 3]), "две карты из четырёх — со второй и третьей попытки");

    [Test("заявка ядра 29.11: maps — нечестные карты — «мимо» с зерном и размером, код 1")]
    public static void Maps_says_miss_on_dishonest_maps()
    {
        string root = Path.Combine(Path.GetTempPath(), "votchina maps корень " + Guid.NewGuid().ToString("N"));
        try
        {
            Directory.CreateDirectory(Path.Combine(root, "balance"));
            foreach (string f in Directory.GetFiles(Repo.Balance, "*.json")) File.Copy(f, Path.Combine(root, "balance", Path.GetFileName(f)));
            string map = Path.Combine(root, "balance", "map.json");
            var node = JsonNode.Parse(File.ReadAllText(map))!;
            node["honest"]!["trees"]!["v"] = 1_000_000;
            File.WriteAllText(map, node.ToJsonString());
            var r = Maps(root, null, "1");
            Assert.Equal(1, r.Code, "нечестные карты — код 1: " + r.Err);
            Assert.Contains($"мимо: зерно 1, small {B.Map.Size.Small.Value.Whole32}×", r.Out, "с зерном и размером");
            Assert.Contains(Honesty.Trees, r.Out, "со строкой честности");
            Assert.Contains("итог: карт 3, нечестных 3 — мимо", r.Out, "итог");
        }
        finally
        {
            if (Directory.Exists(root)) Directory.Delete(root, recursive: true);
        }
    }

    [Test("заявка ядра 29.11: последний прогон maps — разделом в owner.md")]
    public static void Owner_report_shows_the_last_maps_run()
    {
        string root = Path.Combine(Path.GetTempPath(), "votchina maps owner " + Guid.NewGuid().ToString("N"));
        try
        {
            Directory.CreateDirectory(Path.Combine(root, "reports", "latest"));
            File.WriteAllText(Path.Combine(root, "reports", "latest", "maps.txt"), "честность карт · 30.11.2026 21:00 · проба\nитог: карт 3, нечестных 0 — в норме\n");
            Report.Write(root, Layer0.Run(Repo.Root));
            string owner = File.ReadAllText(Path.Combine(root, "reports", "latest", "owner.md"));
            Assert.Contains("## Честность карт — последний прогон", owner, "раздел есть");
            Assert.Contains("- итог: карт 3, нечестных 0 — в норме", owner, "строки прогона");
        }
        finally
        {
            if (Directory.Exists(root)) Directory.Delete(root, recursive: true);
        }
    }
}
