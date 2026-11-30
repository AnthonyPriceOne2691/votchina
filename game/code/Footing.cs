using Godot;

namespace Votchina.Game;

/// <summary>
/// Площадка под постройкой: место модели, контур основания в её осях (x, z), высота основания; подсыпать не больше Fill
/// (construction.level_max), срезать не больше Cut (столько же, а на слишком крутом месте — сколько нужно).
/// </summary>
public sealed record Pad(Transform3D At, IReadOnlyList<Rect2> Plan, float Height, float Fill, float Cut);

/// <summary>
/// Опора постройки (правило физики 2: всё стоит на опоре; разведка 9 — 01, п. 2: избы стояли углом над рекой). Контур
/// основания — обвод готовой постройки (RoofBody.Plan), опоры — камни цоколя, нижние ступени крыльца, вымостка, столбы
/// навеса (RoofBody.Supports). Земля под контуром подсыпается или срезается до основания, но не больше level_max (0,5 м,
/// слово ведущего 30.11; construction.level_max у геймдизайнера); остаток добирают камни цоколя (низ на −0,45 м).
/// Высоту основания решит и сохранит ядро (core/physics); пока — здесь (Solve).
/// </summary>
public static class Footing
{
    /// <summary>
    /// Земля сцены между узлами сетки 1 м — смесь четырёх узлов (Ground.HeightAt), поэтому под опорой и под контуром
    /// в счёт идёт природная земля и на 1,5 м вокруг (ровная зона площадки): у предела подсыпки опора дотянется до
    /// земли, а срезка не оставит бугра у края. Плюс 1 см запаса.
    /// </summary>
    const float Around = Ground.PadFlat;
    const float Reserve = 0.01f;

    /// <summary>Точки контура и площади под ним через 0,5 м (с краями), в осях модели, y = 0.</summary>
    public static IEnumerable<Vector3> Samples(IReadOnlyList<Rect2> plan, float step = 0.5f)
    {
        ArgumentNullException.ThrowIfNull(plan);
        foreach (var r in plan)
        {
            int nx = Math.Max(1, (int)MathF.Ceiling(r.Size.X / step)), nz = Math.Max(1, (int)MathF.Ceiling(r.Size.Y / step));
            for (int i = 0; i <= nx; i++)
                for (int j = 0; j <= nz; j++)
                    yield return new Vector3(r.Position.X + r.Size.X * i / nx, 0f, r.Position.Y + r.Size.Y * j / nz);
        }
    }

    /// <summary>Природная земля под контуром на месте at: ниже и выше всего.</summary>
    public static (float Low, float High) Range(Transform3D at, IReadOnlyList<Rect2> plan, Func<float, float, float> natural)
    {
        ArgumentNullException.ThrowIfNull(natural);
        float low = float.MaxValue, high = float.MinValue;
        foreach (var s in Samples(plan))
        {
            var w = at * s;
            float h = natural(w.X, w.Z);
            low = MathF.Min(low, h);
            high = MathF.Max(high, h);
        }
        return (low, high);
    }

    /// <summary>
    /// Высота основания: высшая точка природной земли под контуром, но не выше, чем дотянутся опоры — под каждой земля
    /// подсыпается не больше level, и низ опоры должен её коснуться. Cut — насколько срезать высокую сторону (с метром
    /// вокруг контура): не меньше level. Steep — под самим контуром срезать надо больше level: место круче предела, это
    /// ядру (оно сверяет перепад по серединам клеток, а контур модели шире).
    /// </summary>
    public static (float Base, float Cut, bool Steep) Solve(
        Transform3D at, IReadOnlyList<Rect2> plan, IReadOnlyList<(Rect2 Plan, float Bottom)> supports, Func<float, float, float> natural, float level)
    {
        ArgumentNullException.ThrowIfNull(plan);
        ArgumentNullException.ThrowIfNull(supports);
        float high = Range(at, plan, natural).High, cap = float.MaxValue;
        foreach (var (spot, bottom) in supports)
            cap = MathF.Min(cap, Range(at, [spot.Grow(Around)], natural).Low + level - bottom - Reserve);
        float height = MathF.Min(high, cap);
        float highAround = Range(at, plan.Select(r => r.Grow(Around)).ToList(), natural).High;
        return (height, MathF.Max(level, highAround - height), high - height > level + 1e-4f);
    }

    /// <summary>От точки (оси модели) до контура в плане, м; внутри — 0.</summary>
    public static float Distance(IReadOnlyList<Rect2> plan, float x, float z)
    {
        ArgumentNullException.ThrowIfNull(plan);
        float best = float.MaxValue;
        foreach (var r in plan)
        {
            float dx = MathF.Max(MathF.Max(r.Position.X - x, 0f), x - r.End.X), dz = MathF.Max(MathF.Max(r.Position.Y - z, 0f), z - r.End.Y);
            best = MathF.Min(best, MathF.Sqrt(dx * dx + dz * dz));
        }
        return best;
    }
}
