using System.Diagnostics;
using System.Globalization;
using System.Text;

namespace Votchina.Tests;

/// <summary>
/// Замок гейта (flock через /usr/bin/lockf) — порчи, что выжили на проверке 30.11: убитый lockf и удалённый .flock
/// (гейт шёл дальше без замка), замок на fd, который наследуют серверы сборки, проба без -k, один замок на все копии.
/// </summary>
public static partial class GateTests
{
    /// <summary>Коммит в фоне: вывод ошибок копится по строкам, а ждать можно появления нужной строки.</summary>
    sealed class Background(Process p, StringBuilder err)
    {
        public Process P { get; } = p;
        public string Err { get { lock (err) return err.ToString(); } }

        public bool WaitFor(string part, int ms)
        {
            var sw = Stopwatch.StartNew();
            while (!Err.Contains(part, StringComparison.Ordinal))
            {
                if (sw.ElapsedMilliseconds > ms) return false;
                Thread.Sleep(20);
            }
            return true;
        }
    }

    static Background Start(string dir, params string[] args)
    {
        var p = Process.Start(Psi(dir, null, "git", args))!;
        var err = new StringBuilder();
        p.ErrorDataReceived += (_, e) => { if (e.Data is { } line) lock (err) err.AppendLine(line); };
        p.BeginErrorReadLine();
        _ = p.StandardOutput.ReadToEndAsync();
        return new Background(p, err);
    }

    /// <summary>
    /// Отдать pid через FIFO: запись проходит, только когда читатель пришёл (гейт читает pid сироты в каждом витке
    /// ожидания), — так виток виден событием. Не пришёл за ms — false; писатель — отдельный sh, его и убиваем.
    /// </summary>
    static bool Feed(string fifo, int pid, int ms)
    {
        using var w = Process.Start(new ProcessStartInfo("/bin/sh", ["-c", "echo \"$1\" > \"$2\"", "кормилец", pid.ToString(CultureInfo.InvariantCulture), fifo]))!;
        if (w.WaitForExit(ms)) return w.ExitCode == 0;
        w.Kill();
        w.WaitForExit();
        return false;
    }

    /// <summary>Как теряется замок: убит lockf (true) или удалён файл .flock (false).</summary>
    static readonly bool[] LostWays = [true, false];

