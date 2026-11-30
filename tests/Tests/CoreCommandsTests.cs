using Votchina.Core;
using Votchina.Core.Balance;
using Votchina.Core.Sim;
using Votchina.Tools.Stand;

namespace Votchina.Tests;

/// <summary>
/// Команды ядра у стенда (заявка ядра «карты, скорость, вход»): play — вход ботов и агентов, speed — замер скорости.
/// Это не проверки — «мимо» не говорят, поэтому без подсадок. Тест держит устройство: те же зерно, размер, сезон и
/// команды — та же партия, что у ядра напрямую; файл и стандартный вход — один хэш; плохие аргументы — отказ с кодом 2.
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
                     (["1", "small", "spring", "нет-такого-файла.txt"], "не прочитать"),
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
        foreach (string[] bad in new[] { new[] { "0" }, ["x"], ["1", "-1"], ["1", "1", "1"] })
        {
            using var e = new StringWriter();
            Assert.Equal(2, SpeedCommand.Run(Repo.Root, bad, TextWriter.Null, e, null), string.Join(' ', bad));
            Assert.Contains("./stand.sh speed", e.ToString(), "подсказка, как звать");
        }
    }
}
