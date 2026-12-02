using System.Diagnostics;
using System.Globalization;
using System.Security.Cryptography;
using System.Text.RegularExpressions;
using Votchina.Core.Maps;

namespace Votchina.Tools.Stand;

/// <summary>
/// Последний прогон отдельной команды (maps, speed) — строкой в шапке сводки и owner.md (проверка 30.11: «мимо» команды не
/// доходило до сводки, а раздел owner.md показывал прошлый прогон с другими таблицами). В строке — дата, те ли таблицы и код,
/// и итог; таблицы или код другие, прогона не было, файл не прочесть или не разобрать, итога нет — «устарело». Файл прогона
/// пишет сама команда: первая строка «название · дата · таблицы отпечаток · код отпечаток · …», строка итога — «итог: …».
/// Отпечаток таблиц — тот же, что у слоя 0 (Layer0.Hash и BalanceData.Fingerprint сверяет тест); кода — <see cref="Code"/>.
/// </summary>
public static class Runs
{
    public sealed record Kind(string File, string Title, string Command);

    public static readonly Kind Maps = new("maps.txt", "честность карт", "./stand.sh maps");
    public static readonly Kind Speed = new("speed.txt", "скорость ядра", "./stand.sh speed");
    public static readonly Kind[] All = [Maps, Speed];

    /// <summary>Файл прогона, прочитанный один раз за check: строки — или почему не прочесть; файла нет — оба null.</summary>
    public sealed record RunFile(Kind Kind, string[]? Lines, string? Error);

    /// <summary>
    /// Отпечаток кода — SHA-256 по байтам сборок <see cref="CodeFiles"/>, первые 8 знаков (проверка 30.11: правка генератора
    /// или суда при тех же таблицах оставляла «таблицы те же — в норме»). Сборка детерминированная (Directory.Build.props):
    /// те же исходники — те же байты, а копия сборки, из которой идут maps и speed, — та же сборка.
    /// </summary>
    public static string Code() => code ??= Print(CodeFiles);

    static string? code;

    /// <summary>
    /// Сборки, по которым идут maps и speed, — те, что сейчас работают: ядро (Votchina.Core.dll) и стенд (stand.dll). Всё,
    /// что стенд берёт не из .NET, — здесь же; новый пакет или проект без строки тут ловит тест (проверка 30.11: отпечаток
    /// без stand.dll не видел правки суда).
    /// </summary>
    public static IReadOnlyList<string> CodeFiles { get; } = [typeof(MapGen).Assembly.Location, typeof(Runs).Assembly.Location];

    static string Print(IEnumerable<string> files)
    {
        using var sha = IncrementalHash.CreateHash(HashAlgorithmName.SHA256);
        foreach (string f in files) sha.AppendData(File.ReadAllBytes(f));
        return Convert.ToHexStringLower(sha.GetHashAndReset())[..8];
    }

    /// <summary>
    /// Файл прогона — целиком или никак: команда идёт из копии сборки без замка стенда (stand.sh), и check может читать
    /// reports/latest в ту же минуту — недописанного файла он не увидит: запись во временный файл и подмена; кто уже
    /// читает прежний файл, дочитает прежний текст. Временный файл умершего процесса (kill -9 между записью и подменой)
    /// убирает следующая запись.
    /// </summary>
    public static void Write(string dir, Kind k, string text)
    {
        Directory.CreateDirectory(dir);
        foreach (string old in Directory.GetFiles(dir).Where(f => Tmp(Path.GetFileName(f), k) is { } pid && !Alive(pid))) File.Delete(old);
        string tmp = Path.Combine(dir, $".{k.File}.{Environment.ProcessId}.tmp");
        try
        {
            File.WriteAllText(tmp, text);
            File.Move(tmp, Path.Combine(dir, k.File), overwrite: true);
        }
        finally
        {
            File.Delete(tmp); // после подмены его уже нет; сбой записи — не оставлять хвост
        }
    }

    /// <summary>Номер процесса из имени временного файла записи «.maps.txt.123.tmp»; не он — null.</summary>
    static int? Tmp(string name, Kind k)
    {
        string head = $".{k.File}.";
        return name.StartsWith(head, StringComparison.Ordinal) && name.EndsWith(".tmp", StringComparison.Ordinal)
            && int.TryParse(name[head.Length..^4], NumberStyles.None, CultureInfo.InvariantCulture, out int pid) ? pid : null;
    }

    static bool Alive(int pid)
    {
        try
        {
            using var p = Process.GetProcessById(pid);
            return !p.HasExited;
        }
        catch (ArgumentException)
        {
            return false;
        }
    }

    /// <summary>Файлы прогонов всех команд — по разу; dir — reports/latest.</summary>
    public static List<RunFile> Read(string dir) => [.. All.Select(k => Read(dir, k))];

    public static RunFile Read(string dir, Kind k)
    {
        string path = Path.Combine(dir, k.File);
        if (!File.Exists(path)) return new(k, null, null);
        try { return new(k, File.ReadAllLines(path), null); }
        catch (Exception e) when (e is IOException or UnauthorizedAccessException) { return new(k, null, e.Message); }
    }

    /// <summary>Строки шапки по всем командам; tables и code — отпечатки нынешних таблиц и кода.</summary>
    public static List<string> Lines(IEnumerable<RunFile> files, string tables, string code) => [.. files.Select(f => Line(f, tables, code))];

    public static string Line(RunFile f, string tables, string code)
    {
        var k = f.Kind;
        if (f.Error is not null) return $"{k.Title}: устарело — reports/latest/{k.File} не прочесть: {f.Error} ({k.Command})";
        if (f.Lines is null) return $"{k.Title}: устарело — прогона не было ({k.Command})";
        var lines = f.Lines.Where(l => l.Trim().Length > 0).ToArray();
        var head = lines.Length == 0 ? Match.Empty : Head.Match(lines[0]);
        if (!head.Success || head.Groups["title"].Value != k.Title)
            return $"{k.Title}: устарело — reports/latest/{k.File} не разобрать ({k.Command})";
        string date = head.Groups["date"].Value, was = head.Groups["fp"].Value, wasCode = head.Groups["code"].Value;
        string? total = lines.LastOrDefault(l => l.StartsWith("итог: ", StringComparison.Ordinal));
        if (total is null) return $"{k.Title}: устарело — у прогона {date} нет итога ({k.Command})";
        if (was != tables) return $"{k.Title}: устарело — прогон {date} на других таблицах ({was}, сейчас {tables}); тогда {total}";
        if (wasCode != code) return $"{k.Title}: устарело — прогон {date} на другом коде ({wasCode}, сейчас {code}); тогда {total}";
        return $"{k.Title}: прогон {date}, таблицы и код те же; {total}";
    }

    /// <summary>Первая строка файла прогона — у обеих команд одна.</summary>
    public static string Header(Kind k, string tables) =>
        string.Create(CultureInfo.InvariantCulture, $"{k.Title} · {DateTime.Now:dd.MM.yyyy HH:mm} · таблицы {tables} · код {Code()} · ");

    static readonly Regex Head = new(@"\A(?<title>[^·]+?) · (?<date>\d\d\.\d\d\.\d{4} \d\d:\d\d) · таблицы (?<fp>[0-9a-f]{8}) · код (?<code>[0-9a-f]{8}) · ",
        RegexOptions.CultureInvariant);
}
