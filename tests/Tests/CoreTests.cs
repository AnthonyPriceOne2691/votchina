using System.Text.Json.Nodes;
using Votchina.Core;
using Votchina.Core.Balance;
using Votchina.Core.Rules;

namespace Votchina.Tests;

public static class FxTests
{
    [Test]
    public static void Parse_exact_and_refuses_four_decimals()
    {
        Assert.Equal(1250L, Fx.FromDecimal(1.25m).Raw, "1,25");
        Assert.Equal(-500L, Fx.FromDecimal(-0.5m).Raw, "−0,5");
        Assert.Throws<FormatException>(() => Fx.FromDecimal(0.0005m), "четыре знака после запятой");
    }

    [Test]
    public static void Rounding_is_half_away_from_zero()
    {
        Assert.Equal(2L, Fx.DivRound(3, 2), "1,5 → 2");
        Assert.Equal(-2L, Fx.DivRound(-3, 2), "−1,5 → −2");
        Assert.Equal(1L, Fx.DivRound(4, 3), "1,33 → 1");
        Assert.Equal(Fx.FromDecimal(0.333m), Fx.One / Fx.Of(3), "1/3 в тысячных");
        Assert.Equal(Fx.FromDecimal(0.667m), Fx.Of(2) / Fx.Of(3), "2/3 в тысячных");
    }

    [Test]
    public static void Multiply_keeps_scale()
    {
        Assert.Equal(Fx.FromDecimal(1.625m), Fx.FromDecimal(1.25m) * Fx.FromDecimal(1.3m), "1,25 × 1,3");
        Assert.Equal(Fx.Of(6), Fx.FromDecimal(1.5m) * 4L, "1,5 × 4");
    }

    [Test]
    public static void Russian_format()
    {
        Assert.Equal("1,25", Fx.FromDecimal(1.25m).ToString());
        Assert.Equal("−3", Fx.Of(-3).ToString());
        Assert.Equal("12 500", Ru.Num(12500L));
    }
}

public static class StageTests
{
    [Test]
    public static void Order_and_latin_hint()
    {
        Assert.True(Stages.Index("0а") < Stages.Index("1"), "0а раньше 1");
        Assert.True(Stages.Index("2б") < Stages.Index("3"), "2б раньше 3");
        var e = Assert.Throws<ArgumentException>(() => Stages.Index("0a"), "латинская a");
        Assert.Contains("латинская", e.Message);
    }
}

public static class BalanceTests
{
    static LoadResult Real() => BalanceLoader.LoadDir(Repo.Balance);

    /// <summary>Загрузить таблицы, подменив один файл (подсадка ошибки).</summary>
    public static LoadResult With(string file, Func<string, string> patch) =>
        BalanceLoader.Load(name => name == file ? patch(Repo.ReadBalance(name)) : Repo.ReadBalance(name));

    [Test]
    public static void Real_tables_load()
    {
        var r = Real();
        Assert.True(r.Ok, "таблицы грузятся: " + string.Join("; ", r.Errors.Select(e => $"{e.File} {e.Path}: {e.Text}")));
        Assert.True(r.Data!.Entries.Count > 200, $"чисел больше 200 (их {r.Data.Entries.Count})");
    }

    [Test]
    public static void Every_number_knows_path_and_stage()
    {
        var d = Real().Data!;
        foreach (var e in d.Entries)
        {
            Assert.True(e.Path.Length > 0, "у числа есть путь");
            Assert.True(Stages.IsKnown(e.EffectiveStage), $"у {e.Path} известный этап, а не «{e.EffectiveStage}»");
        }
        var loss = d.People.Hunger.LossAwake;
        Assert.Equal("people.hunger.loss_awake", loss.Path);
        Assert.Equal("2", loss.EffectiveStage);
        Assert.Equal("5", d.Money.Wages.Guard.EffectiveStage, "раздел со своим этапом");
        Assert.Equal("6", d.Money.Wages.Warrior.EffectiveStage, "своя пометка числа сильнее раздела");
    }

    [Test]
    public static void Unknown_field_is_an_error()
    {
        var r = With("people", t => t.Replace("\"loss_awake\": {", "\"loss_awak\": {", StringComparison.Ordinal));
        Assert.False(r.Ok, "опечатка в имени поля проходит");
        Assert.Contains("loss_awak", string.Join(" ", r.Errors.Select(e => e.Text)));
    }

    [Test]
    public static void Missing_required_is_an_error()
    {
        var r = With("time", t => t.Replace("\"unit\": \"ч\", \"st\": \"решено\", \"note\": \"в любом сезоне; ночью спят дома\"", "\"note\": \"в любом сезоне\"", StringComparison.Ordinal));
        Assert.False(r.Ok, "число без единицы и пометки проходит");
        Assert.Contains("нет обязательного поля", string.Join(" ", r.Errors.Select(e => e.Text)));
    }

    [Test]
    public static void Four_decimals_are_an_error()
    {
        var r = With("seasons", t => t.Replace("\"spring\": 0.6, \"summer\": 1, \"autumn\": 0.4", "\"spring\": 0.6001, \"summer\": 1, \"autumn\": 0.4", StringComparison.Ordinal));
        Assert.False(r.Ok, "0,6001 проходит");
        Assert.Contains("трёх знаков", string.Join(" ", r.Errors.Select(e => e.Text)));
    }

