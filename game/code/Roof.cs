using System.Text.Json.Nodes;
using Godot;

namespace Votchina.Game;

/// <summary>Касание кровли за шаг: было ли; снизу (кровля над комком — потолок); сбоку против выхода из проёма.</summary>
public readonly record struct Contact(bool Any, bool Ceiling, bool Blocked);

/// <summary>Постройка с телом кровли на сцене: тело в осях модели и место модели в мире.</summary>
public sealed record RoofPlace(RoofBody Body, Transform3D At);

/// <summary>
/// Тело кровли постройки для дыма — столкновение, а не прятанье (слово владельца 30.11: «дым всё равно идёт сквозь
/// крышу, это нужно физикой править»; правило физики 1: ничто не проходит сквозь другое). В осях модели, из её кусков
/// стройки (номер куска — UV2.x, стадии — json стадий), пока техарт не дал размеры кровли в json:
/// - скат — коробка в осях ската (вдоль конька, вдоль ската, по нормали) вокруг всего тёса ската;
/// - причелины — коробками в осях своего ската; конёк, слеги и концы брёвен фронтона, что выходят за сруб, — коробками;
/// - сруб с фронтонами — выпуклое тело: стены по брёвнам середины стен, сверху — низ скатов; выпуски брёвен на углах
///   («в обло») — столбами-коробками на каждом углу; крыльцо — коробкой.
/// Комок — шар: задел тело — выходит по нормали ближней грани, скорость внутрь грани снята, касательная осталась.
/// Для охраны в check — треугольники всей постройки, кроме колышков стройки: комок не должен их задевать.
/// </summary>
public sealed class RoofBody
{
    /// <summary>
    /// Коробка: середина, оси (столбцы), полуразмеры по осям; Reach — радиус описанного шара. Plate — слой досок ската
    /// (третья ось — нормаль вверх): над ним и под ним шар выходит по вертикали (правило техарта, art/blender/vroof.py).
    /// </summary>
    readonly record struct Box(Vector3 Center, Basis Axes, Vector3 Half, float Reach, bool Plate = false);

    enum Part { Other, Roof, Ridge, Barge, Slega, Gable, Wall, Porch, Mark, Stone, Canopy, CanopyRoof }

    readonly List<Box> boxes = [];
    readonly List<Plane> house = [];
    readonly List<(Aabb Bounds, Vector3[] Tris, bool Wall)> shell = [];

    /// <summary>Подсадка pushup: из-под ската шар выходит вверх — сквозь доску; охрана «сквозь доску за шаг» обязана поймать.</summary>
    public static bool FaultPushUp { get; set; }
    Vector2 footLo, footHi;
    float baseY;

    /// <summary>Рамка всего тела в осях модели.</summary>
    public Aabb Bounds { get; private set; }

    /// <summary>
    /// Контур основания в плане (оси модели x, z): обвод готовой постройки из json техарта (footprint.box_built_m — стены с
    /// концами брёвен, крыльцо, навес), а без него — рамка брёвен сруба с выпусками и крыльцо по модели.
    /// </summary>
    public IReadOnlyList<Rect2> Plan => plan;

    readonly List<Rect2> plan = [];

    /// <summary>
    /// Опоры — куски, что опускаются до земли (низ не выше 5 см над землёй модели): камни цоколя, нижние ступени крыльца,
    /// вымостка, пол, столбы и лаги навеса. Брёвна сруба лежат на камнях — не опоры. Каждая обязана касаться земли.
    /// </summary>
    public IReadOnlyList<(Rect2 Plan, float Bottom)> Supports => supports;

    readonly List<(Rect2 Plan, float Bottom)> supports = [];

    public int BoxCount => boxes.Count;
    public int TriangleCount => shell.Sum(s => s.Tris.Length / 3);

    static readonly Dictionary<string, RoofBody?> Cache = new(StringComparer.Ordinal);

    /// <summary>Тело кровли модели (один раз на модель): node — её экземпляр, stages — json стадий; без кровли и конька — null.</summary>
    public static RoofBody? Of(string model, Node3D node, JsonNode? stages)
    {
        ArgumentNullException.ThrowIfNull(model);
        ArgumentNullException.ThrowIfNull(node);
        if (!Cache.TryGetValue(model, out var body))
            Cache[model] = body = Build(node, stages);
        return body;
    }

