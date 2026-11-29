using System.Globalization;
using Godot;

namespace Votchina.Game;

/// <summary>
/// Ввод камеры под трекпад (план, «Техника»; разведка 07): два пальца двигают карту, щипок — масштаб
/// к месту под курсором, Option и два пальца или Q/E — поворот, клик строит, клик двумя пальцами
/// (правый клик, Ctrl+клик) и Esc снимают инструмент. Мышь: колесо — масштаб.
/// С --journal каждое событие пишется строкой в game/out/input/ — числа для пробы «Жесты».
/// </summary>
public partial class CameraInput : Node
{
    const float PanScrollUnit = 0.03f;   // Godot на macOS умножает прокрутку на 0,03 (разведка 02)
    const float TurnPerPoint = 0.25f;    // градусов поворота на точку движения пальцев
    const float KeyPan = 0.9f;           // доля расстояния до точки взгляда в секунду
    const float KeyTurn = 75f;           // градусов в секунду
    const float KeyZoom = 1.8f;          // во сколько раз в секунду
    const float WheelZoom = 1.12f;       // на щелчок колеса

    public CameraRig Rig { get; set; } = null!;
    public bool Journal { get; set; }

    /// <summary>Подсадки самопроверки (--fault): знак сдвига карты наоборот; масштаб без привязки к курсору.</summary>
    public bool FaultPan { get; set; }
    public bool FaultZoom { get; set; }

    /// <summary>Сколько метров земли приходится на одну точку экрана у точки взгляда.</summary>
    float MetersPerPoint
    {
        get
        {
            Vector2I window = DisplayServer.WindowGetSize();
            float heightPoints = window.Y > 0
                ? window.Y / Mathf.Max(DisplayServer.ScreenGetScale(), 1f)
                : GetViewport().GetVisibleRect().Size.Y;   // без окна (самопроверка)
            return 2f * Rig.Distance * Mathf.Tan(Mathf.DegToRad(CameraRig.FovDegrees / 2f)) / Mathf.Max(heightPoints, 1f);
        }
    }

    StreamWriter? journal;
    ulong startUsec;

    public override void _Ready()
    {
        Controls.Register();
        startUsec = Time.GetTicksUsec();
        if (Journal)
            OpenJournal();
    }

    public override void _ExitTree()
    {
        journal?.Dispose();
        journal = null;
    }

    public override void _UnhandledInput(InputEvent @event)
    {
        switch (@event)
        {
            case InputEventPanGesture pan when pan.AltPressed:
                Rig.GoalYaw += Mathf.DegToRad(pan.Delta.X / PanScrollUnit * TurnPerPoint);
                Write("turn", pan.Delta.X, pan.Delta.Y, 1f, pan, pan.Position);
                break;
            case InputEventPanGesture pan:
                Pan(pan.Delta / PanScrollUnit);
                Write("pan", pan.Delta.X, pan.Delta.Y, 1f, pan, pan.Position);
                break;
            case InputEventMagnifyGesture mag:
                ZoomAt(mag.Position, mag.Factor);
                Write("pinch", 0f, 0f, mag.Factor, mag, mag.Position);
                break;
            case InputEventMouseButton { Pressed: true } mb:
                Click(mb);
                break;
        }
    }

    void Click(InputEventMouseButton mb)
    {
        switch (mb.ButtonIndex)
        {
            case MouseButton.WheelUp:
                ZoomAt(mb.Position, Mathf.Pow(WheelZoom, Mathf.Max(mb.Factor, 1f)));
                Write("wheel", 0f, 0f, mb.Factor, mb, mb.Position);
                break;
            case MouseButton.WheelDown:
                ZoomAt(mb.Position, 1f / Mathf.Pow(WheelZoom, Mathf.Max(mb.Factor, 1f)));
                Write("wheel", 0f, 0f, -mb.Factor, mb, mb.Position);
                break;
            case MouseButton.Left when mb.CtrlPressed:
            case MouseButton.Right:
                // Инструментов ещё нет (этап 1): снять инструмент — пока только строка журнала.
                Write("cancel", 0f, 0f, 1f, mb, mb.Position);
                break;
            case MouseButton.Left:
                Write("click", 0f, 0f, 1f, mb, mb.Position);
                break;
        }
    }

