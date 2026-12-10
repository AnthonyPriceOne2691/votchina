using System.Diagnostics;

namespace Votchina.Tests;

/// <summary>
/// Код выхода ./stand.sh check — от него зависит гейт (проверка 30.11: порча «exit 0» при красных тестах проходила,
/// GateTests гоняют поддельный стенд). Подсадка — копия настоящего stand.sh во временной папке и поддельный dotnet
/// первым в PATH: коды сборки, тестов и слоя 0 — из окружения, вызовы — в журнал.
/// </summary>
public static class StandScriptTests
{
    /// <summary>Сброс «игнорировать» у SIGINT — до первого скрипта этих тестов (<see cref="ShellSignals"/>).</summary>
    static StandScriptTests() => ShellSignals.LetShTrapInt();

    /// <summary>
    /// Начало поддельных dotnet: ворота. Долгий шаг ждёт, пока тест не создаст файл FAKE_GATE (<see cref="Open"/>), а не
    /// спит N секунд: со сном тест обязан был успеть своё — Ctrl-C, второй прогон, порчу замка — за 1–2 с и под нагрузкой
    /// мог не успеть. Нет FAKE_GATE — шаг не ждёт. Ворота не открыли за 60 с по часам — код 97 (досмотр ctrlc 06.12: 1200
    /// витков по 0,05 с под нагрузкой тянулись дольше 65 с); папки теста уже нет — тест кончился, шаг тоже (сирота после
    /// kill -9 не висит). Причину выхода 97 шаг пишет и в журнал вызовов $CALLS: его показывают почти все сообщения тестов,
    /// а stderr — не все.
    /// </summary>
    const string GateHead = """
        #!/bin/sh
        gate() {
          [ -n "${FAKE_GATE:-}" ] || return 0
          t0=$(date +%s)
          while [ ! -e "$FAKE_GATE" ]; do
            [ -d "${FAKE_GATE%/*}" ] || { { echo "ворота: папки теста нет — выход 97" >> "$CALLS"; } 2>/dev/null; exit 97; }
            [ $(($(date +%s) - t0)) -lt 60 ] || { echo "ворота: не открыли за 60 с — выход 97" | tee -a "$CALLS" >&2; exit 97; }
            sleep 0.05
          done
        }

        """;

    const string FakeDotnet = GateHead + """
        case "$1" in
          build) echo build >> "$CALLS"; exit "$FAKE_BUILD" ;;
          artifacts/bin/Tests/*) echo tests >> "$CALLS"; gate; exit "$FAKE_TESTS" ;;
          artifacts/bin/Tools/*) echo layer0 >> "$CALLS"; echo "сводка слоя 0"; exit "$FAKE_LAYER0" ;;
        esac
        echo "неизвестный вызов: $*" >&2
        exit 99

        """;

    /// <summary>Файл ворот в папке теста: поддельный шаг с FAKE_GATE ждёт, пока его нет.</summary>
    static string Gate(string dir) => Path.Combine(dir, "gate");

    /// <summary>Открыть ворота: шаг, что ждал, идёт дальше. Тест открывает их, когда сделал своё, — гонки со сном нет.</summary>
    static void Open(string dir) => File.WriteAllText(Gate(dir), "");

    /// <summary>
    /// Строки stderr прогона — пока не придёт строка с text, не дольше ms: второй прогон сказал, что ждёт замок, и только
    /// тогда тест открывает ворота первому. Возвращает прочитанное, остальное — ReadToEnd.
    /// </summary>
    static string ErrUntil(Process p, string text, int ms)
    {
        var seen = new System.Text.StringBuilder();
        var sw = Stopwatch.StartNew();
        while (true)
        {
            var line = p.StandardError.ReadLineAsync();
            Assert.True(line.Wait(TimeSpan.FromMilliseconds(Math.Max(0, ms - sw.ElapsedMilliseconds))), $"за {ms} мс нет строки «{text}»: {seen}");
            Assert.True(line.Result is not null, $"прогон кончился, не сказав «{text}»: {seen}");
            seen.Append(line.Result).Append('\n');
            if (line.Result!.Contains(text, StringComparison.Ordinal)) return seen.ToString();
        }
    }

