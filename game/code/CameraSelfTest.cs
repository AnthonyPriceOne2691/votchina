using System.Globalization;
using Godot;

namespace Votchina.Game;

/// <summary>
/// Самопроверка камеры и ввода без окна (game/godot.sh check, ключ --selftest): жесты и клавиши
/// подаются программно, камера обязана сдвинуться куда надо. Провал — строка ERROR и код выхода 1.
/// Подсадки --fault pan|zoom ломают по одному правилу; check требует, чтобы самопроверка их поймала.
/// Удобство руками это не заменяет: его решает проба «Жесты» у владельца.
/// </summary>
public partial class CameraSelfTest : Node
{
    public CameraRig Rig { get; set; } = null!;
    public CameraInput Controller { get; set; } = null!;
    public Vector3 Home { get; set; }

    int checks;
    readonly List<string> misses = [];

    public override void _Process(double delta)
    {
        SetProcess(false);
        Run();
        if (misses.Count == 0)
        {
            GD.Print($"самопроверка камеры: {checks} из {checks} (окно {DisplayServer.WindowGetSize()}, " +
                $"масштаб экрана {DisplayServer.ScreenGetScale()}, вьюпорт {GetViewport().GetVisibleRect().Size})");
            GetTree().Quit();
            return;
        }
        foreach (string m in misses)
            GD.PushError("самопроверка камеры, мимо: " + m);
        GetTree().Quit(1);
    }

    void Run()
    {
        Vector2 size = GetViewport().GetVisibleRect().Size;
        Vector2 center = size / 2f, aside = new(size.X * 0.8f, size.Y * 0.3f);

        Reset();
        Vector3 under = Rig.GroundPoint(aside) ?? Vector3.Zero;
        Controller._UnhandledInput(new InputEventMagnifyGesture { Position = aside, Factor = 1.6f });
        Rig.Jump();
        Vector3 drift = Flat((Rig.GroundPoint(aside) ?? Vector3.Zero) - under);
        Check(drift.Length() < 0.05f, $"щипок: точка под курсором уехала на {M(drift.Length())} м");
        Check(Mathf.Abs(Rig.Distance - 70f / 1.6f) < 0.01f, $"щипок ×1,6: расстояние {M(Rig.Distance)} вместо 43,75 м");

        Reset();
        Controller._UnhandledInput(new InputEventPanGesture { Position = center, Delta = new Vector2(0f, 0.3f) });
        Vector3 up = Rig.GoalTarget - Home;
        Check(up.Dot(Rig.Forward) < -0.1f && Mathf.Abs(up.Dot(Rig.Right)) < 1e-3f,
            $"два пальца вверх: точка взгляда должна уйти к камере, ушла на {M(up.Dot(Rig.Forward))} м вперёд");
        Reset();
        Controller._UnhandledInput(new InputEventPanGesture { Position = center, Delta = new Vector2(0f, 0.6f) });
        float twice = -(Rig.GoalTarget - Home).Dot(Rig.Forward), once = -up.Dot(Rig.Forward);
        Check(Mathf.Abs(twice - 2f * once) < 1e-3f && once < 5f,
            $"два пальца: сдвиг пропорционален движению и не скачет ({M(once)} м за 10 точек, {M(twice)} за 20)");
        Reset();
        Controller._UnhandledInput(new InputEventPanGesture { Position = center, Delta = new Vector2(0.6f, 0f) });
        Vector3 right = Rig.GoalTarget - Home;
        Check(right.Dot(Rig.Right) > 0.1f && Mathf.Abs(right.Dot(Rig.Forward)) < 1e-3f,
            $"два пальца вправо: точка взгляда должна уйти вправо, ушла на {M(right.Dot(Rig.Right))} м");

        Reset();
        Controller._UnhandledInput(new InputEventPanGesture { Position = center, Delta = new Vector2(0.3f, 0f), AltPressed = true });
        Check(Rig.GoalYaw > 0.01f && Flat(Rig.GoalTarget - Home).Length() < 1e-3f, "Option и два пальца: поворот без сдвига");

        Reset();
        Controller._UnhandledInput(new InputEventMouseButton { ButtonIndex = MouseButton.WheelUp, Pressed = true, Position = center, Factor = 1f });
        Check(Rig.GoalDistance < 70f, "колесо вверх: камера ближе");

        Reset();
        var russianQ = new InputEventKey { PhysicalKeycode = Key.Q, Keycode = (Key)0x0419, Unicode = 0x0439, Pressed = true };
        Check(russianQ.IsAction(Controls.TurnLeft), "Q в русской раскладке (Й) — то же действие, что Q");
        Input.ActionPress(Controls.TurnLeft);
        Controller._Process(0.5);
        Input.ActionRelease(Controls.TurnLeft);
        Check(Rig.GoalYaw < -0.1f, "Q держим полсекунды: поворот налево");

        Reset();
        Controller._UnhandledInput(new InputEventPanGesture { Position = center, Delta = new Vector2(400f, 400f) });
        Rig.Jump();
        Check(Rig.Bounds.Grow(0.01f).HasPoint(new Vector2(Rig.GoalTarget.X, Rig.GoalTarget.Z)), "далеко за край: точка взгляда остаётся на карте");
    }

    void Reset()
    {
        Rig.GoalTarget = Home;
        Rig.GoalYaw = 0f;
        Rig.GoalDistance = 70f;
        Rig.Jump();
    }

    void Check(bool ok, string what)
    {
        checks++;
        if (!ok)
            misses.Add(what);
    }

    static Vector3 Flat(Vector3 v) => new(v.X, 0f, v.Z);

    static string M(float v) => v.ToString("0.###", CultureInfo.InvariantCulture);
}
