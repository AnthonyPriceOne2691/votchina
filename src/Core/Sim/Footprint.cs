using Votchina.Core.Maps;

namespace Votchina.Core.Sim;

/// <summary>
/// Целые синус и косинус на целые градусы (механика 14.5): значения × 65 536 из таблицы, без дробей —
/// одна и та же постройка ложится на те же клетки на любой машине.
/// </summary>
public static class Trig
{
    public const int One = 65536;

    // sin 0°…90° × 65 536, округлено; остальное — по симметрии.
    static ReadOnlySpan<int> Quarter =>
    [
        0, 1144, 2287, 3430, 4572, 5712, 6850, 7987, 9121, 10252, 11380, 12505, 13626, 14742, 15855, 16962, 18064, 19161,
        20252, 21336, 22415, 23486, 24550, 25607, 26656, 27697, 28729, 29753, 30767, 31772, 32768, 33754, 34729, 35693,
        36647, 37590, 38521, 39441, 40348, 41243, 42126, 42995, 43852, 44695, 45525, 46341, 47143, 47930, 48703, 49461,
        50203, 50931, 51643, 52339, 53020, 53684, 54332, 54963, 55578, 56175, 56756, 57319, 57865, 58393, 58903, 59396,
        59870, 60326, 60764, 61183, 61584, 61966, 62328, 62672, 62997, 63303, 63589, 63856, 64104, 64332, 64540, 64729,
        64898, 65048, 65177, 65287, 65376, 65446, 65496, 65526, 65536,
    ];

    public static int Sin(int deg)
    {
        int d = ((deg % 360) + 360) % 360;
        return d switch
        {
            <= 90 => Quarter[d],
            <= 180 => Quarter[180 - d],
            <= 270 => -Quarter[d - 180],
            _ => -Quarter[360 - d],
        };
    }

    /// <summary>Косинус через синус со сдвигом на 90°; угол сначала по модулю 360 — без переполнения на краях int.</summary>
    public static int Cos(int deg) => Sin(deg % 360 + 90);
}

