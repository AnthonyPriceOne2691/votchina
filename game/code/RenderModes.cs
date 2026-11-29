using Godot;

namespace Votchina.Game;

/// <summary>
/// Варианты сглаживания для пробы «Сглаживание и тени» (визуальный стиль §5, разведка 02):
/// MSAA 4× в родном разрешении; MSAA 4× с MetalFX Spatial из 75 % (на этом Маке 75 % — ровно точки экрана
/// при «больше места»); MetalFX Temporal из 75 % и 100 % (сам выключает MSAA, шлейфы за мелким движущимся).
/// </summary>
public static class RenderModes
{
    public static readonly (string Key, string Title)[] All =
    [
        ("msaa4", "MSAA 4×, родное"),
        ("msaa4_spatial75", "MSAA 4× + MetalFX Spatial 75 %"),
        ("temporal75", "MetalFX Temporal 75 %"),
        ("temporal100", "MetalFX Temporal 100 %"),
        ("none", "без сглаживания"),
    ];

    public static bool Known(string key) => Array.Exists(All, m => m.Key == key);

    public static void Apply(Viewport viewport, string key)
    {
        ArgumentNullException.ThrowIfNull(viewport);
        (Viewport.Msaa msaa, Viewport.Scaling3DModeEnum scaling, float scale) = key switch
        {
            "msaa4_spatial75" => (Viewport.Msaa.Msaa4X, Viewport.Scaling3DModeEnum.MetalfxSpatial, 0.75f),
            "temporal75" => (Viewport.Msaa.Disabled, Viewport.Scaling3DModeEnum.MetalfxTemporal, 0.75f),
            "temporal100" => (Viewport.Msaa.Disabled, Viewport.Scaling3DModeEnum.MetalfxTemporal, 1f),
            "none" => (Viewport.Msaa.Disabled, Viewport.Scaling3DModeEnum.Bilinear, 1f),
            _ => (Viewport.Msaa.Msaa4X, Viewport.Scaling3DModeEnum.Bilinear, 1f),
        };
        viewport.Msaa3D = msaa;
        viewport.Scaling3DMode = scaling;
        viewport.Scaling3DScale = scale;
    }
}
