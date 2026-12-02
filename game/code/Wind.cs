using Godot;

namespace Votchina.Game;

/// <summary>
/// Один ветер на всю сцену (заявка техарта «деревья живые и ветер», п. 4): общие параметры шейдеров
/// (project.godot, [shader_globals]) — для деревьев, травы, дыма, ряби и огня.
/// Задаётся как у ядра (этап 3, заявка «пожар, ветер и вода»): From — откуда дует, градусы 0–359 (0 — север, 90 — восток),
/// Force — 0 тихо, 1 ветер, 2 сильный, дробное — между. До ветра ядра его задаёт панель вида.
/// Смена плавная: направление — не быстрее 30° в секунду, сила подходит за пару секунд.
/// Шейдерам: wind_dir — куда движется воздух (x — восток, y — юг), wind_strength 0–1, wind_speed м/с,
/// wind_offset — на сколько ушёл воздух, м (порыв волной: шум по мировому xz − wind_offset), wind_gust 0–1 — ритм порывов,
/// wind_time — часы ветра, с (дрожь листвы, рябь): идут с игрой, на паузе стоят, на снимке замирают — встроенный TIME
/// на снимках не замирает. Имена и смысл сверены с техартом 30.11.
/// </summary>
public partial class Wind : Node
{
    public const string DirKey = "wind_dir";
    public const string StrengthKey = "wind_strength";
    public const string SpeedKey = "wind_speed";
    public const string OffsetKey = "wind_offset";
    public const string GustKey = "wind_gust";
    public const string TimeKey = "wind_time";

    const float TurnDegPerSecond = 30f;
    const float ForceEaseSeconds = 2f;

    /// <summary>Откуда дует, градусы (0 — север, 90 — восток).</summary>
    public float From { get; set; } = 270f;

    /// <summary>Сила: 0 тихо, 1 ветер, 2 сильный.</summary>
    public float Force { get; set; } = 1f;

    /// <summary>Снимок: воздух не движется и порыв не меняется — кадр повторяется байт в байт.</summary>
    public bool Frozen { get; set; }

    /// <summary>Подсадка: параметры не доходят до шейдеров — проверка окна обязана поймать.</summary>
    public bool FaultSkip { get; set; }

    /// <summary>Подсадка from: «откуда» принято за «куда» (без +180°) — самопроверка «окно = ядро» обязана поймать.</summary>
    public static bool FaultFrom { get; set; }

    /// <summary>Сейчас (сглажено): откуда, градусы, и сила.</summary>
    public float NowFrom { get; private set; }
    public float NowForce { get; private set; }

    public Vector2 Dir => DirOf(NowFrom);
    public float Strength => StrengthOf(NowForce);
    public float Speed => SpeedOf(NowForce);
    public Vector2 Offset { get; private set; }
    public float Gust { get; private set; } = 0.5f;

    /// <summary>Часы ветра, с. Через 10 часов игры шаг float ≈ 4 мс — дрожь листвы этого не покажет.</summary>
    public float Clock => (float)time;

    double time;
    bool pinned;
    readonly FastNoiseLite gustNoise = new()
    {
        Seed = 11,
        NoiseType = FastNoiseLite.NoiseTypeEnum.SimplexSmooth,
        Frequency = 0.09f,
        FractalOctaves = 2,
    };

    /// <summary>Куда движется воздух: дует «откуда» — значит, к азимуту From + 180°; север — −Z, восток — +X.</summary>
    public static Vector2 DirOf(float fromDeg)
    {
        float to = Mathf.DegToRad(fromDeg + (FaultFrom ? 0f : 180f));
        return new Vector2(MathF.Sin(to), -MathF.Cos(to));
    }

    /// <summary>Сила для шейдеров 0–1: тихо 0,1 (листва всё равно дрожит), ветер 0,55, сильный 1. Прикидка вида.</summary>
    public static float StrengthOf(float force) => 0.1f + 0.45f * Math.Clamp(force, 0f, 2f);

    /// <summary>
    /// Скорость полевого ветра на 10 м, м/с: тихо 1, обычный день 3, сильный 8,5 — снос дыма, бег ряби и порыва
    /// (решение 30.11, журнал решений: по умолчанию лёгкий ветер, сильный — редкая погода, не больше 5 %).
    /// </summary>
    public static float SpeedOf(float force)
    {
        float f = Math.Clamp(force, 0f, 2f);
        if (FaultOldLevels)
            return f <= 1f ? 1f + 4.5f * f : 5.5f + 4.5f * (f - 1f);
        return f <= 1f ? 1f + 2f * f : 3f + 5.5f * (f - 1f);
    }

    /// <summary>Подсадка oldwind: прежние уровни 1 / 5,5 / 10 м/с — самопроверка уровней обязана поймать.</summary>
    public static bool FaultOldLevels { get; set; }

    public override void _Ready()
    {
        NowFrom = Mathf.PosMod(From, 360f);
        NowForce = Math.Clamp(Force, 0f, 2f);
        if (!pinned)
            Gust = GustAt(0.0);
        Push();
    }

