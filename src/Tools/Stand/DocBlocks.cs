using System.Text;
using System.Text.RegularExpressions;
using Votchina.Core.Balance;

namespace Votchina.Tools.Stand;

/// <summary>
/// Собранный блок. Fresh — содержимое совпало со сборкой из таблиц; Diff — первое расхождение;
/// Unshown — что есть в данных, а таблица не показывает. Свежести блока это не касается: непоказанное идёт
/// отдельной находкой К4 (…:unshown), а ./stand.sh docs его не добавит — таблицу учат показывать поле.
/// </summary>
public sealed record DocBlock(string Name, int Line, bool Fresh, string Diff, IReadOnlyList<string> Unshown);

/// <summary>Метка, по которой таблицу не собрать: непарная, с неизвестным именем, неразобранная. Key — хвост ключа К4.</summary>
public sealed record DocProblem(string Key, int Line, string Title);

public sealed record DocRender(string Text, List<DocBlock> Blocks, List<DocProblem> Problems)
{
    public bool Changed(string before) => !string.Equals(Text, before, StringComparison.Ordinal);
}

/// <summary>
/// Блоки таблиц в документах: строки между «&lt;!-- stand:table ИМЯ --&gt;» и «&lt;!-- /stand:table --&gt;».
/// Метка — отдельной строкой. Сборка переписывает только строки между парой меток; сами метки, текст вне
/// меток, метки внутри ``` и блок без пары не трогает. Перевод строки в блоке — как у открывающей метки.
/// </summary>
public static partial class DocBlocks
{
    [GeneratedRegex(@"^\s*<!--\s*stand:table\s+(\S+)\s*-->\s*$")]
    private static partial Regex OpenRx();

    [GeneratedRegex(@"^\s*<!--\s*/stand:table\s*-->\s*$")]
    private static partial Regex CloseRx();

    static readonly char[] Eol = ['\r', '\n'];

    public static DocRender Render(string text, BalanceData b)
    {
        var w = new Walker(b);
        int n = 0;
        foreach (string raw in SplitKeep(text)) w.Line(raw, ++n);
        w.Finish(n);
        return new(w.Out.ToString(), w.Blocks, w.Problems);
    }

    /// <summary>Строки вместе с их переводом строки: склеенные обратно, они дают ровно исходный текст.</summary>
    static List<string> SplitKeep(string text)
    {
        var list = new List<string>();
        for (int start = 0; start < text.Length;)
        {
            int nl = text.IndexOf('\n', start);
            int end = nl < 0 ? text.Length : nl + 1;
            list.Add(text[start..end]);
            start = end;
        }
        return list;
    }

    static bool IsFence(string body)
    {
        string t = body.TrimStart();
        return t.StartsWith("```", StringComparison.Ordinal) || t.StartsWith("~~~", StringComparison.Ordinal);
    }

    /// <summary>Проход по строкам документа: снаружи блока строки идут как есть, внутри — копятся до закрывающей метки.</summary>
    sealed class Walker(BalanceData b)
    {
        public StringBuilder Out { get; } = new();
        public List<DocBlock> Blocks { get; } = [];
        public List<DocProblem> Problems { get; } = [];
        readonly List<string> inner = [];
        string? open;
        int openLine;
        string eol = "\n";
        bool fence;

        public void Line(string raw, int n)
        {
            string body = raw.TrimEnd(Eol);
            if (open is null && IsFence(body)) fence = !fence;
            if (fence)
            {
                Out.Append(raw);
                return;
            }
            var m = OpenRx().Match(body);
            if (m.Success)
            {
                Start(m.Groups[1].Value, raw, n);
                return;
            }
            if (CloseRx().IsMatch(body))
            {
                End(raw, n);
                return;
            }
            if (body.TrimStart().StartsWith("<!--", StringComparison.Ordinal) && body.Contains("stand:table", StringComparison.Ordinal))
                Problems.Add(new($"bad:{n}", n, "метка не разобрана: " + body.Trim()));
            if (open is null) Out.Append(raw);
            else inner.Add(raw);
        }

        public void Finish(int lines)
        {
            if (open is not null) Unclosed($"до конца документа (строк {lines})");
        }

        void Start(string name, string raw, int n)
        {
            if (open is not null) Unclosed($"до следующей метки на строке {n}");
            Out.Append(raw);
            open = name;
            openLine = n;
            eol = raw.EndsWith("\r\n", StringComparison.Ordinal) ? "\r\n" : "\n";
            inner.Clear();
        }

        void End(string raw, int n)
        {
            if (open is null)
            {
                Problems.Add(new($"close:{n}", n, "закрывающая метка без открывающей"));
                Out.Append(raw);
                return;
            }
            if (DocTables.Build(open, b) is { } table)
            {
                var old = inner.Select(l => l.TrimEnd(Eol)).ToList();
                Blocks.Add(new(open, openLine, old.SequenceEqual(table, StringComparer.Ordinal), Diff(old, table, openLine + 1), DocTables.Unshown(open, b)));
                foreach (string t in table) Out.Append(t).Append(eol);
                inner.Clear();
                open = null;
            }
            else
            {
                Problems.Add(new(open, openLine, $"нет таблицы «{open}»; есть: {string.Join(", ", DocTables.Names)}"));
                Flush();
            }
            Out.Append(raw);
        }

        void Unclosed(string until)
        {
            Problems.Add(new($"{open}:unclosed", openLine, $"метка «{open}» не закрыта {until}"));
            Flush();
        }

        /// <summary>Блок, который не собрать, остаётся как был: строки не теряются.</summary>
        void Flush()
        {
            foreach (string l in inner) Out.Append(l);
            inner.Clear();
            open = null;
        }
    }

    /// <summary>Первое расхождение блока с данными: строка документа, строка таблицы, столбец.</summary>
    static string Diff(List<string> doc, List<string> data, int firstLine)
    {
        for (int i = 0; i < Math.Max(doc.Count, data.Count); i++)
        {
            if (i >= doc.Count) return $"строка {firstLine + i}: в документе нет строки «{Short(data[i])}»";
            if (i >= data.Count) return $"строка {firstLine + i}: в данных нет строки «{Short(doc[i])}»";
            if (doc[i] != data[i]) return $"строка {firstLine + i}: {CellDiff(Cells(doc[i]), Cells(data[i]))}";
        }
        return "";
    }

    static string CellDiff(List<string> doc, List<string> data)
    {
        string title = data.Count > 0 ? data[0] : "";
        for (int j = 0; j < Math.Max(doc.Count, data.Count); j++)
        {
            string a = j < doc.Count ? doc[j] : "—", c = j < data.Count ? data[j] : "—";
            if (a != c) return $"{(title.Length > 0 ? $"«{Short(title)}», " : "")}столбец {j + 1}: в документе «{Short(a)}», в данных «{Short(c)}»";
        }
        return "разошлись пробелы или разметка";
    }

    static List<string> Cells(string row) => row.Trim().Trim('|').Split('|').Select(s => s.Trim()).ToList();

    static string Short(string s) => s.Length <= 100 ? s : s[..100] + "…";
}
