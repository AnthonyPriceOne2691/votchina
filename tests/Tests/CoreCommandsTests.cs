using Votchina.Core;
using Votchina.Core.Balance;
using Votchina.Core.Maps;
using Votchina.Core.Sim;
using Votchina.Tools.Stand;

namespace Votchina.Tests;

/// <summary>
/// Команды ядра у стенда (заявка ядра «карты, скорость, вход»): play — вход ботов и агентов, speed — замер скорости.
/// Тест держит устройство: те же зерно, размер, сезон и команды — та же партия, что у ядра напрямую; файл и вход — одни
/// строки «строка N…» и один хэш; ответ на каждую строку входа — с рамкой; плохие аргументы и таблицы — код 2. speed
/// говорит «мимо» только про нечестную карту — у этого подсадка (временная копия таблиц с недостижимым порогом).
/// </summary>
public static class CoreCommandsTests
{
    const string Script = "# проба\nwait 2h\ncheat give log 10\nbuild house 30 31\nwait 1d\n";

    static BalanceData B { get; } = BalanceLoader.Load(Repo.ReadBalance).Data ?? throw new InvalidOperationException("таблицы не загрузились");

    static (int Code, string Out, string Err) Play(string[] args, string input = "")
    {
        using var o = new StringWriter();
        using var e = new StringWriter();
        int code = PlayCommand.Run(Repo.Root, args, new StringReader(input), o, e);
        return (code, o.ToString(), e.ToString());
    }

    static int Count(string text, string part) => (text.Length - text.Replace(part, "", StringComparison.Ordinal).Length) / part.Length;

    static void InTemp(string text, Action<string> act)
    {
        string file = Path.Combine(Path.GetTempPath(), "votchina play " + Guid.NewGuid().ToString("N") + ".txt");
        File.WriteAllText(file, text);
        try { act(file); }
        finally { File.Delete(file); }
    }

    [Test("заявка ядра 29.11: play — та же партия, что у ядра напрямую; файл и вход — один хэш")]
    public static void Play_is_the_core_game() => InTemp(Script, file =>
    {
        var g = Game.New(B, new Settings(7, B.Map.Size.Small.Value.Whole32, Season.Summer));
        var want = CommandScript.Run(g, Script);
        var r = Play(["7", "small", "summer", file]);
        Assert.Equal(0, r.Code, r.Err);
        Assert.True(r.Out.TrimEnd().EndsWith($"хэш: {want.Hash}", StringComparison.Ordinal), "в конце — хэш ядра с теми же зерном, размером, сезоном и командами: " + r.Out);
        Assert.Contains(g.Observe().ToText(), r.Out, "сводка — как у ядра");
        Assert.Contains("строка 3, тик ", r.Out, "итог команды — с номером строки и тиком");
        Assert.Equal(1, Count(r.Out, "\nлюди: "), "с файлом — одна сводка, в конце");

        var stdin = Play(["7", "small", "лето"], Script);
        Assert.Equal(0, stdin.Code, stdin.Err);
        Assert.True(stdin.Out.TrimEnd().EndsWith($"хэш: {want.Hash}", StringComparison.Ordinal), "со входа построчно — та же партия: " + stdin.Out);
        Assert.Equal(4, Count(stdin.Out, "\nлюди: "), "со входа — сводка после каждой из четырёх команд, заметка не в счёт");
        Assert.Contains("строка 3, тик ", stdin.Out, "номер — строки входа");

        var other = Play(["8", "small", "summer", file]);
        Assert.False(other.Out.Contains($"хэш: {want.Hash}", StringComparison.Ordinal), "другое зерно — другая партия");
    });