    [Test("проверка 30.11: убит lockf или удалён .flock — гейт стоит и папку гейта не трогает")]
    public static void Gate_stops_when_its_lock_is_lost() => InSample(dir =>
    {
        Git(dir, "config", "core.hooksPath", Hooks);
        Git(dir, "add", "need.txt");
        Commit(dir, true, "", "первый коммит — папка гейта готова", "commit", "-q", "-m", "1");
        foreach (bool killLockf in LostWays)
            {
                string gate = GateDir(dir), flock = gate + ".flock", ran = Path.Combine(Path.GetDirectoryName(gate)!, "stand-ran");
                File.Delete(ran);

                // «прошлый прогон» в папке гейта — его сторож держит замок стенда: гейт ждёт его конца до checkout — в это время замок и теряется
                string standLock = Path.Combine(gate, ".stand.flock");
                using var orphan = Process.Start(Psi(dir, null, "/usr/bin/lockf", "-k", standLock, "sleep", "60"))!;
                var held = Stopwatch.StartNew();
                while (Run(dir, null, "/usr/bin/lockf", "-k", "-s", "-t", "0", standLock, "true").Code != 75)
                {
                    // без замка гейт не ждал бы «прошлый прогон», и тест ниже упал бы с чужой причиной; 30 с — запас на занятую машину
                    Assert.True(held.ElapsedMilliseconds < 30_000 && !orphan.HasExited, "«прошлый прогон» не взял замок стенда за 30 с");
                    Thread.Sleep(20);
                }
                // «второй коммит уже в папке гейта»: его файл и его снимок. Гейт без замка их не трогает — ни clean, ни checkout.
                // Стенд-подделка сама стоит без замка гейта, поэтому «стенд не запускался» этого не видит (досмотр ctrlc 06.12:
                // порча «замок потерян, а не стоп» проходила)
                string theirs = Path.Combine(gate, "чужое в папке гейта.txt"), head = Git(gate, "rev-parse", "HEAD").Trim();
                File.WriteAllText(theirs, "второй коммит уже здесь\n");
                Background? commit = null;
                try
                {
                    Write(dir, "g.txt", killLockf ? "g\n" : "gg\n");
                    Git(dir, "add", "g.txt");
                    commit = Start(dir, "commit", "-q", "-m", "2");
                    Assert.True(commit.WaitFor("ещё идёт прошлый прогон", 15_000), "гейт ждёт прошлый прогон: " + commit.Err);
                    // замок гейта держит lockf (после exec у хука тот же pid), под ним — bash гейта. Его выход — событие «гейт
                    // кончил»: только после него «стенд не запускался» что-то значит (досмотр ctrlc 06.12: пауза 300 мс под
                    // нагрузкой не краснела, а слепла)
                    string holder = Run(dir, null, "/usr/sbin/lsof", "-t", "--", flock).Output.Trim();
                    Assert.True(int.TryParse(holder, CultureInfo.InvariantCulture, out int pid), "замок держит lockf: " + holder);
                    int[] body = Procs.Children(pid);
                    Assert.True(body.Length == 1, $"под lockf — один bash гейта: «{string.Join(' ', body)}»");
                    if (killLockf) Procs.Kill(pid, "lockf гейта"); // только lockf: bash гейта остаётся сиротой
                    else File.Delete(flock);
                    orphan.Kill(entireProcessTree: true); // «прошлый прогон» кончился — с его sleep: без дерева sleep жил сиротой 60 с
                    Assert.True(commit.WaitFor("замок потерян", 15_000), (killLockf ? "lockf убит" : ".flock удалён") + " — гейт видит и стоит: " + commit.Err);
                    Assert.True(commit.P.WaitForExit(15_000) && commit.P.ExitCode != 0, "коммит не прошёл");
                    Procs.Until(() => !Procs.Alive(body[0]), 15_000, "bash гейта вышел после «стоп»: " + commit.Err);
                    Assert.False(File.Exists(ran), "стенд в папке гейта не запускался");
                    Assert.True(File.Exists(theirs), "папку гейта не тронули: чужой файл в ней цел (clean не шёл)");
                    Assert.Equal(head, Git(gate, "rev-parse", "HEAD").Trim(), "папку гейта не тронули: снимок в ней прежний (checkout не шёл)");
                    Assert.Equal("1", Git(dir, "log", "-1", "--format=%s").Trim(), "в истории — только первый коммит");
                }
                finally
                {
                    orphan.Kill(entireProcessTree: true);
                    commit?.P.Kill(entireProcessTree: true);
                }
            }
    });

    [Test("проверка 30.11: дети стенда замок не держат, файл замка тот же")]
    public static void Gate_lock_is_not_inherited_and_keeps_its_file()
    {
        // ребёнок стенда живёт дольше гейта, как серверы сборки MSBuild; его pid — рядом с папкой гейта, чтобы убрать
        // ребёнок у каждого прогона стенда (коммитов два) — pid дописываем, а не перезаписываем: иначе ребёнок первого жил
        // сиротой все 30 с (досмотр ctrlc 06.12)
        const string Child = "sleep 30 >/dev/null 2>&1 </dev/null & echo $! >> ../child.pid\n";
        InSample(dir =>
        {
            Git(dir, "config", "core.hooksPath", Hooks);
            Git(dir, "add", "need.txt");
            Commit(dir, true, "", "первый коммит — файл замка есть", "commit", "-q", "-m", "1");
            string gate = GateDir(dir), flock = gate + ".flock", child = Path.Combine(Path.GetDirectoryName(gate)!, "child.pid");
            string inode = Run(dir, null, "/usr/bin/stat", "-f", "%i", flock).Output.Trim();
            try
            {
                Write(dir, "h.txt", "h\n");
                Git(dir, "add", "h.txt");
                Commit(dir, true, "", "второй коммит", "commit", "-q", "-m", "2");
                Assert.Equal(0, Run(dir, null, "/usr/bin/lockf", "-k", "-s", "-t", "0", flock, "true").Code,
                    "после коммита замок свободен, хотя ребёнок стенда жив: замок не на fd, который наследуют");
                Assert.Equal(inode, Run(dir, null, "/usr/bin/stat", "-f", "%i", flock).Output.Trim(), "файл замка тот же: без -k lockf удалял бы его");
            }
            finally
            {
                foreach (string line in File.Exists(child) ? File.ReadAllLines(child) : [])
                    if (int.TryParse(line, CultureInfo.InvariantCulture, out int pid))
                        Procs.KillIfAlive(pid); // уже вышел — уже убран
            }
        }, _ => FakeStand + Child);
    }

