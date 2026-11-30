using System.Globalization;
using System.Text.Encodings.Web;
using System.Text.Json;
using System.Text.Json.Nodes;
using Godot;

namespace Votchina.Game;

/// <summary>
/// Панель вида (план, «Вид»: «владелец сам подбирает солнце, туман и цвет»). Клавиша P — показать и спрятать.
/// Ползунки меняют свет на лету; «Записать» кладёт значения в game/out/look/ДАТА.json — по ним техарт
/// переносит выбор в свой профиль (art/look). Сам профиль панель не правит: свет — техарта.
/// </summary>
public partial class ViewPanel : CanvasLayer
{
    static readonly JsonSerializerOptions Pretty = new()
    {
        WriteIndented = true,
        Encoder = JavaScriptEncoder.UnsafeRelaxedJsonEscaping,
    };

    public SunClock Clock { get; set; } = null!;
    public Wind Wind { get; set; } = null!;
    public WorldEnvironment World { get; set; } = null!;
    public bool StartOpen { get; set; }

    /// <summary>Режим сглаживания (RenderModes), он же пишется в «Записать».</summary>
    public string AaMode { get; set; } = "msaa4";

    readonly List<(string Key, Func<float> Get, Action<float> Set, HSlider Slider, Label Value)> rows = [];
    PanelContainer panel = null!;
    Label status = null!;

    Godot.Environment Env => World.Environment;
    DirectionalLight3D Sun => Clock.Sun;

    public override void _Ready()
    {
        panel = new PanelContainer { Position = new Vector2(16, 16), Visible = StartOpen, MouseFilter = Control.MouseFilterEnum.Stop };
        AddChild(panel);
        var box = new VBoxContainer();
        panel.AddChild(new MarginContainer { Name = "Margin" });
        panel.GetNode("Margin").AddChild(box);
        box.AddChild(new Label { Text = "Вид — P спрятать" });
        Env.AdjustmentEnabled = true;
        Row(box, "час", "Час дня", 3f, 22f, 0.25f, () => Clock.Hour, v => Clock.Hour = v);
        Row(box, "солнце_сила", "Солнце: сила", 0f, 3f, 0.05f, () => Sun.LightEnergy, v => Sun.LightEnergy = v);
        Row(box, "солнце_тепло_к", "Солнце: тепло, К", 2500f, 8000f, 100f, () => Kelvin, v => Kelvin = v);
        Row(box, "солнце_угол_град", "Солнце: полутень, °", 0f, 3f, 0.05f, () => Sun.LightAngularDistance, v => Sun.LightAngularDistance = v);
        Row(box, "тень_мягкость", "Тень: мягкость", 0f, 4f, 0.1f, () => Sun.ShadowBlur, v => Sun.ShadowBlur = v);
        Row(box, "рассеянный", "Рассеянный свет", 0f, 2f, 0.05f, () => Env.AmbientLightEnergy, v => Env.AmbientLightEnergy = v);
        Row(box, "экспозиция", "Экспозиция", 0.3f, 2.5f, 0.05f, () => Env.TonemapExposure, v => Env.TonemapExposure = v);
        Row(box, "туман", "Туман (0 — нет)", 0f, 0.01f, 0.0002f, () => Env.FogEnabled ? Env.FogDensity : 0f, Fog);
        Row(box, "насыщенность", "Цвет: насыщенность", 0.3f, 1.8f, 0.02f, () => Env.AdjustmentSaturation, v => Env.AdjustmentSaturation = v);
        Row(box, "контраст", "Цвет: контраст", 0.6f, 1.6f, 0.02f, () => Env.AdjustmentContrast, v => Env.AdjustmentContrast = v);
        Row(box, "яркость", "Цвет: яркость", 0.6f, 1.6f, 0.02f, () => Env.AdjustmentBrightness, v => Env.AdjustmentBrightness = v);
        // Ветер — как у ядра (этап 3): откуда дует, 0 — север, 90 — восток; сила 0 тихо, 1 ветер, 2 сильный.
        Row(box, "ветер_откуда_град", "Ветер: откуда, °", 0f, 359f, 1f, () => Wind.From, v => Wind.From = v);
        Row(box, "ветер_сила", "Ветер: сила 0–2", 0f, 2f, 0.05f, () => Wind.Force, v => Wind.Force = v);
        Choice(box, "Сглаживание", RenderModes.All.Select(m => m.Title).ToArray(),
            Array.FindIndex(RenderModes.All, m => m.Key == AaMode), i =>
            {
                AaMode = RenderModes.All[i].Key;
                RenderModes.Apply(GetViewport(), AaMode);
            });
        Choice(box, "Тени: каскадов", ["1", "2", "4"], Clock.Cascades switch { 1 => 0, 4 => 2, _ => 1 },
            i => Clock.Cascades = i switch { 0 => 1, 2 => 4, _ => 2 });
        Choice(box, "Солнце идёт (×1)", ["стоит", "плавно", "шагом 0,5 с", "шагом 1 с"], 0, i =>
        {
            Clock.TimeRuns = i > 0;
            Clock.StepSeconds = i switch { 2 => 0.5f, 3 => 1f, _ => 0f };
        });
        var buttons = new HBoxContainer();
        box.AddChild(buttons);
        var save = new Button { Text = "Записать", FocusMode = Control.FocusModeEnum.None };
        save.Pressed += Save;
        buttons.AddChild(save);
        status = new Label();
        buttons.AddChild(status);
    }

