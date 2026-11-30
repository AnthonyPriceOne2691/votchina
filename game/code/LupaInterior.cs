using System.Text.Json.Nodes;
using Godot;

namespace Votchina.Game;

/// <summary>
/// Убранство постройки под лупой (проба аниматора, перенос interior.gd). Модель — int_ИМЯ.glb рядом с bld_ИМЯ.glb,
/// данные — int_ИМЯ.json: места людей (places) и огни (lights) в осях постройки. Модель меняется без перешивки окна.
/// Видно только у открытой постройки; огонь печи днём топится, ночью тлеет; лучина горит только ночью.
/// Люди по местам — общий chr_man.glb аниматора с позами: днём прядут, едят, сидят; ночью спят, одна прядёт при лучине
/// (до ядра, этап 2). Человек встаёт ровно в узел места; видна только ноша своей позы; фаза клипа — от имени места.
/// Нет chr_man.glb — людей нет, убранство и свет работают.
/// </summary>
public partial class LupaInterior : Node3D
{
    /// <summary>Огни по имени точки: цвет по умолчанию, сила ночью, доля днём, дальность, радиус огонька.</summary>
    static readonly Dictionary<string, (Color Color, float Energy, float Day, float Range, float Flame)> Lamps = new(StringComparer.Ordinal)
    {
        ["light_stove_mouth"] = (new Color(1f, 0.56f, 0.26f), 2.2f, 0.8f, 3.6f, 0.07f),
        ["light_luchina"] = (Color.FromHtml("#FFC870"), 1.2f, 0f, 2.8f, 0.022f),
    };

    public const string ManPath = "res://art/models/chr_man.glb";
    static readonly string[] DayPeople = ["spin_bench_1", "eat_table_1", "sit_bench_1"];
    static readonly string[] NightPeople = ["spin_bench_1", "sleep_bench_1", "sleep_polati_1"];
    static readonly Dictionary<string, string> HandProp = new(StringComparer.Ordinal) { ["eat"] = "prop_spoon", ["spin"] = "prop_spindle" };

    /// <summary>Снимок и проверка: позы стоят — кадр повторяется.</summary>
    public bool Frozen { get; set; }

    readonly List<Node3D> people = [];
    bool? peopleNight;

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
            AddChild(Res.Load<PackedScene>(glbPath).Instantiate());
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
        if (Visible && peopleNight != night)
            PlacePeople(night);
        float flick = 1f + 0.12f * noise.GetNoise1D((float)clock * 7f) + 0.06f * noise.GetNoise1D((float)clock * 19f + 40f);
        foreach (var (light, energy, day) in lights)
        {
            light.LightEnergy = energy * (night ? 1f : day) * e * flick;
            light.Visible = light.LightEnergy > 0.005f;
        }
    }

    /// <summary>Кто дома: люди в узлы мест (узел модели, а без него — место из json); прежние уходят.</summary>
    void PlacePeople(bool night)
    {
        peopleNight = night;
        foreach (var p in people)
            p.QueueFree();
        people.Clear();
        if (!ResourceLoader.Exists(ManPath))
            return;
        var man = Res.Load<PackedScene>(ManPath);
        foreach (string spot in night ? NightPeople : DayPeople)
        {
            var node = FindChild(spot, true, false) as Node3D;
            var place = places.FirstOrDefault(p => p.Name == spot);
            if ((node is null && place.Name is null) || Person(man, spot.Split('_')[0], spot) is not { } who)
                continue;
            AddChild(who);
            if (node is not null)
                who.GlobalTransform = node.GlobalTransform.Orthonormalized();   // узел места: Root человека — ровно в него
            else
                who.Transform = new Transform3D(new Basis(Vector3.Up, Mathf.DegToRad(place.YawDeg)), place.At);
            people.Add(who);
        }
    }

    /// <summary>Человек в позе: клип по слову позы, видна только ноша этой позы, фаза — от имени места.</summary>
    Node3D? Person(PackedScene man, string pose, string spot)
    {
        var who = man.Instantiate<Node3D>();
        var player = who.FindChildren("*", "AnimationPlayer", true, false).OfType<AnimationPlayer>().FirstOrDefault();
        // клипы поз дома — anm_<поза>_<место> (Godot снимает «-loop» и ставит клип по кругу)
        string clip = player?.GetAnimationList().FirstOrDefault(a => a.StartsWith($"anm_{pose}_", StringComparison.Ordinal)) ?? "";
        if (player is null || clip.Length == 0)
        {
            who.Free();
            return null;
        }
        HandProp.TryGetValue(pose, out string? keep);
        foreach (var prop in who.FindChildren("prop_*", "MeshInstance3D", true, false).OfType<Node3D>())
            prop.Visible = keep is not null && prop.Name == keep;
        player.Play(clip);
        player.Seek((GD.Hash(spot) % 1000) / 1000.0 * player.CurrentAnimationLength, true);
        player.SpeedScale = Frozen ? 0f : 1f;
        return who;
    }
}
