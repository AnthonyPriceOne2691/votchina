using System.Text.Json.Nodes;
using Votchina.Core;
using Votchina.Core.Sim;

namespace Votchina.Tests;

/// <summary>Сохранение и хэш (вопрос 9, закон 5) и проба «Детерминизм» (план, «Ранние пробы»).</summary>
public static class SaveTests
{
    static string Fixture(string name) => File.ReadAllText(Path.Combine(Repo.Root, "tests", "Tests", "Fixtures", name));

    [Test("вопрос 9")]
    public static void Format_number_is_the_first_field()
    {
        string json = TestWorld.New().Save();
        Assert.True(json.StartsWith($"{{\n  \"format\": {SaveFormat.Number},", StringComparison.Ordinal), "первое поле — номер формата: " + json[..40]);
        var head = JsonNode.Parse(json)!["head"]!;
        Assert.Equal(TestWorld.B.Fingerprint, (string?)head["tables"], "в шапке — отпечаток таблиц, как у стенда");
        Assert.Equal(8, TestWorld.B.Fingerprint.Length, "отпечаток таблиц — 8 знаков");
    }

    [Test("вопрос 9")]
    public static void Old_or_alien_file_is_refused_in_plain_words()
    {
        string json = TestWorld.New().Save();
        string old = json.Replace($"\"format\": {SaveFormat.Number},", "\"format\": 0,", StringComparison.Ordinal);
        var e = Assert.Throws<SaveException>(() => Game.Load(TestWorld.B, old), "старый формат");
        Assert.Contains("от старой версии", e.Message);
        Assert.Contains("не сохранение", Assert.Throws<SaveException>(() => Game.Load(TestWorld.B, "{\"head\": 1}"), "без номера").Message);
        Assert.Contains("не сохранение", Assert.Throws<SaveException>(() => Game.Load(TestWorld.B, "мусор"), "не JSON").Message);
        var other = JsonNode.Parse(json)!;
        other["head"]!["tables"] = "00000000";
        Assert.Contains("других таблицах", Assert.Throws<SaveException>(() => Game.Load(TestWorld.B, other.ToJsonString()), "другие таблицы").Message);
        Assert.Equal(TestWorld.New().Hash(), Game.Load(TestWorld.B, other.ToJsonString(), otherTables: true).Hash(), "на других таблицах — только явно");
    }

    [Test("вопрос 9")]
    public static void Schema_fingerprint_is_registered_for_the_format_number()
    {
        var last = SaveFormat.History[^1];
        Assert.Equal(SaveFormat.Number, last.Number, "последняя строка истории — текущий номер");
        Assert.Equal(last.Fingerprint, SaveFormat.Fingerprint(),
            "схема сохранения поменялась: подними SaveFormat.Number и допиши в историю новый отпечаток");
        for (int i = 1; i < SaveFormat.History.Length; i++)
        {
            Assert.True(SaveFormat.History[i].Number > SaveFormat.History[i - 1].Number, "номера в истории растут");
            Assert.True(SaveFormat.History[i].Fingerprint != SaveFormat.History[i - 1].Fingerprint, "новый номер — новая схема");
        }
    }

    [Probe("сохранение: отпечаток схемы")]
    [Test("вопрос 9")]
    public static void Probe_fingerprint_sees_a_renamed_or_retyped_field()
    {
        string a = SaveFormat.Fingerprint(typeof(PlantedSave.A));
        Assert.True(a != SaveFormat.Fingerprint(typeof(PlantedSave.Renamed)), "переименованное поле");
        Assert.True(a != SaveFormat.Fingerprint(typeof(PlantedSave.Retyped)), "поле другого типа");
        Assert.True(a != SaveFormat.Fingerprint(typeof(PlantedSave.Added)), "добавленное поле");
        Assert.Equal(a, SaveFormat.Fingerprint(typeof(PlantedSave.A)), "та же схема — тот же отпечаток");
    }

    [Test("закон 5")]
    public static void Save_load_gives_the_same_hash_and_the_same_future()
    {
        var a = TestWorld.New();
        CommandScript.Run(a, "build house 3300 3300\ncheat give log 5\nwait 3h\nbuild fishery 2100 900 15\nwait 1d");
        string json = a.Save();
        var b = Game.Load(TestWorld.B, json);
        Assert.Equal(a.Hash(), b.Hash(), "сохранил и загрузил — тот же хэш");
        Assert.Equal(json, b.Save(), "и тот же файл, вместе с учётом для книги");
        foreach (var g in new[] { a, b })
            CommandScript.Run(g, "build house 4500 7500 200\nwait 7h\ncheat take bread 2\nwait 2d");
        Assert.Equal(a.Hash(), b.Hash(), "и дальше идёт так же (закон 5)");
    }

