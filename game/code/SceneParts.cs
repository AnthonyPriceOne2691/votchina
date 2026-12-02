using Godot;

namespace Votchina.Game;

/// <summary>Части сцены, вынесенные из Main (связность Main упёрлась в предел CA1506): ветер, дым, подсадки и самопроверки.</summary>
public static class SceneParts
{
    /// <summary>Подсадки в рабочем коде: постройки, земля, сплайн, ветер; остальные ключи --fault разбирают их узлы.</summary>
    public static void Faults(Launch launch)
    {
        ArgumentNullException.ThrowIfNull(launch);
        StartBuildings.Fault = launch.Fault ?? "";
        GroundShape.Fault = launch.Fault ?? "";
        Wind.FaultFrom = launch.Fault == "from";
        SceneCheck.SiteFault = launch.Fault ?? "";
        WindowLimits.FaultMissing = launch.Fault == "limits";
        RoofBody.FaultPushUp = launch.Fault == "pushup";
        Wind.FaultOldLevels = launch.Fault == "oldwind";
        LupaCut.Fault = launch.Fault ?? "";
        Lupa.Fault = launch.Fault ?? "";
    }

    /// <summary>
    /// Ветер сцены (до ветра ядра — из ключа и панели). На снимке и в проверке воздух стоит — кадр повторяется.
    /// В проверке с окном — шейдер-проба во всё окно: по её цветам проверка видит, дошёл ли ветер до шейдеров.
    /// </summary>
    public static Wind AddWind(Node parent, Launch launch)
    {
        ArgumentNullException.ThrowIfNull(parent);
        ArgumentNullException.ThrowIfNull(launch);
        var w = new Wind
        {
            Name = "Wind",
            From = launch.WindSetting.From,
            Force = launch.WindSetting.Force,
            Frozen = launch.Snap is not null || launch.CheckFrames > 0,
            FaultSkip = launch.Fault == "wind",
        };
        parent.AddChild(w);
        if (launch.CheckFrames > 0 && DisplayServer.GetName() != "headless")
        {
            var layer = new CanvasLayer { Name = "WindProbe", Layer = 100 };
            var rect = new ColorRect { Material = new ShaderMaterial { Shader = Wind.ProbeShader() } };
            rect.SetAnchorsPreset(Control.LayoutPreset.FullRect);
            layer.AddChild(rect);
            parent.AddChild(layer);
            w.FreezeAt(new Vector2(37.5f, -12.25f), 42.5, 0.8f);   // все шесть параметров — не по умолчанию
        }
        return w;
    }

    /// <summary>Дым сцены по ключу --smoke: комками (MultiMesh), объёмным туманом (FogVolume), тем и другим или без дыма.</summary>
    internal static Smoke? AddSmoke(Node parent, Launch launch, Scenery scene, Wind w, SunClock clock, CameraRig rig)
    {
        Smoke? puffs = null;
        if (launch.SmokeMode is "puffs" or "both")
        {
            puffs = new Smoke
            {
                Name = "Smoke", Wind = w, Clock = clock, Frozen = launch.Snap is not null || launch.CheckFrames > 0,
                FaultUpwind = launch.Fault == "upwind",
                Roofs = new Roofs(scene.Roofs),
                Ground = scene.Ground.HeightAt,
                FaultNoRoof = launch.Fault == "roof",
                FaultSink = launch.Fault == "sink",
                FaultWallBirth = launch.Fault == "wallbirth",
                Audit = launch.CheckFrames > 0,
            };
            foreach (var source in scene.Smoke)
                puffs.Add(source);
            parent.AddChild(puffs);
        }
        if (launch.SmokeMode is "fog" or "both")
        {
            var fog = new SmokeFog { Name = "SmokeFog", Wind = w, Rig = rig, World = scene.Look.GetChildren().OfType<WorldEnvironment>().First() };
            foreach (var source in scene.Smoke)
                fog.Add(source);
            parent.AddChild(fog);
        }
        return puffs;
    }

