using Godot;
using Votchina.Core.Maps;

namespace Votchina.Game;

/// <summary>
/// Рельеф и цвет земли по карте ядра — в любой точке, м. Клетка 3 м, x — восток, y карты — юг (+Z), высота клетки — её середина.
/// Высота суши — сплайн Катмулла — Рома по серединам клеток с ограничением перехлёста: в середине клетки — ровно высота
/// ядра, склоны и бровка холма плавные, ровное (площадка старта, вершина холма) остаётся ровным.
/// Берег — где размытая доля воды вокруг ровно половина: у прямого берега это граница клеток, углы скруглены,
/// край чуть изогнут шумом — без ступенек по клеткам; ближе 0,9 м к середине клетки — её собственный вид.
/// За краем карты — кайма: высота края, а дальше пологие холмы; у воды холмов нет — река уходит за край.
/// Цвет по виду земли — временно, до шейдера земли техарта (палитра §4 и art/blender/vground.py).
/// </summary>
public sealed class GroundShape
{
    public const float Cell = 3f;
    public const float Margin = 336f;     // кайма за краем карты, м: дальний вид с края не видит её конца
    const float BankHeight = 0.3f;        // суша у воды, м (у ядра — 30 см над водой)
    const float Shallow = -0.3f;          // дно у самого берега, м
    const float ShoreWarp = 0.8f;         // изгиб берега, м — меньше полклетки: клетки воды остаются водой
    const float PaintWarp = 1.5f;         // изгиб границ цвета, м

    static readonly float[] Sharp = [1f / 8f, 6f / 8f, 1f / 8f];   // маска воды: одна клетка воды остаётся водой
    static readonly float[] Soft = [0.25f, 0.5f, 0.25f];           // цвет: переход на две-три клетки

    readonly MapData map;
    readonly int n;
    readonly float[] wet;                 // доля воды вокруг клетки, 0…1
    readonly float[] landHeight;          // высота суши клетки; у клетки воды — средняя у соседней суши
    readonly float[] waterHeight;         // дно клетки воды; у суши — мелко
    readonly float[] gap;                 // от клетки до ближней воды, м
    readonly Color[] paint;               // цвет клетки, размытый по соседям
    readonly FastNoiseLite hills;
    readonly FastNoiseLite warp;
    readonly FastNoiseLite tint;

    /// <summary>Подсадки самопроверки «окно = ядро»: bspline — веса B-сплайна вместо Катмулла — Рома, unclamped — без ограничения.</summary>
    public static string Fault { get; set; } = "";

    public GroundShape(MapData map, int seed)
    {
        ArgumentNullException.ThrowIfNull(map);
        this.map = map;
        n = map.Size;
        Side = n * (int)Cell;
        hills = Noise(seed + 3, 0.007f, 3);
        warp = Noise(seed + 5, 0.11f, 2);
        tint = Noise(seed + 7, 0.045f, 2);
        int cells = n * n;
        wet = new float[cells];
        landHeight = new float[cells];
        waterHeight = new float[cells];
        paint = new Color[cells];
        for (int j = 0; j < n; j++)
            for (int i = 0; i < n; i++)
            {
                int k = j * n + i;
                bool water = IsWater(i, j);
                wet[k] = Blur(i, j, Sharp, (a, b) => IsWater(a, b) ? 1f : 0f);
                landHeight[k] = water ? NearLand(i, j) : map.Height[k] / 100f;
                waterHeight[k] = water ? map.Height[k] / 100f : Shallow;
                paint[k] = BlurColor(i, j);
            }
        gap = WaterGaps();
    }

    /// <summary>Сторона карты, м.</summary>
    public int Side { get; }

    static FastNoiseLite Noise(int seed, float frequency, int octaves) => new()
    {
        Seed = seed,
        NoiseType = FastNoiseLite.NoiseTypeEnum.SimplexSmooth,
        Frequency = frequency,
        FractalOctaves = octaves,
    };