    static RoofBody? Build(Node3D model, JsonNode? stages)
    {
        var partOf = Parts(stages);
        var pieces = Pieces(model);
        var of = pieces.GroupBy(kv => partOf(kv.Key)).ToDictionary(g => g.Key, g => g.Select(kv => kv.Value).ToList());
        if (!of.TryGetValue(Part.Roof, out var roof) || !of.TryGetValue(Part.Ridge, out var ridge))
            return null;
        var body = new RoofBody();
        var ridgeBox = AabbOf(ridge.SelectMany(p => p.Points));
        bool alongZ = ridgeBox.Size.Z > ridgeBox.Size.X;
        Vector3 along = alongZ ? Vector3.Back : Vector3.Right, across = alongZ ? Vector3.Right : Vector3.Back;
        float mid = ridgeBox.GetCenter().Dot(across);
        var frames = new Dictionary<int, Basis>();
        foreach (int side in (int[])[-1, 1])
        {
            var mine = roof.Where(p => Side(p.Points, across, mid) == side).SelectMany(p => p.Points).ToList();
            if (mine.Count < 3)
                continue;
            frames[side] = SlopeFrame(mine, along, across, mid, side);
            var slab = Fit(mine, frames[side], plate: true);
            body.boxes.Add(slab);
            body.house.Add(new Plane(frames[side].Column2, slab.Center.Dot(frames[side].Column2) - slab.Half.Z));   // низ ската
        }
        foreach (var p in of.GetValueOrDefault(Part.Barge) ?? [])
            body.boxes.Add(Fit(p.Points, frames.GetValueOrDefault(Side(p.Points, across, mid), Basis.Identity)));
        foreach (var p in ridge.Concat(of.GetValueOrDefault(Part.Slega) ?? []))
            body.boxes.Add(Fit(p.Points, Basis.Identity));
        body.AddHouse(of.GetValueOrDefault(Part.Wall) ?? [], of.GetValueOrDefault(Part.Gable) ?? []);
        if (of.GetValueOrDefault(Part.Porch) is { Count: > 0 } porch)
        {
            body.boxes.Add(Fit(porch.SelectMany(p => p.Points), Basis.Identity));   // крыльцо низкое — одной коробкой
            body.plan.Add(Flat(AabbOf(porch.SelectMany(p => p.Points))));
        }
        foreach (var p in of.GetValueOrDefault(Part.Canopy) ?? [])
            body.boxes.Add(Fit(p.Points, Basis.Identity));                          // столбы, прогоны и лаги навеса
        if (of.GetValueOrDefault(Part.CanopyRoof) is { Count: > 0 } shed)
        {
            var pts = shed.SelectMany(p => p.Points).ToList();
            body.boxes.Add(Fit(pts, PlaneFrame(pts), plate: true));                 // тёс навеса — плитой по своей плоскости
        }
        body.AddSupports(pieces, partOf);
        if (Footprint(stages) is { } built)
        {
            body.plan.Clear();
            body.plan.Add(built);
        }
        body.AddShell(pieces, partOf);
        var bounds = AabbOf(body.boxes.SelectMany(Corners));
        if (body.house.Count > 0)
            bounds = bounds.Merge(new Aabb(new Vector3(body.footLo.X, body.baseY, body.footLo.Y),
                new Vector3(body.footHi.X - body.footLo.X, bounds.End.Y - body.baseY, body.footHi.Y - body.footLo.Y)));
        body.Bounds = bounds;
        return body;
    }

    /// <summary>Сруб: стены по брёвнам середины стен (без выпусков углов), низ — окладной венец; концы брёвен фронтона за срубом — коробками.</summary>
    void AddHouse(List<(List<Vector3> Points, List<Vector3> Tris)> walls, List<(List<Vector3> Points, List<Vector3> Tris)> gables)
    {
        var all = walls.SelectMany(p => p.Points).ToList();
        if (all.Count == 0)
        {
            house.Clear();
            return;
        }
        var box = AabbOf(all);
        plan.Insert(0, Flat(box));
        var c = box.GetCenter();
        var midX = all.Where(p => MathF.Abs(p.Z - c.Z) < 0.3f * box.Size.Z).ToList();
        var midZ = all.Where(p => MathF.Abs(p.X - c.X) < 0.3f * box.Size.X).ToList();
        footLo = new Vector2(midX.Min(p => p.X), midZ.Min(p => p.Z));
        footHi = new Vector2(midX.Max(p => p.X), midZ.Max(p => p.Z));
        house.Add(new Plane(Vector3.Right, footHi.X));
        house.Add(new Plane(Vector3.Left, -footLo.X));
        house.Add(new Plane(Vector3.Back, footHi.Y));
        house.Add(new Plane(Vector3.Forward, -footLo.Y));
        baseY = box.Position.Y;
        house.Add(new Plane(Vector3.Down, -baseY));
        foreach (var g in gables)
        {
            var gb = AabbOf(g.Points);
            if (gb.Position.X < footLo.X - 0.02f || gb.End.X > footHi.X + 0.02f || gb.Position.Z < footLo.Y - 0.02f || gb.End.Z > footHi.Y + 0.02f)
                boxes.Add(Fit(g.Points, Basis.Identity));
        }
        // выпуски брёвен на углах: всё, что за плоскостями стен, — по четвертям вокруг середины, столбом на угол
        var ends = all.Where(p => p.X < footLo.X - 0.02f || p.X > footHi.X + 0.02f || p.Z < footLo.Y - 0.02f || p.Z > footHi.Y + 0.02f);
        foreach (var corner in ends.GroupBy(p => (p.X > c.X, p.Z > c.Z)).OrderBy(g => g.Key.Item1).ThenBy(g => g.Key.Item2))
            boxes.Add(Fit(corner, Basis.Identity));
    }