/// <summary>
/// Постройка как повёрнутый прямоугольник (механика 14.5): середина (Cx, Cy) в сантиметрах от угла карты, угол в градусах 0–359,
/// размер W × H в клетках до поворота. Оси: u — вдоль ширины (на восток при 0°), n — наружу от передней стороны
/// (на юг при 0°, как вход в каркасе 0б). Угол растёт по часовой на карте, где x — восток, y — юг.
/// </summary>
public readonly record struct Footprint(int Cx, int Cy, int Angle, int W, int H)
{
    long Ux => Trig.Cos(Angle);
    long Uy => Trig.Sin(Angle);
    long Nx => -Trig.Sin(Angle);
    long Ny => Trig.Cos(Angle);

    /// <summary>Точка строго внутри прямоугольника, раздутого на grow см с каждой стороны.</summary>
    public bool Inside(long px, long py, int cell, long grow = 0)
    {
        long dx = px - Cx, dy = py - Cy;
        long du = dx * Ux + dy * Uy, dn = dx * Nx + dy * Ny;
        long hu = ((long)W * cell / 2 + grow) * Trig.One, hn = ((long)H * cell / 2 + grow) * Trig.One;
        return Math.Abs(du) < hu && Math.Abs(dn) < hn;
    }

    /// <summary>
    /// Занятые клетки: середина клетки или одна из четырёх точек на полпути к её углам (± четверть клетки) — строго внутри.
    /// Порядок — по индексу клетки. Середина — для полноты правила 14.5: постройка не меньше клетки не накрывает её одну,
    /// без четвертной точки (перебор 30.11: 2,2 млн мест, ни одного), поэтому её порча тестом не видна.
    /// </summary>
    public int[] Cells(MapData map, int cell)
    {
        long reach = ((long)W + H) * cell / 2 + cell;
        int x0 = Math.Max(0, FloorDiv(Cx - reach, cell)), x1 = Math.Min(map.Size - 1, FloorDiv(Cx + reach, cell));
        int y0 = Math.Max(0, FloorDiv(Cy - reach, cell)), y1 = Math.Min(map.Size - 1, FloorDiv(Cy + reach, cell));
        var list = new List<int>();
        int q = cell / 4;
        for (int y = y0; y <= y1; y++)
            for (int x = x0; x <= x1; x++)
            {
                long mx = (long)x * cell + cell / 2, my = (long)y * cell + cell / 2;
                if (Inside(mx, my, cell) || Inside(mx - q, my - q, cell) || Inside(mx + q, my - q, cell)
                    || Inside(mx - q, my + q, cell) || Inside(mx + q, my + q, cell))
                    list.Add(y * map.Size + x);
            }
        return [.. list];
    }

    /// <summary>
    /// Клетки опоры (физика, производство §16: всё стоит на опоре) — все клетки, которых прямоугольник касается площадью, и
    /// те, что след задевает краем, а пять точек <see cref="Cells"/> их не видят: стена заходила на воду до 0,75 м даже под 0°.
    /// Касание по одной границе — не касание. Разделяющие оси — стороны клетки и стороны прямоугольника, всё в целых:
    /// координаты удвоены (половины сторон в см бывают нечётными) и × One. Порядок — по индексу клетки.
    /// </summary>
    public int[] Touched(MapData map, int cell)
    {
        ArgumentNullException.ThrowIfNull(map);
        long reach = ((long)W + H) * cell / 2 + cell;
        int x0 = Math.Max(0, FloorDiv(Cx - reach, cell)), x1 = Math.Min(map.Size - 1, FloorDiv(Cx + reach, cell));
        int y0 = Math.Max(0, FloorDiv(Cy - reach, cell)), y1 = Math.Min(map.Size - 1, FloorDiv(Cy + reach, cell));
        long w2 = (long)W * cell, h2 = (long)H * cell; // стороны — это удвоенные половины
        long ax = Math.Abs(Ux), ay = Math.Abs(Uy), bx = Math.Abs(Nx), by = Math.Abs(Ny);
        long rx = w2 * ax + h2 * bx, ry = w2 * ay + h2 * by, sq = (long)cell * Trig.One;
        var list = new List<int>();
        for (int y = y0; y <= y1; y++)
            for (int x = x0; x <= x1; x++)
            {
                long dx = 2L * x * cell + cell - 2L * Cx, dy = 2L * y * cell + cell - 2L * Cy;
                if (Math.Abs(dx) * Trig.One >= rx + sq || Math.Abs(dy) * Trig.One >= ry + sq) continue;
                if (Math.Abs(dx * Ux + dy * Uy) >= w2 * Trig.One + cell * (ax + ay)) continue;
                if (Math.Abs(dx * Nx + dy * Ny) >= h2 * Trig.One + cell * (bx + by)) continue;
                list.Add(y * map.Size + x);
            }
        return [.. list];
    }

    /// <summary>
    /// Клетка входа: точка в ahead см перед дверью, по нормали наружу; дверь — на передней стене, сдвинута от её середины
    /// на door см вдоль u (плюс — вправо, если смотреть на дверь снаружи; заявка «сдвиг двери», 30.11). Клетка — где лежит
    /// точка (деление вниз). Пока эту клетку занимает сама постройка, точка уходит ещё на step см: под углом 29–61° внутри
    /// четверти одного шага мало. Своей клетки вход не получает никогда; не вышло и за (W + H) клеток — (−1, −1), вне карты.
    /// </summary>
    public (int X, int Y) Entry(int cell, int door, int ahead, int step, int[] own, int mapSize)
    {
        long cx = Cx, cy = Cy, nx = Nx, ny = Ny, sx = door * Ux, sy = door * Uy;
        (int X, int Y) At(long d) => (FloorDiv(cx + FloorDiv(sx + d * nx, Trig.One), cell), FloorDiv(cy + FloorDiv(sy + d * ny, Trig.One), cell));
        bool Own((int X, int Y) p) => p.X >= 0 && p.Y >= 0 && p.X < mapSize && p.Y < mapSize && Array.IndexOf(own, p.Y * mapSize + p.X) >= 0;
        long d = (long)H * cell / 2 + ahead, limit = d + ((long)W + H) * cell;
        var e = At(d);
        while (Own(e))
        {
            d += Math.Max(step, 1);
            if (d > limit) return (-1, -1);
            e = At(d);
        }
        return e;
    }

    /// <summary>
    /// Прямоугольник, раздутый на полосы m, целиком в карте mapCm × mapCm, ужатой на margin см с каждой стороны
    /// (касание — можно). Край 14.9: край карты — стена соседа, раздутая, как и постройка, на полосу с боков.
    /// Углы — без округления до сантиметра (× 2·One): округлённый вниз угол пускал к правому и нижнему краю на сантиметр ближе.
    /// </summary>
    public bool InsideMap(int cell, int mapCm, Margins m, long margin)
    {
        long lo = 2 * margin * Trig.One, hi = 2 * (mapCm - margin) * Trig.One;
        for (int su = -1; su <= 1; su += 2)
            for (int sn = -1; sn <= 1; sn += 2)
            {
                var (x, y) = Corner2(cell, su, sn, m);
                if (x < lo || y < lo || x > hi || y > hi) return false;
            }
        return true;
    }

    /// <summary>Угол прямоугольника, раздутого на полосы, в см × 2·One: su, sn — ±1 по осям u и n; спереди (sn = +1) — полоса перед дверью.</summary>
    (long X, long Y) Corner2(int cell, int su, int sn, Margins m)
    {
        long hu2 = (long)W * cell + 2 * m.Side, hn2 = (long)H * cell + 2 * (sn > 0 ? m.Front : m.Side);
        return (2L * Cx * Trig.One + su * hu2 * Ux + sn * hn2 * Nx, 2L * Cy * Trig.One + su * hu2 * Uy + sn * hn2 * Ny);
    }

    /// <summary>
    /// Пересекаются ли прямоугольники, раздутые каждый на свои полосы m (14.9: перед дверью — m.Front, с боков и сзади —
    /// m.Side). Раздутый так прямоугольник — тоже прямоугольник, только середина сдвинута вперёд на (Front − Side) / 2.
    /// Разделяющие оси — стороны обоих прямоугольников; всё в целых. Касание — не пересечение.
    /// </summary>
    public static bool Overlap(Footprint a, Footprint b, int cell, Margins m)
    {
        long dx = (long)b.Cx - a.Cx, dy = (long)b.Cy - a.Cy;
        Span<(long X, long Y)> axes = [(a.Ux, a.Uy), (a.Nx, a.Ny), (b.Ux, b.Uy), (b.Nx, b.Ny)];
        foreach (var (lx, ly) in axes)
        {
            long dist = Math.Abs(dx * lx + dy * ly + Shift(b, lx, ly, m) - Shift(a, lx, ly, m));
            if (dist >= Radius(a, lx, ly, cell, m) + Radius(b, lx, ly, cell, m)) return false;
        }
        return true;
    }

    /// <summary>Сдвиг середины раздутого прямоугольника, (Front − Side) / 2 по n, в проекции на ось (lx, ly), × One; поровну полосы — ноль.</summary>
    static long Shift(Footprint f, long lx, long ly, Margins m) => (m.Front - m.Side) * (f.Nx * lx + f.Ny * ly) / (2L * Trig.One);

    /// <summary>Полупроекция раздутого прямоугольника на ось (lx, ly), × One. Половины сторон удвоены — полоса может быть нечётной в см.</summary>
    static long Radius(Footprint f, long lx, long ly, int cell, Margins m)
    {
        long hu2 = (long)f.W * cell + 2 * m.Side, hn2 = (long)f.H * cell + m.Front + m.Side;
        long pu = Math.Abs(f.Ux * lx + f.Uy * ly), pn = Math.Abs(f.Nx * lx + f.Ny * ly);
        return (hu2 * pu + hn2 * pn) / (2L * Trig.One);
    }

    public static int FloorDiv(long a, long b)
    {
        long q = a / b;
        if ((a % b != 0) && ((a < 0) != (b < 0))) q--;
        return checked((int)q);
    }
}

/// <summary>
/// Полосы зазора постройки (механика 14.9), см: перед дверью (Front) и с боков и сзади (Side). Полосы двух построек
/// не пересекаются: бок к боку — 2 × Side, дверью к боку или спине — Front + Side, дверь к двери — 2 × Front.
/// </summary>
public readonly record struct Margins(long Front, long Side);
