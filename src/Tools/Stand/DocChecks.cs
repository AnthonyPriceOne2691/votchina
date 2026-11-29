using System.Text;
using Votchina.Core.Balance;

namespace Votchina.Tools.Stand;

/// <summary>
/// Слой 0, К4: таблицы чисел в живых документах собраны из balance/*.json и не разошлись с ними (решено 29.11).
/// Устаревший блок, неизвестное имя блока, непарная или неразобранная метка — находка, чинит ./stand.sh docs.
/// Данные, которых таблица показать не умеет, — тоже находка: генератор не пропускает их молча (разбор «stand docs» 29.11).
/// </summary>
public static class DocChecks
{
    /// <summary>Где живут блоки: живые документы, как у К3. Журналы и записки — история, старые числа там законны.</summary>
    public static IReadOnlyList<string> Docs => ConsistencyChecks.LivingDocs;

    const string Fix = "./stand.sh docs — пересобрать таблицы документов из balance/*.json";

    public static List<Finding> Run(BalanceData b, Func<string, string[]?>? readDoc, Levels? lv)
    {
        var f = new List<Finding>();
        if (readDoc is null) return f; // как у К3: без чтения документов сверка не идёт
        int docs = 0, blocks = 0, stale = 0, unshown = 0;
        foreach (string doc in Docs)
        {
            if (readDoc(doc) is not { } lines) continue;
            docs++;
            var r = DocBlocks.Render(string.Join('\n', lines) + "\n", b);
            blocks += r.Blocks.Count;
            foreach (var x in r.Blocks.Where(x => !x.Fresh))
            {
                stale++;
                f.Add(new("К4", $"К4:stale:{doc}:{x.Name}", lv.Of(l => l.K4Stale), "0а", $"{doc}: таблица «{x.Name}» разошлась с данными", x.Diff, Fix));
            }
            foreach (var x in r.Blocks.Where(x => x.Unshown.Count > 0))
            {
                unshown += x.Unshown.Count;
                f.Add(new("К4", $"К4:stale:{doc}:{x.Name}:unshown", lv.Of(l => l.K4Stale), "0а", $"{doc}: таблица «{x.Name}» не показывает часть данных",
                    "в данных есть, в таблице нет: " + string.Join(", ", x.Unshown.Take(8)) + (x.Unshown.Count > 8 ? $" и ещё {x.Unshown.Count - 8}" : ""),
                    "научить генератор (src/Tools/Stand/DocTables.cs) показывать это поле или назвать его нарочно непоказанным (DocTables.Fields)"));
            }
            foreach (var p in r.Problems)
                f.Add(new("К4", $"К4:marker:{doc}:{p.Key}", lv.Of(l => l.K4Marker), "0а", $"{doc}, строка {p.Line}: {p.Title}",
                    "таблицу здесь не собрать: метки ставятся парой, отдельными строками, имя — из списка", Fix));
        }
        f.Add(new("К4", "К4", Verdict.Info, "0а", "таблицы в документах", $"документов {docs}, блоков {blocks}, устарело {stale}, не показано полей {unshown}"));
        return f;
    }
}

/// <summary>./stand.sh docs — пересобрать блоки таблиц в живых документах. Текст вне меток не меняется.</summary>
public static class DocsCommand
{
    public static int Run(string root)
    {
        var load = BalanceLoader.LoadDir(Path.Combine(root, "balance"));
        if (load.Data is not { } b)
        {
            foreach (var e in load.Errors) Console.Error.WriteLine($"{e.File} {e.Path}: {e.Text}");
            Console.Error.WriteLine("таблицы не загрузились — документы не трогаю");
            return 1;
        }
        int blocks = 0, rebuilt = 0, problems = 0;
        foreach (string doc in DocChecks.Docs)
        {
            if (One(root, doc, b) is not { } r) continue;
            blocks += r.Blocks.Count;
            rebuilt += r.Blocks.Count(x => !x.Fresh);
            problems += r.Problems.Count;
        }
        Console.WriteLine($"таблицы в документах: блоков {blocks}, пересобрано {rebuilt}, ошибок в метках {problems}");
        return problems > 0 ? 1 : 0;
    }

    /// <summary>Один документ: кодировка (с BOM или без) и переводы строк сохраняются.</summary>
    static DocRender? One(string root, string doc, BalanceData b)
    {
        string path = Path.Combine(root, "docs", doc);
        if (!File.Exists(path)) return null;
        byte[] bytes = File.ReadAllBytes(path);
        bool bom = bytes.Length >= 3 && bytes[0] == 0xEF && bytes[1] == 0xBB && bytes[2] == 0xBF;
        var enc = new UTF8Encoding(bom);
        string text = enc.GetString(bytes, bom ? 3 : 0, bytes.Length - (bom ? 3 : 0));
        var r = DocBlocks.Render(text, b);
        if (r.Blocks.Count == 0 && r.Problems.Count == 0) return r;
        if (r.Changed(text)) File.WriteAllText(path, r.Text, enc);
        Console.WriteLine($"docs/{doc}: блоков {r.Blocks.Count}, пересобрано {r.Blocks.Count(x => !x.Fresh)}");
        foreach (var x in r.Blocks.Where(x => !x.Fresh)) Console.WriteLine($"  {x.Name}: {x.Diff}");
        foreach (var p in r.Problems) Console.WriteLine($"  строка {p.Line}: {p.Title}");
        return r;
    }
}