    [Test("заявка ядра 29.11: play со входа — ошибка в строке не роняет партию")]
    public static void Play_line_error_keeps_the_game()
    {
        var r = Play(["1"], "wait x\ncheat give log 5\n@0 cheat give log 1\n");
        Assert.Equal(0, r.Code, r.Err);
        Assert.Contains("строка 1: wait <число>[h|d], а не «x»", r.Out, "ошибка — с номером строки входа, без второго «строка 1»");
        Assert.Contains($"строка 2, тик {Game.New(B, new Settings(1, B.Map.Size.Normal.Value.Whole32, Season.Spring)).W.Tick}: cheat give log 5 → ок: ", r.Out,
            "следующая строка пошла — с начала партии, по умолчанию обычная карта и весна");
        Assert.Contains("строка 3: тик 0 уже прошёл", r.Out, "время назад — тоже строкой, с номером строки входа");
        Assert.Contains("хэш: ", r.Out, "в конце — хэш");
    }

    [Test("заявка ядра 29.11: play — плохие аргументы и файл — отказ с кодом 2")]
    public static void Play_refuses_bad_input()
    {
        foreach (var (args, why) in new (string[], string)[]
                 {
                     ([], "play <зерно>"),
                     (["семь"], "play <зерно>"),
                     (["1", "huge"], "нет размера карты «huge»"),
                     (["1", "small", "осенью"], "нет сезона «осенью»"),
                     (["1", "small", "spring", "нет-такого-файла.txt"], "нет файла команд нет-такого-файла.txt"),
                     (["1", "small", "spring", "docs"], "файл команд docs — папка, а не файл"),
                     (["1", "small", "spring", "a", "b"], "play <зерно>"),
                 })
        {
            var r = Play(args);
            Assert.Equal(2, r.Code, string.Join(' ', args));
            Assert.Contains(why, r.Err, string.Join(' ', args));
        }
        InTemp("wait 1h\n@0 cheat give log 1\n", file =>
        {
            var r = Play(["1", "small", "spring", file]);
            Assert.Equal(2, r.Code, "время назад в файле — отказ");
            Assert.Contains("строка 2: тик 0 уже прошёл", r.Err, "с номером строки файла");
        });
    }

    [Test("заявка ядра 29.11: speed — замер на каждом размере карты, итог и в файл")]
    public static void Speed_measures_every_size()
    {
        string dir = Path.Combine(Path.GetTempPath(), "votchina speed " + Guid.NewGuid().ToString("N"));
        try
        {
            using var o = new StringWriter();
            using var e = new StringWriter();
            Assert.Equal(0, SpeedCommand.Run(Repo.Root, ["1", "1"], o, e, dir), e.ToString());
            string text = o.ToString();
            Assert.Contains("1 карта × 1 сутки на размер, одна нить", text, "что мерили");
            foreach (var (name, cells) in CoreArgs.Sizes(B))
                Assert.Contains($"  {name} {cells}×{cells}: ", text, $"размер {name}");
            Assert.Equal(3, Count(text, "тиков в секунду"), "по строке на размер");
            Assert.Equal(text, File.ReadAllText(Path.Combine(dir, "speed.txt")), "итог — и в speed.txt");
        }
        finally
        {
            if (Directory.Exists(dir)) Directory.Delete(dir, recursive: true);
        }
        foreach (string[] bad in new[] { new[] { "0" }, ["x"], ["1", "-1"], ["1", "1", "0"], ["1", "1", "1", "1"] })
        {
            using var e = new StringWriter();
            Assert.Equal(2, SpeedCommand.Run(Repo.Root, bad, TextWriter.Null, e, null), string.Join(' ', bad));
            Assert.Contains("./stand.sh speed", e.ToString(), "подсказка, как звать");
        }
    }

    /// <summary>Временный корень: копия balance/ и плана; patch портит её, как нужно подсадке.</summary>
    static void InRoot(Action<string> patch, Action<string> act)
    {
        string root = Path.Combine(Path.GetTempPath(), "votchina корень " + Guid.NewGuid().ToString("N"));
        try
        {
            Directory.CreateDirectory(Path.Combine(root, "balance"));
            foreach (string f in Directory.GetFiles(Repo.Balance, "*.json")) File.Copy(f, Path.Combine(root, "balance", Path.GetFileName(f)));
            Directory.CreateDirectory(Path.Combine(root, "docs"));
            File.Copy(Path.Combine(Repo.Root, "docs", "план.md"), Path.Combine(root, "docs", "план.md"));
            patch(root);
            act(root);
        }
        finally
        {
            if (Directory.Exists(root)) Directory.Delete(root, recursive: true);
        }
    }