    [Test("проверка 30.11: lockf — из /usr/bin, подменный из PATH гейт не обманет")]
    public static void Gate_ignores_lockf_from_path()
    {
        InSample(dir =>
        {
            Git(dir, "config", "core.hooksPath", Hooks);
            Git(dir, "add", "need.txt");
            // «lockf» без замка раньше /usr/bin в PATH: пропускает опции и файл и просто запускает команду
            string bin = Path.Combine(Path.GetDirectoryName(dir)!, "подмена");
            Directory.CreateDirectory(bin);
            File.WriteAllText(Path.Combine(bin, "lockf"), "#!/bin/sh\nwhile [ \"${1#-}\" != \"$1\" ]; do [ \"$1\" = -t ] && shift; shift; done\nshift\n[ $# -gt 0 ] && exec \"$@\"\nexit 0\n");
            if (!OperatingSystem.IsWindows())
                File.SetUnixFileMode(Path.Combine(bin, "lockf"), UnixFileMode.UserRead | UnixFileMode.UserWrite | UnixFileMode.UserExecute);
            var env = new Dictionary<string, string> { ["PATH"] = bin + ":" + Environment.GetEnvironmentVariable("PATH") };
            Commit(dir, true, "", "подменный lockf в PATH — гейт берёт /usr/bin/lockf, стенд под замком", env, "commit", "-q", "-m", "1");
        });
    }

    [Test("проверка 30.11: замок свой у каждой рабочей копии")]
    public static void Gate_lock_is_per_worktree()
    {
        InSample(dir =>
        {
            Git(dir, "config", "core.hooksPath", Hooks);
            Git(dir, "add", "need.txt");
            Commit(dir, true, "", "основная копия", "commit", "-q", "-m", "1");
            string other = Path.Combine(Path.GetDirectoryName(dir)!, "вторая копия");
            Git(dir, "worktree", "add", "-q", "-b", "вторая", other);
            using var held = Hold(dir, GateDir(dir) + ".flock", 60);
            try
            {
                Write(other, "w.txt", "w\n");
                Git(other, "add", "w.txt");
                var (code, output) = Run(other, null, "git", "commit", "-q", "-m", "w");
                Assert.Equal(0, code, "коммит во второй копии: " + output);
                Assert.False(output.Contains("гейт занят", StringComparison.Ordinal), "вторая копия не ждёт замка основной: " + output);
            }
            finally { held.Kill(entireProcessTree: true); }
        });
    }