    static (int Code, string Output, string Calls) Check(int build, int tests, int layer0, bool ctrlC = false)
    {
        string dir = Path.Combine(Path.GetTempPath(), "votchina stand.sh " + Guid.NewGuid().ToString("N"));
        try
        {
            Directory.CreateDirectory(Path.Combine(dir, "bin"));
            CopyStand(dir);
            File.WriteAllText(Path.Combine(dir, "bin", "dotnet"), FakeDotnet.Replace("\r\n", "\n", StringComparison.Ordinal));
            if (!OperatingSystem.IsWindows())
                File.SetUnixFileMode(Path.Combine(dir, "bin", "dotnet"), UnixFileMode.UserRead | UnixFileMode.UserWrite | UnixFileMode.UserExecute);
            string calls = Path.Combine(dir, "calls.txt");
            File.WriteAllText(calls, "");
            var psi = new ProcessStartInfo("/bin/sh") { WorkingDirectory = dir, RedirectStandardOutput = true, RedirectStandardError = true };
            psi.ArgumentList.Add(Path.Combine(dir, "stand.sh"));
            psi.ArgumentList.Add("check");
            psi.Environment["PATH"] = Path.Combine(dir, "bin") + ":/usr/bin:/bin";
            psi.Environment["CALLS"] = calls;
            psi.Environment["FAKE_BUILD"] = build.ToString(System.Globalization.CultureInfo.InvariantCulture);
            psi.Environment["FAKE_TESTS"] = tests.ToString(System.Globalization.CultureInfo.InvariantCulture);
            psi.Environment["FAKE_LAYER0"] = layer0.ToString(System.Globalization.CultureInfo.InvariantCulture);
            if (ctrlC) psi.Environment["FAKE_GATE"] = Gate(dir);
            using var p = Process.Start(psi)!;
            var err = p.StandardError.ReadToEndAsync();
            var outTask = p.StandardOutput.ReadToEndAsync();
            if (ctrlC)
            {
                // Ctrl-C, пока идут тесты. Тесты ждут ворот — кончатся только после сигнала, как бы ни была занята машина
                Until(() => File.ReadAllText(calls).Contains("tests", StringComparison.Ordinal), 30_000, "прогон дошёл до тестов: " + File.ReadAllText(calls));
                CtrlC(p);
                Open(dir);
            }
            // сначала выход в срок, потом вывод: зависший stand.sh — красный через 30 с, а не вечное ожидание вывода (досмотр
            // ctrlc 06.12: порчи «sleep 40 перед выходом» и «ворота не открыты» проходили зелёными за 71–83 с)
            if (!p.WaitForExit(30_000))
            {
                p.Kill(entireProcessTree: true);
                Assert.True(false, "stand.sh висит дольше 30 с; вызовы: " + File.ReadAllText(calls));
            }
            Assert.True(outTask.Wait(10_000) && err.Wait(10_000), "вывод stand.sh не закрыт после выхода — его держит потомок, переживший скрипт");
            string output = outTask.Result;
            Assert.True(LockFree(dir), "замок снят по выходу");
            // метки — по началу имени: шаблон «.stand.flock.*» у GetFiles ловит и сам .stand.flock (хвост «.*» по правилу DOS может быть пустым)
            Assert.Equal("", string.Join(" ", Directory.GetFiles(dir).Select(Path.GetFileName).Where(n => n!.StartsWith(".stand.flock.", StringComparison.Ordinal))), "меток сторожа не осталось");
            return (p.ExitCode, output + err.Result, File.ReadAllText(calls).Replace("\n", " ", StringComparison.Ordinal).Trim());
        }
        finally
        {
            if (Directory.Exists(dir)) Directory.Delete(dir, recursive: true);
        }
    }

    /// <summary>Замок стенда свободен: проба lockf без ожидания берёт его (75 — занят).</summary>
    static bool LockFree(string dir) => LockProbe(dir) == 0;

    static int LockProbe(string dir)
    {
        using var p = Process.Start("/usr/bin/lockf", ["-k", "-s", "-t", "0", Path.Combine(dir, ".stand.flock"), "true"])!;
        p.WaitForExit();
        return p.ExitCode;
    }

    /// <summary>Копия стенда во временную папку: stand.sh и общий замок tools/stand-lock.sh — без него копия не возьмёт замок.</summary>
    static void CopyStand(string dir)
    {
        File.Copy(Path.Combine(Repo.Root, "stand.sh"), Path.Combine(dir, "stand.sh"));
        Directory.CreateDirectory(Path.Combine(dir, "tools"));
        File.Copy(Path.Combine(Repo.Root, "tools", "stand-lock.sh"), Path.Combine(dir, "tools", "stand-lock.sh"));
    }

