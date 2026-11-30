using System.Text.Json.Nodes;
using Godot;

namespace Votchina.Game;

/// <summary>
/// Убранство постройки под лупой (проба аниматора, перенос interior.gd). Модель — int_ИМЯ.glb рядом с bld_ИМЯ.glb,
/// данные — int_ИМЯ.json: места людей (places) и огни (lights) в осях постройки. Модель меняется без перешивки окна.
/// Видно только у открытой постройки; огонь печи днём топится, ночью тлеет; лучина горит только ночью.
/// Люди по местам — когда в игре будет общий chr_man.glb с позами (пока мест только читаем).
/// </summary>
public partial class LupaInterior : Node3D
{
    /// <summary>Огни по имени точки: цвет по умолчанию, сила ночью, доля днём, дальность, радиус огонька.</summary>
    static readonly Dictionary<string, (Color Color, float Energy, float Day, float Range, float Flame)> Lamps = new(StringComparer.Ordinal)
    {
        ["light_stove_mouth"] = (new Color(1f, 0.56f, 0.26f), 2.2f, 0.8f, 3.6f, 0.07f),
        ["light_luchina"] = (Color.FromHtml("#FFC870"), 1.2f, 0f, 2.8f, 0.022f),
    };

    public IReadOnlyList<MeshInstance3D> CutMeshes => cut;

    /// <summary>Места людей из json убранства: имя, поза, место, положение и поворот в осях постройки.</summary>
    public IReadOnlyList<(string Name, string Pose, Vector3 At, float YawDeg)> Places => places;

    readonly List<MeshInstance3D> cut = [];
    readonly List<(string Name, string Pose, Vector3 At, float YawDeg)> places = [];
    readonly List<(OmniLight3D Light, float Energy, float Day)> lights = [];
    readonly FastNoiseLite noise = new() { Frequency = 1f, Seed = 3 };

    public void Build(string glbPath, JsonNode? info)
    {
        if (ResourceLoader.Exists(glbPath))
            AddChild(GD.Load<PackedScene>(glbPath).Instantiate());
        foreach (var mi in FindChildren("*", "MeshInstance3D", true, false).OfType<MeshInstance3D>())
        {
            cut.Add(mi);
            if (mi.Name.ToString().Contains("soot", StringComparison.Ordinal))   // копоть — оболочка 5 мм, тень не нужна
                mi.CastShadow = GeometryInstance3D.ShadowCastingSetting.Off;
        }
        foreach (var p in info?["places"]?.AsArray() ?? [])
            if (p is not null && Vec(p["pos"]) is { } at)
                places.Add(((string?)p["name"] ?? "", (string?)p["pose"] ?? "", at, p["yaw_deg"] is { } y ? (float)y.GetValue<double>() : 0f));
        foreach (var l in info?["lights"]?.AsArray() ?? [])
            if (l is not null && Vec(l["pos"]) is { } at && Lamps.TryGetValue((string?)l["name"] ?? "", out var cfg))
                AddLamp(at, (string?)l["color"] is { } hex ? Color.FromHtml(hex) : cfg.Color, cfg);
        GD.Print($"убранство: {glbPath}; мест людей {places.Count}, огней {lights.Count}");
        Visible = false;
    }

    static Vector3? Vec(JsonNode? n) => n is JsonArray a && a.Count == 3
        ? new Vector3((float)a[0]!.GetValue<double>(), (float)a[1]!.GetValue<double>(), (float)a[2]!.GetValue<double>())
        : null;

    /// <summary>Огонь: свет с тенями (без них печь светила бы сквозь дальние стены на улицу) и огонёк-светлячок.</summary>
    void AddLamp(Vector3 at, Color color, (Color Color, float Energy, float Day, float Range, float Flame) cfg)
    {
        var light = new OmniLight3D
        {
            LightColor = color, OmniRange = cfg.Range, OmniAttenuation = 1.4f, ShadowEnabled = true, Position = at, Visible = false,
        };
        AddChild(light);
        lights.Add((light, cfg.Energy, cfg.Day));
        var flame = new MeshInstance3D
        {
            Mesh = new SphereMesh { Radius = cfg.Flame, Height = cfg.Flame * 2.6f, RadialSegments = 12, Rings = 6 },
            MaterialOverride = new StandardMaterial3D
            {
                AlbedoColor = Colors.Black, EmissionEnabled = true, Emission = color, EmissionEnergyMultiplier = 4f,
            },
            CastShadow = GeometryInstance3D.ShadowCastingSetting.Off,
            Position = at,
        };
        AddChild(flame);
    }

    /// <summary>Открытость 0–1: видно и светит только у открытой; огонь чуть мерцает.</summary>
    public void SetOpen(float e, bool night, double clock)
    {
        Visible = e > 0.001f;
        float flick = 1f + 0.12f * noise.GetNoise1D((float)clock * 7f) + 0.06f * noise.GetNoise1D((float)clock * 19f + 40f);
        foreach (var (light, energy, day) in lights)
        {
            light.LightEnergy = energy * (night ? 1f : day) * e * flick;
            light.Visible = light.LightEnergy > 0.005f;
        }
    }
}