    /// <summary>Для охраны: треугольники всей постройки — кровли, сруба, фронтона, крыльца, двери, окон; без колышков стройки.</summary>
    void AddShell(Dictionary<int, (List<Vector3> Points, List<Vector3> Tris)> pieces, Func<int, Part> partOf)
    {
        foreach (var (n, piece) in pieces.OrderBy(kv => kv.Key))
            if (partOf(n) != Part.Mark && piece.Tris.Count > 0)
                shell.Add((AabbOf(piece.Tris), piece.Tris.ToArray(), partOf(n) is Part.Wall or Part.Gable));
    }

    /// <summary>Скат: ось вдоль конька, вдоль ската (вниз наружу) и нормаль (вверх наружу) — уклон по тёсу наименьшими квадратами.</summary>
    static Basis SlopeFrame(List<Vector3> pts, Vector3 along, Vector3 across, float mid, int side)
    {
        double su = 0, sy = 0;
        foreach (var p in pts)
        {
            su += side * (p.Dot(across) - mid);
            sy += p.Y;
        }
        double mu = su / pts.Count, my = sy / pts.Count, suu = 0, suy = 0;
        foreach (var p in pts)
        {
            double u = side * (p.Dot(across) - mid) - mu;
            suu += u * u;
            suy += u * (p.Y - my);
        }
        float k = suu > 1e-9 ? (float)(suy / suu) : 0f;
        var down = (across * side + Vector3.Up * k).Normalized();
        var up = (across * (-k * side) + Vector3.Up).Normalized();
        return new Basis(along, down, up);
    }

    /// <summary>С какой стороны конька кусок: −1 или 1 (по середине его вершин поперёк конька).</summary>
    static int Side(List<Vector3> pts, Vector3 across, float mid) => pts.Average(p => p.Dot(across)) < mid ? -1 : 1;

    /// <summary>Коробка вокруг точек в осях axes (столбцы ортонормированы).</summary>
    static Box Fit(IEnumerable<Vector3> pts, Basis axes, bool plate = false)
    {
        Vector3 lo = Vector3.Inf, hi = -Vector3.Inf;
        foreach (var p in pts)
        {
            var q = p * axes;
            lo = lo.Min(q);
            hi = hi.Max(q);
        }
        var half = (hi - lo) * 0.5f;
        return new Box(axes * ((lo + hi) * 0.5f), axes, half, half.Length(), plate);
    }

    static Rect2 Flat(Aabb a) => new(a.Position.X, a.Position.Z, a.Size.X, a.Size.Z);

    /// <summary>Опоры: куски, что доходят до земли модели (кроме колышков, брёвен сруба и всего, что выше стен).</summary>
    void AddSupports(Dictionary<int, (List<Vector3> Points, List<Vector3> Tris)> pieces, Func<int, Part> partOf)
    {
        foreach (var (n, piece) in pieces.OrderBy(kv => kv.Key))
        {
            var part = partOf(n);
            if (part is Part.Mark or Part.Wall or Part.Roof or Part.Ridge or Part.Barge or Part.Slega or Part.Gable or Part.CanopyRoof)
                continue;
            var b = AabbOf(piece.Points);
            if (b.Position.Y <= 0.05f)
                supports.Add((Flat(b), MathF.Min(b.Position.Y, 0f)));   // лежит на земле модели — щель в сантиметры не в счёт
        }
    }

    /// <summary>Обвод готовой постройки из json техарта: footprint.box_built_m — вынос от середины по сторонам; нет — null.</summary>
    static Rect2? Footprint(JsonNode? stages)
    {
        if (stages?["footprint"]?["box_built_m"] is not JsonObject b)
            return null;
        float V(string k) => b[k] is { } v ? (float)v.GetValue<double>() : float.NaN;
        float x0 = -V("-x"), x1 = V("+x"), z0 = -V("-z"), z1 = V("+z");
        return float.IsNaN(x0 + x1 + z0 + z1) ? null : new Rect2(x0, z0, x1 - x0, z1 - z0);
    }