    static (int Code, string Out, string Err) Speed(string root, params string[] args)
    {
        using var o = new StringWriter();
        using var e = new StringWriter();
        int code = SpeedCommand.Run(root, args, o, e, null);
        return (code, o.ToString(), e.ToString());
    }

    [Test("проверка 30.11: play со входа — ответ на каждую строку, в конце ответа рамка")]
    public static void Play_answers_every_line()
    {
        var r = Play(["1"], "# начало\nwait 1h\n\n   \n# ещё\ncheat give log 1\n");
        Assert.Equal(0, r.Code, r.Err);
        Assert.True(r.Out.StartsWith($"партия: зерно 1, карта normal {B.Map.Size.Normal.Value.Whole32}×", StringComparison.Ordinal), "stdout начинается шапкой, по умолчанию обычная карта: " + r.Out.Split('\n')[0]);
        Assert.Contains("весна", r.Out.Split('\n')[0], "по умолчанию — весна");
        var lines = r.Out.Split('\n').Where(l => l.StartsWith("строка ", StringComparison.Ordinal)).ToList();
        Assert.Equal(6, lines.Count, "ответ на каждую из шести строк: " + string.Join(" | ", lines));
        Assert.Equal("строка 1: заметка", lines[0], "заметка");
        Assert.True(lines[1].StartsWith("строка 2: wait 1h → тик ", StringComparison.Ordinal), lines[1]);
        Assert.Equal("строка 3: пусто", lines[2], "пустая строка");
        Assert.Equal("строка 4: пусто", lines[3], "строка из пробелов");
        Assert.Equal("строка 5: заметка", lines[4], "номер после пустых — свой");
        Assert.True(lines[5].StartsWith("строка 6, тик ", StringComparison.Ordinal) && lines[5].Contains("cheat give log 1 → ок", StringComparison.Ordinal), lines[5]);
        var all = r.Out.Split('\n').ToList();
        foreach (string l in lines)
        {
            int at = all.IndexOf(l);
            int frame = all.FindIndex(at, x => x == PlayCommand.Frame);
            int next = all.FindIndex(at + 1, x => x.StartsWith("строка ", StringComparison.Ordinal));
            Assert.True(frame > at && (next < 0 || frame < next), $"«{l}» — ответ кончается рамкой до следующей строки");
        }
        Assert.Equal(6, Count(r.Out, PlayCommand.Frame), "рамка — по одной на строку входа");
        Assert.True(r.Out.TrimEnd().Split('\n')[^1].StartsWith("хэш: ", StringComparison.Ordinal), "после конца входа — хэш");
        Assert.Contains(PlayCommand.Frame, PlayCommand.Usage, "протокол описан в подсказке");
    }

    [Test("проверка 30.11: play — файл и вход дают одни и те же строки «строка N…»")]
    public static void Play_file_and_input_give_the_same_lines()
    {
        const string text = "# проба\nwait 2h\n\ncheat give log 10\n# между\nbuild house 30 31\nwait 1d\n";
        InTemp(text, file =>
        {
            static List<string> Lines(string output) => output.Split('\n').Where(l => l.StartsWith("строка ", StringComparison.Ordinal)).ToList();
            var fromFile = Play(["3", "small", "winter", file]);
            var fromInput = Play(["3", "small", "winter"], text);
            Assert.Equal(0, fromFile.Code, fromFile.Err);
            Assert.Equal(7, Lines(fromFile.Out).Count, "семь строк файла — семь ответов: " + fromFile.Out);
            Assert.Equal(string.Join("\n", Lines(fromFile.Out)), string.Join("\n", Lines(fromInput.Out)), "те же строки, в том же порядке");
        });
    }

    [Test("проверка 30.11: размеры карт — из таблицы map.json")]
    public static void Core_sizes_are_the_tables()
    {
        Assert.Equal(B.Map.Size.Small.Value.Whole32, CoreArgs.Size(B, "small"), "small");
        Assert.Equal(B.Map.Size.Normal.Value.Whole32, CoreArgs.Size(B, "normal"), "normal");
        Assert.Equal(B.Map.Size.War.Value.Whole32, CoreArgs.Size(B, "war"), "war");
        Assert.Equal(0, CoreArgs.Size(B, "huge"), "нет такого — 0");
    }

