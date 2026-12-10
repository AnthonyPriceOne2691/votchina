using System.Diagnostics;

namespace Votchina.Tests;

/// <summary>
/// Гейт коммита (tools/git-hooks/pre-commit) проверяет снимок индекса, а не рабочую папку: в ней правки других сессий.
/// Подсадка — пробный репозиторий во временной папке (с пробелом и кириллицей в пути) со своим stand.sh: тот зелёный,
/// только если a.txt — «ok» и есть need.txt. Настоящий стенд тут не гоняется, поэтому тест быстрый и не зовёт сам себя.
/// </summary>
public static partial class GateTests
{
    // Стенд-подделка сам проверяет, что идёт под замком гейта (проверка 30.11: тест не ловил гейт без замка — сообщение
    // «гейт занят» печатает проба до ожидания), и оставляет метку «стенд был» рядом с папкой гейта.
    const string FakeStand = "#!/bin/sh\n" +
        "/usr/bin/lockf -k -s -t 0 ../stand-gate.flock true; [ $? = 75 ] || { echo 'стенд не под замком гейта' >&2; exit 1; }\n" +
        "[ -z \"${GIT_DIR:-}${GIT_WORK_TREE:-}${GIT_INDEX_FILE:-}\" ] || { echo 'переменные git дошли до стенда' >&2; exit 1; }\n" +
        "touch ../stand-ran\n" +
        "/usr/bin/grep -qx ok a.txt || { echo 'a.txt не ok' >&2; exit 1; }\ntest -f need.txt || { echo 'нет need.txt' >&2; exit 1; }\n";

    static string Hooks => Path.Combine(Repo.Root, "tools", "git-hooks");

    [Test("заявка ведущего 29.11: гейт проверяет то, что коммитится, а не рабочую папку")]
    public static void Gate_checks_the_index_not_the_folder()
    {
        InSample(dir =>
        {
            Gate(dir, false, "нет need.txt", "need.txt есть только в рабочей папке — коммит без него красный");
            Git(dir, "add", "need.txt");
            Gate(dir, true, "", "need.txt в индексе — зелёный");
            Write(dir, "a.txt", "bad\n");
            Gate(dir, true, "", "чужая порча a.txt вне индекса коммит не роняет");
            Git(dir, "add", "a.txt");
            Gate(dir, false, "a.txt не ok", "порча в индексе — красный");

            // «git commit -a» и частичный коммит идут со своим индексом (GIT_INDEX_FILE): гейт смотрит его, а сам его не пишет.
            string alt = Path.Combine(dir, ".git", "commit-index");
            File.Copy(Path.Combine(dir, ".git", "index"), alt);
            var altEnv = new Dictionary<string, string> { ["GIT_INDEX_FILE"] = alt };
            Write(dir, "a.txt", "ok\n");
            GitWith(dir, altEnv, "add", "a.txt");
            Write(dir, "a.txt", "bad\n");
            string before = GitWith(dir, altEnv, "ls-files", "--stage"); // записи, а не байты: write-tree дописывает в индекс кэш деревьев
            Gate(dir, true, "", "индекс коммита — свой, в нём a.txt «ok»", altEnv);
            Assert.Equal(before, GitWith(dir, altEnv, "ls-files", "--stage"), "записи индекса коммита гейт не тронул");
            Assert.Equal("", Git(GateDir(dir), "status", "--short").Trim(), "папка гейта — ровно снимок, её свой индекс в порядке");

            Assert.Equal("bad\n", File.ReadAllText(Path.Combine(dir, "a.txt")), "рабочую папку гейт не трогает");
            Assert.Equal("чужая работа\n", File.ReadAllText(Path.Combine(dir, "чужое.txt")), "чужой файл вне индекса цел");
            Assert.Equal("A  a.txt\nA  need.txt\nA  stand.sh\n?? чужое.txt", Git(dir, "status", "--short").Trim(), "индекс и рабочая папка — как были");
        });
    }