    /// <summary>
    /// Временная папка с копией stand.sh и поддельным dotnet; start(hold) — новый ./stand.sh check в ней. hold — тесты ждут
    /// ворот (<see cref="Open"/>), иначе идут сразу.
    /// </summary>
    static void InCheckDir(Action<string, Func<bool, Process>> act)
    {
        string dir = Path.Combine(Path.GetTempPath(), "votchina замок " + Guid.NewGuid().ToString("N"));
        var started = new List<Process>();
        try
        {
            Directory.CreateDirectory(Path.Combine(dir, "bin"));
            CopyStand(dir);
            File.WriteAllText(Path.Combine(dir, "bin", "dotnet"), FakeDotnet.Replace("\r\n", "\n", StringComparison.Ordinal));
            if (!OperatingSystem.IsWindows())
                File.SetUnixFileMode(Path.Combine(dir, "bin", "dotnet"), UnixFileMode.UserRead | UnixFileMode.UserWrite | UnixFileMode.UserExecute);
            File.WriteAllText(Path.Combine(dir, "calls.txt"), "");
            Process Start(bool hold)
            {
                var psi = new ProcessStartInfo("/bin/sh") { WorkingDirectory = dir, RedirectStandardOutput = true, RedirectStandardError = true };
                psi.ArgumentList.Add(Path.Combine(dir, "stand.sh"));
                psi.ArgumentList.Add("check");
                psi.Environment["PATH"] = Path.Combine(dir, "bin") + ":/usr/bin:/bin";
                psi.Environment["CALLS"] = Path.Combine(dir, "calls.txt");
                psi.Environment["FAKE_BUILD"] = "0";
                psi.Environment["FAKE_TESTS"] = "0";
                psi.Environment["FAKE_LAYER0"] = "0";
                if (hold) psi.Environment["FAKE_GATE"] = Gate(dir);
                var p = Process.Start(psi)!;
                started.Add(p);
                return p;
            }
            act(dir, Start);
        }
        finally
        {
            foreach (var p in started)
            {
                if (!p.HasExited) p.Kill(entireProcessTree: true);
                p.Dispose();
            }
            if (Directory.Exists(dir)) Directory.Delete(dir, recursive: true);
        }
    }

    static string Calls(string dir) => File.ReadAllText(Path.Combine(dir, "calls.txt")).Replace("\n", " ", StringComparison.Ordinal).Trim();

    static void Until(Func<bool> ok, int ms, string what) => Procs.Until(ok, ms, what);

    /// <summary>
    /// Ctrl-C скрипту — SIGINT только ему, как kill (у настоящего Ctrl-C — всей группе). Сначала проба: sh, запущенный
    /// отсюда, ставит ловушку INT — иначе красный с причиной, а не «ждали 130, вышло 0» (<see cref="ShellSignals"/>).
    /// </summary>
    static void CtrlC(Process p)
    {
        Assert.True(ShellSignals.ShTrapsInt(), "sh из прогона тестов не ставит ловушку INT: прогон запущен с SIGINT «игнорировать» (через «&» из sh без "
            + "управления заданиями), а сброс не сработал — Ctrl-C проверял бы не stand.sh");
        using var kill = Process.Start("/bin/kill", ["-INT", p.Id.ToString(System.Globalization.CultureInfo.InvariantCulture)])!;
        Assert.True(kill.WaitForExit(30_000) && kill.ExitCode == 0, $"kill -INT {p.Id}: скрипт ещё жив и сигнал дошёл");
    }

    [Test("досмотр ctrlc 06.12: прогон с SIGINT «игнорировать» (через «&» без управления заданиями) — sh ловушку INT не ставит, проба это видит, сброс возвращает")]
    public static void Ignored_int_is_seen_and_reset()
    {
        try
        {
            ShellSignals.IgnoreInt(); // как у команды через «&» в sh без управления заданиями
            Assert.False(ShellSignals.ShTrapsInt(), "SIGINT игнорирован — sh ловушку INT не ставит, и проба это видит");
            ShellSignals.LetShTrapInt();
            Assert.True(ShellSignals.ShTrapsInt(), "после сброса sh ловит INT");
        }
        finally
        {
            ShellSignals.LetShTrapInt();
        }
    }

    [Test("заявка ведущего 30.11: замок stand.sh — flock; второй прогон ждёт первого, а не идёт рядом")]
    public static void Second_run_waits_for_the_first() => InCheckDir((dir, start) =>
    {
        var first = start(true);
        var firstOut = first.StandardOutput.ReadToEndAsync();
        var firstErr = first.StandardError.ReadToEndAsync();
        Until(() => Calls(dir) == "build tests", 30_000, "первый прогон дошёл до тестов: " + Calls(dir));
        Assert.Equal(75, LockProbe(dir), "пока идут тесты, замок занят");
        var second = start(false);
        var secondOut = second.StandardOutput.ReadToEndAsync();
        // ворота первому — только когда второй сказал, что ждёт: со сном первый мог кончить раньше, и второй не застал бы замок
        string said = ErrUntil(second, "стенд занят другим прогоном (pid ", 30_000);
        var secondErr = second.StandardError.ReadToEndAsync();
        Assert.Equal("build tests", Calls(dir), "второй ждёт: ни сборки, ни тестов, пока первый держит замок");
        Open(dir);
        Assert.True(first.WaitForExit(20_000) && second.WaitForExit(20_000), "оба прогона кончились");
        Assert.Equal(0, first.ExitCode, "первый: " + firstOut.Result + firstErr.Result);
        Assert.Equal(0, second.ExitCode, "второй: " + secondOut.Result + said + secondErr.Result);
        Assert.Equal("build tests layer0 build tests layer0", Calls(dir), "по очереди: второй собирает после слоя 0 первого");
        // файл — до пробы: проба (lockf -k) создала бы его заново
        Assert.True(File.Exists(Path.Combine(dir, ".stand.flock")),
            "файл замка на месте: без -k lockf удалял бы его, и ждущий держал бы замок на удалённом файле, а третий — на новом");
        Assert.True(LockFree(dir), "после обоих замок свободен");
    });

