using Godot;

namespace Votchina.Game;

/// <summary>
/// ВРЕМЕННО, только для замеров (--village N): N изб техарта сеткой через 12 м вокруг поляны —
/// самая тяжёлая сцена, пока нет города из ядра. Зерно, сетка и повороты постоянные: замеры сравнимы.
/// </summary>
public static class TestVillage
{
    const float Spacing = 12f;
    static readonly string[] Models =
    [
        "res://art/models/bld_izba_s1.glb", "res://art/models/bld_izba_s2.glb", "res://art/models/bld_izba_s3.glb",
    ];

    public static int Build(Node3D parent, Vector3 center, int count, Func<float, float, float> heightAt)
    {
        ArgumentNullException.ThrowIfNull(parent);
        ArgumentNullException.ThrowIfNull(heightAt);
        var scenes = Models.Where(m => ResourceLoader.Exists(m)).Select(m => GD.Load<PackedScene>(m)).ToList();
        if (scenes.Count == 0 || count <= 0)
            return 0;
        int side = (int)Math.Ceiling(Math.Sqrt(count + 1));
        int placed = 0;
        for (int k = 0; k < side * side && placed < count; k++)
        {
            int i = k % side - side / 2, j = k / side - side / 2;
            if (i == 0 && j == 0)
                continue;   // середина — изба сцены
            float x = center.X + i * Spacing, z = center.Z + j * Spacing;
            var izba = scenes[(k * 7 + 3) % scenes.Count].Instantiate<Node3D>();
            izba.Name = $"test_izba_{placed}";
            izba.Position = new Vector3(x, heightAt(x, z), z);
            izba.RotationDegrees = new Vector3(0f, (k * 5 % 4) * 90f, 0f);
            parent.AddChild(izba);
            placed++;
        }
        return placed;
    }
}