    [Test("заявка ведущего 29.11: гейт в настоящих коммитах — частичный, --amend -a, переменные git, сломанная папка и замок")]
    public static void Gate_in_real_commits()
    {
        InSample(dir =>
        {
            Git(dir, "config", "core.hooksPath", Hooks); // настоящий гейт этого репозитория
            Commit(dir, false, "нет need.txt", "частичный коммит без need.txt — красный", "commit", "-q", "-m", "1", "--", "a.txt", "stand.sh");
            Git(dir, "add", "need.txt");
            Commit(dir, true, "", "всё в индексе — зелёный", "commit", "-q", "-m", "2");

            Write(dir, "a.txt", "bad\n");
            string head = Git(dir, "rev-parse", "HEAD");
            Commit(dir, false, "a.txt не ok", "--amend -a с порчей — красный", "commit", "-q", "--amend", "-a", "--no-edit");
            Assert.Equal(head, Git(dir, "rev-parse", "HEAD"), "--amend не прошёл — HEAD прежний");

            Write(dir, "b.txt", "b\n");
            Git(dir, "add", "b.txt");
            Commit(dir, true, "", "свой файл, а a.txt испорчен только в рабочей папке — зелёный", "commit", "-q", "-m", "3");

            Write(dir, "c.txt", "c\n");
            Git(dir, "add", "c.txt");
            var vars = new Dictionary<string, string> { ["GIT_DIR"] = Path.Combine(dir, ".git"), ["GIT_WORK_TREE"] = dir };
            Commit(dir, true, "", "коммит с GIT_DIR и GIT_WORK_TREE — зелёный", vars, "commit", "-q", "-m", "4");
            Write(dir, "c2.txt", "c\n");
            Git(dir, "add", "c2.txt");
            Commit(dir, true, "", "чужой grep первым в PATH — переменные git до стенда всё равно не дошли", new Dictionary<string, string>(vars) { ["PATH"] = FakeGrep(dir) },
                "commit", "-q", "-m", "4б");

            string gate = GateDir(dir);
            File.WriteAllText(Path.Combine(gate, ".git"), "gitdir: " + Path.Combine(dir, "нет такой папки") + "\n"); // ссылка в никуда
            Write(dir, "d.txt", "d\n");
            Git(dir, "add", "d.txt");
            Commit(dir, true, "", "сломанная папка гейта собирается заново", "commit", "-q", "-m", "5");

            // Замок — flock через lockf: держит его процесс, снимает система. Держателя убили (kill -9) — замок снят сразу,
            // хотя его ребёнок (sleep; у гейта — серверы сборки dotnet) жив: дети замок не наследуют.
            string flock = gate + ".flock";
            using (var dead = Hold(dir, flock, 60)) // секунды — только предел жизни: тест убивает держателя сразу, а не ждёт их конца
            {
                int[] child = [];
                try
                {
                    // ребёнка держателя (sleep) берём до убийства: после него он сирота, и убрать его можно только по pid
                    // (досмотр ctrlc 06.12: сирота жила все 60 с)
                    Procs.Until(() => (child = Procs.Children(dead.Id)).Length == 1, 30_000, "у держателя замка есть ребёнок (sleep)");
                    dead.Kill();
                    dead.WaitForExit();
                    Assert.True(Procs.Alive(child[0]), "ребёнок держателя жив: замок снят не потому, что вышли все");
                    Assert.Equal(0, Run(dir, null, "/usr/bin/lockf", "-k", "-s", "-t", "0", flock, "true").Code, "держатель убит — замок свободен сразу, хотя его ребёнок жив");
                }
                finally
                {
                    dead.Kill(entireProcessTree: true);
                    foreach (int c in child) Procs.KillIfAlive(c);
                }
            }
            Write(dir, "e.txt", "e\n");
            Git(dir, "add", "e.txt");
            Commit(dir, true, "", "держатель замка убит — коммит прошёл", "commit", "-q", "-m", "6");

            // Живой держатель: гейт ждёт и говорит об этом, чужой замок не ломает; держателя не стало — коммит прошёл.
            using (var live = Hold(dir, flock, 60))
            try
            {
                Write(dir, "f.txt", "f\n");
                Git(dir, "add", "f.txt");
                using var commit = Process.Start(Psi(dir, null, "git", "commit", "-q", "-m", "7"))!;
                var err = new System.Text.StringBuilder();
                var waits = new TaskCompletionSource();
                commit.ErrorDataReceived += (_, e) =>
                {
                    if (e.Data is not { } line) return;
                    lock (err) err.AppendLine(line);
                    if (line.Contains("гейт занят другим коммитом", StringComparison.Ordinal)) waits.TrySetResult();
                };
                commit.BeginErrorReadLine();
                var output = commit.StandardOutput.ReadToEndAsync();
                Assert.True(waits.Task.Wait(15_000), "живой замок — гейт ждёт и говорит об этом: " + err);
                Assert.Contains($"держит pid {live.Id}", err.ToString(), "в сообщении — кто держит замок");
                Assert.False(commit.HasExited, "пока держатель жив, коммит ждёт, а не ломает замок");
                live.Kill(entireProcessTree: true);
                Assert.True(commit.WaitForExit(60_000), "держателя не стало — коммит дошёл");
                Assert.Equal(0, commit.ExitCode, "коммит прошёл: " + err + output.Result);
            }
            finally { live.Kill(entireProcessTree: true); }
            Assert.True(File.Exists(flock), "файл замка остаётся: без -k lockf его удаляет, и двое оказываются под замком разных файлов");

            Assert.Equal("bad\n", File.ReadAllText(Path.Combine(dir, "a.txt")), "правка в рабочей папке цела");
            Assert.Equal(" M a.txt\n?? чужое.txt", Git(dir, "status", "--short").TrimEnd(), "рабочая папка — как была: правка и чужой файл");
            Assert.Equal("7", Git(dir, "log", "-1", "--format=%s").Trim(), "зелёные коммиты прошли");
        });
    }