    [Test("проверка 30.11 (SH8): файл замка не открыть — прогон стоит с причиной, а не ждёт метку сторожа вечно")]
    public static void Run_stops_when_the_lock_cannot_be_taken() => InCheckDir((dir, start) =>
    {
        if (OperatingSystem.IsWindows()) return;
        string flock = Path.Combine(dir, ".stand.flock");
        File.WriteAllText(flock, "");
        File.SetUnixFileMode(flock, UnixFileMode.None); // lockf не откроет файл: код 73, сторож умрёт, не поставив метку
        var run = start(false);
        var output = run.StandardOutput.ReadToEndAsync();
        var err = run.StandardError.ReadToEndAsync();
        Assert.True(run.WaitForExit(10_000), "прогон не ждёт вечно");
        Assert.Equal(1, run.ExitCode, "код 1: " + output.Result + err.Result);
        Assert.Contains("стенд: замок .stand.flock не взять", err.Result, "сказано, почему");
        Assert.Equal("", Calls(dir), "без замка — ни сборки, ни тестов");
    });

    [Test("заявка ведущего 30.11: замок stand.sh — kill -9 посреди прогона не оставляет застрявшего замка")]
    public static void Killed_run_releases_the_lock() => InCheckDir((dir, start) =>
    {
        var run = start(true);
        _ = run.StandardOutput.ReadToEndAsync();
        _ = run.StandardError.ReadToEndAsync();
        Until(() => Calls(dir) == "build tests", 30_000, "прогон дошёл до тестов: " + Calls(dir));
        Assert.Equal(75, LockProbe(dir), "замок занят");
        run.Kill(); // SIGKILL: ни ловушек, ни EXIT; шаг тестов остался сиротой у ворот — кончится с папкой теста
        // сторож смотрит раз в 0,2 с; 10 с — запас на занятую машину, а не на медленного сторожа
        Until(() => LockFree(dir), 10_000, "сторож увидел смерть прогона, замок снят без уборки");
        var next = start(false);
        _ = next.StandardOutput.ReadToEndAsync();
        _ = next.StandardError.ReadToEndAsync();
        Assert.True(next.WaitForExit(20_000), "следующий прогон не ждёт мёртвого");
        Assert.Equal(0, next.ExitCode, "и проходит");
    });

    [Test("заявка ведущего 30.11: замок потерян — убит сторож, удалён или подменён .stand.flock — прогон стоит перед следующим шагом")]
    public static void Lost_lock_stops_the_run()
    {
        foreach (string what in new[] { "сторож убит", ".stand.flock удалён", ".stand.flock подменён" })
            InCheckDir((dir, start) =>
            {
                var run = start(true);
                var output = run.StandardOutput.ReadToEndAsync();
                var err = run.StandardError.ReadToEndAsync();
                Until(() => Calls(dir) == "build tests", 30_000, "прогон дошёл до тестов: " + Calls(dir));
                string flock = Path.Combine(dir, ".stand.flock");
                Process? reader = null;
                try
                {
                    if (what == "сторож убит")
                    {
                        // замок держит один процесс — lockf сторожа (дети lockf его не наследуют); вышел до убийства — красный
                        // с причиной, а не ArgumentException (досмотр ctrlc 06.12)
                        using var lsof = Process.Start(new ProcessStartInfo("/usr/sbin/lsof", ["-t", "--", flock]) { RedirectStandardOutput = true })!;
                        string pids = lsof.StandardOutput.ReadToEnd();
                        lsof.WaitForExit();
                        string[] ids = pids.Split('\n', StringSplitOptions.RemoveEmptyEntries);
                        int guard = ids.Length == 1 && int.TryParse(ids[0], System.Globalization.CultureInfo.InvariantCulture, out int one) ? one : 0;
                        Assert.True(guard > 0, $"замок держит один процесс — сторож: «{pids.Trim()}»");
                        Procs.Kill(guard, "сторож замка");
                    }
                    else
                    {
                        File.Delete(flock);
                        if (what == ".stand.flock подменён")
                        {
                            // новый файл замка открыт другим процессом, как у нового прогона, а сторож жив и держит старый:
                            // held() без «-a» у lsof счёл бы замок своим (сторож найден, файл открыт — код 0)
                            File.WriteAllText(flock, "");
                            reader = Process.Start(new ProcessStartInfo("/bin/sh", ["-c", "exec sleep 30 < \"$1\"", "читатель", flock]))!;
                        }
                    }
                    // ворота — после порчи замка: шаг тестов кончится только теперь, и следующий шаг обязан увидеть, что замок потерян
                    Open(dir);
                    Assert.True(run.WaitForExit(20_000), "прогон кончился");
                    Assert.Contains("замок потерян", err.Result, what + ": сказано");
                    Assert.Equal(1, run.ExitCode, what + ": код 1");
                    Assert.Equal("build tests", Calls(dir), what + ": слой 0 без замка не пошёл");
                    _ = output.Result;
                }
                finally
                {
                    if (reader is { HasExited: false }) reader.Kill();
                    reader?.Dispose();
                }
            });
    }

