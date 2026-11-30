using System.Globalization;
using System.Text.Encodings.Web;
using System.Text.Json;
using System.Text.Json.Nodes;
using Godot;

namespace Votchina.Game;

/// <summary>
/// Проба «Снимок» (план): окно открывается, ждёт прогрева, сохраняет кадр и закрывается само.
/// Прогрев: не меньше 60 кадров и 30 кадров подряд без новой сборки шейдеров (разведка 02, §9).
/// Полный кадр и числа — game/out/snap/ИМЯ.png и .json; с --keep малая копия — game/snapshots/ИМЯ.png.
/// </summary>
public partial class Snapshot : Node
{
    const int MinFrames = 60;
    const int QuietFrames = 30;
    const int SmallWidth = 960;

    static readonly JsonSerializerOptions Pretty = new()
    {
        WriteIndented = true,
        Encoder = JavaScriptEncoder.UnsafeRelaxedJsonEscaping,
    };

    public string ShotName { get; set; } = "snap";
    public bool Keep { get; set; }
    public int MaxFrames { get; set; } = 600;
    public CameraRig Rig { get; set; } = null!;
    public SunClock Clock { get; set; } = null!;
    public string ViewName { get; set; } = "mid";
    /// <summary>Карта ядра: зерно, размер, попытки, отпечаток таблиц (CoreGame.Describe).</summary>
    public JsonObject MapInfo { get; set; } = [];
    public string IzbaSource { get; set; } = "";
    public string LookSource { get; set; } = "";
    public Vector3 IzbaAt { get; set; }
    public string AaMode { get; set; } = "msaa4";
    public Wind Wind { get; set; } = null!;

    int frame;
    int quiet;
    long compilations = -1;
    readonly List<double> gpuMs = [];
    readonly List<double> cpuMs = [];

    public override void _Ready()
    {
        RenderingServer.ViewportSetMeasureRenderTime(GetViewport().GetViewportRid(), true);
    }

    public override void _Process(double delta)
    {
        frame++;
        long now = Compilations();
        quiet = now == compilations ? quiet + 1 : 0;
        compilations = now;
        Rid vp = GetViewport().GetViewportRid();
        gpuMs.Add(RenderingServer.ViewportGetMeasuredRenderTimeGpu(vp));
        cpuMs.Add(RenderingServer.ViewportGetMeasuredRenderTimeCpu(vp));
        bool ready = frame >= MinFrames && quiet >= QuietFrames;
        if (!ready && frame < MaxFrames)
            return;
        SetProcess(false);
        int code = Save(ready) ? 0 : 1;
        GetTree().Quit(code);
    }

    static long Compilations() =>
        (long)RenderingServer.GetRenderingInfo(RenderingServer.RenderingInfo.PipelineCompilationsCanvas) +
        (long)RenderingServer.GetRenderingInfo(RenderingServer.RenderingInfo.PipelineCompilationsMesh) +
        (long)RenderingServer.GetRenderingInfo(RenderingServer.RenderingInfo.PipelineCompilationsSurface) +
        (long)RenderingServer.GetRenderingInfo(RenderingServer.RenderingInfo.PipelineCompilationsDraw) +
        (long)RenderingServer.GetRenderingInfo(RenderingServer.RenderingInfo.PipelineCompilationsSpecialization);

    bool Save(bool settled)
    {
        Image image = GetViewport().GetTexture().GetImage();
        if (image is null || image.IsEmpty())
        {
            GD.PushError("снимок: кадр пустой — окно не рисует (свёрнуто или без экрана?)");
            return false;
        }
        string dir = ProjectSettings.GlobalizePath("res://out/snap");
        Directory.CreateDirectory(dir);
        string png = Path.Combine(dir, ShotName + ".png");
        if (image.SavePng(png) != Error.Ok)
        {
            GD.PushError($"снимок: не записан {png}");
            return false;
        }
        if (Keep)
        {
            var small = (Image)image.Duplicate();
            small.Resize(SmallWidth, SmallWidth * image.GetHeight() / image.GetWidth(), Image.Interpolation.Lanczos);
            string keepDir = ProjectSettings.GlobalizePath("res://snapshots");
            Directory.CreateDirectory(keepDir);
            small.SavePng(Path.Combine(keepDir, ShotName + ".png"));
        }
        File.WriteAllText(Path.Combine(dir, ShotName + ".json"), Numbers(image, settled).ToJsonString(Pretty));
        GD.Print($"снимок {ShotName}: {image.GetWidth()}×{image.GetHeight()}, кадр {frame}, прогрет: {(settled ? "да" : "нет, вышло время")}");
        return settled;
    }