    [Test("проверка ведущего 30.11: индекс поменялся, пока шёл гейт (чужой git add) — отказ, а не непроверенный коммит")]
    public static void Gate_refuses_when_the_index_changes_meanwhile()
    {
        // stand.sh пробы сам делает «чужой git add» в рабочую папку посреди гейта
        InSample(dir =>
        {
            Git(dir, "add", "need.txt");
            Gate(dir, false, "индекс поменялся", "чужой git add посреди гейта — красный");
            Git(dir, "config", "core.hooksPath", Hooks);
            Git(dir, "reset", "-q", "marker");
            Commit(dir, false, "индекс поменялся", "настоящий коммит с чужим git add посреди гейта — красный", "commit", "-q", "-m", "1");
            Assert.False(Run(dir, null, "git", "rev-parse", "-q", "--verify", "HEAD").Code == 0, "коммита нет");
        }, dir => "#!/bin/sh\nprintf 'BROKEN\\n' > '" + Path.Combine(dir, "marker") + "' && git -C '" + dir + "' add marker\n");
    }

    [Test("проверка ведущего 30.11: чужой .git, ветка и ссылка на месте папки гейта — не трогаем, собираем заново")]
    public static void Gate_never_touches_what_is_not_its_own()
    {
        InSample(dir =>
        {
            Git(dir, "add", "need.txt");
            Git(dir, "commit", "-q", "--no-verify", "-m", "основа");
            string other = Path.Combine(Path.GetDirectoryName(dir)!, "другая копия");
            Git(dir, "worktree", "add", "-q", "-b", "другая", other);
            Write(other, "x.txt", "x\n");
            Git(other, "add", "x.txt");
            string otherGit = Git(other, "rev-parse", "--absolute-git-dir").Trim();
            string mainHead = Git(dir, "rev-parse", "HEAD"), otherHead = Git(other, "rev-parse", "HEAD");
            Gate(dir, true, "", "первый прогон");
            string gate = GateDir(dir);

            foreach (string target in new[] { otherGit, Path.Combine(dir, ".git") })
            {
                File.WriteAllText(Path.Combine(gate, ".git"), "gitdir: " + target + "\n");
                Gate(dir, true, "", ".git папки гейта ведёт в чужую git-папку — гейт собирается заново");
            }
            Assert.Equal("A  x.txt", Git(other, "status", "--short", "--untracked-files=no").TrimEnd(), "индекс другой копии цел");
            Assert.Equal(otherHead, Git(other, "rev-parse", "HEAD"), "ветка другой копии на месте");
            Assert.Equal(mainHead, Git(dir, "rev-parse", "HEAD"), "ветка рабочей копии на месте");

            Git(gate, "switch", "-q", "-c", "ветка-в-гейте");
            string branch = Git(dir, "rev-parse", "ветка-в-гейте");
            Write(dir, "b.txt", "b\n");
            Git(dir, "add", "b.txt");
            Gate(dir, true, "", "в папке гейта ветка — гейт её не двигает");
            Assert.Equal(branch, Git(dir, "rev-parse", "ветка-в-гейте"), "ветка в папке гейта на месте");

            Directory.Delete(gate, recursive: true);
            Directory.CreateSymbolicLink(gate, dir);
            Gate(dir, true, "", "ссылка на рабочую папку на месте папки гейта — снята, гейт собран");
            Assert.False(new FileInfo(gate).LinkTarget is not null, "папка гейта — настоящая, не ссылка");
            Assert.False(Directory.Exists(Path.Combine(Path.GetDirectoryName(dir)!, "stand-gate")), "гейт не ушёл рядом с рабочей папкой");
            Assert.Equal("A  b.txt\n?? чужое.txt", Git(dir, "status", "--short").TrimEnd(), "рабочая папка — как была");
        });
    }

