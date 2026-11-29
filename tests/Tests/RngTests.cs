using Votchina.Core;

namespace Votchina.Tests;

/// <summary>Свой генератор случайных чисел (план, «Техника»): PCG32, потоки по системам, бросок по ключу.</summary>
public static class RngTests
{
    [Test]
    public static void Pcg32_matches_the_reference_output()
    {
        // Образец PCG (pcg32-demo): pcg32_srandom_r(&rng, 42u, 54u) даёт эти шесть чисел.
        var r = Rng.FromSeed(42, 54);
        uint[] want = [0xa15c02b7, 0x7b47f409, 0xba1d3330, 0x83d2f293, 0xbfa4784b, 0xcbed606e];
        foreach (uint w in want) Assert.Equal(w, r.NextU32(), "PCG32 с зерном 42 и потоком 54");
    }

    [Test]
    public static void First_numbers_of_seed_1_are_frozen()
    {
        // Записаны навсегда (разведка 03): другая последовательность — другие партии у всех зёрен.
        var r = Rng.Create(1, "world");
        uint[] got = [r.NextU32(), r.NextU32(), r.NextU32(), r.NextU32()];
        Assert.Equal(Frozen, string.Join(" ", got.Select(x => x.ToString("x8", System.Globalization.CultureInfo.InvariantCulture))),
            "первые числа потока «world» при зерне 1");
    }

    const string Frozen = "97e69402 d4118ffb a0a3d18f 17668e6f";

    const ulong StrMap = 11370673274833692233UL;

    [Test]
    public static void Streams_are_independent_and_repeatable()
    {
        var a1 = Rng.Create(7, "map");
        var a2 = Rng.Create(7, "map");
        var b = Rng.Create(7, "world");
        var c = Rng.Create(8, "map");
        int sameB = 0, sameC = 0;
        for (int i = 0; i < 1000; i++)
        {
            uint x = a1.NextU32();
            Assert.Equal(x, a2.NextU32(), "один поток при одном зерне повторяется");
            if (x == b.NextU32()) sameB++;
            if (x == c.NextU32()) sameC++;
        }
        Assert.True(sameB < 3 && sameC < 3, $"другие поток и зерно — другие числа (совпало {sameB} и {sameC} из 1000)");
    }

    [Test]
    public static void Bounded_is_in_range_and_roughly_uniform()
    {
        var r = Rng.Create(3, "test");
        int[] hits = new int[6];
        for (int i = 0; i < 60_000; i++) hits[r.Next(6)]++;
        foreach (int h in hits) Assert.True(h is > 9_400 and < 10_600, $"кость в 6 граней: каждая грань около 10 000, вышло {string.Join(", ", hits)}");
        for (int i = 0; i < 1000; i++)
        {
            int v = r.Range(-3, 3);
            Assert.True(v is >= -3 and <= 3, $"Range(−3, 3) дал {v}");
        }
        Assert.Throws<ArgumentOutOfRangeException>(() => r.Next(0), "граница 0");
    }

    [Test]
    public static void Chance_follows_the_share()
    {
        var r = Rng.Create(5, "test");
        int yes = 0, pct = 0;
        for (int i = 0; i < 100_000; i++)
        {
            if (r.Chance(Fx.FromDecimal(0.25m))) yes++;
            if (r.ChancePct(Fx.FromDecimal(0.6m))) pct++;
        }
        Assert.True(yes is > 24_300 and < 25_700, $"доля 0,25: да {yes} из 100 000");
        Assert.True(pct is > 520 and < 680, $"0,6 %: да {pct} из 100 000");
        Assert.False(r.Chance(Fx.Zero), "доля 0 — никогда");
        Assert.True(r.Chance(Fx.One), "доля 1 — всегда");
    }

    [Test]
    public static void State_round_trips_through_text()
    {
        var r = Rng.Create(11, "world");
        for (int i = 0; i < 17; i++) r.NextU32();
        var copy = Rng.FromState(r.State);
        for (int i = 0; i < 100; i++) Assert.Equal(r.NextU32(), copy.NextU32(), "после записи и чтения состояния числа те же");
        Assert.Throws<FormatException>(() => Rng.FromState("12:ac"), "чётное приращение PCG — не состояние");
        Assert.Throws<FormatException>(() => Rng.FromState("nonsense"), "мусор вместо состояния");
    }

    [Test]
    public static void Keyed_roll_is_stable_and_spreads()
    {
        Assert.Equal(Hash.Key(1, 2, 3, 4), Hash.Key(1, 2, 3, 4), "один ключ — один бросок");
        Assert.True(Hash.Key(1, 2, 3, 4) != Hash.Key(1, 2, 3, 5), "соседний ключ — другой бросок");
        Assert.Equal(0xcbf29ce484222325UL, Hash.Str(""), "FNV-1a пустой строки — начальное число FNV");
        Assert.Equal(StrMap, Hash.Str("map"), "хэш имени потока записан навсегда");
        int[] hits = new int[4];
        for (int d = 0; d < 40_000; d++) hits[Hash.Roll(Hash.Key(9, 1, d), 4)]++;
        foreach (int h in hits) Assert.True(h is > 9_400 and < 10_600, $"броски по ключу ровные: {string.Join(", ", hits)}");
    }
}
