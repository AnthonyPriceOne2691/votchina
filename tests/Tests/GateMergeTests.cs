using System.Diagnostics;

namespace Votchina.Tests;

/// <summary>
/// Гейт слияния (tools/git-hooks/pre-merge-commit): git merge без конфликтов зовёт его, а не pre-commit, и без него
/// любое обычное слияние проходило мимо гейта (проверка 30.11). Подсадка — пробный репозиторий во временной папке:
/// его stand.sh зелёный, только если a.txt — «ok»; красная ветка заведена в обход гейта (--no-verify).
/// </summary>
public static class GateMergeTests
{
    const string FakeStand = "#!/bin/sh\ngrep -qx ok a.txt || { echo 'a.txt не ok' >&2; exit 1; }\n";

    static string Hooks => Path.Combine(Repo.Root, "tools", "git-hooks");

    [Test("проверка 30.11: слияние с красной веткой гейт отклоняет, с зелёной — пропускает")]
    public static void Merge_runs_the_gate()
    {
        string top = Path.Combine(Path.GetTempPath(), "votchina слияние " + Guid.NewGuid().ToString("N"));
        string dir = Path.Combine(top, "пробный репо");
        Directory.CreateDirectory(dir);
        try
        {
            Git(dir, "init", "-q");
            Git(dir, "config", "user.name", "gate-test");
            Git(dir, "config", "user.email", "gate-test@example.invalid");
            Git(dir, "config", "commit.gpgsign", "false");
            Git(dir, "config", "core.hooksPath", Hooks);
            File.WriteAllText(Path.Combine(dir, "a.txt"), "ok\n");
            File.WriteAllText(Path.Combine(dir, "stand.sh"), FakeStand);
            if (!OperatingSystem.IsWindows())
                File.SetUnixFileMode(Path.Combine(dir, "stand.sh"), UnixFileMode.UserRead | UnixFileMode.UserWrite | UnixFileMode.UserExecute);
            Git(dir, "add", "a.txt", "stand.sh");
            Git(dir, "commit", "-q", "-m", "основа");
            string main = Git(dir, "symbolic-ref", "--short", "HEAD").Trim();

            Git(dir, "checkout", "-q", "-b", "красная");
            File.WriteAllText(Path.Combine(dir, "a.txt"), "bad\n");
            Git(dir, "commit", "-q", "--no-verify", "-am", "красная"); // в обход гейта — так её и не пустил бы pre-commit
            Git(dir, "checkout", "-q", main);
            File.WriteAllText(Path.Combine(dir, "b.txt"), "b\n");
            Git(dir, "add", "b.txt");
            Git(dir, "commit", "-q", "-m", "своя правка"); // не перемотка: слиянию нужен свой коммит
            string head = Git(dir, "rev-parse", "HEAD").Trim();

            var (code, output) = Run(dir, "git", "merge", "--no-edit", "красная");
            Assert.False(code == 0, "слияние с красной веткой не прошло: " + output);
            Assert.Contains("a.txt не ok", output, "это гейт сказал, а не конфликт");
            Assert.Equal(head, Git(dir, "rev-parse", "HEAD").Trim(), "коммита слияния нет");
            Git(dir, "merge", "--abort");

            Git(dir, "checkout", "-q", "-b", "зелёная", head);
            File.WriteAllText(Path.Combine(dir, "c.txt"), "c\n");
            Git(dir, "add", "c.txt");
            Git(dir, "commit", "-q", "-m", "зелёная");
            Git(dir, "checkout", "-q", main);
            var (ok, okOutput) = Run(dir, "git", "merge", "--no-edit", "--no-ff", "зелёная"); // --no-ff: коммит слияния, а не перемотка
            Assert.Equal(0, ok, "слияние с зелёной веткой прошло: " + okOutput);
            Assert.Equal(2, Git(dir, "rev-list", "--parents", "-n", "1", "HEAD").Trim().Split(' ').Length - 1, "это коммит слияния — два родителя");
        }
        finally
        {
            Directory.Delete(top, recursive: true);
        }
    }

    static string Git(string dir, params string[] args)
    {
        var (code, output) = Run(dir, "git", args);
        Assert.Equal(0, code, $"git {string.Join(' ', args)}: {output}");
        return output;
    }

    /// <summary>Без чужих переменных GIT_*: тест идёт и внутри гейта настоящего коммита. Висит дольше минуты — провал.</summary>
    static (int Code, string Output) Run(string dir, string exe, params string[] args)
    {
        var psi = new ProcessStartInfo(exe) { WorkingDirectory = dir, RedirectStandardOutput = true, RedirectStandardError = true };
        foreach (string a in args) psi.ArgumentList.Add(a);
        foreach (string key in psi.Environment.Keys.Where(k => k.StartsWith("GIT_", StringComparison.Ordinal)).ToList())
            psi.Environment.Remove(key);
        using var p = Process.Start(psi)!;
        var err = p.StandardError.ReadToEndAsync();
        var output = p.StandardOutput.ReadToEndAsync();
        if (!p.WaitForExit(60_000))
        {
            p.Kill(entireProcessTree: true);
            return (-1, $"{exe} висит дольше минуты");
        }
        return (p.ExitCode, output.Result + err.Result);
    }
}
