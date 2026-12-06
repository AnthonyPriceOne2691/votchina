using System.Globalization;
using Votchina.Core;
using Votchina.Core.Maps;
using Votchina.Core.Sim;

namespace Votchina.Tools.Stand;

/// <summary>
/// Вход ботов и ИИ-агентов (план, «Стенд»: видят только сводку, действуют только командами; заявка ядра «карты,
/// скорость, вход»): партия по зерну, размеру карты и сезону.
/// Протокол (проверка 30.11: агент, что ждёт ответа на строку, не должен повиснуть):
/// - на каждую строку — ответ «строка N…»: заметка «#…» — «строка N: заметка», пустая — «строка N: пусто»,
///   команда — итог (тик, «ок» или отказ с кодом) и сводка, ошибка в строке — она сама и сводка;
/// - со входа ответ на строку кончается строкой <see cref="Frame"/>; после конца входа — «хэш: …»;
/// - с файлом команд — те же строки «строка N…» подряд, в конце сводка и хэш; ошибка в файле — отказ с кодом 2;
/// - законы снимка (закон 15, «на каждом снимке прогона») — после каждой строки с командой, и со входа, и с файлом: файл
///   идёт тем же шагом, что вход (проверка 30.11: файл ядро гоняло целиком, закон видел только конец — нарушение посреди
///   файла, к концу исправленное, проходило с кодом 0). Нарушение — строкой «строка N: закон 15 нарушен — …» сразу после
///   итога строки, до сводки и рамки, и код выхода 1: это ошибка ядра, а не агента, и прятать её нельзя (заявка ведущего
///   30.11). Ошибка в файле после нарушения — тоже код 1: ошибка ядра главнее.
/// </summary>
public static class PlayCommand
{
    /// <summary>Конец ответа на строку входа: агент читает до неё.</summary>
    public const string Frame = "конец ответа";

    public const string Usage =
        "./stand.sh play <зерно> [размер: small, normal, war — по умолчанию normal] [сезон: spring, summer, autumn, winter " +
        "или по-русски — по умолчанию spring] [файл команд от корня проекта]\n" +
        "без файла — команды со входа по строке: на каждую строку ответ «строка N…», в конце ответа строка «" + Frame + "»; " +
        "после конца входа — «хэш: …»; нарушен закон снимка (закон 15) — строкой в ответе, код 1";

    /// <summary>Законы снимка: нарушения — находки «мимо»; подмена — в тестах.</summary>
    public delegate IReadOnlyList<Finding> SnapshotLaws(Game g);

    /// <summary>Законы снимка по умолчанию — закон 15 «вход достижим по суше».</summary>
    public static IReadOnlyList<Finding> Laws(Game g) => [.. EntryLaw.Run(g).Where(f => f.Verdict == Verdict.Miss)];

    /// <summary>prepare — правка мира до первой строки, только для тестов: настоящее нарушение под настоящий закон.</summary>
    public static int Run(string root, IReadOnlyList<string> args, TextReader input, TextWriter output, TextWriter error, SnapshotLaws? laws = null,
        Action<Game>? prepare = null)
    {
        laws ??= Laws;
        if (args.Count is < 1 or > 4 || !ulong.TryParse(args[0], NumberStyles.None, CultureInfo.InvariantCulture, out ulong seed))
        {
            error.WriteLine(Usage);
            return 2;
        }
        if (CoreArgs.Tables(root, error) is not { } b) return 2;
        string sizeName = args.Count > 1 ? args[1] : "normal";
        int cells = CoreArgs.Size(b, sizeName);
        if (cells == 0)
        {
            error.WriteLine($"нет размера карты «{sizeName}»: {string.Join(", ", CoreArgs.Sizes(b).Select(s => s.Name))}");
            return 2;
        }
        string seasonWord = args.Count > 2 ? args[2] : Season.Spring.Key();
        if (CoreArgs.Season(seasonWord) is not { } season)
        {
            error.WriteLine($"нет сезона «{seasonWord}»: {string.Join(", ", Seasons.All.Select(s => s.Key()))} или по-русски");
            return 2;
        }
        string? script = null;
        if (args.Count > 3 && (script = Script(root, args[3], error)) is null) return 2;
        Game g;
        try { g = Game.New(b, new Settings(seed, cells, season)); }
        catch (DishonestMapException e)
        {
            error.WriteLine($"партия не началась: карта по зерну {seed} ({sizeName}) нечестная — {e.Message}");
            return 2;
        }
        prepare?.Invoke(g);
        output.WriteLine($"партия: зерно {seed}, карта {sizeName} {cells}×{cells}, {season.Ru()}; таблицы {b.Fingerprint}");
        return script is null ? Lines(g, input, output, laws) : FromFile(g, script, args[3], output, error, laws);
    }

    /// <summary>Файл команд по пути от корня; нет его или это папка — строка по-русски, null.</summary>
    static string? Script(string root, string file, TextWriter error)
    {
        string path = Path.Combine(root, file);
        string shown = Path.IsPathRooted(file) && !Path.GetFullPath(path).StartsWith(Path.GetFullPath(root), StringComparison.Ordinal)
            ? file : Path.GetRelativePath(root, Path.GetFullPath(path));
        if (Directory.Exists(path)) error.WriteLine($"файл команд {shown} — папка, а не файл");
        else if (!File.Exists(path)) error.WriteLine($"нет файла команд {shown}");
        else
        {
            try { return File.ReadAllText(path); }
            catch (Exception e) when (e is IOException or UnauthorizedAccessException) { error.WriteLine($"файл команд {shown} не прочитать: {e.Message}"); }
        }
        return null;
    }