    JsonObject Numbers(Image image, bool settled)
    {
        static double R(double v, int digits) => Math.Round(v, digits);
        var tail = Math.Min(QuietFrames, gpuMs.Count);
        var sun = Clock.Position;
        return new JsonObject
        {
            ["имя"] = ShotName,
            ["когда"] = DateTime.Now.ToString("yyyy-MM-dd HH:mm:ss", CultureInfo.InvariantCulture),
            ["godot"] = Engine.GetVersionInfo()["string"].AsString(),
            ["видеокарта"] = RenderingServer.GetVideoAdapterName() + ", " + RenderingServer.GetVideoAdapterApiVersion(),
            ["кадр_пикселей"] = $"{image.GetWidth()}x{image.GetHeight()}",
            ["кадров_до_снимка"] = frame,
            ["прогрет"] = settled,
            ["вид"] = ViewName,
            ["карта"] = MapInfo.DeepClone(),
            ["изба"] = IzbaSource,
            ["свет"] = LookSource,
            ["изба_x"] = R(IzbaAt.X, 3),
            ["изба_y"] = R(IzbaAt.Y, 3),
            ["изба_z"] = R(IzbaAt.Z, 3),
            ["сглаживание"] = AaMode,
            ["камера"] = new JsonObject
            {
                ["цель_x"] = R(Rig.Target.X, 2),
                ["цель_y"] = R(Rig.Target.Y, 2),
                ["цель_z"] = R(Rig.Target.Z, 2),
                ["камера_x"] = R(Rig.Camera.GlobalPosition.X, 3),
                ["камера_y"] = R(Rig.Camera.GlobalPosition.Y, 3),
                ["камера_z"] = R(Rig.Camera.GlobalPosition.Z, 3),
                ["поворот_град"] = R(Mathf.RadToDeg(Rig.Yaw), 1),
                ["расстояние_м"] = R(Rig.Distance, 1),
                ["наклон_град"] = R(CameraRig.PitchFor(Rig.Distance), 1),
                ["угол_град"] = CameraRig.FovDegrees,
                ["ближняя_м"] = R(Rig.Camera.Near, 2),
                ["дальняя_м"] = R(Rig.Camera.Far, 1),
            },
            ["ветер"] = new JsonObject
            {
                ["откуда_град"] = R(Wind.NowFrom, 1),
                ["сила"] = R(Wind.NowForce, 2),
                ["куда_x"] = R(Wind.Dir.X, 3),
                ["куда_z"] = R(Wind.Dir.Y, 3),
                ["сила_шейдера"] = R(Wind.Strength, 3),
                ["скорость_м_с"] = R(Wind.Speed, 2),
                ["порыв"] = R(Wind.Gust, 3),
                ["часы_с"] = R(Wind.Clock, 3),
                ["стоит"] = Wind.Frozen,
            },
            ["солнце"] = new JsonObject
            {
                ["час"] = Clock.Hour,
                ["высота_град"] = R(sun.Elevation, 1),
                ["азимут_град"] = R(sun.Azimuth, 1),
                ["каскадов"] = Clock.Cascades,
                ["дальность_теней_м"] = R(Clock.Sun.DirectionalShadowMaxDistance, 1),
            },
            ["кадр"] = new JsonObject
            {
                ["gpu_мс_среднее"] = R(gpuMs.TakeLast(tail).Average(), 3),
                ["cpu_мс_среднее"] = R(cpuMs.TakeLast(tail).Average(), 3),
                ["вызовов_отрисовки"] = (long)RenderingServer.GetRenderingInfo(RenderingServer.RenderingInfo.TotalDrawCallsInFrame),
                ["примитивов"] = (long)RenderingServer.GetRenderingInfo(RenderingServer.RenderingInfo.TotalPrimitivesInFrame),
                ["объектов"] = (long)RenderingServer.GetRenderingInfo(RenderingServer.RenderingInfo.TotalObjectsInFrame),
                ["видеопамять_мб"] = R(RenderingServer.GetRenderingInfo(RenderingServer.RenderingInfo.VideoMemUsed) / 1048576.0, 1),
                ["сборок_шейдеров"] = Compilations(),
            },
        };
    }
}
