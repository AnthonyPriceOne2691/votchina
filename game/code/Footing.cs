using Godot;

namespace Votchina.Game;

/// <summary>Площадка под постройкой: место модели, контур основания в её осях (x, z) и высота основания.</summary>
public sealed record Pad(Transform3D At, IReadOnlyList<Rect2> Plan, float Height);

/// <summary>
/// Опора постройки (правило физики 2: всё стоит на опоре; разведка 9 — 01, п. 2: избы стояли углом над рекой). Контур
/// основания — рамка брёвен сруба с выпусками на углах и крыльцо (RoofBody.Plan). Высота основания — высшая точка
/// природной земли под контуром, пока её не решает и не хранит ядро (core/physics); под контуром земля ровняется до неё
/// (Ground.Level) — угол не висит над склоном и не тонет в нём, порог не ниже земли.
/// </summary>
public static class Footing
{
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