    [Test("проверка 30.11: код выхода ./stand.sh check — сборка, тесты и слой 0")]
    public static void Check_exit_code_follows_build_tests_and_layer0()
    {
        var green = Check(0, 0, 0);
        Assert.Equal(0, green.Code, "всё зелёное — 0: " + green.Output);
        Assert.Equal("build tests layer0", green.Calls, "сборка, тесты, слой 0");

        var red = Check(0, 1, 0);
        Assert.Equal(1, red.Code, "красные тесты — 1, хотя слой 0 зелёный: " + red.Output);
        Assert.Equal("build tests layer0", red.Calls, "слой 0 идёт и после красных тестов: его сводка нужна автору данных");
        Assert.Equal("тесты красные — код 1", red.Output.TrimEnd().Split('\n')[^1], "последняя строка — про тесты, а не зелёная сводка");

        var layer0 = Check(0, 0, 1);
        Assert.Equal(1, layer0.Code, "красный слой 0 — 1");

        var both = Check(0, 1, 1);
        Assert.Equal(1, both.Code, "красное и там, и там — не 0");

        var build = Check(1, 0, 0);
        Assert.Equal(1, build.Code, "сборка упала — 1");
        Assert.Equal("build", build.Calls, "дальше сборки — ничего");

        var ctrlC = Check(0, 0, 0, ctrlC: true);
        Assert.Equal(130, ctrlC.Code, "Ctrl-C посреди тестов — выход 130: " + ctrlC.Output);
        Assert.Equal("build tests", ctrlC.Calls, "после Ctrl-C слой 0 не идёт — и без замка тоже");

        var stopped = Check(0, 130, 0);
        Assert.Equal(130, stopped.Code, "тесты прерваны (Ctrl-C) — их код");
        Assert.Equal("build tests", stopped.Calls, "после прерванных тестов слой 0 не идёт");
    }

    // ---------- ./stand.sh play: exec, копия сборки по pid, уборка мёртвых копий (проверка 30.11) ----------

    // партия ждёт ворот в самом процессе stand.sh (после exec pid тот же): SIGTERM ему — это SIGTERM партии
    const string FakePlayDotnet = GateHead + """
        case "$1" in
          build) exit 0 ;;
          */stand.dll) echo "play $1" >> "$CALLS"; gate; exit 0 ;;
        esac
        exit 99

        """;

    /// <summary>Временная папка: копия stand.sh, сборка-пустышка, поддельный dotnet и свой TMPDIR; команда — play, maps или speed.</summary>
    static void InPlayDir(Action<string, ProcessStartInfo> act, string cmd = "play")
    {
        string dir = Path.Combine(Path.GetTempPath(), "votchina play.sh " + Guid.NewGuid().ToString("N"));
        try
        {
            Directory.CreateDirectory(Path.Combine(dir, "bin"));
            Directory.CreateDirectory(Path.Combine(dir, "tmp"));
            Directory.CreateDirectory(Path.Combine(dir, "artifacts", "bin", "Tools", "release"));
            File.WriteAllText(Path.Combine(dir, "artifacts", "bin", "Tools", "release", "stand.dll"), "пустышка");
            CopyStand(dir);
            File.WriteAllText(Path.Combine(dir, "bin", "dotnet"), FakePlayDotnet.Replace("\r\n", "\n", StringComparison.Ordinal));
            if (!OperatingSystem.IsWindows())
                File.SetUnixFileMode(Path.Combine(dir, "bin", "dotnet"), UnixFileMode.UserRead | UnixFileMode.UserWrite | UnixFileMode.UserExecute);
            File.WriteAllText(Path.Combine(dir, "calls.txt"), "");
            var psi = new ProcessStartInfo("/bin/sh") { WorkingDirectory = dir, RedirectStandardOutput = true, RedirectStandardError = true, RedirectStandardInput = true };
            psi.ArgumentList.Add(Path.Combine(dir, "stand.sh"));
            psi.ArgumentList.Add(cmd);
            if (cmd == "play") psi.ArgumentList.Add("1");
            psi.Environment["PATH"] = Path.Combine(dir, "bin") + ":/usr/bin:/bin";
            psi.Environment["CALLS"] = Path.Combine(dir, "calls.txt");
            psi.Environment["TMPDIR"] = Path.Combine(dir, "tmp") + "/";
            act(dir, psi);
        }
        finally
        {
            if (Directory.Exists(dir)) Directory.Delete(dir, recursive: true);
        }
    }

