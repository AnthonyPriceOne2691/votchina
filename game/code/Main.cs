using Godot;

namespace Votchina.Game;

/// <summary>
/// Корень окна игры: земля, свет, избы, камера, солнце; по ключам — снимок, проверка или сравнение.
/// Клиент только показывает: карту и старт строит ядро (src/Core) по зерну, здесь — их вид.
/// </summary>
public partial class Main : Node3D
{
    /// <summary>Свет и окружение: сначала профиль техарта, иначе временный свой.</summary>
    static readonly string[] Looks = ["res://art/look/summer.tscn", "res://scenes/look_temp.tscn"];

    Launch launch = new();
    Wind? wind;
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
        try
        {
            Run();
        }
        catch (Exception e) when (e is not OutOfMemoryException)
        {
            // Не вышло — окно закрывается с ошибкой, а не висит пустым: снимок и проверка ждали бы вечно.
            GD.PushError("окно не собралось: " + e);
            GetTree().Quit(1);
        }
    }

    /// <summary>Служебные прогоны без сцены (лист, экран, сравнение) — и выход; иначе — сцена.</summary>
    void Run()
    {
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
        var scene = BuildWorld();
        var rig = new CameraRig
        {
            Name = "CameraRig",
            Bounds = new Rect2(0f, 0f, scene.Ground.Size, scene.Ground.Size),
            HeightAt = scene.Ground.HeightAt,
        };
        var look = launch.At is { } at ? new Vector3(at.X, scene.Ground.HeightAt(at.X, at.Z), at.Z) : scene.Site;
        Aim(rig, launch.View, look);
        if (launch.Yaw is float yaw)
            rig.GoalYaw = Mathf.DegToRad(yaw);
        AddChild(rig);

        var clock = new SunClock
        {
            Name = "SunClock",
            Sun = scene.Look.GetNode<DirectionalLight3D>("Sun"),
            Rig = rig,
            Hour = launch.Hour,
            Cascades = launch.Shadows,
        };
        AddChild(clock);
        wind = AddWind();
        var smoke = new Smoke
        {
            Name = "Smoke", Wind = wind, Clock = clock, Frozen = launch.Snap is not null || launch.CheckFrames > 0,
        };
        foreach (var source in scene.Smoke)
            smoke.Add(source);
        AddChild(smoke);
        RenderModes.Apply(GetViewport(), launch.Aa);
        AddChild(new ViewPanel
        {
            Name = "ViewPanel",
            AaMode = launch.Aa,
            Clock = clock,
            Wind = wind,
            World = scene.Look.GetChildren().OfType<WorldEnvironment>().First(),
            StartOpen = launch.Panel,
        });
        AddMode(scene, rig, clock);
        ShowNotice(CoreGame.Notice(scene.Party));
        var w = scene.Party.Game.W;
        GD.Print($"Вотчина: окно готово; карта {w.Map.Size}×{w.Map.Size} клеток, зерно {w.Settings.Seed}; " +
            $"свет — {scene.LookPath}, построек старта {w.Buildings.Count}, изб {scene.Houses.Count}, модель избы — {(scene.IzbaPath.Length > 0 ? scene.IzbaPath : "нет")}, " +
            $"источников дыма {scene.Smoke.Count}");
    }

    /// <summary>Мир сцены: партия ядра по зерну, земля по её карте, свет, избы старта и (для замеров) деревня.</summary>
    Scenery BuildWorld()
    {
        var party = CoreGame.New(launch.Seed, launch.MapCells, launch.Fault == "dishonest" ? launch.Seed : null);
        var game = party.Game;
        var ground = new Ground { Name = "Ground", Map = game.W.Map, Seed = (int)(game.W.Settings.Seed % int.MaxValue) };
        AddChild(ground);

        string lookPath = Looks.First(p => ResourceLoader.Exists(p));
        var look = GD.Load<PackedScene>(lookPath).Instantiate<Node3D>();
        AddChild(look);

        var placed = StartBuildings.Place(this, game, ground.HeightAt);
        var houses = placed.Where(p => p.Type == "house").Select(p => p.At).ToList();
        string izbaPath = placed.FirstOrDefault(p => p.Type == "house" && p.Model.Length > 0)?.Model ?? "";
        var map = game.W.Map;
        Vector3 site = houses.Count > 0 ? houses[0]
            : new Vector3((map.StartX + 0.5f) * Ground.Cell, 0f, (map.StartY + 0.5f) * Ground.Cell);
        site.Y = ground.HeightAt(site.X, site.Z);

        int village = TestVillage.Build(this, site, launch.Village, ground.HeightAt,
            (x, z) => ground.HeightAt(x, z) > 0.2f && placed.TrueForAll(p => new Vector2(p.At.X - x, p.At.Z - z).Length() > 9f));
        return new Scenery(party, ground, look, lookPath, izbaPath, houses, site, village, placed.SelectMany(p => p.Smoke).ToList());
    }

    /// <summary>Что делает окно: замер, снимок или игра (с самопроверкой камеры по ключу).</summary>
    void AddMode(Scenery scene, CameraRig rig, SunClock clock)
    {
        if (launch.BenchSeconds > 0)
        {
            int izbas = scene.Village + (scene.IzbaPath.Length > 0 ? scene.Houses.Count : 0);
            AddChild(new Bench
            {
                Name = "Bench", Rig = rig, Center = scene.Site, Seconds = launch.BenchSeconds, RunName = launch.BenchName,
                Still = launch.Still, Setup = $"вид {launch.View}, сглаживание {launch.Aa}, изб {izbas}",
            });
            return;
        }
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
                MapInfo = CoreGame.Describe(scene.Party),
                IzbaSource = scene.IzbaPath,
                LookSource = scene.LookPath,
                IzbaAt = scene.Site,
                AaMode = launch.Aa,
                Wind = wind!,
            });
            return;
        }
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
            AddChild(new CameraSelfTest { Name = "CameraSelfTest", Rig = rig, Controller = input, Home = scene.Site });
        else if (launch.CheckFrames <= 0)
            DisplayServer.WindowSetMode(DisplayServer.WindowMode.Maximized);
    }

    /// <summary>
    /// Ветер сцены (до ветра ядра — из ключа и панели). На снимке и в проверке воздух стоит — кадр повторяется.
    /// В проверке с окном — шейдер-проба во всё окно: по её цветам проверка видит, дошёл ли ветер до шейдеров.
    /// </summary>
    Wind AddWind()
    {
        var w = new Wind
        {
            Name = "Wind",
            From = launch.WindSetting.From,
            Force = launch.WindSetting.Force,
            Frozen = launch.Snap is not null || launch.CheckFrames > 0,
            FaultSkip = launch.Fault == "wind",
        };
        AddChild(w);
        if (launch.CheckFrames > 0 && DisplayServer.GetName() != "headless")
        {
            var layer = new CanvasLayer { Name = "WindProbe", Layer = 100 };
            var rect = new ColorRect { Material = new ShaderMaterial { Shader = Wind.ProbeShader() } };
            rect.SetAnchorsPreset(Control.LayoutPreset.FullRect);
            layer.AddChild(rect);
            AddChild(layer);
        }
        return w;
    }

    /// <summary>Надпись игроку сверху на десять секунд (нечестное зерно и другое, что окно должно сказать сразу).</summary>
    void ShowNotice(string text)
    {
        if (text.Length == 0)
            return;
        GD.Print("игроку: " + text);
        var layer = new CanvasLayer { Name = "Notice", Layer = 5 };
        var label = new Label
        {
            Text = text,
            HorizontalAlignment = HorizontalAlignment.Center,
            AnchorRight = 1f,
            OffsetTop = 24f,
        };
        label.AddThemeFontSizeOverride("font_size", 26);
        label.AddThemeColorOverride("font_color", Color.FromHtml("#2B1E14"));
        label.AddThemeColorOverride("font_outline_color", Color.FromHtml("#E9DDC2"));
        label.AddThemeConstantOverride("outline_size", 8);
        layer.AddChild(label);
        AddChild(layer);
        GetTree().CreateTimer(10.0).Timeout += layer.QueueFree;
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
        if (wind is not null && DisplayServer.GetName() != "headless")
        {
            var bad = wind.Verify(GetViewport().GetTexture().GetImage());
            if (bad.Count > 0)
            {
                GD.PushError("ветер не дошёл до шейдеров: " + string.Join("; ", bad));
                GetTree().Quit(1);
                return;
            }
            GD.Print($"ветер: в шейдерах как задано — откуда {wind.NowFrom:0}°, сила {wind.NowForce:0.##}, куда ({wind.Dir.X:0.##}; {wind.Dir.Y:0.##})");
        }
        GetTree().Quit();
    }
}

/// <summary>Что построено на сцене: партия ядра, земля, свет, избы старта; Site — первая изба (точка камеры).</summary>
internal sealed record Scenery(
    NewParty Party, Ground Ground, Node3D Look, string LookPath, string IzbaPath, List<Vector3> Houses, Vector3 Site, int Village,
    IReadOnlyList<SmokeSource> Smoke);