    [Probe("закон 5")]
    [Test("закон 5")]
    public static void Probe_tampered_save_is_caught_by_the_head_hash()
    {
        var root = JsonNode.Parse(TestWorld.New().Save())!;
        root["state"]!["settlements"]![0]!["kuna"] = 500;
        Assert.Throws<SaveException>(() => Game.Load(TestWorld.B, root.ToJsonString()), "казну поправили руками — ловит сверка учёта");
        root = JsonNode.Parse(TestWorld.New().Save())!;
        root["state"]!["residents"]![0]!["role"] = "carrier";
        var e = Assert.Throws<SaveException>(() => Game.Load(TestWorld.B, root.ToJsonString()), "строителя сделали носильщиком");
        Assert.Contains("хэш", e.Message);
        root = JsonNode.Parse(TestWorld.New().Save())!;
        root["state"]!["events"] = new JsonArray();
        Assert.Throws<SaveException>(() => Game.Load(TestWorld.B, root.ToJsonString()), "очередь событий потеряна");
    }

    [Test("закон 5")]
    public static void Determinism_probe_20_commands_twice_give_one_hash()
    {
        string script = Fixture("determinism-20.txt");
        var r1 = CommandScript.Run(TestWorld.New(), script);
        var r2 = CommandScript.Run(TestWorld.New(), script);
        Assert.Equal(20, r1.Lines.Count(l => l.Outcome is not null), "в пробе 20 команд");
        string all = string.Join("; ", r1.Lines.Where(l => l.Outcome is not null).Select(l => $"{l.Line}: {l.Outcome!.Code}"));
        Assert.Equal(7, r1.Refused, "из них с отказом — семь: " + all);
        Assert.Equal(r1.Hash, r2.Hash, "один файл команд дважды — один хэш");
        Assert.True(r1.Lines.Select(l => l.Outcome?.Code).SequenceEqual(r2.Lines.Select(l => l.Outcome?.Code)), "и те же итоги команд");
    }

    [Test("закон 6")]
    public static void Determinism_probe_refused_commands_do_not_change_the_hash()
    {
        string script = Fixture("determinism-20.txt");
        var full = CommandScript.Run(TestWorld.New(), script);
        var r = CommandScript.Run(TestWorld.New(), WithoutRefused(script, full, TestWorld.New().W.Tick));
        Assert.Equal(0, r.Refused, "без отклонённых строк отказов нет");
        Assert.Equal(full.Hash, r.Hash, "отклонённые команды хэш не меняют");
    }

    /// <summary>
    /// Сценарий без отклонённых строк. Отклонённая «@тик команда» уходит без команды, но не без времени: на её месте —
    /// wait до того же тика. Иначе хэш менял бы не отказ, а пропавший прыжок времени (закон 6 — про команды).
    /// </summary>
    static string WithoutRefused(string script, ScriptResult full, long start)
    {
        string[] lines = script.Split('\n');
        var instead = new Dictionary<int, string>();
        long before = start;
        foreach (var l in full.Lines)
        {
            if (l.Outcome is { Ok: false })
                instead[l.Line] = lines[l.Line - 1].TrimStart().StartsWith('@') ? $"wait {l.Tick - before}" : "";
            before = l.Tick;
        }
        return string.Join('\n', lines.Select((s, i) => instead.TryGetValue(i + 1, out string? x) ? x : s));
    }

    [Test("закон 6")]
    public static void Refused_command_at_a_tick_leaves_its_time_in_the_clean_script()
    {
        // изба в озере по «@» — отказ; без неё сценарий должен прийти к тому же тику и хэшу
        string script = "build house 3300 3300\n@3000 build house 900 900\nwait 1h\nbuild house 4500 3000";
        var full = CommandScript.Run(TestWorld.New(), script);
        Assert.Equal(1, full.Refused, "изба в озере — отказ");
        string clean = WithoutRefused(script, full, TestWorld.New().W.Tick);
        Assert.Contains("wait ", clean.Split('\n')[1], "на месте «@» — wait: " + clean);
        var r = CommandScript.Run(TestWorld.New(), clean);
        Assert.Equal(full.Tick, r.Tick, "тот же тик в конце");
        Assert.Equal(full.Hash, r.Hash, "и тот же хэш");
    }

