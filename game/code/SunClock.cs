using Godot;

namespace Votchina.Game;

/// <summary>
/// Солнце по часу дня (визуальный стиль §3, §8): угол — по широте края и середине лета,
/// дальность теней и границы каскадов — по расстоянию камеры (разведка 02, приложение Б),
/// иначе на отдалении тени пропадают, а вблизи мылятся. Цвет, сила и мягкость — у техарта (art/look).
/// </summary>
public partial class SunClock : Node
{
    const float Latitude = 58.5f;     // север, пригород Новгородской земли (Руса, Ладога)
    const float Declination = 21f;    // середина июля; профиль сезона уточнит
    const float ShadowMargin = 1.15f; // дальность теней — с запасом за дальний край видимой земли
    const float FirstSplit = 1.0f;    // граница первого каскада — у точки взгляда

    public DirectionalLight3D Sun { get; set; } = null!;
    public CameraRig Rig { get; set; } = null!;

    const float SecondsPerHour = 25f; // сутки — 10 минут на ×1 (план, «Время»)

    /// <summary>Местное солнечное время, часы; 12 — полдень.</summary>
    public float Hour { get; set; } = 16f;

    /// <summary>Каскадов теней: 1, 2 или 4; меняется на лету (проба «Сглаживание и тени»).</summary>
    public int Cascades
    {
        get => cascades;
        set
        {
            cascades = value;
            if (Sun is not null)
                Sun.DirectionalShadowMode = value switch
                {
                    1 => DirectionalLight3D.ShadowMode.Orthogonal,
                    4 => DirectionalLight3D.ShadowMode.Parallel4Splits,
                    _ => DirectionalLight3D.ShadowMode.Parallel2Splits,
                };
        }
    }

    /// <summary>Время идёт: час прибавляется по 1/25 в секунду (×1). Пока ядра нет — для пробы теней.</summary>
    public bool TimeRuns { get; set; }

    /// <summary>Шаг солнца, с: 0 — плавно; 0,3–1 — мелкими шагами, если края теней «кипят» (визуальный стиль §3).</summary>
    public float StepSeconds { get; set; }

    /// <summary>Высота солнца над горизонтом и азимут от севера по часовой, градусы.</summary>
    public (float Elevation, float Azimuth) Position { get; private set; }

    int cascades = 2;
    float sinceStep;

    public override void _Ready()
    {
        Cascades = cascades;
        Aim();
    }

    public override void _Process(double delta)
    {
        if (TimeRuns)
            Hour = (Hour + (float)delta / SecondsPerHour) % 24f;
        sinceStep += (float)delta;
        if (StepSeconds <= 0f || sinceStep >= StepSeconds)
        {
            sinceStep = 0f;
            Aim();
        }
        FitShadows();
    }

    /// <summary>Высота и азимут солнца для широты, склонения и часа.</summary>
    public static (float Elevation, float Azimuth) SunAt(float hour, float latitude, float declination)
    {
        double phi = Mathf.DegToRad(latitude), dec = Mathf.DegToRad(declination);
        double h = Mathf.DegToRad((hour - 12.0) * 15.0);
        double sinEl = Math.Sin(phi) * Math.Sin(dec) + Math.Cos(phi) * Math.Cos(dec) * Math.Cos(h);
        double el = Math.Asin(Math.Clamp(sinEl, -1.0, 1.0));
        double cosAz = (Math.Sin(dec) - Math.Sin(el) * Math.Sin(phi)) / Math.Max(Math.Cos(el) * Math.Cos(phi), 1e-6);
        double az = Math.Acos(Math.Clamp(cosAz, -1.0, 1.0));
        if (h > 0)
            az = 2 * Math.PI - az;   // после полудня солнце на западе
        return ((float)Mathf.RadToDeg(el), (float)Mathf.RadToDeg(az));
    }

    void Aim()
    {
        Position = SunAt(Hour, Latitude, Declination);
        float el = Mathf.DegToRad(Position.Elevation), az = Mathf.DegToRad(Position.Azimuth);
        // Луч к солнцу: восток +X, север −Z. Свет идёт по −Z узла, то есть от солнца к земле.
        var toSun = new Vector3(Mathf.Sin(az) * Mathf.Cos(el), Mathf.Sin(el), -Mathf.Cos(az) * Mathf.Cos(el));
        Sun.Basis = Basis.LookingAt(-toSun, Mathf.Abs(toSun.Y) > 0.99f ? Vector3.Forward : Vector3.Up);
        Sun.Visible = Position.Elevation > -4f;
    }

    void FitShadows()
    {
        float d = Rig.Distance;
        float near = Rig.Camera.Near;
        float reach = ShadowMargin * FarthestGround(d);
        Sun.DirectionalShadowMaxDistance = reach;
        float range = Mathf.Max(reach - near, 1f);
        float Split(float at) => Mathf.Clamp((at * d - near) / range, 0.02f, 0.98f);
        Sun.DirectionalShadowSplit1 = Cascades == 4 ? Split(0.85f) : Split(FirstSplit);
        Sun.DirectionalShadowSplit2 = Split(FirstSplit);
        Sun.DirectionalShadowSplit3 = Split(1.25f);
        Sun.DirectionalShadowFadeStart = 0.92f;
    }

    /// <summary>
    /// Глубина дальнего края видимой земли (верх кадра), м. Камера без крена: у всей строки экрана
    /// глубина до ровной земли одна. Вблизи камера ниже, и земля уходит до 1,8 расстояния, вдали — до 1,1.
    /// </summary>
    public static float FarthestGround(float distance)
    {
        float pitch = Mathf.DegToRad(CameraRig.PitchFor(distance));
        float half = Mathf.DegToRad(CameraRig.FovDegrees / 2f);
        float height = distance * Mathf.Sin(pitch) + CameraRig.Lift(distance);
        return height / Mathf.Sin(pitch - half) * Mathf.Cos(half);
    }
}
