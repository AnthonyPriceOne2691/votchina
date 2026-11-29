using System.Numerics;

namespace Votchina.Core.Maps;

/// <summary>
/// Целочисленный шум для карты (разведка 04, «Генерация карты» и приложение Г): градиентный шум Перлина
/// в фиксированной точке, 1024 — это единица. Дробных чисел нет: одно зерно — одна карта на любой машине.
/// </summary>
internal static class Noise
{
    /// <summary>Единица фиксированной точки.</summary>
    public const int One = 1024;
    const int Frac = One - 1;

    // Восемь направлений градиента ×1024; 724 ≈ 1024 / √2.
    static ReadOnlySpan<int> GradX => [1024, 724, 0, -724, -1024, -724, 0, 724];
    static ReadOnlySpan<int> GradY => [0, 724, 1024, 724, 0, -724, -1024, -724];

    /// <summary>Плавная ступень 6t⁵ − 15t⁴ + 10t³; t и ответ — от 0 до 1024.</summary>
    public static int Fade(int t)
    {
        long x = t;
        return (int)((x * x * x * (6 * x * x - 15L * One * x + 10L * One * One)) >> 40);
    }

    /// <summary>Мягкий подъём: 0 при v ≤ lo, 1024 при v ≥ hi, между — по smoothstep.</summary>
    public static int Ramp(long v, long lo, long hi)
    {
        if (v <= lo) return 0;
        if (v >= hi) return One;
        long t = (v - lo) * One / (hi - lo);
        return (int)((t * t * (3L * One - 2 * t)) >> 20);
    }

    /// <summary>Целый квадратный корень вниз (метод Ньютона от оценки сверху).</summary>
    public static int Sqrt(long v)
    {
        if (v <= 0) return 0;
        long x = 1L << ((BitOperations.Log2((ulong)v) >> 1) + 1);
        while (true)
        {
            long y = (x + v / x) >> 1;
            if (y >= x) return (int)x;
            x = y;
        }
    }

    /// <summary>
    /// Поле шума size × size: сумма октав. periods — шаг решётки в клетках, weights — веса октав.
    /// Значения 0…1023, середина 512: большие пятна дают первые октавы, мелочь — последние.
    /// </summary>
    public static int[] Field(Rng rng, int size, ReadOnlySpan<int> periods, ReadOnlySpan<int> weights)
    {
        var acc = new int[size * size];
        int total = 0;
        for (int o = 0; o < periods.Length; o++)
        {
            Octave(rng, size, periods[o], weights[o], acc);
            total += weights[o];
        }
        // Шум Перлина почти весь лежит в ±0,3 решётки: растягиваем в полтора раза, чтобы поле заняло 0…1023.
        for (int i = 0; i < acc.Length; i++)
            acc[i] = Math.Clamp(512 + acc[i] * 3 / (2 * total), 0, 1023);
        return acc;
    }

    static void Octave(Rng rng, int size, int period, int weight, int[] acc)
    {
        int g = size / period + 3;
        var grad = new byte[g * g];
        for (int i = 0; i < grad.Length; i++) grad[i] = (byte)rng.Next(8);
        int ox = rng.Next(period), oy = rng.Next(period);
        var cx = new int[size];
        var fx = new int[size];
        var ux = new int[size];
        for (int x = 0; x < size; x++)
        {
            int p = (2 * (x + ox) + 1) * One / (2 * period);
            cx[x] = p >> 10;
            fx[x] = p & Frac;
            ux[x] = Fade(fx[x]);
        }
        for (int y = 0; y < size; y++)
        {
            int p = (2 * (y + oy) + 1) * One / (2 * period);
            int fy = p & Frac, v = Fade(fy);
            int row = (p >> 10) * g, next = row + g;
            for (int x = 0; x < size; x++)
            {
                int c = cx[x], f = fx[x], u = ux[x];
                int a = Dot(grad[row + c], f, fy);
                int b = Dot(grad[row + c + 1], f - One, fy);
                int d0 = Dot(grad[next + c], f, fy - One);
                int d1 = Dot(grad[next + c + 1], f - One, fy - One);
                int top = a + (b - a) * u / One;
                int bottom = d0 + (d1 - d0) * u / One;
                acc[y * size + x] += weight * (top + (bottom - top) * v / One);
            }
        }
    }

