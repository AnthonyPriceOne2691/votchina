using System.Text.RegularExpressions;

namespace Votchina.Tools.Stand;

/// <summary>
/// Последний прогон отдельной команды (maps, speed) — строкой в шапке сводки и owner.md (проверка 30.11: «мимо» команды не
/// доходило до сводки, а раздел owner.md показывал прошлый прогон с другими таблицами). В строке — дата, те ли таблицы и итог;
/// таблицы другие, прогона не было, файл не разобрать или итога нет — «устарело». Файл прогона пишет сама команда:
/// первая строка «название · дата · таблицы отпечаток · …», строка итога — «итог: …». Отпечаток — тот же, что у слоя 0
/// (Layer0.Hash и BalanceData.Fingerprint сверяет тест).
/// </summary>
public static class Runs
{
    public sealed record Kind(string File, string Title, string Command);

    public static readonly Kind Maps = new("maps.txt", "честность карт", "./stand.sh maps");
    public static readonly Kind Speed = new("speed.txt", "скорость ядра", "./stand.sh speed");
    public static readonly Kind[] All = [Maps, Speed];

    /// <summary>
    /// Файл прогона — целиком или никак: команда идёт из копии сборки без замка стенда (stand.sh), и check может читать
    /// reports/latest в ту же минуту — недописанного файла он не увидит: запись во временный файл и подмена.
    /// </summary>
    public static void Write(string dir, Kind k, string text)
    {
        Directory.CreateDirectory(dir);
        string tmp = Path.Combine(dir, $".{k.File}.{Environment.ProcessId}.tmp");
        File.WriteAllText(tmp, text);
        File.Move(tmp, Path.Combine(dir, k.File), overwrite: true);
    }

    /// <summary>Строки шапки по всем командам; dir — reports/latest, tables — отпечаток нынешних таблиц.</summary>
    public static List<string> Lines(string dir, string tables) => [.. All.Select(k => Line(dir, k, tables))];

    public static string Line(string dir, Kind k, string tables)
    {
        string path = Path.Combine(dir, k.File);
        if (!File.Exists(path)) return $"{k.Title}: устарело — прогона не было ({k.Command})";
        var lines = File.ReadAllLines(path).Where(l => l.Trim().Length > 0).ToArray();
        var head = lines.Length == 0 ? Match.Empty : Head.Match(lines[0]);
        if (!head.Success || head.Groups["title"].Value != k.Title)
            return $"{k.Title}: устарело — reports/latest/{k.File} не разобрать ({k.Command})";
        string date = head.Groups["date"].Value, was = head.Groups["fp"].Value;
        string? total = lines.LastOrDefault(l => l.StartsWith("итог: ", StringComparison.Ordinal));
        if (total is null) return $"{k.Title}: устарело — у прогона {date} нет итога ({k.Command})";
        return was == tables
            ? $"{k.Title}: прогон {date}, таблицы те же; {total}"
            : $"{k.Title}: устарело — прогон {date} на других таблицах ({was}, сейчас {tables}); тогда {total}";
    }

    static readonly Regex Head = new(@"\A(?<title>[^·]+?) · (?<date>\d\d\.\d\d\.\d{4} \d\d:\d\d) · таблицы (?<fp>[0-9a-f]{8}) · ", RegexOptions.CultureInvariant);
}