    [Test]
    public static void Unknown_status_is_an_error()
    {
        var r = With("map", t => t.Replace("\"v\": 3, \"unit\": \"м\", \"st\": \"решено\"", "\"v\": 3, \"unit\": \"м\", \"st\": \"решенo\"", StringComparison.Ordinal));
        Assert.False(r.Ok, "пометка с латинской «o» проходит");
    }

    [Test]
    public static void Open_number_throws_with_its_path()
    {
        // Число открываем сами: тест не должен зависеть от того, какие числа в таблицах сейчас открыты
        // (29.11 запас рыбы получил число, и прежний тест упал бы молча на следующем открытом).
        var d = BalanceLoader.Load(name =>
        {
            string text = File.ReadAllText(Path.Combine(Repo.Balance, name + ".json"));
            if (name != "map") return text;
            var root = JsonNode.Parse(text)!;
            var fish = root["nature"]!["fish_stock"]!.AsObject();
            fish.Remove("v");
            fish["st"] = "открыто";
            return root.ToJsonString();
        }).Data!;
        var e = Assert.Throws<MissingNumberException>(() => _ = d.Map.Nature.FishStock.Value, "открытое число");
        Assert.Equal("map.nature.fish_stock", e.ParamPath);
    }
}

public static class RulesTests
{
    static BalanceData D => BalanceLoader.LoadDir(Repo.Balance).Data!;

    [Test("7.1")]
    public static void Summer_daily_loss_80_to_94()
    {
        var d = D;
        Assert.Equal(Fx.Of(80), Hunger.LossPerDay(d, Season.Summer, heavyRole: false, coldHouse: false), "лёгкая работа летом");
        Assert.Equal(Fx.Of(94), Hunger.LossPerDay(d, Season.Summer, heavyRole: true, coldHouse: false), "тяжёлая работа летом");
    }

    [Test("7.1")]
    public static void Multipliers_are_capped()
    {
        var d = D;
        Fx perHour = Hunger.LossPerHour(d, Season.Winter, asleep: false, heavyWork: true, coldHouse: true);
        Fx cap = d.People.Hunger.LossAwake.Value * d.People.Hunger.MultCap.Value;
        Assert.True(perHour <= cap, $"убыль {perHour} не выше потолка {cap}");
    }

    [Test("7.4")]
    public static void Speed_floor_is_70_percent()
    {
        var d = D;
        Assert.Equal(Fx.FromDecimal(0.7m), Hunger.WorkSpeed(d, Fx.Zero), "при нуле сытости");
        Assert.Equal(Fx.One, Hunger.WorkSpeed(d, Fx.Of(40)), "от 40 — полная");
        Assert.Equal(Fx.FromDecimal(0.85m), Hunger.WorkSpeed(d, Fx.Of(20)), "на полпути — 0,85");
        for (int s = 0; s <= 100; s++)
            Assert.True(Hunger.WorkSpeed(d, Fx.Of(s)) >= Fx.FromDecimal(0.7m), $"закон 10 при сытости {s}");
    }

    [Test("8.1")]
    public static void Disease_cap_6x()
    {
        var d = D;
        var worst = new Disease.Risk(Cold: true, Weak: true, Crowded: true, Famine: true, Bath: false, Variety: false);
        Assert.Equal(Fx.Of(6), Disease.Mult(d, worst), "×2 × 2 × 1,5 × 1,5 = 9 → потолок 6");
        Assert.Equal(Fx.FromDecimal(0.24m), Disease.DailyChancePct(d, Season.Summer, new(false, false, false, false, false, Variety: true)), "лето, сытый город");
    }

    [Test("9.2")]
    public static void Conditions_levels()
    {
        var d = D;
        var good = new Conditions.House(Winter: false, HasFirewood: false, AvgFullness: Fx.Of(70), Variety: true, VegSet: false, Bath: false, Church: false, Crowded: false);
        Assert.Equal(Conditions.Level.Good, Conditions.LevelOf(d, Conditions.Score(d, good)), "сыты и разнообразно");
        var cold = good with { Winter = true, HasFirewood = false, Variety = false, AvgFullness = Fx.Of(50) };
        Assert.Equal(Conditions.Level.Bad, Conditions.LevelOf(d, Conditions.Score(d, cold)), "зимой без дров");
        var veg = good with { Variety = false, VegSet = true };
        Assert.Equal(Fx.Of(2), Conditions.Score(d, veg), "набор овощей даёт +1 (решено 29.11)");
    }

    [Test("11")]
    public static void Field_net_and_winter()
    {
        var d = D;
        Assert.Equal(Fx.Of(20), Field.NetYield(d, Fx.One), "30 − 10 семян");
        Assert.True(Field.GrowDays(d, Season.Winter) is null, "зимой поле не растёт");
        Assert.Equal(Fx.Of(10), Field.GrowDays(d, Season.Spring)!.Value, "весной 6 ÷ 0,6");
    }
}
