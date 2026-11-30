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

                // «прошлый прогон» в папке гейта: гейт ждёт его конца до checkout — в это время замок и теряется
                using var orphan = Process.Start(Psi(dir, null, "sleep", "60"))!;
                Directory.CreateDirectory(Path.Combine(gate, ".stand.lock"));
                File.WriteAllText(Path.Combine(gate, ".stand.lock", "pid"), orphan.Id.ToString(CultureInfo.InvariantCulture));
                Background? commit = null;
                try
                {
                    Write(dir, "g.txt", killLockf ? "g\n" : "gg\n");
                    Git(dir, "add", "g.txt");
                    commit = Start(dir, "commit", "-q", "-m", "2");
                    Assert.True(commit.WaitFor("ещё идёт прошлый прогон", 15_000), "гейт ждёт прошлый прогон: " + commit.Err);
                    if (killLockf)
                    {
                        string holder = Run(dir, null, "/usr/sbin/lsof", "-t", "--", flock).Output.Trim();
                        Assert.True(int.TryParse(holder, CultureInfo.InvariantCulture, out int pid), "замок держит lockf: " + holder);
                        Process.GetProcessById(pid).Kill(); // только lockf: bash гейта остаётся сиротой
                    }
                    else File.Delete(flock);
                    orphan.Kill();
                    Assert.True(commit.WaitFor("замок потерян", 15_000), (killLockf ? "lockf убит" : ".flock удалён") + " — гейт видит и стоит: " + commit.Err);
                    Assert.True(commit.P.WaitForExit(15_000) && commit.P.ExitCode != 0, "коммит не прошёл");
                    Thread.Sleep(300); // сирота после «стоп» уже ничего не делает; даём ей выйти
                    Assert.False(File.Exists(ran), "стенд в папке гейта не запускался");
                    Assert.Equal("1", Git(dir, "log", "-1", "--format=%s").Trim(), "в истории — только первый коммит");
                }
                finally
                {
                    orphan.Kill(entireProcessTree: true);
                    commit?.P.Kill(entireProcessTree: true);
                    // порченый гейт мог снести папку гейта: уборка не должна заслонить настоящее сообщение
                    if (Directory.Exists(Path.Combine(gate, ".stand.lock"))) Directory.Delete(Path.Combine(gate, ".stand.lock"), recursive: true);
                }
            }
    });

    [Test("проверка 30.11: дети стенда замок не держат, файл замка тот же")]
    public static void Gate_lock_is_not_inherited_and_keeps_its_file()
    {
        // ребёнок стенда живёт дольше гейта, как серверы сборки MSBuild; его pid — рядом с папкой гейта, чтобы убрать
        const string Child = "sleep 30 >/dev/null 2>&1 </dev/null & echo $! > ../child.pid\n";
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
                        try { Process.GetProcessById(pid).Kill(); } catch (ArgumentException) { } // уже вышел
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
}