    int Index(int i, int j) => Math.Clamp(j, 0, n - 1) * n + Math.Clamp(i, 0, n - 1);

    bool IsWater(int i, int j) => map.LandLayer[Index(i, j)] == (byte)Land.Water;

    /// <summary>Свёртка 3×3 по клеткам с ядром kernel по обеим осям; за краем — крайние клетки.</summary>
    static float Blur(int i, int j, float[] kernel, Func<int, int, float> value)
    {
        float sum = 0f;
        for (int b = -1; b <= 1; b++)
            for (int a = -1; a <= 1; a++)
                sum += kernel[a + 1] * kernel[b + 1] * value(i + a, j + b);
        return sum;
    }

    Color BlurColor(int i, int j)
    {
        var sum = new Color(0f, 0f, 0f, 0f);
        for (int b = -1; b <= 1; b++)
            for (int a = -1; a <= 1; a++)
                sum += CellColor(i + a, j + b) * (Soft[a + 1] * Soft[b + 1]);
        return sum;
    }

    /// <summary>Высота соседней суши для клетки воды — чтобы берег не тянуло ко дну раньше уреза.</summary>
    float NearLand(int i, int j)
    {
        float sum = 0f;
        int count = 0;
        for (int b = -1; b <= 1; b++)
            for (int a = -1; a <= 1; a++)
                if (map.In(i + a, j + b) && !IsWater(i + a, j + b))
                {
                    sum += map.Height[Index(i + a, j + b)] / 100f;
                    count++;
                }
        return count > 0 ? sum / count : BankHeight;
    }

    /// <summary>Билинейно по сетке середин клеток: (x, z) в метрах, значение середины — layer[клетка].</summary>
    float Dual(float x, float z, float[] layer)
    {
        float u = x / Cell - 0.5f, v = z / Cell - 0.5f;
        int i = (int)MathF.Floor(u), j = (int)MathF.Floor(v);
        float fu = u - i, fv = v - j;
        float top = Mathf.Lerp(layer[Index(i, j)], layer[Index(i + 1, j)], fu);
        float bottom = Mathf.Lerp(layer[Index(i, j + 1)], layer[Index(i + 1, j + 1)], fu);
        return Mathf.Lerp(top, bottom, fv);
    }

    /// <summary>
    /// Сплайн Катмулла — Рома по серединам клеток (4 × 4 соседних): проходит ровно через высоты клеток ядра, между ними —
    /// гладко; перехлёст ограничен — значение не выходит за высоты четырёх ближних середин (ровное остаётся ровным).
    /// </summary>
    float Cubic(float x, float z, float[] layer)
    {
        float u = x / Cell - 0.5f, v = z / Cell - 0.5f;
        int i = (int)MathF.Floor(u), j = (int)MathF.Floor(v);
        var wu = Fault == "bspline" ? BSpline(u - i) : CatmullRom(u - i);
        var wv = Fault == "bspline" ? BSpline(v - j) : CatmullRom(v - j);
        float sum = 0f;
        for (int b = 0; b < 4; b++)
            for (int a = 0; a < 4; a++)
                sum += wu[a] * wv[b] * layer[Index(i - 1 + a, j - 1 + b)];
        float c00 = layer[Index(i, j)], c10 = layer[Index(i + 1, j)], c01 = layer[Index(i, j + 1)], c11 = layer[Index(i + 1, j + 1)];
        float lo = MathF.Min(MathF.Min(c00, c10), MathF.Min(c01, c11)), hi = MathF.Max(MathF.Max(c00, c10), MathF.Max(c01, c11));
        return Fault == "unclamped" ? sum : Math.Clamp(sum, lo, hi);
    }

    static float[] BSpline(float t)
    {
        float t2 = t * t, t3 = t2 * t, s = 1f - t;
        return [s * s * s / 6f, (3f * t3 - 6f * t2 + 4f) / 6f, (-3f * t3 + 3f * t2 + 3f * t + 1f) / 6f, t3 / 6f];
    }

