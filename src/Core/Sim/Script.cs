using System.Globalization;

namespace Votchina.Core.Sim;

/// <summary>Строка файла команд и что с ней стало: тик, перед которым применена, и итог (у «wait» итога нет).</summary>
public sealed record ScriptLine(int Line, long Tick, string Text, Outcome? Outcome);

/// <summary>Итог сценария: строки, тик в конце и хэш состояния (пусто, если хэш не просили).</summary>
public sealed record ScriptResult(IReadOnlyList<ScriptLine> Lines, long Tick, string Hash)
{
    public int Refused => Lines.Count(l => l.Outcome is { Ok: false });
}

/// <summary>
/// Файл команд — вход ботов, агентов и пробы «Детерминизм». Построчно:
/// «# …» — заметка; «wait 250», «wait 2h», «wait 1d» — время по команде (тики, часы, сутки);
/// «@1500 build house 30 31» — команда перед тиком 1500; «build house 30 31» — команда сейчас.
/// </summary>
public static class CommandScript
{
    /// <summary>
    /// Прогнать сценарий. hash: false — без хэша в конце: вход play идёт строкой за строкой и хэш выбрасывает, а SHA-256
    /// всего состояния — около 0,6 мс на строку и растёт с картой (проверка стенда 30.11).
    /// </summary>
    public static ScriptResult Run(Game g, string text, bool hash = true)
    {
        var lines = new List<ScriptLine>();
        string[] all = text.Split('\n');
        for (int i = 0; i < all.Length; i++)
        {
            string line = all[i].Trim();
            if (line.Length == 0 || line.StartsWith('#')) continue;
            if (line.StartsWith("wait ", StringComparison.Ordinal))
            {
                g.Advance(WaitTicks(g, line[5..].Trim(), i + 1));
                lines.Add(new ScriptLine(i + 1, g.W.Tick, line, null));
                continue;
            }
            if (line.StartsWith('@'))
            {
                int sp = line.IndexOf(' ', StringComparison.Ordinal);
                if (sp < 0 || !long.TryParse(line[1..sp], NumberStyles.None, CultureInfo.InvariantCulture, out long at))
                    throw new FormatException($"строка {i + 1}: после «@» — номер тика и команда");
                if (at < g.W.Tick) throw new FormatException($"строка {i + 1}: тик {at} уже прошёл (сейчас {g.W.Tick}) — время назад не идёт");
                if (at - g.W.Tick > MaxWaitDays * g.Clock.DayTicks)
                    throw new FormatException($"строка {i + 1}: «@» — не дальше {MaxWaitDays} суток вперёд, а тик {at} — через {(at - g.W.Tick) / g.Clock.DayTicks} суток");
                g.RunTo(at);
                line = line[(sp + 1)..].Trim();
            }
            lines.Add(new ScriptLine(i + 1, g.W.Tick, line, g.Submit(line)));
        }
        return new ScriptResult(lines, g.W.Tick, hash ? g.Hash() : "");
    }

    /// <summary>Не больше стольких суток за один wait или «@»: иначе файл команд мог бы повесить прогон (проверки ядра и стенда 30.11).</summary>
    const long MaxWaitDays = 1000;

    static long WaitTicks(Game g, string s, int line)
    {
        long mult = 1;
        if (s.EndsWith('h')) { mult = g.Clock.HourTicks; s = s[..^1]; }
        else if (s.EndsWith('d')) { mult = g.Clock.DayTicks; s = s[..^1]; }
        if (!long.TryParse(s, NumberStyles.None, CultureInfo.InvariantCulture, out long n))
            throw new FormatException($"строка {line}: wait <число>[h|d], а не «{s}»");
        long max = MaxWaitDays * g.Clock.DayTicks;
        if (n > max / mult) throw new FormatException($"строка {line}: wait — не больше {MaxWaitDays} суток за раз");
        return n * mult;
    }
}
