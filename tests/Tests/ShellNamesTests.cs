namespace Votchina.Tests;

/// <summary>
/// Грабли sh (находка клиента 06.12, подпись caught в game/godot.sh): /bin/sh на macOS — bash 3.2; в локали UTF-8, как в
/// терминале, в «"«$x»"» он берёт первый байт «»» в имя переменной и печатает пусто и битый байт (в локали C — верно).
/// Перед не-ASCII имя — только в скобках: «${x}». Тест
/// читает все скрипты sh проекта (*.sh и хуки tools/git-hooks) и ищет «$имя» вплотную к не-ASCII там, где sh раскрывает
/// переменную: без кавычек, в двойных кавычках, в теле heredoc с голым ограничителем. Где не раскрывает — не ищет: «\$»,
/// одинарные кавычки, $'…', комментарий, heredoc с ограничителем в кавычках.
/// </summary>
public static class ShellNamesTests
{
    /// <summary>Скрипты sh проекта: *.sh, кроме того, что пишет сборка, и всё в tools/git-hooks.</summary>
    static List<string> Scripts() =>
        [.. Repo.Files("*.sh").Concat(Directory.EnumerateFiles(Path.Combine(Repo.Root, "tools", "git-hooks"))).Distinct().Order(StringComparer.Ordinal)];

    [Test("находка клиента 06.12: в скриптах sh «$имя» перед не-ASCII — только «${имя}»: bash 3.2 берёт байт в имя")]
    public static void Names_before_non_ascii_are_braced()
    {
        var scripts = Scripts();
        var names = scripts.Select(f => Path.GetRelativePath(Repo.Root, f)).ToList();
        foreach (string must in new[] { "stand.sh", Path.Combine("game", "godot.sh"), Path.Combine("tools", "stand-lock.sh"), Path.Combine("tools", "git-hooks", "pre-commit") })
            Assert.True(names.Contains(must), $"{must} — в обходе: {string.Join(", ", names)}");
        var glued = scripts.SelectMany(f => Glued(File.ReadAllText(f)).Select(p => $"{Path.GetRelativePath(Repo.Root, f)}:{p.Line} ${p.Name}")).ToList();
        Assert.True(glued.Count == 0, "«$имя» вплотную к не-ASCII — пиши «${имя}»: " + string.Join("; ", glued));
    }

    [Test("находка клиента 06.12: подсадка — «$x» перед не-ASCII находится там, где sh его раскрывает, и только там")]
    public static void Glued_names_are_found_where_sh_expands()
    {
        string[] script =
        [
            "#!/bin/sh",
            "echo \"caught «$x»\"", // 2: в двойных кавычках — находка
            "echo \"caught «${x}»\"", // скобки — верно
            "echo 'caught «$x»'", // одинарные кавычки не раскрывают
            "echo \"caught \\$x»\"", // «\$» — не переменная
            "# пример: «$x»", // комментарий
            "echo caught $x_y«", // 7: без кавычек — находка, имя целиком
            "echo 'две", // одинарные кавычки на две строки
            "строки $x«'",
            "echo \"$a«$b»\"", // 10: две находки в строке
            "cat <<EOF",
            "тело $x«", // 12: heredoc с голым ограничителем раскрывает
            "EOF",
            "cat <<'EOF'",
            "тело $x«", // ограничитель в кавычках — не раскрывает
            "EOF",
            "cat <<-\"END\"",
            "\tтело $x«",
            "\tEND",
            "echo $'caught\\'s «$x»'", // $'…' — тоже кавычки, и «\'» их не закрывает
            "echo \"$1«\" \"$@«\" \"$#»\" $((1 << 2))", // особые параметры — один знак; сдвиг в арифметике — не heredoc
            "echo готово $y»", // 22: после heredoc сверка идёт дальше
            "x=1 # «$z»", // комментарий после команды
            "echo a#$w«", // 24: «#» внутри слова — не комментарий
        ];
        Assert.Equal("2:x, 7:x_y, 10:a, 10:b, 12:x, 22:y, 24:w", string.Join(", ", Glued(string.Join("\n", script)).Select(p => $"{p.Line}:{p.Name}")),
            "находки — ровно там, где sh раскрывает имя");
    }

