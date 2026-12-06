namespace Votchina.Tests;

/// <summary>
/// Грабли sh (находка клиента 06.12, подпись caught в game/godot.sh): /bin/sh на macOS — bash 3.2; в локали UTF-8, как в
/// терминале, в «"«$x»"» он берёт первый байт «»» в имя переменной и печатает пусто и битый байт (в локали C — верно), а
/// «$» вплотную к не-ASCII съедает вместе с первым байтом. Перед не-ASCII имя — только в скобках: «${x}». Тест читает все
/// скрипты sh проекта (*.sh и файлы с первой строкой «#!…sh») и ищет «$имя» и голый «$» вплотную к не-ASCII там, где sh
/// раскрывает: без кавычек, в двойных кавычках, внутри $(…), $((…)), ((…)) и `…`, в теле heredoc с голым ограничителем и
/// в коде в одинарных кавычках у trap, eval и «-c» — его sh раскроет, когда исполнит. Где не раскрывает — не ищет: «\$»,
/// прочие одинарные кавычки, $'…', комментарий, heredoc с ограничителем в кавычках. Разбор сверяет себя: к концу скрипта
/// ничего не открыто, иначе он сбился, и дальше места сбоя сверки нет — это красный, а не молчание. Чего разбор не знает
/// (кавычки внутри ${…} в "…", как «"${x//'"'/}"»), то сбивает его — красный «разбор сбился»: расширь разбор.
/// </summary>
public static class ShellNamesTests
{
    /// <summary>
    /// Скрипты sh проекта: *.sh и файлы с первой строкой «#!…sh» (sh, bash; хуки — без расширения), кроме того, что пишет
    /// сборка, и выхода окна и анимации (<see cref="Repo.Generated(string)"/>). README рядом с хуками — не скрипт.
    /// </summary>
    static List<string> Scripts() => [.. Repo.Files("*").Where(IsScript)];

    static bool IsScript(string file) => file.EndsWith(".sh", StringComparison.OrdinalIgnoreCase) || Shebang(file);

    /// <summary>Первая строка «#!…sh»: программа (или программа после env) кончается на «sh».</summary>
    static bool Shebang(string file)
    {
        var head = new byte[256];
        int n;
        using (var f = File.OpenRead(file)) n = f.ReadAtLeast(head, head.Length, throwOnEndOfStream: false);
        if (n < 2 || head[0] != '#' || head[1] != '!') return false;
        string[] words = System.Text.Encoding.UTF8.GetString(head, 2, n - 2).Split('\n')[0].Split([' ', '\t'], StringSplitOptions.RemoveEmptyEntries);
        string prog = words.Length == 0 ? "" : Path.GetFileName(words[0]);
        if (prog == "env" && words.Length > 1) prog = words[1];
        return prog.EndsWith("sh", StringComparison.Ordinal);
    }

    [Test("находка клиента 06.12: в скриптах sh «$имя» перед не-ASCII — только «${имя}»: bash 3.2 берёт байт в имя")]
    public static void Names_before_non_ascii_are_braced()
    {
        var scripts = Scripts().Select(f => (Name: Path.GetRelativePath(Repo.Root, f), Scan: Glued(File.ReadAllText(f)))).ToList();
        var names = scripts.Select(f => f.Name).ToList();
        foreach (string must in new[] { "stand.sh", Path.Combine("game", "godot.sh"), Path.Combine("tools", "stand-lock.sh"), Path.Combine("tools", "git-hooks", "pre-commit"), Path.Combine("tools", "git-hooks", "pre-merge-commit") })
            Assert.True(names.Contains(must), $"{must} — в обходе: {string.Join(", ", names)}");
        var open = scripts.Where(f => f.Scan.Open is not null).Select(f => $"{f.Name}: {f.Scan.Open}").ToList();
        Assert.True(open.Count == 0, "разбор сбился — к концу скрипта открыто (дальше места сбоя сверки нет): " + string.Join("; ", open));
        var glued = scripts.SelectMany(f => f.Scan.Found.Select(p => $"{f.Name}:{p.Line} ${p.Name}")).ToList();
        Assert.True(glued.Count == 0, "«$имя» вплотную к не-ASCII — пиши «${имя}»: " + string.Join("; ", glued));
    }