    [Test("проверка 30.11: speed — сутки и повторы как заданы, порог — строкой из плана")]
    public static void Speed_takes_days_repeats_and_the_plan_line()
    {
        var r = Speed(Repo.Root, "1", "2", "1");
        Assert.Equal(0, r.Code, r.Err);
        Assert.Contains("1 карта × 2 суток на размер, одна нить, лучшее из 1 повтора", r.Out, "несимметричные карты и сутки, один повтор");
        Assert.Contains("порог плана: ", r.Out, "строка порога");
        Assert.Contains("(план, «Скорость ядра», этапы ", r.Out, "строка найдена в плане, а не вписана в код");
        InRoot(root => File.WriteAllText(Path.Combine(root, "docs", "план.md"), "# план без таблицы\n"), root =>
            Assert.Contains("порог плана: не найден", Speed(root, "1", "1", "1").Out, "нет строки в плане — так и сказано"));
    }

    [Test("проверка 30.11: speed берёт лучший повтор — наименьшее общее время")]
    public static void Speed_takes_the_best_repeat()
    {
        static SpeedCommand.Sample S(double gen, double run) => new(TimeSpan.FromSeconds(gen), TimeSpan.FromSeconds(run), 100);
        var best = SpeedCommand.Best([S(0.3, 0.3), S(0.1, 0.2), S(0.2, 0.4)]);
        Assert.Equal(TimeSpan.FromSeconds(0.3), best.Gen + best.Run, "из 0,6, 0,3 и 0,6 с — 0,3");
        Assert.Equal(TimeSpan.FromSeconds(0.1), SpeedCommand.Best([S(0.3, 0.05), S(0.1, 0.1)]).Gen, "по общему времени (0,35 и 0,2 с), а не по одному ходу (0,05 и 0,1 с)");
    }

    [Test("проверка 30.11: битые таблицы — play и speed отказывают с кодом 2")]
    public static void Broken_tables_refuse_play_and_speed() => InRoot(
        root => File.WriteAllText(Path.Combine(root, "balance", "buildings.json"), "{"),
        root =>
        {
            using var e = new StringWriter();
            Assert.Equal(2, PlayCommand.Run(root, ["1"], new StringReader(""), TextWriter.Null, e), "play");
            Assert.Contains("buildings.json", e.ToString(), "сказано, какой файл");
            var s = Speed(root, "1", "1", "1");
            Assert.Equal(2, s.Code, "speed");
            Assert.Contains("buildings.json", s.Err, "сказано, какой файл");
        });

    [Probe("speed")]
    [Test("проверка 30.11: нечестная карта в замере — «мимо» и код 1, а не тихий пропуск")]
    public static void Speed_says_miss_on_a_dishonest_map() => InRoot(
        root =>
        {
            string map = Path.Combine(root, "balance", "map.json");
            var node = System.Text.Json.Nodes.JsonNode.Parse(File.ReadAllText(map))!;
            node["honest"]!["trees"]!["v"] = 1_000_000; // столько деревьев рядом со стартом не бывает
            File.WriteAllText(map, node.ToJsonString());
        },
        root =>
        {
            var s = Speed(root, "1", "1", "1");
            Assert.Equal(1, s.Code, "нечестная карта — код 1: " + s.Err);
            Assert.Contains("мимо: карта по зерну 1, ", s.Out, "с зерном и размером");
            Assert.Contains($"; нечестных карт {CoreArgs.Sizes(B).Count} — мимо", s.Out, "итог — «мимо»: строка для шапки сводки (проверка 30.11)");
            using var e = new StringWriter();
            Assert.Equal(2, PlayCommand.Run(root, ["1"], new StringReader(""), TextWriter.Null, e), "партия на нечестной карте не начинается");
            Assert.Contains("партия не началась: карта по зерну 1", e.ToString(), "сказано почему");
        });

