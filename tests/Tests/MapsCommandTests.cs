using System.Globalization;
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

    static (int Code, string Out, string Err) Maps(string root, string? dir, params string[] args) => Maps(root, dir, null, args);

    static (int Code, string Out, string Err) Maps(string root, string? dir, MapsCommand.Generator? generate, params string[] args)
    {
        using var o = new StringWriter();
        using var e = new StringWriter();
        int code = MapsCommand.Run(root, args, o, e, dir, generate);
        return (code, o.ToString(), e.ToString());
    }

    /// <summary>
    /// Подмена генератора: записывает каждый вызов (край, клеток, зерно) и отдаёт честную карту по зерну 1 — одну на край
    /// и размер, без нового счёта. size — какого размера карту отдать на заказанный (подсадка «не тот размер»).
    /// </summary>
    internal static MapsCommand.Generator Recording(List<(string Region, int Cells, ulong Seed)> calls, Func<int, int>? size = null)
    {
        var made = new Dictionary<(string, int), (MapData, MapReport)>();
        return (b, seed, cells, region) =>
        {
            calls.Add((region, cells, seed));
            int real = size?.Invoke(cells) ?? cells;
            if (!made.TryGetValue((region, real), out var m)) made[(region, real)] = m = MapGen.Generate(b, 1, real, region);
            return m;
        };
    }

    /// <summary>Временный корень с копией balance/; patch правит таблицы по имени файла.</summary>
    /// <summary>Временный корень с копией balance/ и stand/; patch правит таблицы по имени файла, checks — stand/checks.json.</summary>
    static void WithTables(Action<string, JsonNode> patch, Action<string> act, Action<JsonNode>? checks = null)
    {
        string root = Path.Combine(Path.GetTempPath(), "votchina maps корень " + Guid.NewGuid().ToString("N"));
        try
        {
            Directory.CreateDirectory(Path.Combine(root, "balance"));
            Directory.CreateDirectory(Path.Combine(root, "stand"));
            foreach (string f in Directory.GetFiles(Repo.Balance, "*.json"))
            {
                var node = JsonNode.Parse(File.ReadAllText(f))!;
                patch(Path.GetFileNameWithoutExtension(f), node);
                File.WriteAllText(Path.Combine(root, "balance", Path.GetFileName(f)), node.ToJsonString());
            }
            foreach (string f in Directory.GetFiles(Path.Combine(Repo.Root, "stand"), "*.json"))
            {
                var node = JsonNode.Parse(File.ReadAllText(f))!;
                if (Path.GetFileName(f) == "checks.json") checks?.Invoke(node);
                File.WriteAllText(Path.Combine(root, "stand", Path.GetFileName(f)), node.ToJsonString());
            }
            act(root);
        }
        finally
        {
            if (Directory.Exists(root)) Directory.Delete(root, recursive: true);
        }
    }

    [Probe("maps")]
    [Test("заявка ядра 29.11: maps — у старта дерево в 5 клетках — «мимо»")]
    public static void Maps_judge_catches_a_tree_at_the_start()
    {
        var (map, report) = MapGen.Generate(B, 3, B.Map.Size.Normal.Value.Whole32, B.Regions.Regions[0].Id);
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
            Assert.Contains("итог: карт 6, нечестных 0, не с первой 0 — в норме", r.Out, "итог");
            Assert.Contains($"в норме (проба, не {MapsCommand.Promise} зёрен)", r.Out, "зёрен меньше обещанных 3.5 — проба, а не обещание");
            Assert.Equal(r.Out, File.ReadAllText(Path.Combine(dir, "maps.txt")), "итог — и в maps.txt");
        }
        finally
        {
            if (Directory.Exists(dir)) Directory.Delete(dir, recursive: true);
        }
        foreach (string[] bad in new[] { new[] { "0" }, ["x"], ["1", "2"] })
            Assert.Equal(2, Maps(Repo.Root, null, bad).Code, "плохие аргументы — 2: " + string.Join(' ', bad));
    }

    [Test("проверка 30.11: maps — «проба» только когда зёрен меньше обещанных; ровно обещанные и больше — не проба")]
    public static void Maps_probe_is_fewer_seeds_than_promised()
    {
        Assert.Equal(1000, MapsCommand.Promise, "механика 3.5: «проверка — на 1000 зёрен по трём размерам»");
        var gen = Recording([]); // одна подмена на весь тест: карта на край и размер строится один раз
        string Total(int promise, params string[] args)
        {
            using var o = new StringWriter();
            using var e = new StringWriter();
            int code = MapsCommand.Run(Repo.Root, args, o, e, null, gen, promise);
            Assert.Equal(0, code, e + o.ToString());
            return o.ToString().Split('\n').Single(l => l.StartsWith("итог: ", StringComparison.Ordinal));
        }
        Assert.Contains("в норме (проба, не 3 зерна)", Total(3, "2"), "зёрен меньше обещанных — проба, с числом обещанных");
        foreach (string[] full in new[] { Array.Empty<string>(), ["3"], ["4"] })
        {
            string t = Total(3, full);
            Assert.False(t.Contains("проба", StringComparison.Ordinal), $"по умолчанию, ровно обещанные и больше — не проба ({string.Join(' ', full)}): {t}");
        }
    }

    [Test("заявка ядра 29.11: maps — попытки генератора: среднее, худшее, не с первой")]
    public static void Maps_attempts_line() =>
        Assert.Equal("попыток в среднем 1,75, худшее 3, не с первой — 2", MapsCommand.Attempts([1, 2, 1, 3]), "две карты из четырёх — со второй и третьей попытки");

    [Test("заявка ядра 29.11: maps — нечестные карты — «мимо» с зерном и размером, код 1")]
    public static void Maps_says_miss_on_dishonest_maps() => WithTables(
        (name, node) => { if (name == "map") node["honest"]!["trees"]!["v"] = 1_000_000; },
        root =>
        {
            var r = Maps(root, null, "1");
            Assert.Equal(1, r.Code, "нечестные карты — код 1: " + r.Err);
            Assert.Contains($"мимо: зерно 1, small {B.Map.Size.Small.Value.Whole32}×", r.Out, "с зерном и размером");
            Assert.Contains(Honesty.Trees, r.Out, "со строкой честности");
            Assert.Contains($"попыток в среднем {MapGen.MaxAttempts}, худшее {MapGen.MaxAttempts}, не с первой — 1", r.Out,
                "строка попыток: генератор истратил все попытки (проверка 30.11 — строку не держал ни один тест)");
            Assert.Contains("итог: карт 3, нечестных 3, не с первой 0 — мимо", r.Out, "итог");
        });

    [Probe("maps")]
    [Test("проверка 30.11: maps — карта не того размера, что заказан, — «мимо»")]
    public static void Maps_checks_the_map_size()
    {
        int small = B.Map.Size.Small.Value.Whole32;
        var r = Maps(Repo.Root, null, Recording([], _ => small), "1");
        Assert.Equal(1, r.Code, r.Out);
        foreach (var (name, cells) in CoreArgs.Sizes(B).Where(s => s.Cells != small))
            Assert.Contains($"мимо: зерно 1, {name} {cells}×{cells}: карта {small}×{small}, а заказан размер {cells}×{cells}", r.Out, $"размер {name}: подписи верные, карта — малая");
        Assert.Contains($"итог: карт {CoreArgs.Sizes(B).Count}, нечестных {CoreArgs.Sizes(B).Count - 1}, не с первой 0 — мимо", r.Out, "итог");
    }

    [Probe("maps")]
    [Test("проверка 30.11: maps — проверено каждое зерно каждого размера; «в норме» — только когда честных столько же, сколько зёрен")]
    public static void Maps_checks_every_seed()
    {
        const int n = 14;
        var calls = new List<(string Region, int Cells, ulong Seed)>();
        var r = Maps(Repo.Root, null, Recording(calls), n.ToString(CultureInfo.InvariantCulture));
        Assert.Equal(0, r.Code, r.Out);
        foreach (var (name, cells) in CoreArgs.Sizes(B))
        {
            Assert.Equal(string.Join(" ", Enumerable.Range(1, n)), string.Join(" ", calls.Where(c => c.Cells == cells).Select(c => c.Seed)),
                $"{name}: зёрна 1…{n} по порядку, ни одно не пропущено");
            Assert.Contains($"  {name} {cells}×{cells}: честных {n} из {n}; ", r.Out, $"{name}: честных столько же, сколько зёрен");
        }
        Assert.Contains($"итог: карт {n * CoreArgs.Sizes(B).Count}, нечестных 0, не с первой 0 — в норме", r.Out, "итог — по проверенным картам");
    }

    [Probe("maps")]
    [Test("проверка 30.11: на одном размере и честные карты, и нечестная — «мимо», а не «в норме»")]
    public static void Maps_mixed_size_is_a_miss()
    {
        int small = B.Map.Size.Small.Value.Whole32;
        var honest = Recording([]);
        MapsCommand.Generator gen = (b, seed, cells, region) =>
        {
            var (map, report) = honest(b, seed, cells, region);
            return seed == 2 && cells == small ? (map, report with { Honest = false }) : (map, report);
        };
        var r = Maps(Repo.Root, null, gen, "3");
        Assert.Equal(1, r.Code, r.Out);
        Assert.Contains($"  small {small}×{small}: честных 2 из 3; ", r.Out, "на малом — две честные из трёх");
        Assert.Contains($"итог: карт {3 * CoreArgs.Sizes(B).Count}, нечестных 1, не с первой 0 — мимо", r.Out, "одна нечестная среди честных — «мимо»");
    }

    [Probe("maps")]
    [Test("проверка 30.11: в regions.json нет краёв — не «в норме» без единой карты")]
    public static void Maps_without_regions_is_not_fine() => WithTables(
        (name, node) => { if (name == "regions") node["regions"] = new JsonArray(); },
        root =>
        {
            var r = Maps(root, null, Recording([]), "1");
            Assert.True(r.Code != 0, "код не 0: " + r.Err + r.Out);
            Assert.False(r.Out.Contains("в норме", StringComparison.Ordinal), "«в норме» без единой карты — нет: " + r.Out);
            Assert.True(r.Err.Contains("нет краёв", StringComparison.Ordinal) || r.Err.Contains("regions", StringComparison.Ordinal), "сказано, что не так: " + r.Err);
        });

    /// <summary>Подмена генератора: честная карта по зерну 1 малого размера — со второй попытки; остальные — с первой.</summary>
    static MapsCommand.Generator SecondAttempt()
    {
        var honest = Recording([]);
        int small = B.Map.Size.Small.Value.Whole32;
        return (b, seed, cells, region) =>
        {
            var (map, report) = honest(b, seed, cells, region);
            return seed == 1 && cells == small ? (map, report with { Attempts = 2, Repairs = ["попытка 1 не честна: проба-повтор", .. report.Repairs] }) : (map, report);
        };
    }

    [Probe("maps")]
    [Test("судья 30.11: карта честна не с первой попытки — уровень maps:retry из stand/checks.json; «мимо» — код 1")]
    public static void Maps_retry_level_comes_from_the_file()
    {
        int small = B.Map.Size.Small.Value.Whole32;
        foreach (var (level, code, word) in new[] { ("мимо", 1, "мимо"), ("на грани", 0, "на грани"), ("справочно", 0, "в норме") })
            WithTables((_, _) => { }, root =>
            {
                var r = Maps(root, null, SecondAttempt(), "1");
                Assert.Equal(code, r.Code, $"уровень «{level}»: " + r.Err + r.Out);
                Assert.Contains($", не с первой 1 — {word}", r.Out, $"уровень «{level}» — вердикт итога");
                Assert.Contains($"  не с первой: зерно 1, small {small}×{small}: честна с 2-й попытки; первая: проба-повтор", r.Out, "зерно с повтором — строкой, с тем, что не сошлось");
            }, checks => checks["levels"]!["maps:retry"] = level);
        WithTables((_, _) => { }, root =>
        {
            var r = Maps(root, null, Recording([]), "1");
            Assert.Equal(0, r.Code, "все с первой попытки — тишина: " + r.Out);
            Assert.Contains(", не с первой 0 — в норме", r.Out, "итог");
        }, checks => checks["levels"]!["maps:retry"] = "мимо");
        WithTables((_, _) => { }, root =>
        {
            var r = Maps(root, null, Recording([]), "1");
            Assert.Equal(2, r.Code, "ключа нет — команда не судит наугад");
            Assert.Contains("maps:retry", r.Err, "сказано, чего нет: " + r.Err);
        }, checks => checks["levels"]!.AsObject().Remove("maps:retry"));
    }

    [Test("проверка 30.11: maps — каждый край из regions.json, второй не пропускается молча")]
    public static void Maps_runs_every_region() => WithTables(
        (name, node) =>
        {
            if (name != "regions") return;
            var south = node["regions"]![0]!.DeepClone();
            south["id"] = "south";
            south["name"] = "край-проба";
            node["regions"]!.AsArray().Add(south);
        },
        root =>
        {
            var calls = new List<(string Region, int Cells, ulong Seed)>();
            var r = Maps(root, null, Recording(calls), "1");
            Assert.Equal(0, r.Code, r.Err + r.Out);
            string first = B.Regions.Regions[0].Id;
            Assert.Contains($"края {first}, south", r.Out, "в шапке — оба края");
            foreach (string region in new[] { first, "south" })
                foreach (var (name, cells) in CoreArgs.Sizes(B))
                {
                    Assert.True(calls.Contains((region, cells, 1UL)), $"{region}, {name}: карта заказана");
                    Assert.Contains($"  {region}, {name} {cells}×{cells}: честных 1 из 1; ", r.Out, $"строка {region}, {name}");
                }
            Assert.Contains($"итог: карт {2 * CoreArgs.Sizes(B).Count}, нечестных 0", r.Out, "итог — по обоим краям");
        });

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
