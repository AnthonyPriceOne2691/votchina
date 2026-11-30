using System.Globalization;

namespace Votchina.Core;

/// <summary>
/// Свой генератор случайных чисел (план, «Техника»; производство §6): PCG32 (XSH-RR) М. О'Нил,
/// посев через SplitMix64. System.Random не годится: его последовательность не обещана между версиями .NET.
/// У каждой системы свой поток: <see cref="Create"/> с именем потока. Состояние — два 64-битных числа,
/// в сохранении — строкой hex (<see cref="State"/>), потому что JSON с числами больше 2^53 ненадёжен.
/// </summary>
public sealed class Rng
{
    const ulong Mult = 6364136223846793005UL;

    ulong state;
    readonly ulong inc;

    Rng(ulong state, ulong inc)
    {
        this.state = state;
        this.inc = inc | 1UL;
    }

    /// <summary>Как pcg32_srandom_r(initstate, initseq) из образца PCG: проверяется по его выводу.</summary>
    public static Rng FromSeed(ulong initState, ulong initSeq)
    {
        var r = new Rng(0, (initSeq << 1) | 1UL);
        r.NextU32();
        r.state = unchecked(r.state + initState);
        r.NextU32();
        return r;
    }

    /// <summary>Поток системы: зерно партии и имя потока («map», «world», …) дают независимую последовательность.</summary>
    public static Rng Create(ulong seed, string stream)
    {
        ulong key = Hash.Str(stream);
        return FromSeed(Hash.Mix(seed ^ key), Hash.Mix(unchecked(key + 0x9E3779B97F4A7C15UL)));
    }

    public uint NextU32()
    {
        ulong old = state;
        state = unchecked(old * Mult + inc);
        uint xorshifted = (uint)(((old >> 18) ^ old) >> 27);
        int rot = (int)(old >> 59);
        return (xorshifted >> rot) | (xorshifted << ((-rot) & 31));
    }

    /// <summary>Целое в [0, bound) без перекоса: отбрасываем хвост, как pcg32_boundedrand_r.</summary>
    public int Next(int bound)
    {
        if (bound <= 0) throw new ArgumentOutOfRangeException(nameof(bound), bound, "граница должна быть больше нуля");
        uint b = (uint)bound;
        uint threshold = unchecked(0u - b) % b; // 2^32 mod b — хвост, который отбрасываем
        while (true)
        {
            uint r = NextU32();
            if (r >= threshold) return (int)(r % b);
        }
    }

    /// <summary>Целое от lo до hi включительно.</summary>
    public int Range(int lo, int hi)
    {
        if (hi < lo) throw new ArgumentOutOfRangeException(nameof(hi), hi, $"верх {hi} меньше низа {lo}");
        return lo + Next(checked(hi - lo + 1));
    }

    /// <summary>Да с вероятностью share (доля от 0 до 1, в тысячных).</summary>
    public bool Chance(Fx share) => Next((int)Fx.Scale) < share.Raw;

    /// <summary>Да с вероятностью pct процентов (0,24 % — это Raw 240 из 100 000).</summary>
    public bool ChancePct(Fx pct) => Next(100 * (int)Fx.Scale) < pct.Raw;

    /// <summary>Состояние для сохранения: «state:inc» в hex.</summary>
    public string State => string.Create(CultureInfo.InvariantCulture, $"{state:x16}:{inc:x16}");

    public static Rng FromState(string s)
    {
        var parts = s.Split(':');
        if (parts.Length != 2
            || !ulong.TryParse(parts[0], NumberStyles.AllowHexSpecifier, CultureInfo.InvariantCulture, out ulong st)
            || !ulong.TryParse(parts[1], NumberStyles.AllowHexSpecifier, CultureInfo.InvariantCulture, out ulong inc)
            || (inc & 1UL) == 0)
            throw new FormatException($"состояние генератора не прочитать: «{s}»");
        return new Rng(st, inc);
    }
}

/// <summary>
/// Стабильные хэши: одинаковы на любой машине и при любом запуске (string.GetHashCode меняется от запуска к запуску).
/// «Бросок по ключу» — для посуточных шансов: правка одной системы не сдвигает удачу других.
/// </summary>
public static class Hash
{
    /// <summary>Перемешивание SplitMix64.</summary>
    public static ulong Mix(ulong z)
    {
        unchecked
        {
            z += 0x9E3779B97F4A7C15UL;
            z = (z ^ (z >> 30)) * 0xBF58476D1CE4E5B9UL;
            z = (z ^ (z >> 27)) * 0x94D049BB133111EBUL;
            return z ^ (z >> 31);
        }
    }

    /// <summary>FNV-1a 64 по символам строки (UTF-16, младший байт первым).</summary>
    public static ulong Str(string s)
    {
        ulong h = 14695981039346656037UL;
        foreach (char c in s)
        {
            h = unchecked((h ^ (byte)c) * 1099511628211UL);
            h = unchecked((h ^ (byte)(c >> 8)) * 1099511628211UL);
        }
        return h;
    }

    /// <summary>Ключ из нескольких целых: зерно, цель, житель, сутки…</summary>
    public static ulong Key(ulong seed, long a, long b = 0, long c = 0)
    {
        ulong h = Mix(seed);
        h = Mix(h ^ unchecked((ulong)a));
        h = Mix(h ^ unchecked((ulong)b));
        return Mix(h ^ unchecked((ulong)c));
    }

    /// <summary>Бросок по ключу: целое в [0, bound). Перекос не больше bound / 2^64 — ничтожен.</summary>
    public static int Roll(ulong key, int bound)
    {
        if (bound <= 0) throw new ArgumentOutOfRangeException(nameof(bound), bound, "граница должна быть больше нуля");
        return (int)(key % (ulong)bound);
    }
}
