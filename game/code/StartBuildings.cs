using System.Text.Json.Nodes;
using Godot;
using Party = Votchina.Core.Sim.Game;

namespace Votchina.Game;

/// <summary>Постройка старта на сцене: тип из buildings.json, середина на земле, модель (пусто — модели нет), источники дыма.</summary>
public sealed record Placed(
    string Type, Vector3 At, string Model, IReadOnlyList<SmokeSource> Smoke, Node3D? Node, LupaCut? Lupa, int StakeMeshes = 0, RoofBody? Roof = null,
    IReadOnlyList<Rect2>? Plan = null, float Cut = 0f, bool Steep = false);

/// <summary>
/// Постройки старта из ядра — моделями техарта (механика 14.5). Начало модели — середина участка, она же середина постройки
/// Cx, Cy (см от угла карты); угол Angle — по часовой, при 0° перед смотрит на юг. Перед модели — +Z, Godot крутит
/// против часовой, если смотреть сверху: поворот −Angle. Избы — s1 и s2 по очереди; амбар — двойня, у готового —
/// кули и кадь у входа (props_glb из json стадий). Нет модели для типа — постройка не показана, но в списке есть.
/// Из json стадий модели (рядом с GLB): stakes_until — каждой постройке своё (instance uniform шейдера стройки техарта),
/// smoke — точки дыма в осях модели (дымник и волоковые окна). Тело кровли — из кусков модели (RoofBody): о него бьётся дым.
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

    /// <summary>
    /// Подсадка для самопроверки «окно = ядро»: angle — знак угла наоборот, transpose — Cx и Cy местами; footing — постройка
    /// по высоте земли в середине и без площадки, как до правила опоры; level — площадка без предела подсыпки; nodone —
    /// готовая постройка сеткой стройки, doneall — и стройка готовой сеткой, donedoor — дверь готовой материалом корпуса,
    /// nodoor — у готовой нет узла двери (охрана сеток обязана поймать).
    /// </summary>
    public static string Fault { get; set; } = "";

    /// <summary>
    /// Что рисовать: готовой постройке — сетку техарта без кусков стройки (bld_X_done.glb, 250d885: без discard и правки
    /// вершин — уровни детализации, сетка тени и отсев невидимого на Apple GPU; вершины те же, вид тот же); стройке и
    /// постройке без готовой сетки — сетку по кускам. Json стадий, убранство и тело кровли — по пути стройки (model).
    /// </summary>
    public static string Shown(string model, bool built)
    {
        ArgumentNullException.ThrowIfNull(model);
        bool done = Fault switch { "nodone" => false, "doneall" => true, _ => built };
        return done && ResourceLoader.Exists(DonePath(model)) ? DonePath(model) : model;
    }

    /// <summary>
    /// Экземпляр того, что рисовать (Shown). Подсадка donedoor: дверь готовой — материалом корпуса wood_done, как в готовой
    /// сетке до двери отдельным узлом (днём не откроется): охрана двери обязана поймать.
    /// </summary>
    static Node3D Instance(string model, bool built)
    {
        var node = Res.Load<PackedScene>(Shown(model, built)).Instantiate<Node3D>();
        if (Fault == "donedoor" && node.FindChild("door", true, false) is MeshInstance3D door)
            door.SetSurfaceOverrideMaterial(0, Res.Load<Material>(LupaCut.WoodDonePath));
        if (Fault == "nodoor" && node.FindChild("door", true, false) is { } gone)
            gone.Free();   // готовая без двери: днём проём пустой — охрана двери готовой обязана сказать «мимо»
        return node;
    }

    /// <summary>Готовая сетка модели: bld_X.glb → bld_X_done.glb (art/blender/far_lod.py).</summary>
    public static string DonePath(string model) => model.Replace(".glb", "_done.glb", StringComparison.Ordinal);

    /// <summary>Насколько земля под площадкой может отойти от природной (construction.level_max; под подсадкой level — без предела).</summary>
    public static float Level => Fault == "level" ? 1000f : CoreGame.LevelMax();

    /// <summary>Место постройки в окне: середина (Cx, Cy — см от угла карты) на высоте height, поворот −Angle вокруг +Y.</summary>
    public static Transform3D Placement(int cx, int cy, int angle, float height)
    {
        float x = cx / 100f, z = cy / 100f;
        if (Fault == "transpose")
            (x, z) = (z, x);
        float turn = Fault == "angle" ? angle : -angle;
        return new Transform3D(new Basis(Vector3.Up, Mathf.DegToRad(turn)), new Vector3(x, height, z));
    }

    /// <summary>
    /// Постройки ядра — на сцену. heightAt — природная земля (без площадок): основание — по высшей точке земли под контуром
    /// модели (Footing), площадки под ними потом ровняет земля (Pads, Ground.Level).
    /// </summary>
    public static List<Placed> Place(Node3D parent, Party game, Func<float, float, float> heightAt)
    {
        ArgumentNullException.ThrowIfNull(parent);
        ArgumentNullException.ThrowIfNull(game);
        ArgumentNullException.ThrowIfNull(heightAt);
        var placed = new List<Placed>();
        var used = new Dictionary<string, int>(StringComparer.Ordinal);
        foreach (var b in game.W.Buildings)
        {
            var place = Placement(b.Cx, b.Cy, b.Angle, 0f);
            place.Origin = place.Origin with { Y = heightAt(place.Origin.X, place.Origin.Z) };
            var at = place.Origin;
            string model = Pick(b.Type, used);
            var smoke = new List<SmokeSource>();
            Node3D? node = null;
            LupaCut? lupa = null;
            int meshes = 0;
            RoofBody? roof = null;
            float cut = Level;
            bool steep = false;
            if (model.Length > 0)
            {
                node = Instance(model, b.Built);
                node.Name = $"{b.Type}_{b.Id}";
                var stages = Stages(model);
                // подсадка nobody: у изб s2 будто нет тела — охрана «у дыма нет тела постройки» обязана поймать
                roof = Fault == "nobody" && model.Contains("izba_s2", StringComparison.Ordinal) ? null : RoofBody.Of(model, node, stages);
                if (roof is { Plan.Count: > 0 } && Fault != "footing")
                {
                    (float height, cut, steep) = Footing.Solve(place, roof.Plan, roof.Supports, heightAt, Level);
                    place.Origin = place.Origin with { Y = height };
                }
                at = place.Origin;
                node.Transform = place;
                if (b.Built && Props.TryGetValue(b.Type, out var props) && ResourceLoader.Exists(props))
                    node.AddChild(Res.Load<PackedScene>(props).Instantiate<Node3D>());
                parent.AddChild(node);
                float stakes = stages?["stakes_until"] is { } su ? (float)su.GetValue<double>() : float.NaN;
                meshes = float.IsNaN(stakes) ? 0 : SetInstance(node, "stakes_until", stakes);
                lupa = new LupaCut { Name = "lupa" };
                node.AddChild(lupa);
                string interior = model.Replace("/bld_", "/int_", StringComparison.Ordinal);
                lupa.Setup(node, stages, Json(model.Replace(".glb", ".json", StringComparison.Ordinal)),
                    ResourceLoader.Exists(interior) ? interior : "", Json(interior.Replace(".glb", ".json", StringComparison.Ordinal)));
                smoke.AddRange(SmokeOf(stages, node.Transform, lupa.Box.End.Y, roof));   // конёк — верх рамки модели
                GD.Print($"постройка {b.Type} {b.Id}: колышки до куска {stakes} (сеток {meshes}), точек дыма {smoke.Count}, " +
                    $"тело кровли — коробок {roof?.BoxCount ?? 0}, треугольников охраны {roof?.TriangleCount ?? 0}, сетка {node.SceneFilePath.GetFile()}");
            }
            placed.Add(new Placed(b.Type, at, model, smoke, node, lupa, meshes, roof, roof?.Plan, cut, steep));
        }
        overlapRoofs.Clear();
        planted.Clear();
        Probe(parent, placed);
        return placed;
    }

    /// <summary>Подсадки построек после расстановки: overlap — тела наложены, crowded — соседи теснее ровной зоны.</summary>
    static void Probe(Node3D parent, List<Placed> placed)
    {
        if (Fault == "overlap")
            Overlap(parent, placed);
        else if (Fault == "crowded")
            Crowd(parent, placed);
    }

    /// <summary>
    /// Подсадка crowded: лишняя изба — копия первой, тем же поворотом, в 1 м от её обвода (теснее ровной зоны площадки,
    /// 1,5 м). У ядра её нет: в постройки сцены не берём, «окно = ядро» и опора её не судят — «мимо» обязана сказать охрана
    /// соседей своей строкой (досмотр 06.12: прежняя подсадка сдвигала избу ядра и падала расхождением середины с ядром,
    /// а порча охраны соседей выживала).
    /// </summary>
    static void Crowd(Node3D parent, List<Placed> placed)
    {
        if (placed.FirstOrDefault(p => p.Type == "house" && p.Node is not null && p.Plan is { Count: > 0 }) is not { } first)
            return;
        var t = first.Node!.Transform;
        float width = first.Plan!.Max(r => r.End.X) - first.Plan!.Min(r => r.Position.X) + 1f;
        float depth = first.Plan!.Max(r => r.End.Y) - first.Plan!.Min(r => r.Position.Y) + 1f;
        // сторона, где до прочих построек дальше всего: лишняя изба тесна первой, а не стоит в амбаре
        var others = placed.Where(p => p != first && p.Node is not null && p.Plan is { Count: > 0 }).ToList();
        var place = new[] { t.Basis.X * width, -t.Basis.X * width, t.Basis.Z * depth, -t.Basis.Z * depth }
            .Select(shift => t with { Origin = t.Origin + shift })
            .MaxBy(c => others.Count == 0 ? 0f : others.Min(o => Gap(first.Plan!, c, o)));
        var node = Instance(first.Model, built: true);
        node.Name = "crowded";
        node.Transform = place;
        parent.AddChild(node);
        planted.Add(first with { At = place.Origin, Node = node, Smoke = [], Lupa = null, Roof = null });
    }

    /// <summary>Наименьшее расстояние от обвода plan на месте at до обвода постройки other, м.</summary>
    static float Gap(IReadOnlyList<Rect2> plan, Transform3D at, Placed other)
    {
        var inv = other.Node!.Transform.AffineInverse();
        return Footing.Samples(plan).Select(s => inv * (at * s)).Min(q => Footing.Distance(other.Plan!, q.X, q.Z));
    }

    /// <summary>
    /// Постройки подсадок, которых нет у ядра (crowded): «окно = ядро» и опора их не судят, охрана соседей судит вместе
    /// с постройками старта. Без подсадки пусто.
    /// </summary>
    public static IReadOnlyList<Placed> Planted => planted;

    static readonly List<Placed> planted = [];

    /// <summary>
    /// Подсадка overlap: копия первой избы на 2 м внутри неё — тела кровли и срубы соседей наложены (как у охотников-1,
    /// разведка 9-01, п. 22): дым одной выталкивается в другую. Охрана дыма обязана сказать «сквозь постройки».
    /// </summary>
    static void Overlap(Node3D parent, List<Placed> placed)
    {
        if (placed.FirstOrDefault(p => p.Type == "house" && p.Node is not null && p.Roof is not null) is not { } first)
            return;
        var node = Res.Load<PackedScene>(Shown(first.Model, built: true)).Instantiate<Node3D>();
        node.Name = "overlap";
        var place = first.Node!.Transform;
        place.Origin += place.Basis.X * 2f;
        node.Transform = place;
        parent.AddChild(node);
        // копии нет в ядре: в постройки сцены её не берём (сверка «окно = ядро» не про то) — тело и дым идут к первой избе
        overlapRoofs.Add(new RoofPlace(first.Roof!, place));
        int index = placed.IndexOf(first);
        placed[index] = first with { Smoke = first.Smoke.Concat(SmokeOf(Stages(first.Model), place, 5.2f, first.Roof)).ToList() };
    }

    static readonly List<RoofPlace> overlapRoofs = [];

    /// <summary>Точки дыма модели (из её json стадий) для постройки на месте t — и для изб деревни замеров.</summary>
    public static IEnumerable<SmokeSource> SmokeOfModel(string model, Transform3D t, RoofBody? roof) => SmokeOf(Stages(model), t, 5.2f, roof);

    /// <summary>Тело кровли модели (по её кускам и json стадий) — и для изб деревни замеров.</summary>
    public static RoofBody? RoofOf(string model, Node3D node) => RoofBody.Of(model, node, Stages(model));

    /// <summary>Площадки под постройками старта (под подсадкой footing — нет: земля как до правила опоры).</summary>
    public static List<Pad> Pads(IEnumerable<Placed> placed) => Fault == "footing" ? []
        : placed.Where(p => p.Node is not null && p.Plan is { Count: > 0 }).Select(p => new Pad(p.Node!.Transform, p.Plan!, p.At.Y, Level, p.Cut)).ToList();

    /// <summary>Тела кровли построек старта на их местах — дыму (столкновение) и охране.</summary>
    public static List<RoofPlace> RoofPlaces(IEnumerable<Placed> placed) =>
        placed.Where(p => p.Roof is not null && p.Node is not null).Select(p => new RoofPlace(p.Roof!, p.Node!.Transform)).Concat(overlapRoofs).ToList();

    /// <summary>Json стадий модели (bld_X.glb → bld_X_stages.json); нет — null.</summary>
    static JsonNode? Stages(string model) => Json(model.Replace(".glb", "_stages.json", StringComparison.Ordinal));

    /// <summary>Json по пути res://; нет файла — null.</summary>
    static JsonNode? Json(string path) =>
        Godot.FileAccess.FileExists(path) ? JsonNode.Parse(Godot.FileAccess.GetFileAsString(path)) : null;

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

    /// <summary>
    /// Шейдер сетки объявил параметр экземпляра name — ставить его можно. Объявление ищется и во включаемых файлах
    /// (#include …gdshaderinc): техарт держит тело шейдера стройки и вырез лупы там, и без этого параметры молча не ставились.
    /// </summary>
    public static bool Declares(GeometryInstance3D g, string name)
    {
        ArgumentNullException.ThrowIfNull(g);
        // обёртки сеток, материалов и шейдеров — живыми (Res): иначе их финализатор гоняется с главным потоком
        var materials = new List<Material?> { Res.Keep(g.MaterialOverride) };
        if (g is MeshInstance3D { Mesh: { } mesh })
        {
            Res.Keep(mesh);
            for (int i = 0; i < mesh.GetSurfaceCount(); i++)
                materials.Add(Res.Keep(mesh.SurfaceGetMaterial(i)));
        }
        if (FaultDeclares(name))
            return false;
        return materials.OfType<ShaderMaterial>().Any(m => Res.Keep(m.Shader) is { } sh && DeclaredIn(Text(sh), name));
    }

    static readonly Dictionary<string, string> Texts = new(StringComparer.Ordinal);

    /// <summary>Текст шейдера вместе с включаемыми файлами (вложенные — тоже); по пути ресурса — один раз.</summary>
    static string Text(Shader shader)
    {
        string key = shader.ResourcePath.Length > 0 ? shader.ResourcePath : shader.GetInstanceId().ToString(System.Globalization.CultureInfo.InvariantCulture);
        if (!Texts.TryGetValue(key, out string? text))
            Texts[key] = text = WithIncludes(shader.Code, 0);
        return text;
    }

    /// <summary>Подсадки nostakes и nocut: шейдер будто не объявил колышки или вырез — охрана сеток обязана поймать.</summary>
    static bool FaultDeclares(string name) =>
        (Fault == "nostakes" && name == "stakes_until") || (Fault == "nocut" && name == "lupa_open");

    /// <summary>
    /// Объявлен ли в тексте шейдера параметр экземпляра name (float или vec4) — целиком: имя словом, а не началом другого
    /// (stakes_until2), и не в комментарии. Подсадка prefix — прежняя сверка по началу строки: самопроверка обязана поймать.
    /// </summary>
    public static bool DeclaredIn(string code, string name)
    {
        ArgumentNullException.ThrowIfNull(code);
        ArgumentNullException.ThrowIfNull(name);
        if (Fault == "prefix")
            return code.Contains($"instance uniform float {name}", StringComparison.Ordinal) || code.Contains($"instance uniform vec4 {name}", StringComparison.Ordinal);
        return System.Text.RegularExpressions.Regex.IsMatch(Uncommented(code), $@"\binstance\s+uniform\s+(float|vec4)\s+{System.Text.RegularExpressions.Regex.Escape(name)}\b");
    }

    /// <summary>Текст шейдера без комментариев // и /* */: закомментированное объявление — не объявление.</summary>
    static string Uncommented(string code) =>
        System.Text.RegularExpressions.Regex.Replace(code, @"/\*.*?\*/|//[^\n]*", " ", System.Text.RegularExpressions.RegexOptions.Singleline);

    static string WithIncludes(string code, int depth)
    {
        if (depth > 4)
            return code;
        var all = new System.Text.StringBuilder(code);
        foreach (System.Text.RegularExpressions.Match m in System.Text.RegularExpressions.Regex.Matches(code, "#include\\s+\"([^\"]+)\""))
            if (ResourceLoader.Exists(m.Groups[1].Value) && Res.Load<ShaderInclude>(m.Groups[1].Value) is { } inc)
                all.Append('\n').Append(WithIncludes(inc.Code, depth + 1));
        return all.ToString();
    }

    /// <summary>
    /// Точки дыма из json стадий (оси модели, перед — +Z) — в мир; у дымника дым идёт вверх, из проёма — по нормали.
    /// По телу кровли — вынос свеса перед проёмом, где кончается стена и насколько точка уже снаружи стены.
    /// </summary>
    static IEnumerable<SmokeSource> SmokeOf(JsonNode? stages, Transform3D model, float ridge, RoofBody? roof)
    {
        foreach (var point in stages?["smoke"]?.AsArray() ?? [])
        {
            if (point?["center"] is not JsonArray c || c.Count != 3)
                continue;
            var local = new Vector3((float)c[0]!.GetValue<double>(), (float)c[1]!.GetValue<double>(), (float)c[2]!.GetValue<double>());
            // Изба по-чёрному (слово владельца 30.11): дым — из волоковых окон и двери, по нормали из стены; дверь жирнее (2).
            string kind = (string?)point["kind"] ?? "";
            int code = kind switch { "дымник" => 0, "дверь" => 2, _ => 1 };
            var normal = Vector3.Up;
            if (point["normal"] is JsonArray nv && nv.Count == 3)
                normal = new Vector3((float)nv[0]!.GetValue<double>(), (float)nv[1]!.GetValue<double>(), (float)nv[2]!.GetValue<double>());
            var (reach, lo, hi, wall) = roof?.Opening(local, normal) ?? (0f, -1000f, 1000f, 0f);
            yield return new SmokeSource(model * local, (model.Basis * normal).Normalized(), code, model.Origin.Y, ridge, reach, lo, hi, wall);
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