    [Test("закон 5")]
    public static void Save_in_the_middle_gives_the_same_hash()
    {
        string script = Fixture("determinism-20.txt");
        string[] lines = script.Split('\n');
        var whole = CommandScript.Run(TestWorld.New(), script);
        foreach (int cut in new[] { 5, 12, 20 })
        {
            var a = TestWorld.New();
            CommandScript.Run(a, string.Join('\n', lines.Take(cut)));
            var b = Game.Load(TestWorld.B, a.Save());
            var rest = CommandScript.Run(b, string.Join('\n', lines.Skip(cut)));
            Assert.Equal(whole.Hash, rest.Hash, $"сохранение после строки {cut} и загрузка — тот же хэш в конце");
        }
    }

    [Test("закон 5")]
    public static void Hash_does_not_depend_on_checks_or_view_events()
    {
        string script = Fixture("determinism-20.txt");
        var a = TestWorld.New();
        var b = TestWorld.New();
        b.Checks = false;
        var ra = CommandScript.Run(a, script);
        var rb = CommandScript.Run(b, script);
        a.DrainEvents();
        Assert.Equal(ra.Hash, rb.Hash, "проверки законов и события показа на ход игры не влияют");
    }
}

/// <summary>Подсадки для отпечатка схемы: четыре почти одинаковые записи.</summary>
public static class PlantedSave
{
    public sealed class A { public int Format { get; init; } public string Head { get; init; } = ""; }
    public sealed class Renamed { public int Format { get; init; } public string Header { get; init; } = ""; }
    public sealed class Retyped { public int Format { get; init; } public long Head { get; init; } }
    public sealed class Added { public int Format { get; init; } public string Head { get; init; } = ""; public int More { get; init; } }
}

/// <summary>Партия на карте по зерну: старт ставится на любой карте, одно зерно — одна игра (закон 5).</summary>
public static class GeneratedGameTests
{
    static readonly string Script = "wait 2h\ncheat give log 7\nwait 1d\ncheat take bread 3\nwait 5h";

    [Test("§5")]
    public static void Start_fits_on_every_generated_map()
    {
        var b = TestWorld.B;
        foreach (int size in new[] { b.Map.Size.Small.Value.Whole32, b.Map.Size.Normal.Value.Whole32, b.Map.Size.War.Value.Whole32 })
            for (ulong seed = 1; seed <= 40; seed++)
            {
                var g = Game.New(b, new Settings(seed, size, Season.Summer));
                Assert.Equal(3, g.W.Buildings.Count(x => x.Built), $"карта {size}, зерно {seed}: амбар и две избы");
                Assert.True(g.W.Residents.All(r => r.House != 0), $"карта {size}, зерно {seed}: все по избам");
            }
    }

    [Test("закон 5")]
    public static void Two_runs_of_one_seed_give_one_hash()
    {
        var b = TestWorld.B;
        var s = new Settings(42, b.Map.Size.Small.Value.Whole32, Season.Summer);
        var r1 = CommandScript.Run(Game.New(b, s), Script);
        var r2 = CommandScript.Run(Game.New(b, s), Script);
        var r3 = CommandScript.Run(Game.New(b, s with { Seed = 43 }), Script);
        Assert.Equal(r1.Hash, r2.Hash, "два запуска одного зерна — один хэш");
        Assert.True(r1.Hash != r3.Hash, "другое зерно — другая игра");
    }

    [Test("закон 5")]
    public static void Save_in_the_middle_on_a_generated_map()
    {
        var b = TestWorld.B;
        var s = new Settings(7, b.Map.Size.Normal.Value.Whole32, Season.Winter);
        var whole = CommandScript.Run(Game.New(b, s), Script);
        var a = Game.New(b, s);
        CommandScript.Run(a, "wait 2h\ncheat give log 7\nwait 9h");
        var c = Game.Load(b, a.Save());
        var rest = CommandScript.Run(c, "wait 15h\ncheat take bread 3\nwait 5h");
        Assert.Equal(whole.Hash, rest.Hash, "сохранение посередине на карте по зерну — тот же хэш");
    }
}
