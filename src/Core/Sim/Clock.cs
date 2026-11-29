using System.Globalization;
using Votchina.Core.Balance;

namespace Votchina.Core.Sim;

/// <summary>
/// Время партии (механика §1): тик — 0,1 с на ×1, игровой час — hour_ticks тиков, сутки — day_hours часов.
/// Тик 0 — полночь первых суток. Ядро часов не читает: сколько тиков прогнать, решает тот, кто зовёт (окно, стенд, бот).
/// </summary>
public sealed class Clock
{
    public int HourTicks { get; }
    public int DayHours { get; }
    public int DayTicks => HourTicks * DayHours;

    public Clock(int hourTicks, int dayHours)
    {
        if (hourTicks <= 0 || dayHours <= 0) throw new ArgumentOutOfRangeException(nameof(hourTicks), "час и сутки — больше нуля тиков");
        HourTicks = hourTicks;
        DayHours = dayHours;
    }

    public static Clock From(BalanceData b) => new(b.Time.Clock.HourTicks.Value.Whole32, b.Time.Clock.DayHours.Value.Whole32);

    /// <summary>Сутки партии, с первых.</summary>
    public int Day(long tick) => checked((int)(tick / DayTicks) + 1);

    public int Hour(long tick) => (int)(tick % DayTicks / HourTicks);

    public int Minute(long tick) => (int)(tick % HourTicks * 60 / HourTicks);

    /// <summary>Тиков в часах (часы — Fx, бывают дробные: 0,25 ч дороги).</summary>
    public long Ticks(Fx hours) => Fx.DivRound((Int128)hours.Raw * HourTicks, Fx.Scale);

    /// <summary>Тик начала часа суток hour (Fx) в сутках day.</summary>
    public long At(int day, Fx hour) => checked((long)(day - 1) * DayTicks + Ticks(hour));

    /// <summary>Светлое время по сезону карты (механика §1): от light_from до light_to.</summary>
    public bool Light(BalanceData b, Season s, long tick)
    {
        long inDay = tick % DayTicks;
        return inDay >= Ticks(b.Time.Day.LightFrom[s]) && inDay < Ticks(b.Time.Day.LightTo[s]);
    }

    /// <summary>«сутки 3, 06:15».</summary>
    public string Show(long tick) =>
        string.Create(CultureInfo.InvariantCulture, $"сутки {Day(tick)}, {Hour(tick):00}:{Minute(tick):00}");
}