    /// <summary>«$имя» вплотную к не-ASCII там, где sh раскрывает переменную: номер строки и имя.</summary>
    static List<(int Line, string Name)> Glued(string text) => new Scan(text).Run();

    /// <summary>Разбор скрипта sh — ровно настолько, чтобы знать, где sh раскрывает «$имя».</summary>
    sealed class Scan(string s)
    {
        readonly List<(int Line, string Name)> found = [];
        readonly List<(string Tag, bool Expand, bool Tabs)> docs = [];
        int line = 1;
        bool dq;

        public List<(int Line, string Name)> Run()
        {
            for (int i = 0; i < s.Length;) i = Step(i);
            return found;
        }

        char At(int k) => k < s.Length ? s[k] : '\0';

        static bool Head(char c) => char.IsAsciiLetter(c) || c == '_';

        static bool Tail(char c) => char.IsAsciiLetterOrDigit(c) || c == '_';

        int EndOfLine(int k) => s.IndexOf('\n', k) is var e and >= 0 ? e : s.Length;

        int Step(int i)
        {
            char c = s[i];
            if (c == '\n')
            {
                line++;
                return !dq && docs.Count > 0 ? Bodies(i + 1) : i + 1;
            }
            if (c == '\\')
            {
                if (At(i + 1) == '\n') line++;
                return i + 2;
            }
            if (dq)
            {
                dq = c != '"';
                return c == '$' ? Name(i) : i + 1;
            }
            return c switch
            {
                '"' => Open(i),
                '\'' => Quoted(i + 1, escapes: false),
                '$' when At(i + 1) == '\'' => Quoted(i + 2, escapes: true),
                '$' => Name(i),
                '#' when i == 0 || " \t\n;&|()".Contains(s[i - 1], StringComparison.Ordinal) => EndOfLine(i),
                '<' when At(i + 1) == '<' && At(i + 2) != '<' => HereDoc(i + 2),
                _ => i + 1,
            };
        }

        int Open(int i)
        {
            dq = true;
            return i + 1;
        }

        /// <summary>$имя с позиции k: вплотную за именем не-ASCII — находка; дальше — за именем.</summary>
        int Name(int k)
        {
            int from = k + 1, end = from;
            if (!Head(At(from))) return from;
            while (Tail(At(end))) end++;
            if (At(end) > '\x7F') found.Add((line, s[from..end]));
            return end;
        }

        /// <summary>Одинарные кавычки (и $'…' с «\»): до закрывающей, переводы строк — в счёт.</summary>
        int Quoted(int k, bool escapes)
        {
            for (; k < s.Length && s[k] != '\''; k++)
            {
                if (escapes && s[k] == '\\') k++;
                if (At(k) == '\n') line++;
            }
            return k + 1;
        }

        /// <summary>«<<» и ограничитель: в кавычках или с «\» — тело не раскрывается; «<<-» срезает табуляции.</summary>
        int HereDoc(int k)
        {
            bool tabs = At(k) == '-';
            if (tabs) k++;
            while (At(k) is ' ' or '\t') k++;
            char q = At(k);
            bool quoted = q is '\'' or '"' or '\\';
            int from = quoted ? k + 1 : k, end = from;
            if (!Head(At(from))) return k; // «1 << 2» в арифметике — не heredoc
            while (Tail(At(end))) end++;
            docs.Add((s[from..end], !quoted, tabs));
            return q is '\'' or '"' && At(end) == q ? end + 1 : end;
        }

        /// <summary>Тела heredoc по порядку, с начала строки k.</summary>
        int Bodies(int k)
        {
            foreach (var (tag, expand, tabs) in docs) k = Body(k, tag, expand, tabs);
            docs.Clear();
            return k;
        }

        /// <summary>Строки тела до ограничителя; в раскрываемом теле только «\» перед «$» спасает.</summary>
        int Body(int k, string tag, bool expand, bool tabs)
        {
            while (k < s.Length)
            {
                int e = EndOfLine(k);
                string text = s[k..e];
                bool last = (tabs ? text.TrimStart('\t') : text) == tag;
                for (int j = k; expand && !last && j < e; j++)
                {
                    if (s[j] == '\\') j++;
                    else if (s[j] == '$') j = Name(j) - 1;
                }
                k = Math.Min(e + 1, s.Length);
                if (e < s.Length) line++;
                if (last) break;
            }
            return k;
        }
    }
}
