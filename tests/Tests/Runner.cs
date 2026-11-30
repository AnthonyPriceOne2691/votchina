using System.Diagnostics;
using System.Reflection;
using Votchina.Core.Balance;
using Votchina.Tools.Stand;

namespace Votchina.Tests;

/// <summary>
/// Тест — метод с [Test] в любом классе этой сборки. Номер правила механики пишем в атрибут:
/// [Test("7.4")] — так у каждого правила виден свой тест (план, «Согласованность»).
/// </summary>
[AttributeUsage(AttributeTargets.Method)]
public sealed class TestAttribute(string? rule = null) : Attribute
{
    public string? Rule { get; } = rule;
}

/// <summary>Подсадка: тест подсовывает проверке стенда нарушение её класса и требует «мимо».</summary>
[AttributeUsage(AttributeTargets.Method, AllowMultiple = true)]
public sealed class ProbeAttribute(string check) : Attribute
{
    public string Check { get; } = check;
}

public sealed class AssertException(string message) : Exception(message);

public static class Assert
{
    public static void True(bool cond, string what)
    {
        if (!cond) throw new AssertException("неверно: " + what);
    }

    public static void False(bool cond, string what) => True(!cond, "не должно быть: " + what);

    public static void Equal<T>(T expected, T actual, string? what = null)
    {
        if (!EqualityComparer<T>.Default.Equals(expected, actual))
            throw new AssertException($"{what ?? "значение"}: ждали «{expected}», вышло «{actual}»");
    }

    public static void Near(double expected, double actual, double tol, string? what = null)
    {
        if (double.IsNaN(actual) || Math.Abs(expected - actual) > tol)
            throw new AssertException($"{what ?? "число"}: ждали {expected} ± {tol}, вышло {actual}");
    }

    public static T Throws<T>(Action act, string what) where T : Exception
    {
        try { act(); }
        catch (T e) { return e; }
        catch (Exception e) { throw new AssertException($"{what}: ждали {typeof(T).Name}, вышло {e.GetType().Name}: {e.Message}"); }
        throw new AssertException($"{what}: ждали {typeof(T).Name}, исключения не было");
    }

    public static void Contains(string needle, string haystack, string? what = null)
    {
        if (!haystack.Contains(needle, StringComparison.Ordinal))
            throw new AssertException($"{what ?? "текст"}: нет «{needle}» в «{haystack}»");
    }
}

public static class Program
{
    /// <summary>Без аргументов — все тесты; с аргументом — только те, в чьём имени есть эта строка.</summary>
    public static int Main(string[] args) =>
        Run(args, Repo.ReadBalance, n => File.ReadAllText(Path.Combine(Repo.Root, "stand", n + ".json")), Console.Out);

    /// <summary>Прогон с подменным чтением таблиц: тест проверяет ранний выход на битых таблицах (проверка 30.11).</summary>
    public static int Run(string[] args, Func<string, string> readBalance, Func<string, string> readStand, TextWriter output)
    {
        string? filter = args.Length > 0 ? args[0] : null;
        var tests = typeof(Program).Assembly.GetTypes()
            .SelectMany(t => t.GetMethods(BindingFlags.Public | BindingFlags.NonPublic | BindingFlags.Static | BindingFlags.Instance)
                .Where(m => m.GetCustomAttribute<TestAttribute>() is not null)
                .Select(m => (Type: t, Method: m, Name: $"{t.Name}.{m.Name}")))
            .Where(x => filter is null || x.Name.Contains(filter, StringComparison.OrdinalIgnoreCase))
            .OrderBy(x => x.Name, StringComparer.Ordinal)
            .ToList();

        // Сломанные таблицы роняют почти каждый тест — нет данных, статический помощник не поднялся, — и сотня падений
        // прячет одну понятную строку (проверка core/tree, 30.11). Поэтому сначала сами таблицы и данные стенда:
        // не грузятся — их ошибки по строке и ни одного теста; ./stand.sh check после этого всё равно гонит слой 0.
        if (Unloadable(readBalance, readStand) is { Count: > 0 } broken)
        {
            output.WriteLine($"ТАБЛИЦЫ НЕ ГРУЗЯТСЯ — тесты не гоняю, сначала их ({broken.Count}):");
            foreach (string line in broken) output.WriteLine("  " + line);
            return 1;
        }

        int passed = 0;
        var failures = new List<string>();
        var sw = Stopwatch.StartNew();
        foreach (var (type, method, name) in tests)
        {
            try
            {
                object? target = method.IsStatic ? null : Activator.CreateInstance(type);
                method.Invoke(target, null);
                passed++;
            }
            catch (TargetInvocationException tie) when (tie.InnerException is AssertException ae)
            {
                failures.Add($"✗ {name}: {ae.Message}");
            }
            catch (TargetInvocationException tie)
            {
                var e = tie.InnerException ?? tie;
                failures.Add($"✗ {name}: {e.GetType().Name}: {e.Message}\n{e.StackTrace}");
            }
        }
        sw.Stop();

        foreach (string f in failures) output.WriteLine(f);
        output.WriteLine($"Тесты: {passed} из {tests.Count} прошли за {sw.Elapsed.TotalSeconds:0.00} с" +
                          (failures.Count > 0 ? $" · упало {failures.Count}" : ""));
        return failures.Count == 0 && tests.Count > 0 ? 0 : 1;
    }

    /// <summary>Ошибки чтения balance/*.json и stand/*.json — те же, что слой 0 пишет находками А1, по строке на ошибку.</summary>
    public static List<string> Unloadable(Func<string, string> readBalance, Func<string, string> readStand)
    {
        static string Line(string dir, LoadError e) => $"{dir}{e.File} {e.Path}{(e.Line is { } l ? $", строка {l}" : "")}: {e.Text}";
        var list = new List<string>();
        try
        {
            var load = BalanceLoader.Load(readBalance);
            list.AddRange(load.Errors.Select(e => Line("balance/", e)));
            if (load.Data is null && list.Count == 0) list.Add("balance/: таблицы не загрузились");
            var (_, _, errors) = StandDataLoader.Load(readStand);
            list.AddRange(errors.Select(e => Line("stand/", e)));
        }
        catch (Exception e) when (e is IOException or UnauthorizedAccessException)
        {
            list.Add($"{e.GetType().Name}: {e.Message}");
        }
        return list;
    }
}