    [Test("проверка 30.11: последний замер скорости — строками в owner.md")]
    public static void Owner_report_shows_the_last_speed_run() => InRoot(
        root =>
        {
            Directory.CreateDirectory(Path.Combine(root, "reports", "latest"));
            File.WriteAllText(Path.Combine(root, "reports", "latest", "speed.txt"), "скорость ядра · 30.11.2026 20:00 · проба\n  small 64×64: 0,25 с\n");
        },
        root =>
        {
            Report.Write(root, Layer0.Run(Repo.Root));
            string owner = File.ReadAllText(Path.Combine(root, "reports", "latest", "owner.md"));
            Assert.Contains("## Скорость ядра — последний замер", owner, "раздел есть");
            Assert.Contains("- скорость ядра · 30.11.2026 20:00 · проба", owner, "шапка замера с датой");
            Assert.Contains("- small 64×64: 0,25 с", owner, "строки размеров");
        });

    [Test("проверка 30.11: speed — повторов и карт с сутками столько, сколько задано (подмена замера)")]
    public static void Speed_repeats_and_arguments_reach_the_measure()
    {
        var calls = new List<(int Cells, int Maps, int Days)>();
        using var o = new StringWriter();
        int code = SpeedCommand.Run(Repo.Root, ["2", "5", "3"], o, TextWriter.Null, null, (b, cells, maps, days, _) =>
        {
            calls.Add((cells, maps, days));
            return new SpeedCommand.Sample(TimeSpan.FromSeconds(1), TimeSpan.FromSeconds(1), 10);
        });
        Assert.Equal(0, code, o.ToString());
        Assert.Equal(9, calls.Count, "три размера × три повтора");
        Assert.True(calls.All(c => c.Maps == 2 && c.Days == 5), "карты 2 и сутки 5 — не переставлены: " + string.Join(", ", calls.Distinct()));
        Assert.Equal(3, calls.Select(c => c.Cells).Distinct().Count(), "все три размера");
        Assert.Contains("2 карты × 5 суток на размер, одна нить, лучшее из 3 повторов", o.ToString(), "шапка — как было сделано");
        Assert.Contains("итог: " + string.Join(", ", CoreArgs.Sizes(B).Select(s => $"{s.Name} 2 с")) + "; 2 карты × 5 суток, лучшее из 3 — проба, не 50 × 30 × 3; карты честные", o.ToString(),
            "итог — время лучшего повтора по размерам и нечестные карты: строка для шапки сводки (проверка 30.11)");
    }

    [Test("проверка 30.11: speed — «проба», когда меньше пробы плана хоть одно: карт, суток или повторов; ровно план и больше — не проба")]
    public static void Speed_probe_is_any_count_below_the_plan()
    {
        static string Total(params string[] args)
        {
            using var o = new StringWriter();
            int code = SpeedCommand.Run(Repo.Root, args, o, TextWriter.Null, null,
                (b, cells, maps, days, _) => new SpeedCommand.Sample(TimeSpan.FromSeconds(1), TimeSpan.FromSeconds(1), 10));
            Assert.Equal(0, code, string.Join(' ', args) + ": " + o);
            return o.ToString().Split('\n').Single(l => l.StartsWith("итог: ", StringComparison.Ordinal));
        }
        const int M = SpeedCommand.Maps, D = SpeedCommand.Days, R = SpeedCommand.Repeats;
        foreach (string[] below in new[] { new[] { $"{M - 1}", $"{D}", $"{R}" }, [$"{M}", $"{D - 1}", $"{R}"], [$"{M}", $"{D}", $"{R - 1}"] })
            Assert.Contains($" — проба, не {M} × {D} × {R};", Total(below), "меньше плана хоть одно — проба: " + string.Join(' ', below));
        foreach (string[] full in new[] { Array.Empty<string>(), [$"{M}", $"{D}", $"{R}"], [$"{M + 1}", $"{D + 1}", $"{R + 1}"] })
        {
            string t = Total(full);
            Assert.False(t.Contains("проба", StringComparison.Ordinal), $"по умолчанию, ровно план и больше — не проба ({string.Join(' ', full)}): {t}");
        }
    }

