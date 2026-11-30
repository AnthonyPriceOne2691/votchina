using System.Text.Json.Nodes;
using Godot;
using Party = Votchina.Core.Sim.Game;

namespace Votchina.Game;

/// <summary>Постройка старта на сцене: тип из buildings.json, середина на земле, модель (пусто — модели нет), источники дыма.</summary>
public sealed record Placed(string Type, Vector3 At, string Model, IReadOnlyList<SmokeSource> Smoke);

/// <summary>
/// Постройки старта из ядра — моделями техарта (механика 14.5). Начало модели — середина участка, она же середина постройки
/// Cx, Cy (см от угла карты); угол Angle — по часовой, при 0° перед смотрит на юг. Перед модели — +Z, Godot крутит
/// против часовой, если смотреть сверху: поворот −Angle. Избы — s1 и s2 по очереди; амбар — двойня, у готового —
/// кули и кадь у входа (props_glb из json стадий). Нет модели для типа — постройка не показана, но в списке есть.
/// Из json стадий модели (рядом с GLB): stakes_until — каждой постройке своё (instance uniform шейдера стройки техарта),
/// smoke — точки дыма в осях модели (дымник и волоковые окна).
/// </summary>
public static class StartBuildings
{
    static readonly Dictionary<string, string[]> Models = new(StringComparer.Ordinal)
    {
        ["house"] = ["res://art/models/bld_izba_s1.glb", "res://art/models/bld_izba_s2.glb"],
        ["barn"] = ["res://art/models/bld_barn_s1.glb"],
    };

    static readonly Dictionary<string, string> Props = new(StringComparer.Ordinal)
    {
        ["barn"] = "res://art/models/bld_barn_s1_props.glb",
    };

    public static List<Placed> Place(Node3D parent, Party game, Func<float, float, float> heightAt)
    {
        ArgumentNullException.ThrowIfNull(parent);
        ArgumentNullException.ThrowIfNull(game);
        ArgumentNullException.ThrowIfNull(heightAt);
        var placed = new List<Placed>();
        var used = new Dictionary<string, int>(StringComparer.Ordinal);
        foreach (var b in game.W.Buildings)
        {
            float x = b.Cx / 100f, z = b.Cy / 100f;
            var at = new Vector3(x, heightAt(x, z), z);
            string model = Pick(b.Type, used);
            var smoke = new List<SmokeSource>();
            if (model.Length > 0)
            {
                var node = GD.Load<PackedScene>(model).Instantiate<Node3D>();
                node.Name = $"{b.Type}_{b.Id}";
                node.Position = at;
                node.RotationDegrees = new Vector3(0f, -b.Angle, 0f);
                if (b.Built && Props.TryGetValue(b.Type, out var props) && ResourceLoader.Exists(props))
                    node.AddChild(GD.Load<PackedScene>(props).Instantiate<Node3D>());
                parent.AddChild(node);
                var stages = Stages(model);
                float stakes = stages?["stakes_until"] is { } su ? (float)su.GetValue<double>() : float.NaN;
                int meshes = float.IsNaN(stakes) ? 0 : SetInstance(node, "stakes_until", stakes);
                smoke.AddRange(SmokeOf(stages, node.Transform));
                GD.Print($"постройка {b.Type} {b.Id}: колышки до куска {stakes} (сеток {meshes}), точек дыма {smoke.Count}");
            }
            placed.Add(new Placed(b.Type, at, model, smoke));
        }
        return placed;
    }

    /// <summary>Json стадий модели (bld_X.glb → bld_X_stages.json); нет — null.</summary>
    static JsonNode? Stages(string model)
    {
        string path = model.Replace(".glb", "_stages.json", StringComparison.Ordinal);
        return Godot.FileAccess.FileExists(path) ? JsonNode.Parse(Godot.FileAccess.GetFileAsString(path)) : null;
    }

    /// <summary>Параметр экземпляра — только сеткам, чей шейдер его объявил (шейдер стройки техарта); ответ — скольким.</summary>
    static int SetInstance(Node node, string name, float value)
    {
        int set = 0;
        if (node is GeometryInstance3D g && Declares(g, name))
        {
            g.SetInstanceShaderParameter(name, value);
            set++;
        }
        foreach (var child in node.GetChildren())
            set += SetInstance(child, name, value);
        return set;
    }

    static bool Declares(GeometryInstance3D g, string name)
    {
        var materials = new List<Material?> { g.MaterialOverride };
        if (g is MeshInstance3D { Mesh: { } mesh })
            for (int i = 0; i < mesh.GetSurfaceCount(); i++)
                materials.Add(mesh.SurfaceGetMaterial(i));
        return materials.OfType<ShaderMaterial>().Any(m => m.Shader?.Code.Contains($"instance uniform float {name}", StringComparison.Ordinal) == true);
    }

    /// <summary>Точки дыма из json стадий (оси модели, перед — +Z) — в мир; у дымника дым идёт вверх, у окна — по нормали.</summary>
    static IEnumerable<SmokeSource> SmokeOf(JsonNode? stages, Transform3D model)
    {
        foreach (var point in stages?["smoke"]?.AsArray() ?? [])
        {
            if (point?["center"] is not JsonArray c || c.Count != 3)
                continue;
            var local = new Vector3((float)c[0]!.GetValue<double>(), (float)c[1]!.GetValue<double>(), (float)c[2]!.GetValue<double>());
            bool window = (string?)point["kind"] == "волоковое окно";
            var normal = Vector3.Up;
            if (point["normal"] is JsonArray nv && nv.Count == 3)
                normal = new Vector3((float)nv[0]!.GetValue<double>(), (float)nv[1]!.GetValue<double>(), (float)nv[2]!.GetValue<double>());
            yield return new SmokeSource(model * local, (model.Basis * normal).Normalized(), window ? 1 : 0);
        }
    }

    /// <summary>Модель для типа по очереди из имеющихся; нет ни одной — пусто.</summary>
    static string Pick(string type, Dictionary<string, int> used)
    {
        if (!Models.TryGetValue(type, out var list))
            return "";
        var existing = list.Where(p => ResourceLoader.Exists(p)).ToArray();
        if (existing.Length == 0)
            return "";
        used.TryGetValue(type, out int n);
        used[type] = n + 1;
        return existing[n % existing.Length];
    }
}