    /// <summary>Живое в сцене: ветер, дым, лупа, сглаживание и панель вида — одним вызовом из Main (связность Build).</summary>
    internal static (Wind Wind, Smoke? Smoke) AddLife(Node3D parent, Launch launch, Scenery scene, SunClock clock, CameraRig rig)
    {
        var wind = AddWind(parent, launch);
        var smoke = AddSmoke(parent, launch, scene, wind, clock, rig);
        AddLupa(parent, launch, scene, clock, wind);
        RenderModes.Apply(parent.GetViewport(), launch.Aa);
        parent.AddChild(new ViewPanel
        {
            Name = "ViewPanel",
            AaMode = launch.Aa,
            Clock = clock,
            Wind = wind,
            World = scene.Look.GetChildren().OfType<WorldEnvironment>().First(),
            StartOpen = launch.Panel,
        });
        return (wind, smoke);
    }

    static Lupa? checkLupa;   // лупа сцены — для её самопроверки в CheckScene

    /// <summary>Лупа: кнопка и клавиша L; у каждой постройки с моделью — свой вырез; --lupa-open — первая изба открыта.</summary>
    internal static Lupa AddLupa(Node parent, Launch launch, Scenery scene, SunClock clock, Wind wind)
    {
        var lupa = new Lupa { Name = "Lupa", Clock = clock };
        bool frozen = launch.Snap is not null || launch.CheckFrames > 0;
        foreach (var cut in scene.Placed.Select(p => p.Lupa).OfType<LupaCut>())
        {
            cut.Time = () => wind.Clock;
            cut.Frozen = frozen;
            lupa.Add(cut);
        }
        if (launch.LupaOpen)
            lupa.Pinned = scene.Placed.FirstOrDefault(p => p.Type == "house" && p.Lupa is not null)?.Lupa;
        parent.AddChild(lupa);
        checkLupa = lupa;
        return lupa;
    }

    /// <summary>Самопроверка «окно = ядро» на картах зёрен 1…N: земля, старт и стройки под углами — во временном узле.</summary>
    public static int Sweep(Node parent, Launch launch)
    {
        ArgumentNullException.ThrowIfNull(parent);
        ArgumentNullException.ThrowIfNull(launch);
        Faults(launch);
        int failed = 0;
        for (ulong seed = 1; seed <= (ulong)launch.Sweep; seed++)
        {
            var party = CoreGame.New(seed, launch.MapCells);
            int missing = SceneCheck.AddAngled(party.Game);
            var holder = new Node3D { Name = "Sweep" };
            parent.AddChild(holder);
            var ground = new Ground { Name = "Ground", Map = party.Game.W.Map, Seed = (int)seed, Fault = launch.Fault ?? "" };
            ground.Prepare();
            var placed = StartBuildings.Place(holder, party.Game, ground.FootAt);
            ground.Level(StartBuildings.Pads(placed));
            holder.AddChild(ground);
            var bad = SceneCheck.Run(party.Game, ground, placed, missing);
            if (bad.Count > 0)
            {
                failed++;
                GD.PrintErr($"зерно {seed}: окно ≠ ядро — {string.Join("; ", bad)}");
            }
            holder.Free();
            Res.Settle();   // финализаторы карты — сейчас, а не наперегонки со следующей картой (Res)
        }
        GD.Print($"окно = ядро на {launch.Sweep} картах: мимо {failed}; обёрток держим после прогона {Res.KeptCount}");
        return failed > 0 ? 1 : 0;
    }

    /// <summary>Самопроверка «окно = ядро» сцены проверки; ответ — прошла ли.</summary>
    internal static bool CheckScene(Scenery scene)
    {
        var bad = SceneCheck.Run(scene.Party.Game, scene.Ground, scene.Placed, scene.MissingAngles);
        if (bad.Count > 0)
        {
            GD.PushError("окно ≠ ядро: " + string.Join("; ", bad));
            return false;
        }
        GD.Print(WindowLimits.Report());
        if (checkLupa is not null && LupaCheck.Run(checkLupa, DisplayServer.GetName() != "headless") is { Count: > 0 } lupaBad)
        {
            GD.PushError("окно ≠ ядро: " + string.Join("; ", lupaBad));
            return false;
        }
        GD.Print("окно = ядро: постройки, углы, высоты, шов и ветер — как у ядра");
        return true;
    }
}