    [Test("проверка 30.11: speed — порог из строки плана: столбцы этапов и порога не путаются")]
    public static void Speed_plan_line_columns() => InRoot(
        root => File.WriteAllText(Path.Combine(root, "docs", "план.md"), "| Проба | Этапы | Порог |\n|---|---|---|\n| Скорость ядра | ЭТАП | ПОРОГ |\n"),
        root => Assert.Contains("порог плана: ПОРОГ (план, «Скорость ядра», этапы ЭТАП)", Speed(root, "1", "1", "1").Out, "столбцы — по местам"));

    [Test("проверка 30.11: speed — карты и сутки внутри замера не переставлены")]
    public static void Speed_measure_counts_maps_and_days()
    {
        int day = Game.New(B, new Settings(1, B.Map.Size.Small.Value.Whole32, Season.Spring)).Clock.DayTicks;
        var none = new List<string>();
        Assert.Equal(2L * 3 * day, SpeedCommand.Measure(B, B.Map.Size.Small.Value.Whole32, 2, 3, none).Ticks, "тиков — карты × сутки × тики суток");
        InRoot(
            root =>
            {
                string map = Path.Combine(root, "balance", "map.json");
                var node = System.Text.Json.Nodes.JsonNode.Parse(File.ReadAllText(map))!;
                node["honest"]!["trees"]!["v"] = 1_000_000;
                File.WriteAllText(map, node.ToJsonString());
            },
            root =>
            {
                var b = BalanceLoader.Load(n => File.ReadAllText(Path.Combine(root, "balance", n + ".json"))).Data!;
                var three = new List<string>();
                SpeedCommand.Measure(b, b.Map.Size.Small.Value.Whole32, 3, 1, three);
                Assert.Equal(3, three.Count, "карт — 3 (зёрна 1…3), а не столько, сколько суток: " + string.Join(" | ", three));
            });
    }

    /// <summary>Подменный закон снимка: «мимо» на вызове номер at (с 1), дальше молчит; calls — сколько раз звали.</summary>
    static PlayCommand.SnapshotLaws BreaksOn(int at, List<int> calls) => g =>
    {
        calls.Add(calls.Count + 1);
        return calls.Count == at ? [new Finding(EntryLaw.Check, $"{EntryLaw.Check}:проба", Verdict.Miss, EntryLaw.Stage, "подсаженное нарушение", "")] : [];
    };

    /// <summary>
    /// Подменный закон, что смотрит на мир: «мимо», пока с начала партии прошло от from до to часов (to не входит); в находке —
    /// час снимка. Закон, позванный до команды строки или до прогона файла, видит другой час (проверка 30.11: BreaksOn на мир
    /// не смотрел, и порчи порядка вызова выживали).
    /// </summary>
    static PlayCommand.SnapshotLaws Hours(Func<long> start, int from, int to) => g =>
    {
        long h = (g.W.Tick - start()) / g.Clock.HourTicks;
        return h >= from && h < to ? [new Finding(EntryLaw.Check, $"{EntryLaw.Check}:проба", Verdict.Miss, EntryLaw.Stage, $"подсаженное нарушение на часе {h}", "")] : [];
    };

    /// <summary>play с законом <see cref="Hours"/>: со входа или из файла (file).</summary>
    static (int Code, string Out, string Err) PlayHours(int from, int to, string input, string? file = null)
    {
        long start = 0;
        using var o = new StringWriter();
        using var e = new StringWriter();
        string[] args = file is null ? ["1", "small"] : ["1", "small", "spring", file];
        int code = PlayCommand.Run(Repo.Root, args, new StringReader(input), o, e, Hours(() => start, from, to), g => start = g.W.Tick);
        return (code, o.ToString(), e.ToString());
    }

    /// <summary>Ответы на строки входа: кусок вывода до рамки своей строки (у первого — ещё шапка партии).</summary>
    static string[] Answers(string output) => output.Split(PlayCommand.Frame + "\n");

