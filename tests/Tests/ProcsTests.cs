using System.Diagnostics;

namespace Votchina.Tests;

/// <summary>Помощники процессов тестов скриптов (<see cref="Procs"/>, досмотр ctrlc 06.12).</summary>
public static class ProcsTests
{
    [Test("досмотр ctrlc 06.12: убить вышедший pid — красный с причиной, а не ArgumentException")]
    public static void Kill_of_a_finished_pid_says_so()
    {
        int pid;
        using (var done = Process.Start("/usr/bin/true")!)
        {
            Assert.True(done.WaitForExit(30_000), "true вышел");
            pid = done.Id;
        }
        Assert.False(Procs.Alive(pid), "вышедший — не жив");
        var e = Assert.Throws<AssertException>(() => Procs.Kill(pid, "проба"), "убить вышедший pid");
        Assert.Contains($"проба: pid {pid} уже вышел", e.Message, "сказано, кто и почему");
        Procs.KillIfAlive(pid); // уборка вышедшего — без ошибки
    }

    [Test("досмотр ctrlc 06.12: дети процесса — по pid, чтобы сирот убрать и ждать их выхода, а не паузы")]
    public static void Children_are_found_and_killed()
    {
        // «; :» после sleep — чтобы sh не заменил себя sleep (exec) и sleep остался его ребёнком
        using var sh = Process.Start(new ProcessStartInfo("/bin/sh", ["-c", "sleep 30; :"]))!;
        int[] kids = [];
        try
        {
            Procs.Until(() => (kids = Procs.Children(sh.Id)).Length == 1, 30_000, "у sh есть ребёнок — sleep");
            Assert.True(Procs.Alive(kids[0]), "ребёнок жив");
            Procs.Kill(kids[0], "sleep");
            Procs.Until(() => !Procs.Alive(kids[0]), 30_000, "убитый ребёнок вышел");
            Assert.True(sh.WaitForExit(30_000), "sh вышел вслед за ребёнком");
            Assert.Equal(0, Procs.Children(sh.Id).Length, "у вышедшего детей нет");
        }
        finally
        {
            if (!sh.HasExited) sh.Kill(entireProcessTree: true);
            foreach (int k in kids) Procs.KillIfAlive(k);
        }
    }
}
