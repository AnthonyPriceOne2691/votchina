namespace Votchina.Game;

/// <summary>
/// Правило дыма курной избы на ветру — одно с превью техарта (art/blender/vsmoke.py; визуальный стиль §12 «Дым на ветру»;
/// разведка docs/research/2026-11-30-дым-курной-избы.md; слово владельца 30.11 «дым сильно в сторону уходит»).
/// Штиль — столб 6–7 м; обычный день (3 м/с) — гнётся на 20–40° и поднимается на 3–4 м; 8 м/с — стелется.
/// Скорость ветра сцены — полевой ветер на 10 м.
/// </summary>
public static class SmokeAir
{
    /// <summary>Молодой комок: радиус 0,25 м, к концу жизни 0,75 м (r² растёт линейно с долей жизни).</summary>
    public const float YoungRadius = 0.25f;
    public const float OldRadius = 0.75f;

    /// <summary>Днём (9–17 ч) воздух перемешан — показатель 0,35; утром, вечером, ночью (и зимой) — 0,6.</summary>
    public static bool Day(float hour) => hour is >= 9f and < 17f;

    /// <summary>Ветер у комка на высоте z м над землёй: u(z) = скорость × 0,45 × (max(z, 1) / 10)^α.</summary>
    public static float WindAt(float speed, float z, float hour) =>
        speed * 0.45f * MathF.Pow(MathF.Max(z, 1f) / 10f, Day(hour) ? 0.35f : 0.6f);

    /// <summary>Комок набирает ветер за 0,45 с.</summary>
    public static float Follow(float dt) => 1f - MathF.Exp(-dt / 0.45f);

    /// <summary>Подъём горячего дыма: W0 (окно 1,5 м/с, дверь 1,7) слабеет с возрастом t и с ветром у проёма u0.</summary>
    public static float Rise(int kind, float t, float u0) =>
        (kind == 2 ? 1.7f : 1.5f) * MathF.Pow(1f + t / 0.8f, -1f / 3f) * MathF.Pow(1f + u0 / 0.6f, -1f / 3f) * MathF.Exp(-t * u0 / 12f);

    /// <summary>Толчок наружу по нормали проёма: окно 0,45 м/с, дверь 0,55, гаснет за 0,4 с.</summary>
    public static float Push(int kind, float t) => (kind == 2 ? 0.55f : 0.45f) * MathF.Max(0f, 1f - t / 0.4f);

    /// <summary>Жизнь видимого комка: окно ~12,6 с, дверь ~12,1, на ветру короче (÷ (1 + u0/2)); утром и вечером ×1,12.</summary>
    public static float Life(int kind, float u0, float hour) =>
        (kind == 2 ? 12.1f : 12.6f) / (1f + u0 / 2f) * (Day(hour) ? 1f : 1.12f);

    /// <summary>Доля дыма избы на проём: окно 0,5, дверь 0,75 от прежнего дымника.</summary>
    public static float Density(int kind) => kind switch { 2 => 0.75f, 1 => 0.5f, _ => 1f };

    /// <summary>Крышка инверсии утром, вечером и ночью: на 18 / (1 + 1,5·u0) м над проёмом — выше не всплывает.</summary>
    public static float Cap(float u0, float hour) => Day(hour) ? 0f : 18f / (1f + 1.5f * u0);

    /// <summary>Проём смотрит по ветру (подветренный, клубится во дворе) — больше 0,3; против ветра — меньше −0,3.</summary>
    public static float Facing(Godot.Vector3 normal, Godot.Vector2 dir) => normal.X * dir.X + normal.Z * dir.Y;
}