    static int Finish(Process p, int ms)
    {
        p.StandardInput.Close();
        _ = p.StandardOutput.ReadToEndAsync();
        _ = p.StandardError.ReadToEndAsync();
        Assert.True(p.WaitForExit(ms), "stand.sh play вышел вовремя");
        return p.ExitCode;
    }

    [Test("проверка 30.11: play — копия сборки по pid, мёртвые копии убираются следующим запуском")]
    public static void Play_cleans_dead_copies() => InPlayDir((dir, psi) =>
    {
        string[] Copies() => [.. Directory.GetDirectories(Path.Combine(dir, "tmp"), "stand-play.*").Select(Path.GetFileName).OfType<string>().Order(StringComparer.Ordinal)];
        Directory.CreateDirectory(Path.Combine(dir, "tmp", "stand-play.999999")); // копия мёртвого (kill -9 или упавший cp)
        int first;
        using (var p = Process.Start(psi)!) { first = p.Id; Assert.Equal(0, Finish(p, 15_000), "первая партия"); }
        Assert.Equal($"stand-play.{first}", string.Join(" ", Copies()), "мёртвая копия убрана, своя — по pid (после exec pid тот же)");
        Assert.Contains($"play {Path.Combine(dir, "tmp")}/stand-play.{first}/stand.dll", File.ReadAllText(Path.Combine(dir, "calls.txt")), "партия шла из копии");
        int second;
        using (var p = Process.Start(psi)!) { second = p.Id; Assert.Equal(0, Finish(p, 15_000), "вторая партия"); }
        Assert.Equal($"stand-play.{second}", string.Join(" ", Copies()), "копия первой партии убрана второй");
        Assert.True(LockFree(dir), "замок снят");
    });

    [Test("заявка ведущего 30.11: play отпускает замок на время партии — сборку и копию держит, партию нет")]
    public static void Play_does_not_hold_the_lock() => InPlayDir((dir, psi) =>
    {
        psi.Environment["FAKE_GATE"] = Gate(dir);
        using var p = Process.Start(psi)!;
        Until(() => File.ReadAllText(Path.Combine(dir, "calls.txt")).Contains("play", StringComparison.Ordinal), 30_000, "партия пошла");
        Assert.True(LockFree(dir), "замок свободен, пока партия идёт");
        Assert.Equal("", Guards(dir), "сторож снят целиком: без pkill -P его цикл (дитя lockf) жил бы всю партию");
        Assert.False(p.HasExited, "замок и сторож проверены, пока партия ещё шла");
        Open(dir);
        Assert.Equal(0, Finish(p, 15_000), "партия кончилась");
    });

    /// <summary>Живые процессы сторожа замка этой папки: lockf и его цикл — в их строке путь метки «.stand.flock.pid».</summary>
    static string Guards(string dir)
    {
        using var ps = Process.Start(new ProcessStartInfo("/bin/ps", ["-axww", "-o", "pid,command"]) { RedirectStandardOutput = true })!;
        string all = ps.StandardOutput.ReadToEnd();
        ps.WaitForExit();
        string flag = Path.Combine(dir, ".stand.flock.");
        return string.Join(" | ", all.Split('\n').Where(l => l.Contains(flag, StringComparison.Ordinal)).Select(l => l.Trim()));
    }

    [Test("проверка 30.11: maps и speed идут из копии сборки и не держат замок весь прогон (maps держал 23–31 с)")]
    public static void Maps_and_speed_run_from_a_copy_without_the_lock()
    {
        foreach (string cmd in new[] { "maps", "speed" })
            InPlayDir((dir, psi) =>
            {
                psi.Environment["FAKE_GATE"] = Gate(dir);
                string tmp = Path.Combine(dir, "tmp");
                string[] dead = ["stand-play.999999", "stand-maps.999998", "stand-speed.999997"]; // копии мёртвых (kill -9 или упавший cp)
                foreach (string d in dead) Directory.CreateDirectory(Path.Combine(tmp, d));
                string live = $"stand-maps.{Environment.ProcessId}"; // TMPDIR общий у всех сессий: копию живого не трогать
                Directory.CreateDirectory(Path.Combine(tmp, live));
                using var p = Process.Start(psi)!;
                string calls = Path.Combine(dir, "calls.txt");
                Until(() => File.ReadAllText(calls).Contains("stand.dll", StringComparison.Ordinal), 30_000, $"{cmd} пошёл");
                Assert.Contains($"{Path.Combine(dir, "tmp")}/stand-{cmd}.{p.Id}/stand.dll", File.ReadAllText(calls), $"{cmd} идёт из своей копии");
                Assert.True(LockFree(dir), $"{cmd}: замок снят, пока прогон идёт");
                Assert.False(p.HasExited, $"{cmd}: замок проверен, пока прогон ещё шёл");
                foreach (string d in dead) Assert.False(Directory.Exists(Path.Combine(tmp, d)), $"{cmd}: мёртвая копия {d} убрана");
                Assert.True(Directory.Exists(Path.Combine(tmp, live)), $"{cmd}: копия живого процесса цела");
                Open(dir);
                Assert.Equal(0, Finish(p, 15_000), cmd);
            }, cmd);
    }

