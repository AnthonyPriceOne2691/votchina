using Votchina.Tools.Stand;

namespace Votchina.Tools;

public static class Program
{
    public static int Main(string[] args)
    {
        string cmd = args.Length > 0 ? args[0] : "help";
        string root = StandPaths.FindRoot();
        switch (cmd)
        {
            case "check":
            case "layer0":
                return Layer0Command.Run(root, quiet: cmd == "check");
            case "docs":
                return DocsCommand.Run(root);
            case "lock":
                if (args.Length < 2)
                {
                    Console.Error.WriteLine("./stand.sh lock <файл решения судьи> — только для сессии-судьи после её решения.");
                    return 2;
                }
                Console.WriteLine("отпечатки порогов записаны: " + Path.GetRelativePath(root, Stand.Thresholds.Lock(root, args[1])));
                return 0;
            case "help":
            case "--help":
                Console.WriteLine("""
                    Стенд «Вотчины».
                      ./stand.sh check    сборка, тесты, слой 0 (сверка таблиц и бумажная модель)
                      ./stand.sh layer0   только слой 0, с подробностями
                      ./stand.sh test [часть имени]   только тесты
                      ./stand.sh docs     таблицы чисел в документах — заново из balance/*.json (блоки stand:table)
                      ./stand.sh lock <решение>   отпечатки порогов — только сессия-судья после решения
                    Отчёты: reports/latest/ (digest.txt — для сессии, owner.md — для владельца).
                    """);
                return 0;
            default:
                Console.Error.WriteLine($"Нет такой команды: {cmd}. ./stand.sh help — список.");
                return 2;
        }
    }
}
