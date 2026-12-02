using Godot;

namespace Votchina.Game;

/// <summary>
/// Сборка мира сцены — целым куском по смыслу, вне Main: связность Main подошла к порогу CA1506 (замечание проверяющего
/// 30.11). Партия ядра по зерну, природная земля, свет, постройки старта на опоре, деревня замеров, площадки под постройками.
/// </summary>
internal static class SceneWorld
{
    /// <summary>Свет и окружение: сначала профиль техарта, иначе временный свой.</summary>
    static readonly string[] Looks = ["res://art/look/summer.tscn", "res://scenes/look_temp.tscn"];

    /// <summary>Мир сцены: партия ядра по зерну, земля по её карте, свет, избы старта и (для замеров) деревня.</summary>
    internal static Scenery Build(Node3D parent, Launch launch)
    {
        ArgumentNullException.ThrowIfNull(parent);
        ArgumentNullException.ThrowIfNull(launch);
        var party = CoreGame.New(launch.Seed, launch.MapCells, launch.Fault == "dishonest" ? launch.Seed : null);
        var game = party.Game;
        SceneParts.Faults(launch);
        int missing = launch.CheckFrames > 0 ? SceneCheck.AddAngled(game) : 0;   // стройки под углами — только в проверке
        var ground = new Ground
        {
            Name = "Ground", Map = game.W.Map, Seed = (int)(game.W.Settings.Seed % int.MaxValue), Fault = launch.Fault ?? "",
        };
        ground.Prepare();   // природная земля — раньше сеток: по ней встают постройки, под ними — площадки

        string lookPath = Looks.First(p => ResourceLoader.Exists(p));
        var look = Res.Load<PackedScene>(lookPath).Instantiate<Node3D>();
        parent.AddChild(look);

        var placed = StartBuildings.Place(parent, game, ground.FootAt);
        var roofs = StartBuildings.RoofPlaces(placed);
        var pads = StartBuildings.Pads(placed);
        var houses = placed.Where(p => p.Type == "house").Select(p => p.At).ToList();
        string izbaPath = placed.FirstOrDefault(p => p.Type == "house" && p.Model.Length > 0)?.Model ?? "";
        var map = game.W.Map;
        Vector3 site = houses.Count > 0 ? houses[0]
            : new Vector3((map.StartX + 0.5f) * Ground.Cell, 0f, (map.StartY + 0.5f) * Ground.Cell);

        var smoke = placed.SelectMany(p => p.Smoke).ToList();
        int village = TestVillage.Build(parent, site, launch.Village, ground.NaturalAt, ground.FootAt,
            (x, z) => placed.TrueForAll(p => new Vector2(p.At.X - x, p.At.Z - z).Length() > 9f), smoke, roofs, pads);
        ground.Level(pads);
        parent.AddChild(ground);
        site.Y = ground.HeightAt(site.X, site.Z);
        return new Scenery(party, ground, look, lookPath, izbaPath, houses, site, village, placed, smoke, missing, roofs);
    }
}

/// <summary>Что построено на сцене: партия ядра, земля, свет, избы старта; Site — первая изба (точка камеры).</summary>
internal sealed record Scenery(
    NewParty Party, Ground Ground, Node3D Look, string LookPath, string IzbaPath, List<Vector3> Houses, Vector3 Site, int Village,
    IReadOnlyList<Placed> Placed, IReadOnlyList<SmokeSource> Smoke, int MissingAngles, IReadOnlyList<RoofPlace> Roofs);