    [Test("проверка 30.11: play — SIGTERM обвязки агента останавливает партию сразу")]
    public static void Play_stops_on_sigterm() => InPlayDir((dir, psi) =>
    {
        psi.Environment["FAKE_GATE"] = Gate(dir); // ворота не открываем: партия шла бы до 60 с
        using var p = Process.Start(psi)!;
        Until(() => File.ReadAllText(Path.Combine(dir, "calls.txt")).Contains("play", StringComparison.Ordinal), 30_000, "партия пошла");
        using (var kill = Process.Start("/bin/kill", ["-TERM", p.Id.ToString(System.Globalization.CultureInfo.InvariantCulture)])!) kill.WaitForExit();
        Assert.True(p.WaitForExit(5_000), "SIGTERM — партия встала сразу, а не через 60 с");
        Assert.Equal(143, p.ExitCode, "код — от SIGTERM (128 + 15), а не 130");
    });

    // ---------- сборка окна и стенд: один замок .stand.flock (находка 02.12) ----------

    // долгий шаг — тесты у стенда и сборка окна у godot.sh: ждут ворот, если прогону их дали
    const string FakeDotnetPair = GateHead + """
        case "$1 ${2:-}" in
          "build Votchina.slnx") what=стенд-сборка ;;
          "build Game.slnx") what=окно-сборка ;;
          artifacts/bin/Tests/*) what=тесты ;;
          artifacts/bin/Tools/*) what=слой0 ;;
          *) echo "неизвестный вызов: $*" >&2; exit 99 ;;
        esac
        echo "$what+" >> "$CALLS"
        case "$what" in
          тесты|окно-сборка) gate ;;
        esac
        echo "$what-" >> "$CALLS"

        """;

    // Песочница сети — не предмет этого теста: команда идёт как есть (вложенную песочницу ставить не во всякой сессии можно).
    const string FakeSandbox = """
        #!/bin/sh
        [ "$1" = "-p" ] || { echo "песочница: ждал -p, а пришло $1" >&2; exit 98; }
        shift 2
        exec "$@"

        """;

    /// <summary>
    /// Временная папка — корень копии: stand.sh, tools/stand-lock.sh, game/godot.sh, поддельные dotnet и sandbox-exec.
    /// start("стенд", hold) — ./stand.sh check; start("окно", hold) — game/godot.sh build. hold — долгий шаг (тесты, сборка
    /// окна) ждёт ворот (<see cref="Open"/>), иначе идёт сразу.
    /// </summary>
    static void InPairDir(Action<string, Func<string, bool, Process>> act)
    {
        string dir = Path.Combine(Path.GetTempPath(), "votchina замок окна " + Guid.NewGuid().ToString("N"));
        var started = new List<Process>();
        try
        {
            Directory.CreateDirectory(Path.Combine(dir, "bin"));
            Directory.CreateDirectory(Path.Combine(dir, "game"));
            CopyStand(dir);
            File.Copy(Path.Combine(Repo.Root, "game", "godot.sh"), Path.Combine(dir, "game", "godot.sh"));
            foreach (var (name, text) in new[] { ("dotnet", FakeDotnetPair), ("sandbox-exec", FakeSandbox) })
            {
                File.WriteAllText(Path.Combine(dir, "bin", name), text.Replace("\r\n", "\n", StringComparison.Ordinal));
                if (!OperatingSystem.IsWindows())
                    File.SetUnixFileMode(Path.Combine(dir, "bin", name), UnixFileMode.UserRead | UnixFileMode.UserWrite | UnixFileMode.UserExecute);
            }
            File.WriteAllText(Path.Combine(dir, "calls.txt"), "");
            Process Start(string who, bool hold)
            {
                bool window = who == "окно";
                var psi = new ProcessStartInfo("/bin/sh") { WorkingDirectory = dir, RedirectStandardOutput = true, RedirectStandardError = true };
                psi.ArgumentList.Add(window ? Path.Combine(dir, "game", "godot.sh") : Path.Combine(dir, "stand.sh"));
                psi.ArgumentList.Add(window ? "build" : "check");
                psi.Environment["PATH"] = Path.Combine(dir, "bin") + ":/usr/bin:/bin";
                psi.Environment["CALLS"] = Path.Combine(dir, "calls.txt");
                if (hold) psi.Environment["FAKE_GATE"] = Gate(dir);
                var p = Process.Start(psi)!;
                started.Add(p);
                return p;
            }
            act(dir, Start);
        }
        finally
        {
            foreach (var p in started)
            {
                if (!p.HasExited) p.Kill(entireProcessTree: true);
                p.Dispose();
            }
            if (Directory.Exists(dir)) Directory.Delete(dir, recursive: true);
        }
    }