    [Test("проверка ведущего 30.11: личный путь и в правленом файле, и в переименованном, и в двоичном — и с чужим grep в PATH")]
    public static void Gate_finds_personal_paths_in_edits_renames_and_binaries()
    {
        string personal = "/" + "Users" + "/someone/x"; // в исходнике целиком не пишем: его не пустил бы сам гейт
        InSample(dir =>
        {
            Write(dir, "doc.md", string.Concat(Enumerable.Range(1, 60).Select(i => $"строка {i} документа\n")));
            Git(dir, "add", "need.txt", "doc.md");
            Git(dir, "commit", "-q", "--no-verify", "-m", "основа");
            Git(dir, "mv", "doc.md", "doc2.md");
            File.AppendAllText(Path.Combine(dir, "doc2.md"), personal + "\n");
            Git(dir, "add", "doc2.md");
            Gate(dir, false, "doc2.md", "git mv и личный путь — красный");
            Git(dir, "reset", "-q", "--hard");
            File.AppendAllText(Path.Combine(dir, "doc.md"), personal + "\n");
            Git(dir, "add", "doc.md");
            Gate(dir, false, "doc.md", "правленый файл с личным путём — красный (проверка 30.11: порча «только новые файлы» выжила)");
            Git(dir, "reset", "-q", "--hard");
            File.WriteAllBytes(Path.Combine(dir, "pic.png"), [0x89, 0x50, 0x00, 0x00, .. System.Text.Encoding.UTF8.GetBytes(personal), 0x00]);
            Git(dir, "add", "pic.png");
            Gate(dir, false, "pic.png", "двоичный файл с личным путём — красный");
            Gate(dir, false, "pic.png", "чужой grep первым в PATH — гейт всё равно видит личный путь", new() { ["PATH"] = FakeGrep(dir) });
        });
    }

    /// <summary>
    /// PATH, где первым стоит grep, что ничего не находит, — как обёртка, которая не ищет в двоичных файлах. Гейт зовёт
    /// /usr/bin/grep полным путём, и от такого grep ни поиск личных путей, ни снятие переменных git не зависят.
    /// </summary>
    static string FakeGrep(string dir)
    {
        string fake = Path.Combine(Path.GetDirectoryName(dir)!, "fake-bin");
        Directory.CreateDirectory(fake);
        Write(fake, "grep", "#!/bin/sh\nexit 1\n");
        if (!OperatingSystem.IsWindows()) // проект только под macOS; проверка — для анализатора
            File.SetUnixFileMode(Path.Combine(fake, "grep"), UnixFileMode.UserRead | UnixFileMode.UserWrite | UnixFileMode.UserExecute);
        return fake + ":" + Environment.GetEnvironmentVariable("PATH");
    }

    /// <summary>Пробный репозиторий: a.txt «ok» и stand.sh в индексе, need.txt и чужой файл — только в рабочей папке.</summary>
    static void InSample(Action<string> act, Func<string, string>? stand = null)
    {
        string top = Path.Combine(Path.GetTempPath(), "votchina гейт " + Guid.NewGuid().ToString("N"));
        string dir = Path.Combine(top, "пробный репо");
        Directory.CreateDirectory(dir);
        try
        {
            Git(dir, "init", "-q");
            Git(dir, "config", "user.name", "gate-test");
            Git(dir, "config", "user.email", "gate-test@example.invalid");
            Git(dir, "config", "commit.gpgsign", "false");
            Git(dir, "config", "core.quotePath", "false");
            Git(dir, "config", "core.hooksPath", Path.Combine(top, "no-hooks")); // хук зовём сами, пока тест не скажет иначе
            Write(dir, "a.txt", "ok\n");
            Write(dir, "stand.sh", stand?.Invoke(dir) ?? FakeStand);
            if (!OperatingSystem.IsWindows()) // проект только под macOS; проверка — для анализатора
                File.SetUnixFileMode(Path.Combine(dir, "stand.sh"), UnixFileMode.UserRead | UnixFileMode.UserWrite | UnixFileMode.UserExecute);
            Git(dir, "add", "a.txt", "stand.sh");
            Write(dir, "need.txt", "x\n");
            Write(dir, "чужое.txt", "чужая работа\n");
            act(dir);
        }
        finally
        {
            Directory.Delete(top, recursive: true);
        }
    }