    static float[] CatmullRom(float t)
    {
        float t2 = t * t, t3 = t2 * t;
        return [(-t3 + 2f * t2 - t) / 2f, (3f * t3 - 5f * t2 + 2f) / 2f, (-3f * t3 + 4f * t2 + t) / 2f, (t3 - t2) / 2f];
    }

    Color DualColor(float x, float z)
    {
        float u = x / Cell - 0.5f, v = z / Cell - 0.5f;
        int i = (int)MathF.Floor(u), j = (int)MathF.Floor(v);
        float fu = u - i, fv = v - j;
        Color top = paint[Index(i, j)].Lerp(paint[Index(i + 1, j)], fu);
        Color bottom = paint[Index(i, j + 1)].Lerp(paint[Index(i + 1, j + 1)], fu);
        return top.Lerp(bottom, fv);
    }

    Vector2 Warp(float x, float z, float amount) =>
        new Vector2(warp.GetNoise2D(x, z), warp.GetNoise2D(x + 517f, z - 263f)) * amount;

    /// <summary>
    /// Высота на карте: суша спускается к урезу, где размытая доля воды — половина; дальше — дно.
    /// На урезе ровно уровень воды, поэтому берег совпадает с краем плоскости воды.
    /// </summary>
    /// <summary>
    /// Высота суши без береговой растушёвки: сплайн по клеткам, у клетки воды — высота соседней суши (NearLand), как у
    /// ядра. По ней стоят постройки у воды: растушёвка под обводом землю не опускает (решение 30.11, ядро — core/physics).
    /// </summary>
    public float LandHeight(float x, float z) => Cubic(x, z, landHeight);

    public float MapHeight(float x, float z)
    {
        float water = WaterShare(x, z);
        if (water < 0.5f)
            return Cubic(x, z, landHeight) * Mathf.SmoothStep(0.5f, 0.3f, water);
        return Dual(x, z, waterHeight) * Mathf.SmoothStep(0.5f, 0.75f, water);
    }

    /// <summary>
    /// Доля воды в точке: у границы клеток — размытая маска с изгибом шумом (плавный берег), ближе 0,9 м к середине клетки —
    /// ровно вид самой клетки (1 — вода, 0 — суша). Так середина клетки воды всегда под водой, суши — на своей высоте,
    /// и на диагональных стыках изгиб не уводит клетку на чужую сторону.
    /// </summary>
    float WaterShare(float x, float z)
    {
        var w = Warp(x, z, ShoreWarp);
        float soft = Dual(x + w.X, z + w.Y, wet);
        int i = Math.Clamp((int)(x / Cell), 0, n - 1), j = Math.Clamp((int)(z / Cell), 0, n - 1);
        float own = IsWater(i, j) ? 1f : 0f;
        float r = MathF.Max(MathF.Abs(x - (i + 0.5f) * Cell), MathF.Abs(z - (j + 0.5f) * Cell));
        return Mathf.Lerp(own, soft, Mathf.SmoothStep(0.9f, 1.4f, r));
    }

    /// <summary>Кайма: высота края карты (edge — её сетка), а дальше от края — холмы; у воды холмов нет.</summary>
    public float OuterHeight(float x, float z, Func<float, float, float> edge)
    {
        ArgumentNullException.ThrowIfNull(edge);
        float px = Math.Clamp(x, 0f, Side), pz = Math.Clamp(z, 0f, Side);
        float baseHeight = edge(px, pz);
        float away = new Vector2(x - px, z - pz).Length();
        if (away <= 0f)
            return baseHeight;
        float open = Mathf.SmoothStep(6f, 40f, Dual(px, pz, gap));
        float rise = MathF.Max(3f + 4f * hills.GetNoise2D(x, z), 0f);
        return baseHeight + rise * open * Mathf.SmoothStep(0f, 96f, away);
    }