    [Test("находка 02.12: сборка окна и стенд держат один замок .stand.flock — окно ждёт стенд, стенд ждёт окно")]
    public static void Window_build_and_stand_wait_for_each_other()
    {
        foreach (bool standFirst in new[] { true, false })
            InPairDir((dir, start) =>
            {
                string first = standFirst ? "стенд" : "окно", second = standFirst ? "окно" : "стенд";
                var a = start(first, true);
                var aOut = a.StandardOutput.ReadToEndAsync();
                var aErr = a.StandardError.ReadToEndAsync();
                string busy = standFirst ? "стенд-сборка+ стенд-сборка- тесты+" : "окно-сборка+";
                Until(() => Calls(dir) == busy, 30_000, $"{first} дошёл до долгого шага: " + Calls(dir));
                Assert.Equal(75, LockProbe(dir), $"{first}: замок занят");
                var b = start(second, false);
                var bOut = b.StandardOutput.ReadToEndAsync();
                // ворота первому — только когда второй сказал, что ждёт: со сном первый мог кончить раньше, чем второй дошёл до замка
                string said = ErrUntil(b, standFirst ? "сборка окна: ядро собирает другой прогон (pid " : "стенд занят другим прогоном (pid ", 30_000);
                var bErr = b.StandardError.ReadToEndAsync();
                Assert.Equal(busy, Calls(dir), $"{second} ждёт и ничего не начал, пока {first} держит замок");
                Open(dir);
                Assert.True(a.WaitForExit(20_000) && b.WaitForExit(20_000), "оба кончились");
                Assert.Equal(0, a.ExitCode, $"{first}: " + aOut.Result + aErr.Result);
                Assert.Equal(0, b.ExitCode, $"{second}: " + bOut.Result + said + bErr.Result);
                const string stand = "стенд-сборка+ стенд-сборка- тесты+ тесты- слой0+ слой0-", window = "окно-сборка+ окно-сборка-";
                Assert.Equal(standFirst ? stand + " " + window : window + " " + stand, Calls(dir), $"{second} — только после {first}, не рядом");
                Assert.True(File.Exists(Path.Combine(dir, ".stand.flock")), "файл замка на месте");
                Assert.True(LockFree(dir), "после обоих замок свободен");
                Assert.Equal("", Guards(dir), "сторожей не осталось");
                Assert.False(Directory.Exists(Path.Combine(dir, "game", ".godot", "run.lock")), "свой замок окна (run.lock) снят");
            });
    }

    [Test("находка 02.12: Ctrl-C посреди сборки окна — выход 130, а не следующий шаг без замков; оба замка сняты")]
    public static void Window_build_exits_on_ctrl_c() => InPairDir((dir, start) =>
    {
        var w = start("окно", true);
        var wOut = w.StandardOutput.ReadToEndAsync();
        var wErr = w.StandardError.ReadToEndAsync();
        Until(() => Calls(dir) == "окно-сборка+", 30_000, "сборка окна пошла: " + Calls(dir));
        // сигнал — только скрипту, как kill: он ждёт конца шага, потом ловушка; дальше скрипт идти не должен. Шаг ждёт ворот —
        // кончится только после сигнала
        CtrlC(w);
        Open(dir);
        Assert.True(w.WaitForExit(20_000), "сборка окна кончилась");
        Assert.Equal(130, w.ExitCode, "Ctrl-C — код 130: " + wOut.Result + wErr.Result);
        Assert.False(wErr.Result.Contains("замок потерян", StringComparison.Ordinal), "не «замок потерян»: замки сняла сама остановка — " + wErr.Result);
        Assert.True(LockFree(dir), "замок стенда свободен");
        Assert.Equal("", Guards(dir), "сторожей не осталось");
        Assert.False(Directory.Exists(Path.Combine(dir, "game", ".godot", "run.lock")), "свой замок окна (run.lock) снят");
    });

    [Test("находка 02.12: замок потерян за время сборки окна — godot.sh стоит с причиной: рядом мог собирать стенд")]
    public static void Window_build_stops_when_the_lock_is_lost() => InPairDir((dir, start) =>
    {
        var w = start("окно", true);
        var wOut = w.StandardOutput.ReadToEndAsync();
        var wErr = w.StandardError.ReadToEndAsync();
        Until(() => Calls(dir) == "окно-сборка+", 30_000, "сборка окна пошла: " + Calls(dir));
        File.Delete(Path.Combine(dir, ".stand.flock"));
        Open(dir); // шаг кончится только после порчи замка
        Assert.True(w.WaitForExit(20_000), "сборка окна кончилась");
        Assert.Equal(1, w.ExitCode, "код 1: " + wOut.Result + wErr.Result);
        Assert.Contains("сборка окна: замок потерян", wErr.Result, "сказано, почему");
        Assert.Equal("окно-сборка+ окно-сборка-", Calls(dir), "шаг дошёл до конца, а итог не принят");
        Assert.False(Directory.Exists(Path.Combine(dir, "game", ".godot", "run.lock")), "свой замок окна (run.lock) снят и при стопе");
    });
}