    [Test("ведущий 30.11: закон 15 в play — после каждой строки входа; нарушение — строкой в ответе и код 1")]
    public static void Play_checks_the_snapshot_law_after_each_line()
    {
        var calls = new List<int>();
        using var o = new StringWriter();
        int code = PlayCommand.Run(Repo.Root, ["1", "small"], new StringReader("wait 1h\n# заметка\nwait 1h\nwait 1h\n"), o, TextWriter.Null, BreaksOn(2, calls));
        string text = o.ToString();
        Assert.Equal(3, calls.Count, "закон звали после каждой строки с командой — трёх, заметка не в счёт");
        Assert.Equal(1, Count(text, "закон 15 нарушен"), "одно нарушение — одна строка: " + text);
        Assert.Equal(4, Count(text, PlayCommand.Frame), "ответ на каждую строку по-прежнему кончается рамкой");
        // проверка 30.11: тест сверял только с последней рамкой, и порча «нарушение после рамки» выживала
        Assert.Contains("строка 3: закон 15 нарушен — подсаженное нарушение", Answers(text)[2],
            "нарушение — в ответе своей строки, до её рамки (вторая команда — третья строка): " + text);
        Assert.Contains("законы снимка нарушены — ошибка ядра, код 1", text, "в конце сказано");
        Assert.Equal(1, code, "код 1");
        var quiet = Play(["1", "small"], "wait 1h\nwait 1h\n");
        Assert.Equal(0, quiet.Code, "настоящий закон на честной партии молчит: " + quiet.Out);
        Assert.False(quiet.Out.Contains("нарушен", StringComparison.Ordinal), "и строк нарушений нет");
    }

    [Test("проверка 30.11: закон 15 в play — на снимке после команды строки, не до неё")]
    public static void Play_judges_the_snapshot_after_the_command()
    {
        var r = PlayHours(2, 1000, "wait 1h\nwait 1h\nwait 1h\n");
        var a = Answers(r.Out);
        Assert.False(a[0].Contains("нарушен", StringComparison.Ordinal), "после первой строки — час 1, закон молчит: " + r.Out);
        Assert.Contains("строка 2: закон 15 нарушен — подсаженное нарушение на часе 2", a[1], "после второй — час 2: закон видел мир после команды");
        Assert.Contains("строка 3: закон 15 нарушен — подсаженное нарушение на часе 3", a[2], "после третьей — час 3");
        Assert.True(a[1].IndexOf("строка 2: wait 1h → тик", StringComparison.Ordinal) < a[1].IndexOf("закон 15 нарушен", StringComparison.Ordinal),
            "нарушение — после итога своей строки");
        Assert.Equal(1, r.Code, "код 1");
    }

    [Test("проверка 30.11: закон 15 в play с файлом — после каждой строки, как со входа; нарушение посреди файла не прячется")]
    public static void Play_checks_the_snapshot_law_after_each_line_of_a_file() => InTemp("wait 1h\n# заметка\nwait 1h\nwait 1h\n", file =>
    {
        // нарушение только на часе 1: к концу файла мир снова чист — прежний суд «в конце файла» давал код 0
        var r = PlayHours(1, 2, "", file);
        Assert.Equal(1, Count(r.Out, "закон 15 нарушен"), "одно нарушение — одна строка: " + r.Out);
        int at = r.Out.IndexOf("строка 1: закон 15 нарушен — подсаженное нарушение на часе 1", StringComparison.Ordinal);
        Assert.True(at > r.Out.IndexOf("строка 1: wait 1h → тик", StringComparison.Ordinal) && at < r.Out.IndexOf("строка 2: заметка", StringComparison.Ordinal),
            "нарушение — сразу после итога своей строки, до следующей: " + r.Out);
        Assert.Contains("законы снимка нарушены — ошибка ядра, код 1", r.Out, "в конце сказано");
        Assert.Equal(1, r.Code, "код 1, хотя к концу файла закон молчит");
        var late = PlayHours(3, 4, "", file);
        Assert.Contains("строка 4: закон 15 нарушен — подсаженное нарушение на часе 3", late.Out, "и на последней строке — номер строки файла: " + late.Out);
        var calls = new List<int>();
        using var o = new StringWriter();
        PlayCommand.Run(Repo.Root, ["1", "small", "spring", file], new StringReader(""), o, TextWriter.Null, BreaksOn(0, calls));
        Assert.Equal(3, calls.Count, "закон звали после каждой строки с командой — трёх, заметка не в счёт");
    });