    [Test("досмотр shellnames 06.12: скрипт — по .sh или по первой строке «#!…sh»; README у хуков и выход out/ — не скрипты")]
    public static void Scripts_are_found_by_name_and_by_first_line()
    {
        string dir = Path.Combine(Path.GetTempPath(), "votchina скрипты " + Guid.NewGuid().ToString("N"));
        try
        {
            Directory.CreateDirectory(dir);
            var files = new Dictionary<string, string>
            {
                ["run-me"] = "#!/bin/sh\necho 1\n", ["hook"] = "#!/bin/bash\n", ["env-sh"] = "#!/usr/bin/env bash\n", ["lock.sh"] = "# без первой строки\n",
                ["spaced"] = "#! /bin/sh\n", ["README.md"] = "# хуки\n", ["tool.py"] = "#!/usr/bin/python3\n", ["env-py"] = "#!/usr/bin/env python3\n",
                ["empty"] = "", ["note"] = "#\n",
            };
            foreach (var (name, text) in files) File.WriteAllText(Path.Combine(dir, name), text);
            string got = string.Join(", ", files.Keys.Where(n => IsScript(Path.Combine(dir, n))).Order(StringComparer.Ordinal));
            Assert.Equal("env-sh, hook, lock.sh, run-me, spaced", got, "скрипт — по имени .sh или по «#!…sh»; README, python, пустой — нет");
        }
        finally
        {
            if (Directory.Exists(dir)) Directory.Delete(dir, recursive: true);
        }
        foreach (string gen in new[] { "game/out/x.sh", "art/out/x.sh", "art/anim/out/x.sh", "artifacts/x.sh", "src/Core/bin/x.sh", ".git/stand-gate/stand.sh" })
            Assert.True(Repo.Generated(gen), $"{gen} — выход сборки или окна: не читается");
        foreach (string real in new[] { "stand.sh", "art/anim/lupa/lupa.sh", "tools/git-hooks/pre-commit", "docs/out.sh", "tools/out" }) // «out» — файл, а не папка
            Assert.False(Repo.Generated(real), $"{real} — свой файл: читается");
    }

