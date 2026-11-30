using Godot;

namespace Votchina.Game;

/// <summary>
/// Камера-диорама (визуальный стиль §2): узкий угол 30°, наклон около 55° на среднем масштабе,
/// при приближении камера опускается, при отдалении поднимается почти к плану.
/// Ввод меняет цель (Goal*), камера догоняет её плавно. Север — −Z, восток — +X.
/// </summary>
public partial class CameraRig : Node3D
{
    public const float FovDegrees = 30f;
    public const float MinDistance = 14f;

    /// <summary>Ближе всего в этом окне: в игре — 14 м (визуальный стиль §2); снимок вида near — 10 м (лупа вблизи).</summary>
    public float Nearest { get; set; } = MinDistance;
    public const float MaxDistance = 420f;
    const float PitchNear = 42f;   // градусы при MinDistance
    const float PitchFar = 70f;    // градусы при MaxDistance
    const float Follow = 12f;      // скорость догона, 1/с
    const float LiftNear = 2.5f;   // м: вблизи смотрим на середину избы и людей, а не им под ноги

    /// <summary>Точка взгляда на земле, к которой идёт камера.</summary>
    public Vector3 GoalTarget { get; set; }

    /// <summary>Поворот, к которому идёт камера; 0 — смотрим на север.</summary>
    public float GoalYaw { get; set; }

    /// <summary>Расстояние до точки взгляда, к которому идёт камера, м.</summary>
    public float GoalDistance { get; set; } = 70f;

    public Vector3 Target { get; private set; }
    public float Yaw { get; private set; }
    public float Distance { get; private set; } = 70f;

    /// <summary>Куда можно смотреть: прямоугольник карты по X и Z.</summary>
    public Rect2 Bounds { get; set; } = new(-1e6f, -1e6f, 2e6f, 2e6f);

    /// <summary>Высота земли в точке (x, z); без неё точка взгляда на высоте 0.</summary>
    public Func<float, float, float>? HeightAt { get; set; }

    public Camera3D Camera { get; } = new() { Fov = FovDegrees };

    /// <summary>Наклон камеры от горизонта при данном расстоянии, градусы.</summary>
    public static float PitchFor(float distance) => Mathf.Lerp(PitchNear, PitchFar, Zoom(distance));

    /// <summary>Только снимок (вид eave — у стрехи сбоку): свой наклон, градусы; нет — по расстоянию, как в игре.</summary>
    public float? Pitch { get; set; }

    float PitchNow(float distance) => Pitch ?? PitchFor(distance);

    /// <summary>Где масштаб между ближним (0) и дальним (1) — по логарифму расстояния.</summary>
    static float Zoom(float distance) =>
        Mathf.Clamp(Mathf.Log(distance / MinDistance) / Mathf.Log(MaxDistance / MinDistance), 0f, 1f);

    /// <summary>Вперёд по земле (куда смотрит камера) и вправо.</summary>
    public Vector3 Forward => new(-Mathf.Sin(Yaw), 0f, -Mathf.Cos(Yaw));
    public Vector3 Right => new(Mathf.Cos(Yaw), 0f, -Mathf.Sin(Yaw));

    public override void _Ready()
    {
        AddChild(Camera);
        Camera.MakeCurrent();
        Jump();
    }

    /// <summary>Сразу встать в цель, без догона (снимок, старт).</summary>
    public void Jump()
    {
        ClampGoal();
        Target = Grounded(GoalTarget);
        Yaw = GoalYaw;
        Distance = GoalDistance;
        Place();
    }

    public override void _Process(double delta)
    {
        ClampGoal();
        float a = 1f - Mathf.Exp(-Follow * (float)delta);
        Target = Target.Lerp(Grounded(GoalTarget), a);
        Yaw = Mathf.LerpAngle(Yaw, GoalYaw, a);
        Distance = Mathf.Exp(Mathf.Lerp(Mathf.Log(Distance), Mathf.Log(GoalDistance), a));
        Place();
    }

    /// <summary>На сколько точка взгляда выше земли при данном расстоянии, м.</summary>
    public static float Lift(float distance) => LiftNear * (1f - Zoom(distance));

    /// <summary>Точка земли под точкой экрана (по ровной плоскости на высоте земли под точкой взгляда).</summary>
    public Vector3? GroundPoint(Vector2 screen) =>
        RayToPlane(Camera.ProjectRayOrigin(screen), Camera.ProjectRayNormal(screen), GroundY(Target.X, Target.Z));

    /// <summary>
    /// Где будет точка земли под точкой экрана относительно земли под точкой взгляда, если камера встанет
    /// с этим поворотом и расстоянием (по ровной земле). На этом стоит масштаб к курсору.
    /// </summary>
    public Vector3 OffsetUnder(Vector2 screen, float yaw, float distance)
    {
        Transform3D keep = Camera.GlobalTransform;
        Camera.GlobalTransform = Placement(new Vector3(0f, Lift(distance), 0f), yaw, distance);
        Vector3? p = RayToPlane(Camera.ProjectRayOrigin(screen), Camera.ProjectRayNormal(screen), 0f);
        Camera.GlobalTransform = keep;
        return p ?? Vector3.Zero;
    }

    static Vector3? RayToPlane(Vector3 from, Vector3 dir, float y) =>
        dir.Y > -1e-3f ? null : from + dir * ((y - from.Y) / dir.Y);

    float GroundY(float x, float z) => HeightAt?.Invoke(x, z) ?? 0f;

    void ClampGoal()
    {
        GoalDistance = Mathf.Clamp(GoalDistance, Nearest, MaxDistance);
        GoalTarget = new Vector3(
            Mathf.Clamp(GoalTarget.X, Bounds.Position.X, Bounds.End.X),
            0f,
            Mathf.Clamp(GoalTarget.Z, Bounds.Position.Y, Bounds.End.Y));
    }

    Vector3 Grounded(Vector3 p) => new(p.X, GroundY(p.X, p.Z) + Lift(GoalDistance), p.Z);

    /// <summary>Положение камеры для точки взгляда, поворота и расстояния.</summary>
    Transform3D Placement(Vector3 target, float yaw, float distance)
    {
        float pitch = Mathf.DegToRad(PitchNow(distance));
        var back = new Vector3(Mathf.Sin(yaw), 0f, Mathf.Cos(yaw));
        Vector3 at = target + back * (distance * Mathf.Cos(pitch)) + Vector3.Up * (distance * Mathf.Sin(pitch));
        return new Transform3D(Basis.LookingAt(target - at, Vector3.Up), at);
    }

    void Place()
    {
        Camera.GlobalTransform = Placement(Target, Yaw, Distance);
        float height = Distance * Mathf.Sin(Mathf.DegToRad(PitchNow(Distance)));
        // Ближняя плоскость — как можно дальше, но не срезать деревья и кровли до 30 м высотой.
        Camera.Near = Mathf.Clamp(0.5f * (height - 30f), 0.3f, 0.5f * Distance);
        Camera.Far = 2.2f * Distance + 60f;
    }
}