    [Test("проверка 30.11: play с файлом — ошибка в строке после нарушения: код 1, ошибка ядра главнее")]
    public static void Play_file_error_after_a_broken_law_is_still_code_1() => InTemp("wait 1h\nwait 1h\nwait 1x\nwait 1h\n", file =>
    {
        var broken = PlayHours(1, 2, "", file);
        Assert.Contains("файл команд", broken.Err, "ошибка в файле сказана: " + broken.Err);
        Assert.Contains("строка 3: wait <число>[h|d]", broken.Err, "с номером строки файла");
        Assert.Contains("строка 1: закон 15 нарушен", broken.Out, "нарушение до ошибки — в выводе");
        Assert.Equal(1, broken.Code, "нарушение до ошибки — код 1, а не 2");
        var clean = PlayHours(100, 101, "", file);
        Assert.Equal(2, clean.Code, "без нарушения ошибка в файле — по-прежнему код 2");
        Assert.False(clean.Out.Contains("строка 4", StringComparison.Ordinal), "после ошибки файл не идёт дальше: " + clean.Out);
    });

    /// <summary>Настоящее нарушение закона 15: клетку входа постройки старта заливает водой — вход «в воде».</summary>
    static void Flood(Game g)
    {
        var b = g.W.Buildings[0];
        int i = g.W.Map.Index(b.Entry.X, b.Entry.Y);
        g.W.Map.LandLayer[i] = (byte)Land.Water;
        g.W.Map.WaterLayer[i] = 1;
    }

    [Test("проверка 30.11: настоящий закон 15 в play видит настоящее нарушение — и со входа, и с файлом")]
    public static void Play_real_law_sees_a_real_break()
    {
        using var o = new StringWriter();
        int code = PlayCommand.Run(Repo.Root, ["1", "small"], new StringReader("wait 1h\n"), o, TextWriter.Null, prepare: Flood);
        Assert.Contains("строка 1: закон 15 нарушен — вход", o.ToString(), "закон по умолчанию — настоящий, и «мимо» он видит: " + o);
        Assert.Contains("— в воде", o.ToString(), "причина — та, что подсажена");
        Assert.Equal(1, code, "код 1");
        InTemp("wait 1h\n", file =>
        {
            using var f = new StringWriter();
            Assert.Equal(1, PlayCommand.Run(Repo.Root, ["1", "small", "spring", file], new StringReader(""), f, TextWriter.Null, prepare: Flood),
                "с файлом — тоже код 1: " + f);
        });
    }

    [Test("проверка 30.11: play — последняя строка файла без перевода строки тоже исполнена")]
    public static void Play_runs_the_last_line_without_newline() => InTemp("wait 1h\ncheat give log 1", file =>
    {
        var r = Play(["1", "small", "spring", file]);
        Assert.Equal(0, r.Code, r.Err);
        Assert.True(r.Out.Split('\n').Any(l => l.StartsWith("строка 2, тик ", StringComparison.Ordinal) && l.Contains("cheat give log 1 → ок", StringComparison.Ordinal)),
            "последняя строка без \\n — исполнена: " + r.Out);
    });

    [Test("проверка 30.11: play — одиночный \\r не режет строку агента на две")]
    public static void Play_reads_lines_by_newline_only()
    {
        var r = Play(["1"], "wait 1h\rcheat give log 1\nwait 1h\r\n");
        Assert.Equal(0, r.Code, r.Err);
        Assert.Equal(2, Count(r.Out, PlayCommand.Frame), "две строки агента — два ответа: " + r.Out);
        Assert.True(r.Out.Split('\n').Any(l => l.StartsWith("строка 2: wait 1h → тик ", StringComparison.Ordinal)), "CRLF в конце срезан — команда исполнена");
    }
}
