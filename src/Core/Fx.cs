using System.Globalization;

namespace Votchina.Core;

/// <summary>
/// Число ядра: целое в тысячных долях (производство §6). 1,25 хранится как 1250.
/// Одно правило округления на всё ядро: половина — от нуля.
/// В правилах — только Fx; ToDouble — для стенда и отчётов.
/// </summary>
public readonly record struct Fx(long Raw) : IComparable<Fx>
{
    public const long Scale = 1000;
    public static readonly Fx Zero = new(0);
    public static readonly Fx One = new(Scale);

    public static Fx Of(long whole) => new(checked(whole * Scale));

    /// <summary>Точно из десятичной записи; больше трёх знаков после запятой — ошибка.</summary>
    public static Fx FromDecimal(decimal d)
    {
        decimal scaled = d * Scale;
        if (scaled != decimal.Truncate(scaled))
            throw new FormatException(
                $"больше трёх знаков после запятой: {d.ToString(CultureInfo.InvariantCulture)}");
        if (scaled > long.MaxValue || scaled < long.MinValue)
            throw new FormatException("число слишком большое");
        return new((long)scaled);
    }

    public static Fx operator +(Fx a, Fx b) => new(checked(a.Raw + b.Raw));
    public static Fx operator -(Fx a, Fx b) => new(checked(a.Raw - b.Raw));
    public static Fx operator -(Fx a) => new(checked(-a.Raw));
    public static Fx operator *(Fx a, Fx b) => new(DivRound((Int128)a.Raw * b.Raw, Scale));
    public static Fx operator *(Fx a, long k) => new(checked(a.Raw * k));
    public static Fx operator *(long k, Fx a) => new(checked(a.Raw * k));

    public static Fx operator /(Fx a, Fx b)
    {
        if (b.Raw == 0) throw new DivideByZeroException("деление Fx на ноль");
        return new(DivRound((Int128)a.Raw * Scale, b.Raw));
    }

    public static Fx operator /(Fx a, long k)
    {
        if (k == 0) throw new DivideByZeroException("деление Fx на ноль");
        return new(DivRound(a.Raw, k));
    }

    public static bool operator <(Fx a, Fx b) => a.Raw < b.Raw;
    public static bool operator >(Fx a, Fx b) => a.Raw > b.Raw;
    public static bool operator <=(Fx a, Fx b) => a.Raw <= b.Raw;
    public static bool operator >=(Fx a, Fx b) => a.Raw >= b.Raw;

    public int CompareTo(Fx other) => Raw.CompareTo(other.Raw);

    public static Fx Min(Fx a, Fx b) => a.Raw <= b.Raw ? a : b;
    public static Fx Max(Fx a, Fx b) => a.Raw >= b.Raw ? a : b;
    public static Fx Clamp(Fx v, Fx lo, Fx hi) => Max(lo, Min(hi, v));

    /// <summary>Деление с округлением половины от нуля.</summary>
    public static long DivRound(Int128 n, Int128 d)
    {
        if (d < 0) { n = -n; d = -d; }
        Int128 q = n / d, r = n % d;
        if (r * 2 >= d) q += 1;
        else if (r * 2 <= -d) q -= 1;
        return checked((long)q);
    }

    public bool IsWhole => Raw % Scale == 0;
    public double ToDouble() => Raw / (double)Scale;
    public decimal ToDecimal() => Raw / (decimal)Scale;
    public string ToInvariant() => ToDecimal().ToString("0.###", CultureInfo.InvariantCulture);
    public override string ToString() => Ru.Num(ToDecimal());
}
