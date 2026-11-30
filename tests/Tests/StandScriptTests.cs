using System.Diagnostics;

namespace Votchina.Tests;

/// <summary>
/// Код выхода ./stand.sh check — от него зависит гейт (проверка 30.11: порча «exit 0» при красных тестах проходила,
/// GateTests гоняют поддельный стенд). Подсадка — копия настоящего stand.sh во временной папке и поддельный dotnet
/// первым в PATH: коды сборки, тестов и слоя 0 — из окружения, вызовы — в журнал.
/// </summary>
public static class StandScriptTests
{
    const string FakeDotnet = """
        #!/bin/sh
        case "$1" in
          build) echo build >> "$CALLS"; exit "$FAKE_BUILD" ;;
          artifacts/bin/Tests/*) echo tests >> "$CALLS"; [ -z "${FAKE_SLEEP:-}" ] || sleep "$FAKE_SLEEP"; exit "$FAKE_TESTS" ;;
          artifacts/bin/Tools/*) echo layer0 >> "$CALLS"; echo "сводка слоя 0"; exit "$FAKE_LAYER0" ;;
        esac
        echo "неизвестный вызов: $*" >&2
        exit 99

        """;

    static (int Code, string Output, string Calls) Check(int build, int tests, int layer0, bool ctrlC = false)
    {
        string dir = Path.Combine(Path.GetTempPath(), "votchina stand.sh " + Guid.NewGuid().ToString("N"));
        try
        {
            Directory.CreateDirectory(Path.Combine(dir, "bin"));
            File.Copy(Path.Combine(Repo.Root, "stand.sh"), Path.Combine(dir, "stand.sh"));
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
            if (ctrlC) psi.Environment["FAKE_SLEEP"] = "1";
            using var p = Process.Start(psi)!;
            var err = p.StandardError.ReadToEndAsync();
            var outTask = p.StandardOutput.ReadToEndAsync();
            if (ctrlC)
            {
                // Ctrl-C, пока идут тесты: сигнал самому stand.sh (у настоящего Ctrl-C — всей группе)
                var sw = Stopwatch.StartNew();
                while (!File.ReadAllText(calls).Contains("tests", StringComparison.Ordinal) && sw.ElapsedMilliseconds < 10_000) Thread.Sleep(20);
                using var kill = Process.Start("/bin/kill", ["-INT", p.Id.ToString(System.Globalization.CultureInfo.InvariantCulture)])!;
                kill.WaitForExit();
            }
            string output = outTask.Result;
            Assert.True(p.WaitForExit(30_000), "stand.sh висит");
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

    /// <summary>Временная папка с копией stand.sh и поддельным dotnet; start(n) — новый ./stand.sh check в ней, тесты идут n секунд.</summary>
    static void InCheckDir(Action<string, Func<int, Process>> act)
    {
        string dir = Path.Combine(Path.GetTempPath(), "votchina замок " + Guid.NewGuid().ToString("N"));
        var started = new List<Process>();
        try
        {
            Directory.CreateDirectory(Path.Combine(dir, "bin"));
            File.Copy(Path.Combine(Repo.Root, "stand.sh"), Path.Combine(dir, "stand.sh"));
            File.WriteAllText(Path.Combine(dir, "bin", "dotnet"), FakeDotnet.Replace("\r\n", "\n", StringComparison.Ordinal));
            if (!OperatingSystem.IsWindows())
                File.SetUnixFileMode(Path.Combine(dir, "bin", "dotnet"), UnixFileMode.UserRead | UnixFileMode.UserWrite | UnixFileMode.UserExecute);
            File.WriteAllText(Path.Combine(dir, "calls.txt"), "");
            Process Start(int sleep)
            {
                var psi = new ProcessStartInfo("/bin/sh") { WorkingDirectory = dir, RedirectStandardOutput = true, RedirectStandardError = true };
                psi.ArgumentList.Add(Path.Combine(dir, "stand.sh"));
                psi.ArgumentList.Add("check");
                psi.Environment["PATH"] = Path.Combine(dir, "bin") + ":/usr/bin:/bin";
                psi.Environment["CALLS"] = Path.Combine(dir, "calls.txt");
                psi.Environment["FAKE_BUILD"] = "0";
                psi.Environment["FAKE_TESTS"] = "0";
                psi.Environment["FAKE_LAYER0"] = "0";
                psi.Environment["FAKE_SLEEP"] = sleep.ToString(System.Globalization.CultureInfo.InvariantCulture);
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

    static void Until(Func<bool> ok, int ms, string what)
    {
        var sw = Stopwatch.StartNew();
        while (!ok())
        {
            Assert.True(sw.ElapsedMilliseconds < ms, what);
            Thread.Sleep(20);
        }
    }

    [Test("заявка ведущего 30.11: замок stand.sh — flock; второй прогон ждёт первого, а не идёт рядом")]
    public static void Second_run_waits_for_the_first() => InCheckDir((dir, start) =>
    {
        var first = start(2);
        var firstOut = first.StandardOutput.ReadToEndAsync();
        var firstErr = first.StandardError.ReadToEndAsync();
        Until(() => Calls(dir) == "build tests", 10_000, "первый прогон дошёл до тестов: " + Calls(dir));
        Assert.Equal(75, LockProbe(dir), "пока идут тесты, замок занят");
        var second = start(0);
        var secondOut = second.StandardOutput.ReadToEndAsync();
        var secondErr = second.StandardError.ReadToEndAsync();
        Assert.True(first.WaitForExit(20_000) && second.WaitForExit(20_000), "оба прогона кончились");
        Assert.Equal(0, first.ExitCode, "первый: " + firstOut.Result + firstErr.Result);
        Assert.Equal(0, second.ExitCode, "второй: " + secondOut.Result);
        Assert.Equal("build tests layer0 build tests layer0", Calls(dir), "по очереди: второй собирает после слоя 0 первого");
        Assert.Contains("стенд занят другим прогоном (pid ", secondErr.Result, "второй сказал, что ждёт");
        Assert.True(LockFree(dir), "после обоих замок свободен");
    });

    [Test("заявка ведущего 30.11: замок stand.sh — kill -9 посреди прогона не оставляет застрявшего замка")]
    public static void Killed_run_releases_the_lock() => InCheckDir((dir, start) =>
    {
        var run = start(5);
        _ = run.StandardOutput.ReadToEndAsync();
        _ = run.StandardError.ReadToEndAsync();
        Until(() => Calls(dir) == "build tests", 10_000, "прогон дошёл до тестов: " + Calls(dir));
        Assert.Equal(75, LockProbe(dir), "замок занят");
        run.Kill(); // SIGKILL: ни ловушек, ни EXIT
        Until(() => LockFree(dir), 3_000, "сторож увидел смерть прогона, замок снят без уборки");
        var next = start(0);
        _ = next.StandardOutput.ReadToEndAsync();
        _ = next.StandardError.ReadToEndAsync();
        Assert.True(next.WaitForExit(20_000), "следующий прогон не ждёт мёртвого");
        Assert.Equal(0, next.ExitCode, "и проходит");
    });

    [Test("заявка ведущего 30.11: замок потерян — убит сторож или удалён .stand.flock — прогон стоит перед следующим шагом")]
    public static void Lost_lock_stops_the_run()
    {
        foreach (bool killGuard in new[] { true, false })
            InCheckDir((dir, start) =>
            {
                var run = start(2);
                var output = run.StandardOutput.ReadToEndAsync();
                var err = run.StandardError.ReadToEndAsync();
                Until(() => Calls(dir) == "build tests", 10_000, "прогон дошёл до тестов: " + Calls(dir));
                string flock = Path.Combine(dir, ".stand.flock");
                if (killGuard)
                {
                    using var lsof = Process.Start(new ProcessStartInfo("/usr/sbin/lsof", ["-t", "--", flock]) { RedirectStandardOutput = true })!;
                    string pids = lsof.StandardOutput.ReadToEnd();
                    lsof.WaitForExit();
                    foreach (string id in pids.Split('\n', StringSplitOptions.RemoveEmptyEntries))
                        Process.GetProcessById(int.Parse(id, System.Globalization.CultureInfo.InvariantCulture)).Kill();
                }
                else File.Delete(flock);
                Assert.True(run.WaitForExit(20_000), "прогон кончился");
                string what = killGuard ? "сторож убит" : ".stand.flock удалён";
                Assert.Contains("замок потерян", err.Result, what + ": сказано");
                Assert.Equal(1, run.ExitCode, what + ": код 1");
                Assert.Equal("build tests", Calls(dir), what + ": слой 0 без замка не пошёл");
                _ = output.Result;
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

    const string FakePlayDotnet = """
        #!/bin/sh
        case "$1" in
          build) exit 0 ;;
          */stand.dll) echo "play $1" >> "$CALLS"; exec sleep "${FAKE_SLEEP:-0}" ;;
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
            File.Copy(Path.Combine(Repo.Root, "stand.sh"), Path.Combine(dir, "stand.sh"));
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
        psi.Environment["FAKE_SLEEP"] = "3";
        using var p = Process.Start(psi)!;
        Until(() => File.ReadAllText(Path.Combine(dir, "calls.txt")).Contains("play", StringComparison.Ordinal), 10_000, "партия пошла");
        Assert.True(LockFree(dir), "замок свободен, пока партия идёт");
        Assert.Equal(0, Finish(p, 15_000), "партия кончилась");
    });

    [Test("проверка 30.11: maps и speed идут из копии сборки и не держат замок весь прогон (maps держал 23–31 с)")]
    public static void Maps_and_speed_run_from_a_copy_without_the_lock()
    {
        foreach (string cmd in new[] { "maps", "speed" })
            InPlayDir((dir, psi) =>
            {
                psi.Environment["FAKE_SLEEP"] = "1";
                string tmp = Path.Combine(dir, "tmp");
                string[] dead = ["stand-play.999999", "stand-maps.999998", "stand-speed.999997"]; // копии мёртвых (kill -9 или упавший cp)
                foreach (string d in dead) Directory.CreateDirectory(Path.Combine(tmp, d));
                string live = $"stand-maps.{Environment.ProcessId}"; // TMPDIR общий у всех сессий: копию живого не трогать
                Directory.CreateDirectory(Path.Combine(tmp, live));
                using var p = Process.Start(psi)!;
                var sw = Stopwatch.StartNew();
                string calls = Path.Combine(dir, "calls.txt");
                while (!File.ReadAllText(calls).Contains("stand.dll", StringComparison.Ordinal) && sw.ElapsedMilliseconds < 10_000) Thread.Sleep(20);
                Assert.Contains($"{Path.Combine(dir, "tmp")}/stand-{cmd}.{p.Id}/stand.dll", File.ReadAllText(calls), $"{cmd} идёт из своей копии");
                Assert.True(LockFree(dir), $"{cmd}: замок снят, пока прогон идёт");
                Assert.False(p.HasExited, $"{cmd}: замок проверен, пока прогон ещё шёл");
                foreach (string d in dead) Assert.False(Directory.Exists(Path.Combine(tmp, d)), $"{cmd}: мёртвая копия {d} убрана");
                Assert.True(Directory.Exists(Path.Combine(tmp, live)), $"{cmd}: копия живого процесса цела");
                Assert.Equal(0, Finish(p, 15_000), cmd);
            }, cmd);
    }

    [Test("проверка 30.11: play — SIGTERM обвязки агента останавливает партию сразу")]
    public static void Play_stops_on_sigterm() => InPlayDir((dir, psi) =>
    {
        psi.Environment["FAKE_SLEEP"] = "30";
        using var p = Process.Start(psi)!;
        var sw = Stopwatch.StartNew();
        while (!File.ReadAllText(Path.Combine(dir, "calls.txt")).Contains("play", StringComparison.Ordinal) && sw.ElapsedMilliseconds < 10_000) Thread.Sleep(20);
        using (var kill = Process.Start("/bin/kill", ["-TERM", p.Id.ToString(System.Globalization.CultureInfo.InvariantCulture)])!) kill.WaitForExit();
        sw.Restart();
        Assert.True(p.WaitForExit(5_000), "SIGTERM — партия встала сразу, а не через 30 с");
        Assert.Equal(143, p.ExitCode, "код — от SIGTERM (128 + 15), а не 130");
    });
}
