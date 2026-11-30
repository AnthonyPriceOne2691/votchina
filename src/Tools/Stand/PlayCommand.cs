using System.Globalization;
using Votchina.Core;
using Votchina.Core.Sim;

namespace Votchina.Tools.Stand;

/// <summary>
/// Вход ботов и ИИ-агентов (план, «Стенд»: видят только сводку, действуют только командами; заявка ядра «карты,
/// скорость, вход»): партия по зерну, размеру карты и сезону. С файлом команд — CommandScript.Run целиком: итог каждой
/// строки, в конце сводка и хэш. Без файла — построчно со стандартного входа: строка → итог и сводка; в конце — хэш.
/// Ошибка в строке со входа — строкой в вывод, партия идёт дальше; ошибка в файле — отказ с кодом 2.
/// </summary>
public static class PlayCommand
{
    public const string Usage = "./stand.sh play <зерно> [small|normal|war] [spring|summer|autumn|winter] [файл команд] — " +
                                "путь от корня проекта; без файла — команды со стандартного входа, по строке";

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
        if (args.Count > 3)
        {
            try { script = File.ReadAllText(Path.Combine(root, args[3])); }
            catch (Exception e) when (e is IOException or UnauthorizedAccessException)
            {
                error.WriteLine($"файл команд {args[3]} не прочитать: {e.Message}");
                return 2;
            }
        }
        var g = Game.New(b, new Settings(seed, cells, season));
        output.WriteLine($"партия: зерно {seed}, карта {sizeName} {cells}×{cells}, {season.Ru()}; таблицы {b.Fingerprint}");
        return script is null ? Lines(g, input, output) : Script(g, script, args[3], output, error);
    }

    static int Script(Game g, string text, string file, TextWriter output, TextWriter error)
    {
        ScriptResult r;
        try { r = CommandScript.Run(g, text); }
        catch (Exception e) when (e is FormatException or OverflowException)
        {
            error.WriteLine($"файл команд {file}: {e.Message}");
            return 2;
        }
        foreach (var l in r.Lines) output.WriteLine(Show(l));
        output.WriteLine(g.Observe().ToText());
        output.WriteLine($"хэш: {r.Hash}");
        return 0;
    }

    static int Lines(Game g, TextReader input, TextWriter output)
    {
        int n = 0;
        for (string? line; (line = input.ReadLine()) is not null;)
        {
            n++;
            string text = line.Trim();
            if (text.Length == 0 || text.StartsWith('#')) continue;
            try
            {
                foreach (var l in CommandScript.Run(g, text).Lines) output.WriteLine(Show(l with { Line = n }));
            }
            catch (Exception e) when (e is FormatException or OverflowException)
            {
                // у файла из одной строки номер всегда 1 — ставим номер строки входа
                string why = e.Message.StartsWith("строка 1: ", StringComparison.Ordinal) ? e.Message["строка 1: ".Length..] : e.Message;
                output.WriteLine($"строка {n}: {why}");
            }
            output.WriteLine(g.Observe().ToText());
            output.Flush();
        }
        output.WriteLine($"хэш: {g.Hash()}");
        return 0;
    }

    /// <summary>Итог строки: «wait» — до какого тика дошли; команда — тик, «ок» или отказ с кодом.</summary>
    static string Show(ScriptLine l) => l.Outcome switch
    {
        null => $"строка {l.Line}: {l.Text} → тик {l.Tick}",
        { Ok: true } o => $"строка {l.Line}, тик {l.Tick}: {l.Text} → ок: {o.Text}" + (o.Id > 0 ? $" (id {o.Id})" : ""),
        var o => $"строка {l.Line}, тик {l.Tick}: {l.Text} → отказ {o.Code}: {o.Text}",
    };
}