    [Test("находка клиента 06.12, досмотр 06.12: подсадка — «$x» перед не-ASCII находится там, где sh его раскрывает, и только там")]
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
            "echo \"it's $v»\"", // 25: апостроф в двойных кавычках — буква, а не кавычка
            "echo \"a #$u»\"", // 26: «#» в двойных кавычках — не комментарий
            "echo \"$x1»\"", // 27: цифры — часть имени
            "trap 'echo «$t»' EXIT", // 28: код в одинарных кавычках у trap sh раскроет, когда исполнит
            "eval 'echo «$e»'", // 29: и у eval
            "sh -c 'echo \"«$c»\"'", // 30: и у «-c», с двойными кавычками внутри
            "echo \"$«\"", // 31: «$» вплотную к не-ASCII — sh съедает его с первым байтом
            "echo \"$(echo \"it's\") $d»\"", // 32: кавычки внутри $(…) — свои, апостроф там — буква
            "echo $(echo a)#$f«", // 33: «#» сразу за $(…) — часть слова, не комментарий
            "cat <<'END-X'",
            "тело $x«", // ограничитель в кавычках с «-» — не раскрывает, и читается целиком
            "END-X",
            "echo после $g»", // 37: после такого тела сверка идёт дальше
            "cat <<E\"OF\"",
            "тело $x«", // часть ограничителя в кавычках — тело не раскрывается
            "EOF",
            "x=$((2<<n))", // сдвиг в арифметике — не heredoc
            "echo '$k»' конец $h»", // 42: строка — код, а не тело heredoc: '$k»' в одинарных кавычках
            "tr a b <<< \"строка $p»\"", // 43: «<<<» — строка здесь, sh её раскрывает; не heredoc ни с первого «<», ни со второго
            "echo $(((1+2)))#$q«", // 44: «(» внутри $((…)) — глубже; «))» своей глубины кончает, и «#» за ней — часть слова
            "echo $( (echo \"a\") )#$m«", // 45: «(» внутри $(…) — глубже; кончает «)» своей глубины
            "echo \"`echo \"it's\"` $s»\"", // 46: `…` внутри "…" — со своими кавычками
            "cat <<\\EOF",
            "тело $x«", // «\» в ограничителе — тело не раскрывается
            "EOF",
            "x=$(cat <<'EOF'",
            "тело $x«", // heredoc внутри $(…) — тот же разбор: ограничитель в кавычках не раскрывает
            "EOF",
            ")",
            "cat <<EOF",
            "\\$x« ${x}« $(echo D) $r«", // 55: в раскрываемом теле «\$» и «${x}» — нет, $(…) — без вложения, «$r» — да
            "EOF",
            "echo $'две",
            "строки' $o»", // 58: перевод строки внутри $'…' — в счёте
            "echo a \\",
            "$n«", // 60: «\» в конце строки — та же команда, строка в счёте
            "(( n = 1 << 2 ))", // арифметика без «$» — тоже сдвиг, а не heredoc (порча 06.12: разбор сбивался)
            "echo '$k»' $j»", // 62: строка — код: '$k»' в одинарных кавычках, «$j» — да
        ];
        var (found, open) = Glued(string.Join("\n", script));
        Assert.Equal("2:x, 7:x_y, 10:a, 10:b, 12:x, 22:y, 24:w, 25:v, 26:u, 27:x1, 28:t, 29:e, 30:c, 31:, 32:d, 33:f, 37:g, 42:h, 43:p, 44:q, 45:m, 46:s, 55:r, 58:o, 60:n, 62:j",
            string.Join(", ", found.Select(p => $"{p.Line}:{p.Name}")), "находки — ровно там, где sh раскрывает имя");
        Assert.Equal("", open ?? "", "разбор подсадки сошёлся: к концу ничего не открыто");
    }

    [Test("досмотр shellnames 06.12: разбор сбился — к концу скрипта что-то открыто — видно, а не молчаливый пропуск остатка")]
    public static void Parse_drift_is_seen()
    {
        (string Text, string Open)[] cases =
        [
            ("echo \"a", "\"…\""), ("echo 'a", "'…'"), ("echo $'a", "$'…'"), ("echo $(a", "$(…)"), ("echo $(( (1)", "$((…))"),
            ("echo `a", "`…`"), ("cat <<EOF\nтело", "heredoc EOF"), ("cat <<'END-X'\nEND", "heredoc END-X"), ("cat <<EOF", "heredoc EOF"),
            ("trap 'echo \"a' EXIT", "\"…\""), ("echo $(( 1 ) )", "$((…))"), ("echo $(echo \"a)\")", ""), ("echo ok", ""),
        ]; // «)» в кавычках внутри $(…) её не кончает — сошлось
        string got = string.Join("; ", cases.Select(c => $"{c.Text.Replace("\n", "⏎", StringComparison.Ordinal)} → {Glued(c.Text).Open ?? ""}"));
        string want = string.Join("; ", cases.Select(c => $"{c.Text.Replace("\n", "⏎", StringComparison.Ordinal)} → {c.Open}"));
        Assert.Equal(want, got, "что осталось открытым к концу скрипта — названо");
    }

    /// <summary>
    /// «$имя» (и голый «$») вплотную к не-ASCII там, где sh раскрывает: номер строки и имя («» — голый «$»); и что
    /// осталось открытым к концу текста (null — разбор сошёлся).
    /// </summary>
    static (List<(int Line, string Name)> Found, string? Open) Glued(string text)
    {
        var scan = new Scan(text, 1);
        return (scan.Run(), scan.Open);
    }

    /// <summary>
    /// Разбор скрипта sh — ровно настолько, чтобы знать, где sh раскрывает «$имя». Кавычки и подстановки вложены: внутри
    /// "…" — $(…) со своими кавычками, внутри неё — снова "…"; поэтому режим — стек.
    /// </summary>
    sealed class Scan(string s, int first)
    {
        /// <summary>Код; "…"; $(…) — код до своей «)»; $((…)) и ((…)) — арифметика до «))»; `…` — код до «`».</summary>
        enum Mode { Code, Dq, Sub, Math, Tick }

        readonly List<(int Line, string Name)> found = [];
        readonly List<(string Tag, bool Expand, bool Tabs)> docs = [];
        readonly Stack<(Mode Mode, int Depth)> modes = new([(Mode.Code, 0)]); // Depth — открытые «(» внутри $(…) и $((…))
        int line = first;
        int closed = -1; // где кончилась подстановка: «#» сразу за ней — часть слова, а не комментарий

        /// <summary>Что первым осталось открытым к концу текста — разбор сбился или скрипт сломан; null — сошёлся.</summary>
        public string? Open { get; private set; }

        public List<(int Line, string Name)> Run()
        {
            for (int i = 0; i < s.Length;) i = Step(i);
            if (docs.Count > 0) Open ??= $"heredoc {docs[0].Tag}";
            if (modes.Count > 1) Open ??= Now switch { Mode.Dq => "\"…\"", Mode.Sub => "$(…)", Mode.Math => "$((…))", _ => "`…`" };
            return found;
        }

        char At(int k) => k < s.Length ? s[k] : '\0';

        Mode Now => modes.Peek().Mode;

        static bool Head(char c) => char.IsAsciiLetter(c) || c == '_';

        static bool Tail(char c) => char.IsAsciiLetterOrDigit(c) || c == '_';

        int EndOfLine(int k) => s.IndexOf('\n', k) is var e and >= 0 ? e : s.Length;

        void Deeper(int by)
        {
            var (mode, depth) = modes.Pop();
            modes.Push((mode, depth + by));
        }

        int Step(int i)
        {
            char c = s[i];
            if (c == '\n')
            {
                line++;
                return Now is Mode.Code or Mode.Sub or Mode.Tick && docs.Count > 0 ? Bodies(i + 1) : i + 1;
            }
            if (c == '\\')
            {
                if (At(i + 1) == '\n') line++;
                return i + 2;
            }
            return Now switch
            {
                Mode.Dq => InQuotes(i),
                Mode.Math => InMath(i),
                _ => InCode(i),
            };
        }

        /// <summary>Внутри "…": раскрывает «$», открывает $(…) и `…`; апостроф и «#» — буквы.</summary>
        int InQuotes(int i)
        {
            switch (s[i])
            {
                case '"':
                    modes.Pop();
                    return i + 1;
                case '`':
                    modes.Push((Mode.Tick, 0));
                    return i + 1;
                case '$':
                    return Dollar(i);
                default:
                    return i + 1;
            }
        }

        /// <summary>Внутри $((…)): «$» раскрывает, «<<» — сдвиг, а не heredoc; кончается на «))» своей глубины.</summary>
        int InMath(int i)
        {
            switch (s[i])
            {
                case '(':
                    Deeper(1);
                    return i + 1;
                case ')' when modes.Peek().Depth > 0:
                    Deeper(-1);
                    return i + 1;
                case ')' when At(i + 1) == ')':
                    modes.Pop();
                    closed = i + 1;
                    return i + 2;
                case '$':
                    return Dollar(i);
                default:
                    return i + 1;
            }
        }

        /// <summary>Код — сам скрипт, $(…) и `…`.</summary>
        int InCode(int i) => s[i] switch
        {
            '"' => Push(Mode.Dq, i + 1),
            '\'' => Single(i),
            '$' when At(i + 1) == '\'' => Quoted(i + 2),
            '$' => Dollar(i),
            '`' when Now == Mode.Tick => Close(i),
            '`' => Push(Mode.Tick, i + 1),
            '(' when At(i + 1) == '(' => Push(Mode.Math, i + 2), // ((…)) — арифметика, как $((…)): «<<» в ней — сдвиг
            '(' when Now == Mode.Sub => Nest(i),
            ')' when Now == Mode.Sub => modes.Peek().Depth > 0 ? Unnest(i) : Close(i),
            '#' when Comment(i) => EndOfLine(i),
            '<' when At(i + 1) == '<' => At(i + 2) == '<' ? i + 3 : HereDoc(i + 2), // «<<<» — строка здесь, а не heredoc
            _ => i + 1,
        };

        int Push(Mode mode, int next)
        {
            modes.Push((mode, 0));
            return next;
        }

        int Close(int i)
        {
            modes.Pop();
            closed = i;
            return i + 1;
        }

        int Nest(int i)
        {
            Deeper(1);
            return i + 1;
        }

        int Unnest(int i)
        {
            Deeper(-1);
            return i + 1;
        }

        /// <summary>«#» в начале слова — комментарий; за «)» подстановки — нет: «$(…)#» — одно слово.</summary>
        bool Comment(int i) => i == 0 || s[i - 1] is ' ' or '\t' or '\n' or ';' or '&' or '|' or '(' || (s[i - 1] == ')' && closed != i - 1);

        /// <summary>«$» с позиции k: $(…) и $((…)) — вглубь, остальное — <see cref="Name"/>.</summary>
        int Dollar(int k) => At(k + 1) != '(' ? Name(k) : At(k + 2) == '(' ? Push(Mode.Math, k + 3) : Push(Mode.Sub, k + 2);

        /// <summary>
        /// «$» с позиции k без вложений (так и в теле heredoc): вплотную не-ASCII — находка «голый $»; $имя, за которым
        /// вплотную не-ASCII, — находка; дальше — за именем. ${…}, $1, $@ и прочие — не имя, разбор идёт дальше.
        /// </summary>
        int Name(int k)
        {
            char n = At(k + 1);
            if (n > '\x7F')
            {
                found.Add((line, ""));
                return k + 1;
            }
            if (!Head(n)) return k + 1;
            int end = k + 1;
            while (Tail(At(end))) end++;
            if (At(end) > '\x7F') found.Add((line, s[(k + 1)..end]));
            return end;
        }

        /// <summary>
        /// Одинарные кавычки — до закрывающей. Код у trap, eval и «-c» sh раскроет, когда исполнит: его разбираем как скрипт
        /// (досмотр 06.12: trap '…' в godot.sh не проверялся).
        /// </summary>
        int Single(int i)
        {
            int end = s.IndexOf('\'', i + 1);
            if (end < 0)
            {
                Open ??= "'…'";
                end = s.Length;
            }
            if (Code(i))
            {
                var code = new Scan(s[(i + 1)..end], line);
                found.AddRange(code.Run());
                Open ??= code.Open;
            }
            line += s.AsSpan(i + 1, end - i - 1).Count('\n');
            return end + 1;
        }

        /// <summary>Слово перед кавычкой — trap, eval или «-c» (sh -c, bash -c): в кавычках код.</summary>
        bool Code(int i)
        {
            int end = i;
            while (end > 0 && s[end - 1] is ' ' or '\t') end--;
            int from = end;
            while (from > 0 && s[from - 1] is not (' ' or '\t' or '\n' or ';' or '&' or '|' or '(' or ')')) from--;
            return s[from..end] is "trap" or "eval" or "-c";
        }

        /// <summary>$'…': до закрывающей, «\» её не закрывает; переводы строк — в счёт.</summary>
        int Quoted(int k)
        {
            for (; k < s.Length && s[k] != '\''; k++)
            {
                if (s[k] == '\\') k++;
                if (At(k) == '\n') line++;
            }
            if (k >= s.Length) Open ??= "$'…'";
            return k + 1;
        }

        /// <summary>
        /// «<<» и ограничитель — слово целиком: кавычки в нём (хоть у части, «E"OF"») или «\» — тело не раскрывается, сам
        /// ограничитель — без них («'END-X'» — END-X, досмотр 06.12); «<<-» срезает табуляции. Слова нет — не heredoc.
        /// </summary>
        int HereDoc(int k)
        {
            bool tabs = At(k) == '-';
            if (tabs) k++;
            while (At(k) is ' ' or '\t') k++;
            var tag = new System.Text.StringBuilder();
            bool quoted = false;
            int j = k;
            while (j < s.Length && s[j] is not (' ' or '\t' or '\n' or ';' or '&' or '|' or '<' or '>' or '(' or ')'))
            {
                char c = s[j];
                if (c is '\'' or '"')
                {
                    int e = s.IndexOf(c, j + 1) is var q and >= 0 ? q : s.Length;
                    tag.Append(s, j + 1, e - j - 1);
                    (quoted, j) = (true, e + 1);
                }
                else if (c == '\\')
                {
                    tag.Append(At(j + 1));
                    (quoted, j) = (true, j + 2);
                }
                else
                {
                    tag.Append(c);
                    j++;
                }
            }
            if (tag.Length == 0) return k;
            docs.Add((tag.ToString(), !quoted, tabs));
            return Math.Min(j, s.Length);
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
                if (last) return k;
            }
            Open ??= $"heredoc {tag}";
            return k;
        }
    }
}