    /// <summary>Плоскость по точкам (наименьшие квадраты y = a·x + b·z + c): оси — вдоль x по плоскости, поперёк, нормаль вверх.</summary>
    static Basis PlaneFrame(List<Vector3> pts)
    {
        double sxx = 0, sxz = 0, szz = 0, sx = 0, sz = 0, sxy = 0, szy = 0, sy = 0, n = pts.Count;
        foreach (var p in pts)
        {
            sxx += p.X * p.X; sxz += p.X * p.Z; szz += p.Z * p.Z; sx += p.X; sz += p.Z;
            sxy += p.X * p.Y; szy += p.Z * p.Y; sy += p.Y;
        }
        double det = sxx * (szz * n - sz * sz) - sxz * (sxz * n - sz * sx) + sx * (sxz * sz - szz * sx);
        if (Math.Abs(det) < 1e-9)
            return Basis.Identity;
        double a = (sxy * (szz * n - sz * sz) - sxz * (szy * n - sz * sy) + sx * (szy * sz - szz * sy)) / det;
        double b = (sxx * (szy * n - sy * sz) - sxy * (sxz * n - sz * sx) + sx * (sxz * sy - szy * sx)) / det;
        var up = new Vector3((float)-a, 1f, (float)-b).Normalized();
        var along = new Vector3(1f, (float)a, 0f).Normalized();
        return new Basis(along, up.Cross(along).Normalized(), up);
    }

    static IEnumerable<Vector3> Corners(Box b)
    {
        for (int k = 0; k < 8; k++)
            yield return b.Center + b.Axes * new Vector3((k & 1) == 0 ? -b.Half.X : b.Half.X, (k & 2) == 0 ? -b.Half.Y : b.Half.Y, (k & 4) == 0 ? -b.Half.Z : b.Half.Z);
    }

    static Aabb AabbOf(IEnumerable<Vector3> pts)
    {
        Vector3 lo = Vector3.Inf, hi = -Vector3.Inf;
        foreach (var p in pts)
        {
            lo = lo.Min(p);
            hi = hi.Max(p);
        }
        return new Aabb(lo, hi - lo);
    }

    /// <summary>Чей кусок — по стадиям json: тёс (roof…), конёк, причелина, слеги, фронтон, стена (окладной и венцы).</summary>
    static Func<int, Part> Parts(JsonNode? stages)
    {
        var list = new List<(int Lo, int Hi, Part Part)>();
        foreach (var st in stages?["stages"]?.AsArray() ?? [])
            if (st?["pieces"] is JsonArray pc && pc.Count == 2 && (string?)st["key"] is { } key)
                list.Add(((int)pc[0]!.GetValue<double>(), (int)pc[1]!.GetValue<double>(), PartOf(key)));
        return n => list.FirstOrDefault(x => x.Lo <= n && n <= x.Hi).Part;
    }

    static Part PartOf(string key) => key switch
    {
        "ridge" => Part.Ridge,
        "barge" => Part.Barge,
        "slegi" => Part.Slega,
        "gable" => Part.Gable,
        "base" => Part.Wall,
        "porch" or "vymostka" or "floor" => Part.Porch,
        "mark" => Part.Mark,
        "stones" => Part.Stone,
        "canopy" => Part.Canopy,
        "canopy_roof" => Part.CanopyRoof,
        _ when key.StartsWith("roof", StringComparison.Ordinal) => Part.Roof,
        _ when key.StartsWith("course", StringComparison.Ordinal) => Part.Wall,
        _ => Part.Other,
    };

    /// <summary>Куски модели: номер куска (UV2.x) — его вершины и треугольники в осях модели.</summary>
    static Dictionary<int, (List<Vector3> Points, List<Vector3> Tris)> Pieces(Node3D model)
    {
        var pieces = new Dictionary<int, (List<Vector3> Points, List<Vector3> Tris)>();
        foreach (var mi in model.FindChildren("*", "MeshInstance3D", true, false).OfType<MeshInstance3D>())
        {
            if (Res.Keep(mi.Mesh) is not { } mesh)   // обёртку сетки — живой (Res): гонка финализатора
                continue;
            var place = Rel(model, mi);
            for (int s = 0; s < mesh.GetSurfaceCount(); s++)
                AddSurface(pieces, mesh.SurfaceGetArrays(s), place);
        }
        return pieces;
    }