    public override void _UnhandledKeyInput(InputEvent @event)
    {
        if (@event is InputEventKey { Pressed: true, Echo: false, PhysicalKeycode: Key.P })
            panel.Visible = !panel.Visible;
    }

    void Fog(float density)
    {
        Env.FogEnabled = density > 0f;
        Env.FogDensity = density;
    }

    /// <summary>Цвет солнца по температуре: тёплый закат — около 3000 К, полдень — 5500–6500 К.</summary>
    float Kelvin
    {
        get => (float)Sun.GetMeta("kelvin", 5200f);
        set
        {
            Sun.SetMeta("kelvin", value);
            Sun.LightColor = ColorOf(value);
        }
    }

    /// <summary>Цвет чёрного тела по температуре (приближение Таннера Хелланда), sRGB.</summary>
    static Color ColorOf(float kelvin)
    {
        double t = kelvin / 100.0;
        double r = t <= 66 ? 255 : 329.698727446 * Math.Pow(t - 60, -0.1332047592);
        double g = t <= 66 ? 99.4708025861 * Math.Log(t) - 161.1195681661 : 288.1221695283 * Math.Pow(t - 60, -0.0755148492);
        double b = t >= 66 ? 255 : t <= 19 ? 0 : 138.5177312231 * Math.Log(t - 10) - 305.0447927307;
        static float C(double v) => (float)(Math.Clamp(v, 0, 255) / 255.0);
        return new Color(C(r), C(g), C(b));
    }

    void Row(VBoxContainer box, string key, string title, float min, float max, float step, Func<float> get, Action<float> set)
    {
        var line = new HBoxContainer();
        box.AddChild(line);
        line.AddChild(new Label { Text = title, CustomMinimumSize = new Vector2(210, 0) });
        var slider = new HSlider
        {
            MinValue = min, MaxValue = max, Step = step,
            CustomMinimumSize = new Vector2(220, 0),
            FocusMode = Control.FocusModeEnum.None,
            SizeFlagsVertical = Control.SizeFlags.ShrinkCenter,
        };
        line.AddChild(slider);
        var value = new Label { CustomMinimumSize = new Vector2(70, 0) };
        line.AddChild(value);
        slider.SetValueNoSignal(get());
        value.Text = Show(get());
        slider.ValueChanged += v =>
        {
            set((float)v);
            value.Text = Show((float)v);
        };
        rows.Add((key, get, set, slider, value));
    }

    static void Choice(VBoxContainer box, string title, string[] items, int selected, Action<int> chosen)
    {
        var line = new HBoxContainer();
        box.AddChild(line);
        line.AddChild(new Label { Text = title, CustomMinimumSize = new Vector2(210, 0) });
        var pick = new OptionButton { FocusMode = Control.FocusModeEnum.None, CustomMinimumSize = new Vector2(220, 0) };
        foreach (string item in items)
            pick.AddItem(item);
        pick.Selected = selected;
        pick.ItemSelected += i => chosen((int)i);
        line.AddChild(pick);
    }

    static string Show(float v) => v.ToString(v >= 100 ? "0" : "0.####", CultureInfo.InvariantCulture);

    void Save()
    {
        var json = new JsonObject
        {
            ["когда"] = DateTime.Now.ToString("yyyy-MM-dd HH:mm:ss", CultureInfo.InvariantCulture),
            ["свет"] = Clock.Sun.GetParent()?.SceneFilePath ?? "",
        };
        foreach (var r in rows)
            json[r.Key] = Math.Round(r.Get(), 4);
        json["сглаживание"] = AaMode;
        json["каскадов"] = Clock.Cascades;
        string dir = ProjectSettings.GlobalizePath("res://out/look");
        Directory.CreateDirectory(dir);
        string file = Path.Combine(dir, DateTime.Now.ToString("yyyy-MM-dd_HH-mm-ss", CultureInfo.InvariantCulture) + ".json");
        File.WriteAllText(file, json.ToJsonString(Pretty));
        status.Text = "записано: game/out/look/" + Path.GetFileName(file);
    }
}
