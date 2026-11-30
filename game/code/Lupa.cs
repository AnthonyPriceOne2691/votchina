using Godot;

namespace Votchina.Game;

/// <summary>
/// Лупа (механика 6.8, слово владельца 30.11 «по-моему это супер»): значок на панели и клавиша L. В режиме лупы постройка
/// под курсором открывается (LupaCut), открыта одна. Луч через курсор ловит рамку постройки в её осях — без физики.
/// Ночь — по часу солнца: с 21 до 5. Для снимка и замера (--lupa-open) первая изба держится открытой.
/// </summary>
public partial class Lupa : Node
{
    public SunClock Clock { get; set; } = null!;

    /// <summary>Открыта всегда (снимок, замер): лупа на ней, курсор не нужен.</summary>
    public LupaCut? Pinned { get; set; }

    public bool Active { get; private set; }

    readonly List<LupaCut> cuts = [];
    Button button = null!;

    public void Add(LupaCut cut) => cuts.Add(cut);

    public override void _Ready()
    {
        var layer = new CanvasLayer { Name = "LupaPanel", Layer = 4 };
        button = new Button
        {
            Text = "Лупа (L)", ToggleMode = true, FocusMode = Control.FocusModeEnum.None,
            AnchorTop = 1f, AnchorBottom = 1f, OffsetLeft = 16f, OffsetTop = -56f, OffsetRight = 136f, OffsetBottom = -16f,
        };
        button.Toggled += on => Active = on;
        layer.AddChild(button);
        AddChild(layer);
        Pinned?.Force(1f);
    }

    public override void _UnhandledKeyInput(InputEvent @event)
    {
        if (@event is InputEventKey { Pressed: true, Echo: false, PhysicalKeycode: Key.L })
            button.ButtonPressed = !button.ButtonPressed;
    }

    public override void _Process(double delta)
    {
        bool night = Clock.Hour < 5f || Clock.Hour >= 21f;
        var best = Pinned ?? (Active ? Under() : null);
        foreach (var cut in cuts)
        {
            cut.Night = night;
            cut.Hovered = cut == best;
        }
    }

    /// <summary>Ближайшая постройка под курсором.</summary>
    LupaCut? Under()
    {
        var camera = GetViewport().GetCamera3D();
        if (camera is null)
            return null;
        var mouse = GetViewport().GetMousePosition();
        Vector3 origin = camera.ProjectRayOrigin(mouse), dir = camera.ProjectRayNormal(mouse);
        LupaCut? best = null;
        float nearest = float.PositiveInfinity;
        foreach (var cut in cuts)
        {
            float t = cut.Hit(origin, dir);
            if (t < nearest)
            {
                nearest = t;
                best = cut;
            }
        }
        return best;
    }
}