    static void AddSurface(Dictionary<int, (List<Vector3> Points, List<Vector3> Tris)> pieces, Godot.Collections.Array arrays, Transform3D place)
    {
        if (arrays[(int)Mesh.ArrayType.TexUV2].VariantType == Variant.Type.Nil)
            return;
        var v = arrays[(int)Mesh.ArrayType.Vertex].AsVector3Array();
        var uv2 = arrays[(int)Mesh.ArrayType.TexUV2].AsVector2Array();
        var index = arrays[(int)Mesh.ArrayType.Index].VariantType == Variant.Type.Nil ? [] : arrays[(int)Mesh.ArrayType.Index].AsInt32Array();
        if (uv2.Length != v.Length)
            return;
        int count = index.Length > 0 ? index.Length : v.Length;
        for (int k = 0; k + 2 < count; k += 3)
        {
            int a = index.Length > 0 ? index[k] : k, b = index.Length > 0 ? index[k + 1] : k + 1, c = index.Length > 0 ? index[k + 2] : k + 2;
            int n = (int)MathF.Round(uv2[a].X);
            if (!pieces.TryGetValue(n, out var piece))
                pieces[n] = piece = ([], []);
            Vector3 pa = place * v[a], pb = place * v[b], pc = place * v[c];
            piece.Points.AddRange([pa, pb, pc]);
            piece.Tris.AddRange([pa, pb, pc]);
        }
    }

    /// <summary>Место узла в осях модели (узел может быть ещё не в дереве сцены).</summary>
    static Transform3D Rel(Node3D root, Node3D node)
    {
        var t = Transform3D.Identity;
        for (Node? at = node; at is not null && at != root; at = at.GetParent())
            if (at is Node3D n3)
                t = n3.Transform * t;
        return t;
    }

    /// <summary>
    /// Проём в осях модели (точка дыма у стены, нормаль наружу): докуда выходит кровля перед ним — вынос свеса от точки
    /// (по кускам кровли напротив проёма, ±0,6 м вбок), где кончается стена вдоль неё от точки (от, до) и насколько точка
    /// уже снаружи наружной плоскости стены (у техарта с 30.11 — на 0,28 м, раньше — на самой стене).
    /// </summary>
    public (float Reach, float SpanLo, float SpanHi, float Wall) Opening(Vector3 at, Vector3 normal)
    {
        var n = new Vector3(normal.X, 0f, normal.Z);
        if (n.LengthSquared() < 0.25f)
            return (0f, -1000f, 1000f, 0f);
        n = n.Normalized();
        var side = new Vector3(-n.Z, 0f, n.X);
        float lat = at.Dot(side), reach = 0f;
        foreach (var b in boxes)
        {
            var corners = Corners(b).ToList();
            if (corners.Max(p => p.Dot(side)) < lat - 0.6f || corners.Min(p => p.Dot(side)) > lat + 0.6f)
                continue;
            reach = MathF.Max(reach, corners.Max(p => p.Dot(n)) - at.Dot(n));
        }
        if (house.Count == 0)
            return (reach, -1000f, 1000f, 0f);
        Vector3[] foot = [new(footLo.X, 0f, footLo.Y), new(footHi.X, 0f, footLo.Y), new(footLo.X, 0f, footHi.Y), new(footHi.X, 0f, footHi.Y)];
        float wall = house.Where(h => h.Normal.Dot(n) > 0.9f).Select(h => at.Dot(h.Normal) - h.D).DefaultIfEmpty(0f).Max();
        return (reach, foot.Min(p => p.Dot(side)) - lat, foot.Max(p => p.Dot(side)) - lat, MathF.Max(wall, 0f));
    }

    /// <summary>Шар (c, r) задевает кровлю — скат, причелину, конёк, слегу, фронтон (сруб не в счёт).</summary>
    public bool Overlaps(Vector3 c, float r)
    {
        foreach (var b in boxes)
        {
            var rel = c - b.Center;
            if (rel.LengthSquared() > (b.Reach + r) * (b.Reach + r))
                continue;
            var q = rel * b.Axes;
            if ((q - q.Clamp(-b.Half, b.Half)).LengthSquared() < r * r)
                return true;
        }
        return false;
    }

    /// <summary>Точка внутри сруба с фронтонами — под низом скатов, внутри стен (глубже 1 см).</summary>
    public bool Inside(Vector3 c) => house.Count > 0 && house.All(h => h.DistanceTo(c) < -0.01f);

    /// <summary>От точки до сруба в плане, м (внутри рамки — 0; сруба нет — бесконечность).</summary>
    public float PlanGap(Vector3 c)
    {
        if (house.Count == 0)
            return float.PositiveInfinity;
        float dx = MathF.Max(MathF.Max(footLo.X - c.X, 0f), c.X - footHi.X), dz = MathF.Max(MathF.Max(footLo.Y - c.Z, 0f), c.Z - footHi.Y);
        return MathF.Sqrt(dx * dx + dz * dz);
    }

