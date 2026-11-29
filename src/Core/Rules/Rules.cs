using Votchina.Core.Balance;

namespace Votchina.Core.Rules;

// Правила-функции: их зовут и бумажная модель стенда (слой 0), и ядро игры (этап 0б и дальше),
// чтобы считать по одним формулам. Номер в комментарии — правило из «механики ядра».

/// <summary>Сытость и голод (механика §7).</summary>
public static class Hunger
{
    /// <summary>7.1 Убыль сытости за час. Множители сезона, тяжёлой работы и холода вместе — не больше mult_cap.</summary>
    public static Fx LossPerHour(BalanceData b, Season s, bool asleep, bool heavyWork, bool coldHouse)
    {
        var h = b.People.Hunger;
        Fx mult = b.Seasons.People.FullnessLoss[s];
        if (heavyWork && !asleep) mult *= h.HeavyMult.Value;
        if (coldHouse) mult *= h.ColdMult.Value;
        mult = Fx.Min(mult, h.MultCap.Value);
        return (asleep ? h.LossAsleep.Value : h.LossAwake.Value) * mult;
    }

    /// <summary>7.1, 7.3 Убыль за сутки: сон, бодрствование без работы, рабочие часы.</summary>
    public static Fx LossPerDay(BalanceData b, Season s, bool heavyRole, bool coldHouse)
    {
        Fx day = b.Time.Clock.DayHours.Value;
        Fx sleep = b.Time.Day.SleepHours.Value;
        Fx work = b.Time.Day.WorkHours[s];
        Fx idle = day - sleep - work;
        return LossPerHour(b, s, asleep: true, heavyWork: false, coldHouse) * sleep
             + LossPerHour(b, s, asleep: false, heavyWork: false, coldHouse) * idle
             + LossPerHour(b, s, asleep: false, heavyWork: heavyRole, coldHouse) * work;
    }

    /// <summary>7.2 Сколько мер еды данной сытности покрывают убыль.</summary>
    public static Fx MeasuresFor(BalanceData b, Fx fullness, Fx nutrition)
    {
        var h = b.People.Hunger;
        Fx portions = fullness / h.PortionGain.Value;
        return portions * h.PortionMeasure.Value / nutrition;
    }

    /// <summary>7.4 Скорость работы: от full_speed_from — полная, ниже ровно до speed_floor при нуле.</summary>
    public static Fx WorkSpeed(BalanceData b, Fx fullness)
    {
        var h = b.People.Hunger;
        Fx from = h.FullSpeedFrom.Value;
        if (fullness >= from) return Fx.One;
        Fx floor = h.SpeedFloor.Value;
        Fx f = Fx.Max(Fx.Zero, fullness);
        return floor + (Fx.One - floor) * f / from;
    }
}

/// <summary>Болезни (механика §8).</summary>
public static class Disease
{
    public readonly record struct Risk(bool Cold, bool Weak, bool Crowded, bool Famine, bool Bath, bool Variety);

    /// <summary>8.1 Произведение множителей риска, не больше mult_cap.</summary>
    public static Fx Mult(BalanceData b, Risk r)
    {
        var d = b.People.Disease;
        Fx m = Fx.One;
        if (r.Cold) m *= d.ColdMult.Value;
        if (r.Weak) m *= d.WeakMult.Value;
        if (r.Crowded) m *= d.CrowdMult.Value;
        if (r.Famine) m *= d.FamineMult.Value;
        if (r.Bath) m *= d.BathMult.Value;
        if (r.Variety) m *= d.VarietyMult.Value;
        return Fx.Min(m, d.MultCap.Value);
    }

    /// <summary>8.1 Шанс заболеть за сутки, в процентах.</summary>
    public static Fx DailyChancePct(BalanceData b, Season s, Risk r) =>
        b.Seasons.People.DiseaseBase[s] * Mult(b, r);
}

/// <summary>Условия жизни избы (механика §9).</summary>
public static class Conditions
{
    public enum Level { Bad, Ok, Good }

    public readonly record struct House(
        bool Winter, bool HasFirewood, Fx AvgFullness, bool Variety, bool VegSet, bool Bath, bool Church, bool Crowded);

    /// <summary>9.1 Счёт избы.</summary>
    public static Fx Score(BalanceData b, House h)
    {
        var c = b.People.Conditions;
        Fx s = Fx.Zero;
        if (h.Winter) s += h.HasFirewood ? c.Warm.Value : c.Cold.Value;
        if (h.AvgFullness >= c.FedFrom.Value) s += c.Fed.Value;
        else if (h.AvgFullness < c.HungryBelow.Value) s += c.Hungry.Value;
        if (h.Variety) s += c.Variety.Value;
        if (h.VegSet) s += c.VegSet.Value;
        if (h.Bath) s += c.Bath.Value;
        if (h.Church) s += c.Church.Value;
        if (h.Crowded) s += c.Crowd.Value;
        return s;
    }

    /// <summary>9.2 Ступень: хорошие от good_from, сносные от ok_from, ниже — плохие.</summary>
    public static Level LevelOf(BalanceData b, Fx score)
    {
        var c = b.People.Conditions;
        if (score >= c.GoodFrom.Value) return Level.Good;
        if (score >= c.OkFrom.Value) return Level.Ok;
        return Level.Bad;
    }
}

/// <summary>Поле (механика §11).</summary>
public static class Field
{
    /// <summary>Что даёт поле гумна: зерно одно, как кукуруза в «ВиМ» (журнал решений 29.11). Одно место на всё ядро и стенд.</summary>
    public const string Crop = "grain";

    /// <summary>11 Человеко-часы пахаря на клин за цикл: пахота, сев, жатва, молотьба.</summary>
    public static Fx LaborHours(BalanceData b)
    {
        var f = b.Farming.Field;
        return f.PlowHours.Value + f.SowHours.Value + f.ReapHours.Value + f.ThreshHours.Value;
    }

    /// <summary>11 Суток роста в сезоне карты; зимой поле не растёт — null.</summary>
    public static Fx? GrowDays(BalanceData b, Season s)
    {
        Fx mult = b.Seasons.Nature.FieldGrowth[s];
        if (mult.Raw <= 0) return null;
        return b.Farming.Field.GrowDays.Value / mult;
    }

    /// <summary>11 Урожай клина за цикл за вычетом семян, которые поле оставляет само.</summary>
    public static Fx NetYield(BalanceData b, Fx fertility)
    {
        var f = b.Farming.Field;
        return f.Yield.Value * fertility - f.Seeds.Value;
    }
}