    static int Dot(int g, int dx, int dy) => (GradX[g] * dx + GradY[g] * dy) / One;

    /// <summary>Плавная кривая из length точек: шум 1D с шагом решётки period; значения в пределах ±512.</summary>
    public static int[] Curve(Rng rng, int length, int period)
    {
        int g = length / period + 2;
        var grad = new int[g];
        for (int i = 0; i < g; i++) grad[i] = rng.Range(-One, One);
        var r = new int[length];
        for (int i = 0; i < length; i++)
        {
            int p = i * One / period;
            int c = p >> 10, f = p & Frac;
            int a = grad[c] * f / One;
            int b = grad[c + 1] * (f - One) / One;
            r[i] = a + (b - a) * Fade(f) / One;
        }
        return r;
    }
}

/// <summary>Действия над слоями карты: расстояния, сглаживание, области, пороги. Клетка (x, y) — индекс y × n + x.</summary>
internal static class Grid
{
    /// <summary>«Далеко»: расстояние до источника, которого нет.</summary>
    public const int Far = 1 << 28;

    // Маска 5×5 для расстояния: 5 — шаг в сторону, 7 — по диагонали, 11 — ходом коня (≈ 5 × клетки, ошибка ~2 %).
    static ReadOnlySpan<int> StepX => [-1, -1, 0, 1, -1, 1, -2, 2];
    static ReadOnlySpan<int> StepY => [0, -1, -1, -1, -2, -2, -1, -1];
    static ReadOnlySpan<int> StepCost => [5, 7, 5, 7, 11, 11, 11, 11];

    /// <summary>Сосед клетки i по стороне k (0…3) или −1 за краем карты.</summary>
    public static int Side(int n, int i, int k)
    {
        int x = i % n;
        return k switch
        {
            0 => x + 1 < n ? i + 1 : -1,
            1 => x > 0 ? i - 1 : -1,
            2 => i + n < n * n ? i + n : -1,
            _ => i >= n ? i - n : -1,
        };
    }

    /// <summary>Расстояние до ближайшей клетки-источника, 5 на клетку. Источника нет — <see cref="Far"/>.</summary>
    public static int[] Distance(int n, bool[] source)
    {
        var d = new int[n * n];
        for (int i = 0; i < d.Length; i++) d[i] = source[i] ? 0 : Far;
        Sweep(d, n, 1);
        Sweep(d, n, -1);
        return d;
    }

    static void Sweep(int[] d, int n, int dir)
    {
        var sx = StepX;
        var sy = StepY;
        var cost = StepCost;
        for (int k = 0; k < n; k++)
        {
            int y = dir > 0 ? k : n - 1 - k;
            for (int j = 0; j < n; j++)
            {
                int x = dir > 0 ? j : n - 1 - j;
                int i = y * n + x, best = d[i];
                if (best == 0) continue;
                for (int m = 0; m < 8; m++)
                {
                    int nx = x + sx[m] * dir, ny = y + sy[m] * dir;
                    if ((uint)nx >= (uint)n || (uint)ny >= (uint)n) continue;
                    int c = d[ny * n + nx] + cost[m];
                    if (c < best) best = c;
                }
                d[i] = best;
            }
        }
    }

    /// <summary>
    /// Срезает обрывы сверху: после него любые две соседние (8 соседей) активные клетки различаются не больше step.
    /// Только опускает — ямы не засыпает.
    /// </summary>
    public static void Envelope(int n, int[] h, bool[] active, int step)
    {
        for (int round = 0; round < 64; round++)
        {
            bool down = EnvelopeSweep(n, h, active, step, 1);
            bool up = EnvelopeSweep(n, h, active, step, -1);
            if (!down && !up) return;
        }
    }

    static bool EnvelopeSweep(int n, int[] h, bool[] active, int step, int dir)
    {
        bool changed = false;
        for (int k = 0; k < n; k++)
        {
            int y = dir > 0 ? k : n - 1 - k;
            for (int j = 0; j < n; j++)
            {
                int x = dir > 0 ? j : n - 1 - j;
                int i = y * n + x;
                if (!active[i]) continue;
                int best = h[i];
                // уже пройденные соседи: сбоку и ряд позади
                for (int dx = -1; dx <= 1; dx++)
                    best = Math.Min(best, Lower(n, h, active, x + dx, y - dir, step));
                best = Math.Min(best, Lower(n, h, active, x - dir, y, step));
                if (best < h[i]) { h[i] = best; changed = true; }
            }
        }
        return changed;
    }