    /// <summary>
    /// Шар (середина c, радиус r) — вне тела: задел — выходит по нормали ближней грани, скорость flow внутрь грани снята,
    /// касательная осталась. Два прохода: в углу (стена и низ ската, причелина и низ ската) шар выходит из обоих.
    /// outward — нормаль проёма комка: упёрся в грань против неё — «упёрся сбоку».
    /// </summary>
    public Contact Collide(ref Vector3 c, ref Vector3 flow, float r, Vector3 outward)
    {
        var hits = new Hits();
        for (int pass = 0; pass < 2; pass++)
        {
            bool any = false;
            if (house.Count > 0 && PushHouse(ref c, r, outward, out var n))
            {
                any = true;
                hits.Note(n, outward, ref flow);
            }
            foreach (var box in boxes)
                if (Push(box, ref c, r, out n))
                {
                    any = true;
                    hits.Note(n, outward, ref flow);
                }
            if (!any)
                break;
        }
        return hits.Result;
    }

    struct Hits
    {
        bool any, ceiling, blocked;

        public void Note(Vector3 n, Vector3 outward, ref Vector3 flow)
        {
            any = true;
            if (n.Y < -0.3f)
                ceiling = true;
            else if (MathF.Abs(n.Y) < 0.5f && n.Dot(outward) < -0.3f)
                blocked = true;
            float into = flow.Dot(n);
            if (into < 0f)
                flow -= n * into;
        }

        public readonly Contact Result => new(any, ceiling, blocked);
    }

    /// <summary>
    /// Сруб — выпуклое тело: ближняя грань — та, до плоскости которой дальше всего (вне тела — не меньше расстояния).
    /// Середина внутри сруба — к ближней стене, а стена со стороны проёма (hint) — если она не дальше ближней на 0,3 м.
    /// </summary>
    bool PushHouse(ref Vector3 c, float r, Vector3 hint, out Vector3 normal)
    {
        int best = 0;
        float s = float.NegativeInfinity;
        for (int i = 0; i < house.Count; i++)
        {
            float d = house[i].DistanceTo(c);
            if (d > s)
            {
                s = d;
                best = i;
            }
        }
        if (s < 0f)
            for (int i = 0; i < house.Count; i++)
                if (house[i].Normal.Dot(hint) > 0.7f && house[i].DistanceTo(c) >= s - 0.3f)
                {
                    best = i;
                    s = house[i].DistanceTo(c);
                    break;
                }
        normal = house[best].Normal;
        if (s >= r)
            return false;
        c += normal * (r - s);
        return true;
    }

    /// <summary>Шар и коробка: ближняя точка коробки; середина внутри — выход через ближнюю грань.</summary>
    static bool Push(in Box b, ref Vector3 c, float r, out Vector3 normal)
    {
        normal = Vector3.Zero;
        var rel = c - b.Center;
        if (rel.LengthSquared() > (b.Reach + r) * (b.Reach + r))
            return false;
        var q = rel * b.Axes;
        if (b.Plate && MathF.Abs(q.X) <= b.Half.X && MathF.Abs(q.Y) <= b.Half.Y)
            return Vertical(b, q, ref c, r, out normal);
        var d = q - q.Clamp(-b.Half, b.Half);
        float dist = d.Length(), depth;
        Vector3 local;
        if (dist > 1e-6f)
        {
            if (dist >= r)
                return false;
            local = d / dist;
            depth = r - dist;
        }
        else
        {
            var gap = b.Half - q.Abs();
            int i = gap.X <= gap.Y && gap.X <= gap.Z ? 0 : gap.Y <= gap.Z ? 1 : 2;
            local = Vector3.Zero;
            local[i] = q[i] >= 0f ? 1f : -1f;
            depth = gap[i] + r;
        }
        normal = b.Axes * local;
        c += normal * depth;
        return true;
    }

    /// <summary>
    /// Над слоем досок или под ним (проекция середины на скат — внутри ската): выход по вертикали — снизу вниз (кровля
    /// снизу — потолок, комок у стрехи ниже её края), сверху вверх; шар касается плоскости слоя.
    /// </summary>
    static bool Vertical(in Box b, Vector3 q, ref Vector3 c, float r, out Vector3 normal)
    {
        float ny = b.Axes.Column2.Y;
        normal = Vector3.Zero;
        if (ny < 0.2f)
            return false;
        float lift;
        if (q.Z < 0f && !FaultPushUp)
        {
            if (q.Z <= -b.Half.Z - r)
                return false;
            lift = (-b.Half.Z - r - q.Z) / ny;
            normal = Vector3.Down;
        }
        else
        {
            if (q.Z >= b.Half.Z + r)
                return false;
            lift = (b.Half.Z + r - q.Z) / ny;
            normal = Vector3.Up;
        }
        c.Y += lift;
        return true;
    }

