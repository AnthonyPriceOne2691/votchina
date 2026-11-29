using Godot;

namespace Votchina.Game;

/// <summary>
/// Корень окна игры: земля, свет, изба, камера, солнце; по ключам — снимок, проверка или сравнение.
/// Клиент только показывает: правила считает ядро (src/Core), здесь его пока нет — земля временная.
/// </summary>
public partial class Main : Node3D
{
    /// <summary>Свет и окружение: сначала профиль техарта, иначе временный свой.</summary>
    static readonly string[] Looks = ["res://art/look/summer.tscn", "res://scenes/look_temp.tscn"];

    /// <summary>Изба: импорт техарта, иначе ВРЕМЕННО GLB из art/out как есть (game/temp, не в git).</summary>
    static readonly string[] Izbas = ["res://art/models/bld_izba_s1.glb", "res://temp/izba/bld_izba_s1.glb"];

    Launch launch = new();
    int frames;

    public override void _Ready()
    {
        try
        {
            launch = Launch.Parse(OS.GetCmdlineUserArgs());
        }
        catch (ArgumentException e)
        {
            GD.PushError("ключи запуска: " + e.Message);
            GetTree().Quit(2);
            return;
        }
        if (launch.CompareA is not null && launch.CompareB is not null)
        {
            GetTree().Quit(SnapCompare.Run(launch.CompareA, launch.CompareB));
            return;
        }
        Build();
    }

    void Build()
    {
        var ground = new TempGround { Name = "TempGround", Seed = launch.Seed };
        AddChild(ground);

        string lookPath = Looks.First(p => ResourceLoader.Exists(p));
        var look = GD.Load<PackedScene>(lookPath).Instantiate<Node3D>();
        AddChild(look);

        Vector3 site = TempGround.Clearing;
        site.Y = ground.HeightAt(site.X, site.Z);
        string izbaPath = Izbas.FirstOrDefault(p => ResourceLoader.Exists(p)) ?? "";
        if (izbaPath.Length > 0)
        {
            var izba = GD.Load<PackedScene>(izbaPath).Instantiate<Node3D>();
            izba.Name = "Izba";
            izba.Position = site;   // дверь (+Z) — на юг, к камере по умолчанию
            AddChild(izba);
            HideMarks(izba);
            if (izbaPath.StartsWith("res://temp/", StringComparison.Ordinal))
                UseVertexColors(izba, []);
        }

        var rig = new CameraRig
        {
            Name = "CameraRig",
            Bounds = new Rect2(24f, 24f, TempGround.Size - 48f, TempGround.Size - 48f),
            HeightAt = ground.HeightAt,
        };
        Aim(rig, launch.View, site);
        AddChild(rig);

        var clock = new SunClock
        {
            Name = "SunClock",
            Sun = look.GetNode<DirectionalLight3D>("Sun"),
            Rig = rig,
            Hour = launch.Hour,
            Cascades = launch.Shadows,
        };
        AddChild(clock);

        if (launch.Snap is not null)
        {
            AddChild(new Snapshot
            {
                Name = "Snapshot",
                ShotName = launch.Snap,
                Keep = launch.Keep,
                MaxFrames = launch.MaxFrames,
                Rig = rig,
                Clock = clock,
                ViewName = launch.View,
                Seed = launch.Seed,
                IzbaSource = izbaPath,
            });
        }
        else
        {
            var input = new CameraInput
            {
                Name = "CameraInput",
                Rig = rig,
                Journal = launch.Journal,
                FaultPan = launch.Fault == "pan",
                FaultZoom = launch.Fault == "zoom",
            };
            AddChild(input);
            if (launch.SelfTest)
                AddChild(new CameraSelfTest { Name = "CameraSelfTest", Rig = rig, Controller = input, Home = site });
            else if (launch.CheckFrames <= 0)
                DisplayServer.WindowSetMode(DisplayServer.WindowMode.Maximized);
        }
        GD.Print($"Вотчина: окно готово; свет — {lookPath}, изба — {(izbaPath.Length > 0 ? izbaPath : "нет")}");
    }

    /// <summary>Точки камеры для снимков и старта.</summary>
    static void Aim(CameraRig rig, string view, Vector3 site)
    {
        (float distance, float yawDeg) = view switch
        {
            "izba" => (28f, -20f),
            "close" => (CameraRig.MinDistance, -20f),
            "far" => (220f, 0f),
            _ => (70f, -20f),
        };
        rig.GoalTarget = site;
        rig.GoalDistance = distance;
        rig.GoalYaw = Mathf.DegToRad(yawDeg);
    }

    /// <summary>ВРЕМЕННО: у готовой избы разметка стройки не видна (json стадий техарта); уйдёт с новым GLB.</summary>
    static void HideMarks(Node root)
    {
        foreach (Node child in root.GetChildren())
        {
            if (child is Node3D n3 && child.Name.ToString().EndsWith("_mark", StringComparison.Ordinal))
                n3.Visible = false;
            HideMarks(child);
        }
    }

    /// <summary>
    /// ВРЕМЕННО, только для копии из art/out: импорт Godot 4.7.2 не включает цвет вершин в материале GLB,
    /// и изба выходит белой (вопрос заявки техарта «импорт в Godot»). У импорта техарта материал — его.
    /// </summary>
    static void UseVertexColors(Node root, Dictionary<Material, Material> copies)
    {
        foreach (Node child in root.GetChildren())
        {
            if (child is MeshInstance3D mesh && mesh.Mesh is not null)
                for (int s = 0; s < mesh.Mesh.GetSurfaceCount(); s++)
                {
                    if (mesh.Mesh.SurfaceGetMaterial(s) is not BaseMaterial3D source)
                        continue;
                    if (!copies.TryGetValue(source, out Material? copy))
                    {
                        var made = (BaseMaterial3D)source.Duplicate();
                        made.VertexColorUseAsAlbedo = true;
                        copies[source] = copy = made;
                    }
                    mesh.SetSurfaceOverrideMaterial(s, copy);
                }
            UseVertexColors(child, copies);
        }
    }

    public override void _Process(double delta)
    {
        if (launch.CheckFrames <= 0)
            return;
        frames++;
        if (frames < launch.CheckFrames)
            return;
        GD.Print($"проверка: {frames} кадров без окна, сцена собрана");
        GetTree().Quit();
    }
}