    [Test("проверка 30.11 (G5): сирота-сборка окна в папке гейта — гейт ждёт её конца и только потом гонит стенд")]
    public static void Gate_waits_for_an_orphan_window_build() => InSample(dir =>
    {
        Git(dir, "config", "core.hooksPath", Hooks);
        Git(dir, "add", "need.txt");
        Commit(dir, true, "", "первый коммит — папка гейта готова", "commit", "-q", "-m", "1");
        string gate = GateDir(dir), ran = Path.Combine(Path.GetDirectoryName(gate)!, "stand-ran");
        File.Delete(ran);
        // прошлая сборка окна в папке гейта ещё идёт: её замок Godot с живым pid. pid — через FIFO: гейт читает его в каждом
        // витке ожидания, и запись проходит, только когда он пришёл читать, — каждый виток виден событием (досмотр ctrlc
        // 06.12: пауза 500 мс перед «гейт стоит» под нагрузкой не краснела, а слепла)
        string runLock = Path.Combine(gate, "game", ".godot", "run.lock");
        Directory.CreateDirectory(runLock);
        using var orphan = Process.Start(Psi(dir, null, "/bin/sleep", "60"))!;
        string pidFifo = Path.Combine(runLock, "pid");
        Assert.Equal(0, Run(dir, null, "/usr/bin/mkfifo", pidFifo).Code, "FIFO для pid сироты");
        Background? commit = null;
        try
        {
            Write(dir, "g.txt", "g\n");
            Git(dir, "add", "g.txt");
            commit = Start(dir, "commit", "-q", "-m", "2");
            Assert.True(Feed(pidFifo, orphan.Id, 30_000), "гейт дошёл до сироты и прочёл её pid: " + commit.Err);
            Assert.True(commit.WaitFor($"ещё идёт прошлый прогон (pid {orphan.Id})", 15_000), "гейт ждёт сироту сборки окна: " + commit.Err);
            Assert.True(Feed(pidFifo, orphan.Id, 15_000), "гейт вернулся проверить сироту — ждёт, а не пошёл дальше: " + commit.Err);
            Assert.False(commit.P.HasExited, "пока сирота жива, гейт стоит: " + commit.Err);
            Assert.False(File.Exists(ran), "стенд в папке гейта ещё не запускался");
            // сирота кончилась: в pid — процесс, которого уже нет. Сироту саму не убиваем: прочитанный pid гейт проверяет
            // (kill -0) уже после записи — убитую раньше этой проверки он увидел бы мёртвой на прошлом витке, и третьего
            // чтения не было бы (досмотр ctrlc 06.12: «медленный гейт», 1 с между чтением pid и kill -0, валил тест каждый раз)
            int gone;
            using (var done = Process.Start(new ProcessStartInfo("/usr/bin/true"))!)
            {
                done.WaitForExit();
                gone = done.Id;
            }
            Assert.True(Feed(pidFifo, gone, 15_000), "гейт проверил сироту после её конца: " + commit.Err);
            Assert.True(commit.P.WaitForExit(60_000), "сирота кончилась — гейт пошёл дальше: " + commit.Err);
            Assert.Equal(0, commit.P.ExitCode, "и коммит прошёл: " + commit.Err);
            Assert.True(File.Exists(ran), "стенд в папке гейта прошёл после сироты");
        }
        finally
        {
            if (!orphan.HasExited) orphan.Kill();
            commit?.P.Kill(entireProcessTree: true);
        }
    });

    [Test("проверка 30.11: проба замка стенда в папке гейта ответила не 0 и не 75 — гейт стоит с причиной, а не ждёт вечно")]
    public static void Gate_stops_when_the_stand_lock_cannot_be_probed() => InSample(dir =>
    {
        Git(dir, "config", "core.hooksPath", Hooks);
        Git(dir, "add", "need.txt");
        Commit(dir, true, "", "первый коммит — папка гейта готова", "commit", "-q", "-m", "1");
        string gate = GateDir(dir), ran = Path.Combine(Path.GetDirectoryName(gate)!, "stand-ran");
        File.Delete(ran);
        string standLock = Path.Combine(gate, ".stand.flock");
        File.WriteAllText(standLock, "");
        if (OperatingSystem.IsWindows()) return; // проект только под macOS; проверка — для анализатора
        File.SetUnixFileMode(standLock, UnixFileMode.None); // файл не открыть: lockf отвечает 73, а не «занят»
        try
        {
            Write(dir, "g.txt", "g\n");
            Git(dir, "add", "g.txt");
            var sw = Stopwatch.StartNew();
            var (code, output) = Run(dir, null, "git", "commit", "-q", "-m", "2");
            Assert.True(code > 0, $"гейт стоит (код {code}), а не ждёт вечно: {output}");
            Assert.True(sw.Elapsed < TimeSpan.FromSeconds(30), "и стоит сразу: " + sw.Elapsed);
            Assert.Contains("замок стенда в папке гейта не проверить (lockf ответил 73)", output, "сказано, что не так");
            Assert.False(File.Exists(ran), "стенд в папке гейта не запускался");
            Assert.Equal("1", Git(dir, "log", "-1", "--format=%s").Trim(), "в истории — только первый коммит");
        }
        finally
        {
            File.SetUnixFileMode(standLock, UnixFileMode.UserRead | UnixFileMode.UserWrite);
        }
    });
}