    /// <summary>Насколько шар заходит в треугольники постройки (0 — не задевает); wallOnly — только брёвна сруба и фронтона.</summary>
    public float Depth(Vector3 c, float r, bool wallOnly = false)
    {
        float worst = 0f;
        foreach (var (bounds, tris, wall) in shell)
        {
            if ((wallOnly && !wall) || !bounds.Grow(r).HasPoint(c))
                continue;
            for (int k = 0; k < tris.Length; k += 3)
                worst = MathF.Max(worst, r - c.DistanceTo(Closest(c, tris[k], tris[k + 1], tris[k + 2])));
        }
        return worst;
    }

    /// <summary>Отрезок a→b проходит сквозь треугольник постройки (середина комка за шаг проскочила доску).</summary>
    public bool Crosses(Vector3 a, Vector3 b)
    {
        var span = new Aabb(a, Vector3.Zero).Expand(b);
        foreach (var (bounds, tris, _) in shell)
        {
            if (!bounds.Grow(0.01f).Intersects(span))
                continue;
            for (int k = 0; k < tris.Length; k += 3)
                if (Through(a, b - a, tris[k], tris[k + 1], tris[k + 2]))
                    return true;
        }
        return false;
    }

    /// <summary>Отрезок o + t·d, t в [0, 1], и треугольник (Мёллер — Трумбор).</summary>
    static bool Through(Vector3 o, Vector3 d, Vector3 a, Vector3 b, Vector3 c)
    {
        Vector3 e1 = b - a, e2 = c - a, p = d.Cross(e2);
        float det = e1.Dot(p);
        if (MathF.Abs(det) < 1e-9f)
            return false;
        float inv = 1f / det;
        var s = o - a;
        float u = s.Dot(p) * inv;
        if (u < 0f || u > 1f)
            return false;
        var q = s.Cross(e1);
        float v = d.Dot(q) * inv;
        if (v < 0f || u + v > 1f)
            return false;
        float t = e2.Dot(q) * inv;
        return t >= 0f && t <= 1f;
    }

    /// <summary>Ближняя к p точка треугольника abc (Эриксон, «Real-Time Collision Detection», 5.1.5).</summary>
    static Vector3 Closest(Vector3 p, Vector3 a, Vector3 b, Vector3 c)
    {
        Vector3 ab = b - a, ac = c - a, ap = p - a;
        float d1 = ab.Dot(ap), d2 = ac.Dot(ap);
        if (d1 <= 0f && d2 <= 0f)
            return a;
        Vector3 bp = p - b;
        float d3 = ab.Dot(bp), d4 = ac.Dot(bp);
        if (d3 >= 0f && d4 <= d3)
            return b;
        float vc = d1 * d4 - d3 * d2;
        if (vc <= 0f && d1 >= 0f && d3 <= 0f)
            return a + ab * (d1 / (d1 - d3));
        Vector3 cp = p - c;
        float d5 = ab.Dot(cp), d6 = ac.Dot(cp);
        if (d6 >= 0f && d5 <= d6)
            return c;
        float vb = d5 * d2 - d1 * d6;
        if (vb <= 0f && d2 >= 0f && d6 <= 0f)
            return a + ac * (d2 / (d2 - d6));
        float va = d3 * d6 - d5 * d4;
        if (va <= 0f && d4 - d3 >= 0f && d5 - d6 >= 0f)
            return b + (c - b) * ((d4 - d3) / ((d4 - d3) + (d5 - d6)));
        float denom = 1f / (va + vb + vc);
        return a + ab * (vb * denom) + ac * (vc * denom);
    }
}

/// <summary>Тела кровли сцены и сетка по 8 м: комку — только постройки его клетки.</summary>
public sealed class Roofs
{
    const float CellSize = 8f;
    const float MaxRadius = 2.5f;   // старый комок под крышкой инверсии расплывается до ~2,1 м

    readonly List<(RoofBody Body, Transform3D At, Transform3D Inv, Aabb World)> places = [];
    readonly Dictionary<(int, int), List<int>> grid = [];