    /// <summary>Законы снимка на этом снимке: нарушения — строками; true — нарушен хоть один.</summary>
    static bool Broken(Game g, SnapshotLaws laws, string where, TextWriter output)
    {
        var broken = laws(g);
        foreach (var f in broken) output.WriteLine($"{where}: {f.Check} нарушен — {f.Title}");
        return broken.Count > 0;
    }

    const string Doomed = "законы снимка нарушены — ошибка ядра, код 1";

    /// <summary>Конец партии: хэш и код — 1, если закон снимка нарушался хоть раз.</summary>
    static int End(string hash, bool broken, TextWriter output)
    {
        output.WriteLine($"хэш: {hash}");
        if (!broken) return 0;
        output.WriteLine(Doomed);
        return 1;
    }

    /// <summary>Строка без команды — заметка «#…» или пустая: ядро её пропускает, законы не зовутся.</summary>
    static bool IsQuiet(string line)
    {
        string text = line.Trim();
        return text.Length == 0 || text.StartsWith('#');
    }

    /// <summary>
    /// Шаг партии — одна строка с командой, у входа и у файла один: итог строки, ошибка в ней — через fail, и законы снимка
    /// после неё — и после ошибки: ответ на каждую строку с командой один. Ошибку разбора ядро бросает до хода времени —
    /// снимок тот же, что до строки (у первой строки — мир до первой команды). true — закон нарушен.
    /// </summary>
    static bool Step(Game g, string line, int n, SnapshotLaws laws, TextWriter output, Action<string> fail)
    {
        try
        {
            // без хэша на каждой строке: SHA-256 состояния нужен один раз, в конце партии (просьба ядра, core/load)
            foreach (var l in CommandScript.Run(g, line, hash: false).Lines) output.WriteLine(Show(l with { Line = n }));
        }
        catch (Exception e) when (e is FormatException or OverflowException)
        {
            // у сценария из одной строки номер всегда 1 — ставим номер строки входа или файла
            fail($"строка {n}: " + (e.Message.StartsWith("строка 1: ", StringComparison.Ordinal) ? e.Message["строка 1: ".Length..] : e.Message));
        }
        return Broken(g, laws, $"строка {n}", output);
    }

    static int FromFile(Game g, string text, string file, TextWriter output, TextWriter error, SnapshotLaws laws)
    {
        string[] all = text.Split('\n');
        int count = text.EndsWith('\n') ? all.Length - 1 : all.Length; // перевод строки в конце — не строка
        bool broken = false;
        for (int n = 1; n <= count; n++)
        {
            string line = all[n - 1];
            if (IsQuiet(line))
            {
                output.WriteLine(Quiet(n, line));
                continue;
            }
            string? bad = null;
            broken |= Step(g, line, n, laws, output, why => bad = why);
            if (bad is null) continue;
            error.WriteLine($"файл команд {file}: {bad}");
            if (!broken) return 2;
            output.WriteLine(Doomed);
            return 1;
        }
        output.WriteLine(g.Observe().ToText());
        return End(g.Hash(), broken, output);
    }

    static int Lines(Game g, TextReader input, TextWriter output, SnapshotLaws laws)
    {
        int n = 0;
        bool broken = false;
        for (string? line; (line = ReadLine(input)) is not null;)
        {
            n++;
            if (IsQuiet(line)) output.WriteLine(Quiet(n, line));
            else
            {
                broken |= Step(g, line, n, laws, output, output.WriteLine);
                output.WriteLine(g.Observe().ToText());
            }
            output.WriteLine(Frame);
            output.Flush();
        }
        return End(g.Hash(), broken, output);
    }

    /// <summary>
    /// Строка входа — до \n; \r в конце срезается (CRLF). TextReader.ReadLine режет и по одиночному \r — одна строка
    /// агента давала два ответа (проверка 30.11).
    /// </summary>
    static string? ReadLine(TextReader input)
    {
        var sb = new System.Text.StringBuilder();
        for (int c; (c = input.Read()) != -1;)
        {
            if (c == '\n') return Cut(sb);
            sb.Append((char)c);
        }
        return sb.Length > 0 ? Cut(sb) : null;

        static string Cut(System.Text.StringBuilder sb) => sb.Length > 0 && sb[^1] == '\r' ? sb.ToString(0, sb.Length - 1) : sb.ToString();
    }

    /// <summary>Строка без команды: заметка или пустая.</summary>
    static string Quiet(int n, string line) => line.Trim().Length == 0 ? $"строка {n}: пусто" : $"строка {n}: заметка";

    /// <summary>Итог строки: «wait» — до какого тика дошли; команда — тик, «ок» или отказ с кодом.</summary>
    static string Show(ScriptLine l) => l.Outcome switch
    {
        null => $"строка {l.Line}: {l.Text} → тик {l.Tick}",
        { Ok: true } o => $"строка {l.Line}, тик {l.Tick}: {l.Text} → ок: {o.Text}" + (o.Id > 0 ? $" (id {o.Id})" : ""),
        var o => $"строка {l.Line}, тик {l.Tick}: {l.Text} → отказ {o.Code}: {o.Text}",
    };
}
