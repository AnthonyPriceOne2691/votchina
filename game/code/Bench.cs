using System.Globalization;
using System.Text.Encodings.Web;
using System.Text.Json;
using System.Text.Json.Nodes;
using Godot;

namespace Votchina.Game;

/// <summary>
/// Проба «Нагрев» (план): камера летает по карте по одному и тому же пути, время каждого кадра пишется в
/// game/out/bench/ИМЯ.csv, итог по минутам — в ИМЯ.json и в вывод. GPU-время на Metal движок отдаёт нулём,
/// поэтому меряем промежуток между кадрами. С вертикальной синхронизацией (как в игре) кадр 16,7 мс, опоздавший —
/// дольше 20 мс, пропущенный — дольше 25 мс; без неё (--uncapped у game/godot.sh bench) промежуток — сама работа кадра.
/// </summary>
public partial class Bench : Node
{
    const double FrameMs = 1000.0 / 60.0;

    static readonly JsonSerializerOptions Pretty = new()
    {
        WriteIndented = true,
        Encoder = JavaScriptEncoder.UnsafeRelaxedJsonEscaping,
    };

    static readonly JsonSerializerOptions Line = new() { Encoder = JavaScriptEncoder.UnsafeRelaxedJsonEscaping };

    public CameraRig Rig { get; set; } = null!;
    public Vector3 Center { get; set; }
    public double Seconds { get; set; } = 60;
    public string RunName { get; set; } = "bench";

    /// <summary>Камера стоит на виде (замер одного вида), иначе летает по кругу.</summary>
    public bool Still { get; set; }

    /// <summary>Что мерили: вид, сглаживание, сколько изб — пишется в итог.</summary>
    public string Setup { get; set; } = "";

    readonly List<double> intervals = [];
    readonly List<double> stamps = [];
    ulong startUsec;
    ulong lastUsec;

    public override void _Ready()
    {
        startUsec = lastUsec = Time.GetTicksUsec();
    }

    public override void _Process(double delta)
    {
        ulong now = Time.GetTicksUsec();
        double t = (now - startUsec) / 1e6;
        intervals.Add((now - lastUsec) / 1000.0);
        stamps.Add(t);
        lastUsec = now;
        if (!Still)
            Fly(t);
        if (t < Seconds)
            return;
        SetProcess(false);
        Save();
        GetTree().Quit();
    }

    /// <summary>Путь камеры: круг 90 м вокруг середины за минуту, поворот вслед, масштаб от 25 до 250 м и обратно.</summary>
    void Fly(double t)
    {
        double a = t / 60.0 * Math.Tau;
        Rig.GoalTarget = Center + new Vector3((float)(90 * Math.Cos(a)), 0f, (float)(90 * Math.Sin(a)));
        Rig.GoalYaw = (float)(a * 0.5);
        Rig.GoalDistance = (float)(25 * Math.Pow(10, 0.5 - 0.5 * Math.Cos(a * 1.5)));
    }

    void Save()
    {
        string dir = ProjectSettings.GlobalizePath("res://out/bench");
        Directory.CreateDirectory(dir);
        using (var csv = new StreamWriter(Path.Combine(dir, RunName + ".csv")))
        {
            csv.WriteLine("секунда;мс");
            for (int i = 1; i < intervals.Count; i++)
                csv.WriteLine(string.Create(CultureInfo.InvariantCulture, $"{stamps[i]:0.###};{intervals[i]:0.###}"));
        }
        var minutes = new JsonArray();
        int count = (int)Math.Ceiling(Seconds / 60.0);
        for (int m = 0; m < count; m++)
        {
            var slice = Enumerable.Range(1, intervals.Count - 1)
                .Where(i => stamps[i] >= m * 60 && stamps[i] < (m + 1) * 60)
                .Select(i => intervals[i]).ToList();
            if (slice.Count > 0)
                minutes.Add(Summary(m + 1, slice));
        }
        var all = intervals.Skip(1).ToList();
        var json = new JsonObject
        {
            ["имя"] = RunName,
            ["что"] = Setup,
            ["камера"] = Still ? "стоит" : "летает",
            ["когда"] = DateTime.Now.ToString("yyyy-MM-dd HH:mm:ss", CultureInfo.InvariantCulture),
            ["окно_пикселей"] = DisplayServer.WindowGetSize().ToString(),
            ["вертикальная_синхронизация"] = DisplayServer.WindowGetVsyncMode() != DisplayServer.VSyncMode.Disabled,
            ["видеокарта"] = RenderingServer.GetVideoAdapterName(),
            ["весь_прогон"] = Summary(0, all),
            ["по_минутам"] = minutes,
        };
        File.WriteAllText(Path.Combine(dir, RunName + ".json"), json.ToJsonString(Pretty));
        foreach (JsonNode? line in minutes)
            GD.Print("нагрев: " + line!.ToJsonString(Line));
        GD.Print($"нагрев, весь прогон ({Setup}, окно {DisplayServer.WindowGetSize()}): " + json["весь_прогон"]!.ToJsonString(Line));
    }

    static JsonObject Summary(int minute, List<double> ms)
    {
        var sorted = ms.Order().ToList();
        double P(double q) => sorted[Math.Min(sorted.Count - 1, (int)(q * sorted.Count))];
        static double R(double v) => Math.Round(v, 2);
        return new JsonObject
        {
            ["минута"] = minute,
            ["кадров"] = ms.Count,
            ["кадров_в_секунду"] = R(1000.0 * ms.Count / ms.Sum()),
            ["мс_p50"] = R(P(0.50)),
            ["мс_p95"] = R(P(0.95)),
            ["мс_p99"] = R(P(0.99)),
            ["мс_наибольший"] = R(sorted[^1]),
            ["доля_короче_16_7_мс"] = R(100.0 * ms.Count(x => x <= FrameMs + 0.05) / ms.Count),
            ["доля_опоздавших_20_мс"] = R(100.0 * ms.Count(x => x > 20) / ms.Count),
            ["доля_пропущенных_25_мс"] = R(100.0 * ms.Count(x => x > 25) / ms.Count),
        };
    }
}
