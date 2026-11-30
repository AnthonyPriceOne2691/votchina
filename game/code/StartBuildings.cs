using Godot;
using Party = Votchina.Core.Sim.Game;

namespace Votchina.Game;

/// <summary>Постройка старта на сцене: тип из buildings.json, середина на земле, модель (пусто — модели нет).</summary>
public sealed record Placed(string Type, Vector3 At, string Model);

/// <summary>
/// Постройки старта из ядра — моделями техарта (механика 14.5). Начало модели — середина участка, она же середина постройки
/// Cx, Cy (см от угла карты); угол Angle — по часовой, при 0° перед смотрит на юг. Перед модели — +Z, Godot крутит
/// против часовой, если смотреть сверху: поворот −Angle. Избы — s1 и s2 по очереди; амбар — двойня, у готового —
/// кули и кадь у входа (props_glb из json стадий). Нет модели для типа — постройка не показана, но в списке есть.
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
            if (model.Length > 0)
            {
                var node = GD.Load<PackedScene>(model).Instantiate<Node3D>();
                node.Name = $"{b.Type}_{b.Id}";
                node.Position = at;
                node.RotationDegrees = new Vector3(0f, -b.Angle, 0f);
                if (b.Built && Props.TryGetValue(b.Type, out var props) && ResourceLoader.Exists(props))
                    node.AddChild(GD.Load<PackedScene>(props).Instantiate<Node3D>());
                parent.AddChild(node);
            }
            placed.Add(new Placed(b.Type, at, model));
        }
        return placed;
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