    public override void _Process(double delta)
    {
        float dt = (float)delta;
        float turn = Mathf.PosMod(From - NowFrom + 540f, 360f) - 180f;
        NowFrom = Mathf.PosMod(NowFrom + Math.Clamp(turn, -TurnDegPerSecond * dt, TurnDegPerSecond * dt), 360f);
        NowForce += (Math.Clamp(Force, 0f, 2f) - NowForce) * (1f - MathF.Exp(-dt / ForceEaseSeconds));
        if (!Frozen)
        {
            time += delta;
            Offset += Dir * Speed * dt;
            Gust = GustAt(time);
        }
        Push();
    }

    /// <summary>Проба: воздух стоит на заданных значениях не по умолчанию — проверка видит все шесть параметров.</summary>
    public void FreezeAt(Vector2 offset, double clock, float gust)
    {
        Frozen = true;
        pinned = true;
        Offset = offset;
        time = clock;
        Gust = gust;
        Push();
    }

    float GustAt(double t) => Math.Clamp(0.5f + 0.5f * gustNoise.GetNoise1D((float)t), 0f, 1f);

    void Push()
    {
        if (FaultSkip)
            return;
        RenderingServer.GlobalShaderParameterSet(DirKey, Dir);
        RenderingServer.GlobalShaderParameterSet(StrengthKey, Strength);
        RenderingServer.GlobalShaderParameterSet(SpeedKey, Speed);
        RenderingServer.GlobalShaderParameterSet(OffsetKey, Offset);
        RenderingServer.GlobalShaderParameterSet(GustKey, Gust);
        RenderingServer.GlobalShaderParameterSet(TimeKey, Clock);
    }

    /// <summary>Сколько полос у пробы и что в каждой: цвет точки = значение (8 бит на канал).</summary>
    const int ProbeBands = 3;

    /// <summary>
    /// Дошёл ли ветер до шейдеров — по кадру пробы (<see cref="ProbeShader"/> во всё окно): цвета полос — значения общих
    /// параметров, какими их видит шейдер. Прочитать параметры обратно у RenderingServer вне редактора Godot не даёт.
    /// Сравнение с допуском 3/255. Ответ — что не сошлось; пусто — сошлось. Ветер для пробы стоит (Frozen).
    /// </summary>
    public List<string> Verify(Image frame)
    {
        ArgumentNullException.ThrowIfNull(frame);
        var bad = new List<string>();
        ProbeWorst = 0f;
        Color Band(int i) => frame.GetPixel((int)((i + 0.5f) / ProbeBands * frame.GetWidth()), frame.GetHeight() / 2);
        Color first = Band(0), second = Band(1), third = Band(2);
        Near(bad, DirKey + ".x", first.R, Dir.X * 0.5f + 0.5f);
        Near(bad, DirKey + ".y", first.G, Dir.Y * 0.5f + 0.5f);
        Near(bad, GustKey, first.B, Gust);
        Near(bad, StrengthKey, second.R, Strength);
        Near(bad, SpeedKey + "/10", second.G, Speed / 10f);
        Near(bad, TimeKey + "/100", second.B, Math.Clamp(Clock / 100f, 0f, 1f));
        Near(bad, OffsetKey + ".x/100", third.R, Frac(Offset.X / 100f));
        Near(bad, OffsetKey + ".y/100", third.G, Frac(Offset.Y / 100f));
        return bad;
    }

    static float Frac(float v) => v - MathF.Floor(v);

    /// <summary>Худший отход полосы пробы от значения ветра при последней сверке — запас до допуска 3/255.</summary>
    public float ProbeWorst { get; private set; }

    void Near(List<string> bad, string what, float seen, float want)
    {
        ProbeWorst = MathF.Max(ProbeWorst, MathF.Abs(seen - want));
        if (!(MathF.Abs(seen - want) <= 3f / 255f))
            bad.Add($"{what}: в шейдере {seen:0.###}, у ветра {want:0.###}");
    }

    /// <summary>
    /// Шейдер-проба для проверки в окне: во весь экран три полосы — направление и порыв; сила, скорость и часы; смещение.
    /// Нет объявления общих параметров в project.godot — Godot его не соберёт, а значения видны в цвете полос.
    /// </summary>
    public static Shader ProbeShader() => new()
    {
        Code = """
            shader_type canvas_item;
            global uniform vec2 wind_dir;
            global uniform float wind_strength;
            global uniform float wind_speed;
            global uniform vec2 wind_offset;
            global uniform float wind_gust;
            global uniform float wind_time;
            void fragment() {
                float band = floor(UV.x * 3.0);
                vec3 c = vec3(wind_dir * 0.5 + 0.5, wind_gust);
                if (band > 0.5) c = vec3(wind_strength, wind_speed / 10.0, clamp(wind_time / 100.0, 0.0, 1.0));
                if (band > 1.5) c = vec3(fract(wind_offset / 100.0), 0.0);
                COLOR = vec4(c, 1.0);
            }
            """,
    };
}