    /// <summary>Чужой держатель замка гейта: lockf на файле замка и sleep под ним; возвращается, когда замок взят.</summary>
    static Process Hold(string dir, string flock, int seconds)
    {
        var p = Process.Start(Psi(dir, null, "/usr/bin/lockf", "-k", flock, "sleep", seconds.ToString(System.Globalization.CultureInfo.InvariantCulture)))!;
        var sw = Stopwatch.StartNew();
        while (Run(dir, null, "/usr/bin/lockf", "-k", "-s", "-t", "0", flock, "true").Code != 75)
        {
            Assert.True(sw.Elapsed < TimeSpan.FromSeconds(30) && !p.HasExited, "держатель не взял замок за 30 с"); // 30 с — запас на занятую машину (досмотр 06.12)
            Thread.Sleep(20);
        }
        return p;
    }

    static string GateDir(string dir) => Git(dir, "rev-parse", "--path-format=absolute", "--git-path", "stand-gate").Trim();

    static void Write(string dir, string name, string text) => File.WriteAllText(Path.Combine(dir, name), text);

    static void Gate(string dir, bool green, string why, string what, Dictionary<string, string>? env = null) =>
        Expect(Run(dir, env, "bash", Path.Combine(Hooks, "pre-commit")), green, why, what);

    static void Commit(string dir, bool green, string why, string what, params string[] args) => Commit(dir, green, why, what, null, args);

    static void Commit(string dir, bool green, string why, string what, Dictionary<string, string>? env, params string[] args) =>
        Expect(Run(dir, env, "git", args), green, why, what);

    static void Expect((int Code, string Output) r, bool green, string why, string what)
    {
        Assert.Equal(green, r.Code == 0, $"{what} (код {r.Code}): {r.Output}");
        if (!green) Assert.Contains(why, r.Output, what);
    }

    static string Git(string dir, params string[] args) => GitWith(dir, null, args);

    static string GitWith(string dir, Dictionary<string, string>? env, params string[] args)
    {
        var (code, output) = Run(dir, env, "git", args);
        Assert.Equal(0, code, $"git {string.Join(' ', args)}: {output}");
        return output;
    }

    /// <summary>
    /// Запуск без чужих переменных GIT_*: тесты идут и внутри гейта настоящего коммита, а там GIT_INDEX_FILE — индекс
    /// этого коммита. Пробный репозиторий его трогать не должен. Свои переменные — в env. Висит дольше минуты — провал.
    /// </summary>
    static (int Code, string Output) Run(string dir, Dictionary<string, string>? env, string exe, params string[] args)
    {
        using var p = Process.Start(Psi(dir, env, exe, args))!;
        var err = p.StandardError.ReadToEndAsync();
        var output = p.StandardOutput.ReadToEndAsync();
        if (!p.WaitForExit(60_000))
        {
            p.Kill(entireProcessTree: true);
            return (-1, $"{exe} висит дольше минуты");
        }
        return (p.ExitCode, output.Result + err.Result);
    }

    static ProcessStartInfo Psi(string dir, Dictionary<string, string>? env, string exe, params string[] args)
    {
        var psi = new ProcessStartInfo(exe) { WorkingDirectory = dir, RedirectStandardOutput = true, RedirectStandardError = true };
        foreach (string a in args) psi.ArgumentList.Add(a);
        foreach (string key in psi.Environment.Keys.Where(k => k.StartsWith("GIT_", StringComparison.Ordinal)).ToList())
            psi.Environment.Remove(key);
        foreach (var (key, value) in env ?? []) psi.Environment[key] = value;
        return psi;
    }
}
