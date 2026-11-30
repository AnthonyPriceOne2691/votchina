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
/// - с файлом команд — те же строки «строка N…» подряд, в конце сводка и хэш; ошибка в файле — отказ с кодом 2.
/// </summary>
public static class PlayCommand
{
    /// <summary>Конец ответа на строку входа: агент читает до неё.</summary>
    public const string Frame = "конец ответа";

    public const string Usage =
        "./stand.sh play <зерно> [размер: small, normal, war — по умолчанию normal] [сезон: spring, summer, autumn, winter " +
        "или по-русски — по умолчанию spring] [файл команд от корня проекта]\n" +
        "без файла — команды со входа по строке: на каждую строку ответ «строка N…», в конце ответа строка «" + Frame + "»; " +
        "после конца входа — «хэш: …»";

    public static int Run(string root, IReadOnlyList<string> args, TextReader input, TextWriter output, TextWriter error)
    {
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
        output.WriteLine($"партия: зерно {seed}, карта {sizeName} {cells}×{cells}, {season.Ru()}; таблицы {b.Fingerprint}");
        return script is null ? Lines(g, input, output) : FromFile(g, script, args[3], output, error);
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

    static int FromFile(Game g, string text, string file, TextWriter output, TextWriter error)
    {
        ScriptResult r;
        try { r = CommandScript.Run(g, text); }
        catch (Exception e) when (e is FormatException or OverflowException)
        {
            error.WriteLine($"файл команд {file}: {e.Message}");
            return 2;
        }
        // те же строки «строка N…», что со входа: заметки и пустые — из текста, команды — из итога файла
        var done = r.Lines.ToDictionary(l => l.Line);
        string[] all = text.Split('\n');
        int count = text.EndsWith('\n') ? all.Length - 1 : all.Length; // перевод строки в конце — не строка
        for (int i = 1; i <= count; i++)
            output.WriteLine(done.TryGetValue(i, out var l) ? Show(l) : Quiet(i, all[i - 1]));
        output.WriteLine(g.Observe().ToText());
        output.WriteLine($"хэш: {r.Hash}");
        return 0;
    }

    static int Lines(Game g, TextReader input, TextWriter output)
    {
        int n = 0;
        for (string? line; (line = ReadLine(input)) is not null;)
        {
            n++;
            string text = line.Trim();
            if (text.Length == 0 || text.StartsWith('#')) output.WriteLine(Quiet(n, line));
            else
            {
                try
                {
                    // без хэша на каждой строке: SHA-256 состояния нужен один раз, после конца входа (просьба ядра, core/load)
                    foreach (var l in CommandScript.Run(g, text, hash: false).Lines) output.WriteLine(Show(l with { Line = n }));
                }
                catch (Exception e) when (e is FormatException or OverflowException)
                {
                    // у файла из одной строки номер всегда 1 — ставим номер строки входа
                    string why = e.Message.StartsWith("строка 1: ", StringComparison.Ordinal) ? e.Message["строка 1: ".Length..] : e.Message;
                    output.WriteLine($"строка {n}: {why}");
                }
                output.WriteLine(g.Observe().ToText());
            }
            output.WriteLine(Frame);
            output.Flush();
        }
        output.WriteLine($"хэш: {g.Hash()}");
        return 0;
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