    public override void _Process(double delta)
    {
        float dt = (float)delta;
        Vector2 move = Input.GetVector(Controls.Left, Controls.Right, Controls.Forward, Controls.Back);
        if (move != Vector2.Zero)
        {
            float speed = KeyPan * Rig.Distance * (Input.IsKeyPressed(Key.Shift) ? 2f : 1f);
            Rig.GoalTarget += (Rig.Right * move.X + Rig.Forward * -move.Y) * speed * dt;
        }
        float turn = Input.GetAxis(Controls.TurnLeft, Controls.TurnRight);
        if (turn != 0f)
            Rig.GoalYaw += Mathf.DegToRad(KeyTurn) * turn * dt;
        float zoom = Input.GetAxis(Controls.ZoomOut, Controls.ZoomIn);
        if (zoom != 0f)
            Rig.GoalDistance /= Mathf.Pow(KeyZoom, zoom * dt);
        if (Input.IsActionJustPressed(Controls.North))
            Rig.GoalYaw = 0f;
        if (Input.IsActionJustPressed(Controls.Cancel))
            Write("cancel-key", 0f, 0f, 1f, null, Vector2.Zero);
    }

    /// <summary>Сдвиг карты: точки движения пальцев в метры у точки взгляда. Знак — как у прокрутки в системе.</summary>
    void Pan(Vector2 points)
    {
        float m = MetersPerPoint;
        float pitch = Mathf.DegToRad(CameraRig.PitchFor(Rig.Distance));
        if (FaultPan)
            points = -points;
        Rig.GoalTarget += Rig.Right * (points.X * m) - Rig.Forward * (points.Y * m / Mathf.Sin(pitch));
    }

    /// <summary>Масштаб к месту под курсором: точка земли под курсором остаётся под ним, когда камера встанет.</summary>
    void ZoomAt(Vector2 screen, float factor)
    {
        if (factor <= 0f)
            return;
        float after = Mathf.Clamp(Rig.GoalDistance / factor, CameraRig.MinDistance, CameraRig.MaxDistance);
        if (!FaultZoom && Rig.GroundPoint(screen) is Vector3 p)
        {
            Vector3 off = Rig.OffsetUnder(screen, Rig.GoalYaw, after);
            Rig.GoalTarget = new Vector3(p.X - off.X, 0f, p.Z - off.Z);
        }
        Rig.GoalDistance = after;
    }

    void OpenJournal()
    {
        string dir = ProjectSettings.GlobalizePath("res://out/input");
        Directory.CreateDirectory(dir);
        string file = Path.Combine(dir, DateTime.Now.ToString("yyyy-MM-dd_HH-mm-ss", CultureInfo.InvariantCulture) + ".csv");
        journal = new StreamWriter(file) { AutoFlush = true };
        journal.WriteLine("ms;событие;dx;dy;множитель;клавиши;x;y;цель_x;цель_z;поворот;расстояние");
    }

    void Write(string kind, float dx, float dy, float factor, InputEventWithModifiers? mods, Vector2 at)
    {
        if (journal is null)
            return;
        string keys = mods is null ? "" :
            (mods.AltPressed ? "opt " : "") + (mods.CtrlPressed ? "ctrl " : "") +
            (mods.ShiftPressed ? "shift " : "") + (mods.MetaPressed ? "cmd" : "");
        double ms = (Time.GetTicksUsec() - startUsec) / 1000.0;
        journal.WriteLine(string.Create(CultureInfo.InvariantCulture,
            $"{ms:0.0};{kind};{dx:0.####};{dy:0.####};{factor:0.####};{keys.Trim()};{at.X:0};{at.Y:0};" +
            $"{Rig.GoalTarget.X:0.##};{Rig.GoalTarget.Z:0.##};{Mathf.RadToDeg(Rig.GoalYaw):0.#};{Rig.GoalDistance:0.#}"));
    }
}
