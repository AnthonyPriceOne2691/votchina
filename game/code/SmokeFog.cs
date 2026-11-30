using Godot;

namespace Votchina.Game;

/// <summary>
/// Дым объёмным туманом Godot (FogVolume) — проба по слову ведущего 30.11 («где не дорого; замер кадра до и после»).
/// На источник — один объём вдоль шлейфа: от устья по ветру и вверх, длина и наклон — от силы ветра; плотность — шейдер
/// типа fog на тех же общих параметрах ветра: шлейф расширяется от устья, шум сносится с wind_offset, тает к концу.
/// Объёмный туман включается в окружении на лету с общей плотностью 0 — светят только объёмы, профиль света техарта
/// не меняется. Дальность тумана — по расстоянию камеры. Вид — прикидка до чисел техарта.
/// </summary>
public partial class SmokeFog : Node3D
{
    public Wind Wind { get; set; } = null!;
    public CameraRig Rig { get; set; } = null!;
    public WorldEnvironment World { get; set; } = null!;

    readonly List<(SmokeSource Source, FogVolume Volume)> volumes = [];
    readonly List<SmokeSource> pending = [];

    public void Add(SmokeSource source) => pending.Add(source);

    public override void _Ready()
    {
        var env = World.Environment;
        env.VolumetricFogEnabled = true;
        env.VolumetricFogDensity = 0f;
        env.VolumetricFogAlbedo = new Color(0.92f, 0.9f, 0.87f);
        env.VolumetricFogAnisotropy = 0.3f;
        env.VolumetricFogAmbientInject = 1f;    // свет неба в дыму: без него туман только темнит
        var material = new ShaderMaterial { Shader = new Shader { Code = Code } };
        material.SetShaderParameter("noise_tex", new NoiseTexture3D
        {
            Width = 64, Height = 64, Depth = 64, Seamless = true,
            Noise = new FastNoiseLite { NoiseType = FastNoiseLite.NoiseTypeEnum.SimplexSmooth, Frequency = 0.05f, FractalOctaves = 3, Seed = 5 },
        });
        foreach (var source in pending)
        {
            var volume = new FogVolume { Shape = RenderingServer.FogVolumeShape.Box, Material = material };
            AddChild(volume);
            volumes.Add((source, volume));
        }
        Place();
    }

    public override void _Process(double delta) => Place();

    /// <summary>Объёмы — вдоль шлейфа по нынешнему ветру; дальность тумана — чтобы дым у цели камеры был внутри.</summary>
    void Place()
    {
        World.Environment.VolumetricFogLength = Rig.Distance + 40f;   // слоёв по глубине 64: длиннее — грубее (совет техарта)
        float strength = Wind.Strength;
        float length = Mathf.Lerp(9f, 26f, strength), width = Mathf.Lerp(3.5f, 6f, strength);
        var drift = new Vector3(Wind.Dir.X, 0f, Wind.Dir.Y) * Mathf.Lerp(0.3f, 2.2f, strength);
        var along = (drift + Vector3.Up).Normalized();
        var up = MathF.Abs(along.Y) > 0.98f ? Vector3.Forward : Vector3.Up;
        var basis = Basis.LookingAt(along, up);   // −Z модели — по шлейфу
        foreach (var (source, volume) in volumes)
        {
            volume.Size = new Vector3(width, width, length);
            volume.GlobalTransform = new Transform3D(basis, source.At + along * (length * 0.5f));
        }
    }

    const string Code = """
        shader_type fog;
        global uniform vec2 wind_offset;
        global uniform float wind_gust;
        uniform sampler3D noise_tex : repeat_enable;
        uniform float density = 0.45;
        void fog() {
            float along = 1.0 - UVW.z;                       // 0 — у устья, 1 — конец шлейфа
            float r = length((UVW.xy - 0.5) * 2.0);
            float radius = mix(0.12, 1.0, sqrt(along));      // шлейф расширяется от устья
            float cone = 1.0 - smoothstep(radius * 0.55, radius, r);
            vec3 p = WORLD_POSITION - vec3(wind_offset.x, 0.0, wind_offset.y);
            float n = texture(noise_tex, p * 0.06).r;
            float tail = smoothstep(0.0, 0.06, along) * (1.0 - smoothstep(0.45, 1.0, along));
            DENSITY = density * cone * tail * smoothstep(0.35, 0.75, n + 0.25 * wind_gust);
            ALBEDO = mix(vec3(0.7, 0.68, 0.65), vec3(0.95, 0.93, 0.9), UVW.y);   // сверху светлее
            EMISSION = vec3(0.04) * DENSITY;
        }
        """;
}
