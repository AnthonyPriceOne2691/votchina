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
            case "diff":
                if (args.Length < 2)
                {
                    Console.Error.WriteLine("./stand.sh diff <layer0.json «до»> [<layer0.json «после»>] — пути от корня проекта; без второго файла: с нынешним состоянием проекта.");
                    return 2;
                }
                return DiffCommand.Run(root, args[1], args.Length > 2 ? args[2] : null);
            case "lock":
                if (args.Length < 2)
                {
                    Console.Error.WriteLine("./stand.sh lock <файл решения судьи> — только для сессии-судьи после её решения.");
                    return 2;
                }
                Console.WriteLine("отпечатки порогов записаны: " + Path.GetRelativePath(root, Stand.Thresholds.Lock(root, args[1])));
                return 0;
            case "speed":
                return SpeedCommand.Run(root, args[1..], Console.Out, Console.Error, Path.Combine(root, "reports", "latest"));
            case "maps":
                return MapsCommand.Run(root, args[1..], Console.Out, Console.Error, Path.Combine(root, "reports", "latest"));
            case "play":
                return PlayCommand.Run(root, args[1..], Console.In, Console.Out, Console.Error);
            case "help":
            case "--help":
                Console.WriteLine("""
                    Стенд «Вотчины».
                      ./stand.sh check    сборка, тесты, слой 0 (сверка таблиц и бумажная модель)
                      ./stand.sh layer0   только слой 0, с подробностями
                      ./stand.sh test [часть имени]   только тесты
                      ./stand.sh docs     таблицы чисел в документах — заново из balance/*.json (блоки stand:table)
                      ./stand.sh diff <до> [<после>]   сверка двух отчётов layer0.json по каждой находке и метрике;
                                          пути от корня проекта; без «после» — с нынешним состоянием (для заявок судье)
                      ./stand.sh lock <решение>   отпечатки порогов — только сессия-судья после решения
                      ./stand.sh speed [карт] [суток] [повторов]   скорость ядра: постоянные карты × сутки на каждом размере, одна нить,
                                          лучшее из повторов (по умолчанию 50 × 30, 3); нечестная карта — «мимо»; итог и в speed.txt, строкой в шапке сводки
                      ./stand.sh maps [зёрен]   честность карт: зёрна 1…N (по умолчанию 1000) на каждом размере и краю;
                                          нечестная карта или не того размера — «мимо», код 1; попытки генератора; итог и в maps.txt,
                                          строкой в шапке сводки (с таблицами другими — «устарело»)
                      ./stand.sh play <зерно> [small|normal|war] [сезон] [файл команд]   партия для ботов и агентов (по умолчанию
                                          normal и spring): итог каждой строки, сводка и хэш; без файла — со входа, ответ до «конец ответа»
                    Отчёты: reports/latest/ (digest.txt — для сессии, owner.md — для владельца).
                    """);
                return 0;
            default:
                Console.Error.WriteLine($"Нет такой команды: {cmd}. ./stand.sh help — список.");
                return 2;
        }
    }
}