    /// <summary>Расстояние от каждой клетки до ближней воды, м (волной от всей воды сразу, по четырём соседям).</summary>
    float[] WaterGaps()
    {
        var d = new int[n * n];
        var queue = new Queue<int>();
        for (int k = 0; k < d.Length; k++)
        {
            d[k] = map.LandLayer[k] == (byte)Land.Water ? 0 : int.MaxValue;
            if (d[k] == 0)
                queue.Enqueue(k);
        }
        while (queue.Count > 0)
        {
            int k = queue.Dequeue(), x = k % n, y = k / n;
            Spread(d, queue, k, x + 1, y);
            Spread(d, queue, k, x - 1, y);
            Spread(d, queue, k, x, y + 1);
            Spread(d, queue, k, x, y - 1);
        }
        return d.Select(v => v == int.MaxValue ? 1000f : v * Cell).ToArray();
    }

    void Spread(int[] d, Queue<int> queue, int from, int x, int y)
    {
        if (!map.In(x, y) || d[y * n + x] != int.MaxValue)
            return;
        d[y * n + x] = d[from] + 1;
        queue.Enqueue(y * n + x);
    }

    // Палитра §4 и прикидки техарта (art/blender/vground.py).
    static readonly Color Grass = Color.FromHtml("#759A52");
    static readonly Color GrassShade = Color.FromHtml("#5E7F45");
    static readonly Color GrassLight = Color.FromHtml("#9BBF6A");
    static readonly Color GrassWorn = Color.FromHtml("#8C8253");
    static readonly Color Earth = Color.FromHtml("#9C7C58");
    static readonly Color EarthDark = Color.FromHtml("#7F6448");
    static readonly Color Mud = Color.FromHtml("#5F4936");
    static readonly Color Straw = Color.FromHtml("#EADBA8");
    static readonly Color Stone = Color.FromHtml("#ADA8A0");
    static readonly Color Needles = Color.FromHtml("#3E6B4A");

    /// <summary>Цвет клетки по покрытию, а без него — по виду земли (временно, до шейдера техарта).</summary>
    Color CellColor(int i, int j)
    {
        int k = Index(i, j);
        return (Surface)map.SurfaceLayer[k] switch
        {
            Surface.Path => GrassWorn,
            Surface.Road => Earth,
            Surface.Paved or Surface.Square => Earth.Lerp(Stone, 0.5f),
            _ => (Land)map.LandLayer[k] switch
            {
                Land.Forest => GrassShade,
                Land.Arable => Grass.Lerp(GrassLight, 0.18f),
                Land.Sand => Earth.Lerp(Straw, 0.45f),
                Land.Bog => GrassShade.Lerp(Mud, 0.5f),
                Land.Stone => Grass.Lerp(Stone, 0.7f),
                Land.Water => EarthDark,
                _ => Grass,
            },
        };
    }

    /// <summary>Цвет точки: клетки вокруг, сырой берег, склоны круче 30° — земля, кайма вдали — темнее, к лесу.</summary>
    public Color ColorAt(float x, float z, float height, float flatness)
    {
        float px = Math.Clamp(x, 0f, Side), pz = Math.Clamp(z, 0f, Side);
        var w = Warp(x, z, PaintWarp);
        Color c = DualColor(px + w.X, pz + w.Y);
        c = c.Lerp(GrassShade.Lerp(Needles, 0.4f), Mathf.SmoothStep(16f, 160f, new Vector2(x - px, z - pz).Length()) * 0.8f);
        c = c.Lerp(GrassShade, Mathf.Clamp((0.985f - flatness) * 6f, 0f, 0.35f));
        c = c.Lerp(Earth, Mathf.SmoothStep(0.86f, 0.72f, flatness) * 0.5f);
        c = c.Lerp(EarthDark, Mathf.SmoothStep(0.35f, 0.04f, height) * 0.55f);
        float t = tint.GetNoise2D(x, z);
        return c.Lerp(t > 0f ? GrassLight : GrassShade, MathF.Abs(t) * 0.12f);
    }
}