    static int Lower(int n, int[] h, bool[] active, int x, int y, int step)
    {
        if ((uint)x >= (uint)n || (uint)y >= (uint)n) return int.MaxValue;
        int j = y * n + x;
        return active[j] ? h[j] + step : int.MaxValue;
    }

    /// <summary>Сглаживание большинством 3×3 среди разрешённых клеток: крапинки уходят, края мягчают.</summary>
    public static void Majority(int n, bool[] mask, bool[] allowed)
    {
        var was = (bool[])mask.Clone();
        for (int y = 0; y < n; y++)
            for (int x = 0; x < n; x++)
            {
                int i = y * n + x;
                if (!allowed[i]) continue;
                int yes = 0, all = 0;
                for (int dy = -1; dy <= 1; dy++)
                    for (int dx = -1; dx <= 1; dx++)
                    {
                        int ax = x + dx, ay = y + dy;
                        if ((uint)ax >= (uint)n || (uint)ay >= (uint)n || !allowed[ay * n + ax]) continue;
                        all++;
                        if (was[ay * n + ax]) yes++;
                    }
                if (yes * 2 != all) mask[i] = yes * 2 > all;
            }
    }

    /// <summary>Области маски по 4 соседям: номер области у клетки (с 1), размер — sizes[номер]; sizes[0] = 0.</summary>
    public static int[] Label(int n, bool[] mask, List<int> sizes)
    {
        var label = new int[n * n];
        var queue = new int[n * n];
        sizes.Clear();
        sizes.Add(0);
        for (int s = 0; s < label.Length; s++)
        {
            if (!mask[s] || label[s] != 0) continue;
            int id = sizes.Count, head = 0, tail = 0;
            label[s] = id;
            queue[tail++] = s;
            while (head < tail)
            {
                int i = queue[head++];
                for (int k = 0; k < 4; k++)
                {
                    int j = Side(n, i, k);
                    if (j < 0 || !mask[j] || label[j] != 0) continue;
                    label[j] = id;
                    queue[tail++] = j;
                }
            }
            sizes.Add(tail);
        }
        return label;
    }

    /// <summary>Убирает пятна меньше min клеток и заливает такие же дыры (среди разрешённых клеток).</summary>
    public static void Despeckle(int n, bool[] mask, bool[] allowed, int min)
    {
        var sizes = new List<int>();
        var on = Label(n, mask, sizes);
        for (int i = 0; i < mask.Length; i++)
            if (mask[i] && sizes[on[i]] < min) mask[i] = false;
        var holes = new bool[mask.Length];
        for (int i = 0; i < mask.Length; i++) holes[i] = allowed[i] && !mask[i];
        var off = Label(n, holes, sizes);
        for (int i = 0; i < mask.Length; i++)
            if (holes[i] && sizes[off[i]] < min) mask[i] = true;
    }

    /// <summary>Порог: у примерно permille тысячных клеток списка score не меньше порога. score — 0…max.</summary>
    public static int Threshold(int[] score, List<int> cells, int permille, int max)
    {
        var hist = new int[max + 1];
        foreach (int i in cells) hist[Math.Clamp(score[i], 0, max)]++;
        long want = (long)cells.Count * permille / 1000, got = 0;
        for (int t = max; t > 0; t--)
        {
            got += hist[t];
            if (got >= want) return t;
        }
        return 0;
    }

    /// <summary>Ровно count клеток списка с наибольшим score; при равенстве — по порядку списка.</summary>
    public static List<int> Top(int[] score, List<int> cells, int count, int max)
    {
        var chosen = new List<int>(Math.Max(0, count));
        if (count <= 0) return chosen;
        var hist = new int[max + 1];
        foreach (int i in cells) hist[Math.Clamp(score[i], 0, max)]++;
        int t = max, above = 0;
        while (t > 0 && above + hist[t] < count)
        {
            above += hist[t];
            t--;
        }
        int atEdge = count - above;
        foreach (int i in cells)
        {
            int s = Math.Clamp(score[i], 0, max);
            if (s > t) chosen.Add(i);
            else if (s == t && atEdge > 0)
            {
                chosen.Add(i);
                atEdge--;
            }
        }
        return chosen;
    }
}
