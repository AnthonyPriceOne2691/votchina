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

    /// <summary>Изба — импорт техарта (game/art/models); стройку по кускам открывает его шейдер (pieces_open).</summary>
    const string IzbaPath = "res://art/models/bld_izba_s1.glb";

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
        if (launch.Screen is { } screen)
        {
            GetTree().Quit(SnapSheet.Screen(int.Parse(screen[0], System.Globalization.CultureInfo.InvariantCulture), screen[1], screen[2], screen[3]));
            return;
        }
        if (launch.Sheet is { } sheet)
        {
            GetTree().Quit(SnapSheet.Run(sheet.Skip(1).ToList(), sheet[0]));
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
        string izbaPath = ResourceLoader.Exists(IzbaPath) ? IzbaPath : "";
        if (izbaPath.Length > 0)
        {
            var izba = GD.Load<PackedScene>(izbaPath).Instantiate<Node3D>();
            izba.Name = "Izba";
            izba.Position = site;   // дверь (+Z) — на юг, к камере по умолчанию
            AddChild(izba);
        }

        int village = TestVillage.Build(this, site, launch.Village, ground.HeightAt);

        var rig = new CameraRig
        {
            Name = "CameraRig",
            Bounds = new Rect2(24f, 24f, TempGround.Size - 48f, TempGround.Size - 48f),
            HeightAt = ground.HeightAt,
        };
        Aim(rig, launch.View, site);
        if (launch.Yaw is float yaw)
            rig.GoalYaw = Mathf.DegToRad(yaw);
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
        RenderModes.Apply(GetViewport(), launch.Aa);
        AddChild(new ViewPanel
        {
            Name = "ViewPanel",
            AaMode = launch.Aa,
            Clock = clock,
            World = look.GetChildren().OfType<WorldEnvironment>().First(),
            StartOpen = launch.Panel,
        });

        if (launch.BenchSeconds > 0)
        {
            AddChild(new Bench
            {
                Name = "Bench", Rig = rig, Center = site, Seconds = launch.BenchSeconds, RunName = launch.BenchName,
                Still = launch.Still, Setup = $"вид {launch.View}, сглаживание {launch.Aa}, изб {village + (izbaPath.Length > 0 ? 1 : 0)}",
            });
        }
        else if (launch.Snap is not null)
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
                LookSource = lookPath,
                IzbaAt = site,
                AaMode = launch.Aa,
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

    public override void _Process(double delta)
    {
        if (launch.CheckFrames <= 0)
            return;
        frames++;
        if (frames < launch.CheckFrames)
            return;
        GD.Print($"проверка: {frames} кадров, сцена собрана");
        GetTree().Quit();
    }
}