    public Roofs(IEnumerable<RoofPlace> list)
    {
        ArgumentNullException.ThrowIfNull(list);
        foreach (var p in list)
        {
            var world = p.At * p.Body.Bounds;
            int index = places.Count;
            places.Add((p.Body, p.At, p.At.AffineInverse(), world));
            var lo = world.Position - Vector3.One * MaxRadius;
            var hi = world.End + Vector3.One * MaxRadius;
            for (int i = Cell(lo.X); i <= Cell(hi.X); i++)
                for (int j = Cell(lo.Z); j <= Cell(hi.Z); j++)
                {
                    if (!grid.TryGetValue((i, j), out var cell))
                        grid[(i, j)] = cell = [];
                    cell.Add(index);
                }
        }
    }

    public int Count => places.Count;

    static int Cell(float x) => (int)MathF.Floor(x / CellSize);

    /// <summary>Шар комка (в мире) вне тел кровли своей клетки; скорость flow внутрь граней снята; outward — нормаль его проёма.</summary>
    public Contact Collide(ref Vector3 at, ref Vector3 flow, float r, Vector3 outward)
    {
        if (!grid.TryGetValue((Cell(at.X), Cell(at.Z)), out var cell))
            return default;
        bool any = false, ceiling = false, blocked = false;
        foreach (int k in cell)
        {
            var (body, place, inv, world) = places[k];
            if (!world.Grow(r).HasPoint(at))
                continue;
            Vector3 c = inv * at, f = inv.Basis * flow;
            var hit = body.Collide(ref c, ref f, r, inv.Basis * outward);
            if (!hit.Any)
                continue;
            at = place * c;
            flow = place.Basis * f;
            any = true;
            ceiling |= hit.Ceiling;
            blocked |= hit.Blocked;
        }
        return new Contact(any, ceiling, blocked);
    }

    /// <summary>Комок под кровлей: поднимись он на 0,25 м — заденет кровлю (правило техарта, vroof.Body.under).</summary>
    public bool Under(Vector3 at, float r)
    {
        var up = at + Vector3.Up * 0.25f;
        if (!grid.TryGetValue((Cell(up.X), Cell(up.Z)), out var cell))
            return false;
        foreach (int k in cell)
            if (places[k].World.Grow(r).HasPoint(up) && places[k].Body.Overlaps(places[k].Inv * up, r))
                return true;
        return false;
    }

    /// <summary>От точки до ближнего сруба в плане, м (нет рядом — бесконечность).</summary>
    public float PlanGap(Vector3 at)
    {
        float gap = float.PositiveInfinity;
        if (grid.TryGetValue((Cell(at.X), Cell(at.Z)), out var cell))
            foreach (int k in cell)
                gap = MathF.Min(gap, places[k].Body.PlanGap(places[k].Inv * at));
        return gap;
    }

    /// <summary>Для охраны: насколько шар заходит в треугольники ближних построек (0 — не задевает); wallOnly — в срубы.</summary>
    public float Depth(Vector3 at, float r, bool wallOnly = false)
    {
        if (!grid.TryGetValue((Cell(at.X), Cell(at.Z)), out var cell))
            return 0f;
        float worst = 0f;
        foreach (int k in cell)
            if (places[k].World.Grow(r).HasPoint(at))
                worst = MathF.Max(worst, places[k].Body.Depth(places[k].Inv * at, r, wallOnly));
        return worst;
    }

    /// <summary>Для охраны: середина комка за шаг (a→b) прошла сквозь треугольник ближней постройки.</summary>
    public bool Crosses(Vector3 a, Vector3 b)
    {
        foreach (var at in (Vector3[])[a, b])
            if (grid.TryGetValue((Cell(at.X), Cell(at.Z)), out var cell))
                foreach (int k in cell)
                {
                    var span = new Aabb(a, Vector3.Zero).Expand(b);
                    if (places[k].World.Intersects(span) && places[k].Body.Crosses(places[k].Inv * a, places[k].Inv * b))
                        return true;
                }
        return false;
    }

    /// <summary>Для охраны: середина комка внутри сруба какой-нибудь постройки — шар целиком в ней, треугольников не касаясь.</summary>
    public bool Inside(Vector3 at)
    {
        if (!grid.TryGetValue((Cell(at.X), Cell(at.Z)), out var cell))
            return false;
        foreach (int k in cell)
            if (places[k].World.HasPoint(at) && places[k].Body.Inside(places[k].Inv * at))
                return true;
        return false;
    }

    /// <summary>У точки (источника дыма) есть тело постройки: она в рамке тела, раздутой на метр.</summary>
    public bool Covers(Vector3 at)
    {
        if (!grid.TryGetValue((Cell(at.X), Cell(at.Z)), out var cell))
            return false;
        foreach (int k in cell)
            if (places[k].World.Grow(1f).HasPoint(at))
                return true;
        return false;
    }
}
