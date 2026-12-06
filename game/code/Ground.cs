using Godot;
using Votchina.Core.Maps;

namespace Votchina.Game;

/// <summary>
/// Земля по карте ядра (шаг 5 заявки «проект Godot»): рельеф и цвет — <see cref="GroundShape"/>, здесь — куски сетки.
/// На карте — сетка 1 м кусками по 16 клеток (разведка 02), за краем — кайма четырьмя полосами с крупным шагом,
/// без теней. Вода — одна плоскость на уровне 0, как у ядра. Под постройками — площадки (Level): сетки строятся по ним,
/// а природная земля (NaturalAt) остаётся для места построек и для сверки «окно = ядро».
/// </summary>
public partial class Ground : Node3D
{
    public const float Cell = GroundShape.Cell;
    const int Chunk = 48;
    const float WaterLevel = 0f;
    public const float PadFlat = 1.5f;   // м: ровно и за контуром — у клетки сетки 1 м, что задевает контур, все четыре узла ровные (√2 < 1,5)
    const float PadBlend = 1f;       // м: дальше — плавный переход к природной земле

    public MapData Map { get; init; } = null!;
    public int Seed { get; init; } = 1;

    /// <summary>Подсадки самопроверки «окно = ядро»: height — вся земля на 0,3 м выше; seam — нормали края по шагу 1 м.</summary>
    public string Fault { get; init; } = "";

    /// <summary>Природная высота узла сетки 1 м на карте (gx, gz — метры от угла), без площадок под постройками.</summary>
    public float FineHeight(int gx, int gz) => natural[gz * (side + 1) + gx];

    /// <summary>Вершины края карты у кусков карты и у каймы: высота и нормаль — то, что ушло в сетки (для охраны шва).</summary>
    readonly Dictionary<(int X, int Z), (float Y, Vector3 N)> edgeFine = [];
    readonly Dictionary<(int X, int Z), (float Y, Vector3 N)> edgeMargin = [];

    /// <summary>Худшее у шва при последней сверке: высоты врозь, м, и нормали врозь, ° — запас до допусков.</summary>
    public (float Height, float Angle) SeamWorst { get; private set; }

    /// <summary>Шов по краю карты: у куска карты и у каймы общая вершина — одна высота и одна нормаль. Ответ — расхождения.</summary>
    public List<string> SeamMismatches()
    {
        var bad = new List<string>();
        SeamWorst = (0f, 0f);
        foreach (var (key, m) in edgeMargin)
        {
            if (!edgeFine.TryGetValue(key, out var f))
                continue;
            float angle = Mathf.RadToDeg(f.N.AngleTo(m.N));
            SeamWorst = (MathF.Max(SeamWorst.Height, MathF.Abs(f.Y - m.Y)), MathF.Max(SeamWorst.Angle, angle));
            if (MathF.Abs(f.Y - m.Y) > 1e-3f || angle > 0.1f)
                bad.Add($"шов у ({key.X}; {key.Z}): высота {f.Y:0.###}/{m.Y:0.###}, нормали врозь на {angle:0.#}°");
        }
        if (edgeFine.Count == 0 || edgeMargin.Count == 0)
            bad.Add("шов: вершин края нет — сравнить нечего");
        return bad;
    }

    /// <summary>Сторона карты, м.</summary>
    public float Size => side;

    GroundShape shape = null!;
    int side;
    int step;                        // шаг вершин каймы, м: делит сторону карты
    float[] fine = [];               // высоты сетки 1 м на карте, (side + 1)², с площадками
    float[] natural = [];            // то же без площадок
    float[] dry = [];                // высота суши без береговой растушёвки — под обводами построек

    /// <summary>Рельеф без сеток: форма земли и высоты сетки 1 м — постройкам нужна природная земля раньше сеток.</summary>
    public void Prepare()
    {
        if (fine.Length > 0)
            return;
        shape = new GroundShape(Map, Seed);
        side = shape.Side;
        step = side % 6 == 0 ? 6 : 3;
        fine = FineHeights();
        natural = (float[])fine.Clone();
        int w = side + 1;
        dry = new float[w * w];
        for (int gz = 0; gz <= side; gz++)
            for (int gx = 0; gx <= side; gx++)
                dry[gz * w + gx] = shape.LandHeight(gx, gz) + (Fault == "height" ? 0.3f : 0f);
    }

    /// <summary>
    /// Земля, на которой стоит постройка до площадки: суша без береговой растушёвки (у воды — высота соседней суши, как у
    /// ядра). Подсадка shore — природная земля с растушёвкой: у берега площадка уходит ниже суши.
    /// </summary>
    public float FootAt(float x, float z) => Fault == "shore" ? NaturalAt(x, z) : DryAt(x, z);

    /// <summary>Суша без береговой растушёвки — всегда (для охраны: подсадка shore её не портит).</summary>
    public float DryAt(float x, float z)
    {
        Prepare();
        if (x < 0f || z < 0f || x > side || z > side)
            return shape.OuterHeight(x, z, (a, b) => Sample(dry, a, b));
        return Sample(dry, x, z);
    }

    /// <summary>
    /// Площадки под постройками (правило физики 2; разведка 9 — 01, п. 2): под контуром основания и на 1,5 м вокруг земля
    /// идёт к высоте основания, но подсыпается не больше Fill и срезается не больше Cut; дальше на 1 м — переход к природной
    /// земле; где переходы соседей встречаются — весомее ближняя площадка. Звать до того, как земля попадёт в сцену:
    /// сетки строятся уже по площадкам.
    /// </summary>
    public void Level(IEnumerable<Pad> pads)
    {
        ArgumentNullException.ThrowIfNull(pads);
        Prepare();
        int w = side + 1;
        var weight = new float[w * w];
        var near = new float[w * w];
        Array.Fill(near, float.MaxValue);
        foreach (var pad in pads)
        {
            var inv = pad.At.AffineInverse();
            float reach = PadFlat + PadBlend;
            var box = pad.Plan.Aggregate(new Rect2(pad.Plan[0].Position, Vector2.Zero), (a, r) => a.Merge(r)).Grow(reach);
            var corners = new[] { box.Position, new Vector2(box.End.X, box.Position.Y), new Vector2(box.Position.X, box.End.Y), box.End }
                .Select(c => pad.At * new Vector3(c.X, 0f, c.Y)).ToList();
            int x0 = Math.Max(0, (int)MathF.Floor(corners.Min(c => c.X))), x1 = Math.Min(side, (int)MathF.Ceiling(corners.Max(c => c.X)));
            int z0 = Math.Max(0, (int)MathF.Floor(corners.Min(c => c.Z))), z1 = Math.Min(side, (int)MathF.Ceiling(corners.Max(c => c.Z)));
            for (int gz = z0; gz <= z1; gz++)
                for (int gx = x0; gx <= x1; gx++)
                {
                    var local = inv * new Vector3(gx, 0f, gz);
                    float d = Footing.Distance(pad.Plan, local.X, local.Z);
                    float k = 1f - Mathf.SmoothStep(PadFlat, reach, d);
                    int i = gz * w + gx;
                    if (k <= 0f || k < weight[i] || (k == weight[i] && d >= near[i]))   // весомее — ближняя площадка
                        continue;
                    weight[i] = k;
                    near[i] = d;
                    float foot = Fault == "shore" ? natural[i] : dry[i];   // под обводом — суша без береговой растушёвки
                    fine[i] = Mathf.Lerp(natural[i], Math.Clamp(pad.Height, foot - pad.Cut, foot + pad.Fill), k);
                }
        }
    }

    public override void _Ready()
    {
        Prepare();
        var material = new StandardMaterial3D
        {
            VertexColorUseAsAlbedo = true,
            VertexColorIsSrgb = true,
            Roughness = 1f,
            MetallicSpecular = 0.2f,
        };
        for (int z0 = 0; z0 < side; z0 += Chunk)
            for (int x0 = 0; x0 < side; x0 += Chunk)
            {
                var mesh = Grid(x0, z0, Math.Min(Chunk, side - x0), Math.Min(Chunk, side - z0), 1);
                AddChild(new MeshInstance3D { Name = $"ground_{x0 / Chunk}_{z0 / Chunk}", Mesh = mesh, MaterialOverride = material });
            }
        AddMargin(material);
        AddChild(BuildWater(side));
    }

    /// <summary>Высота земли в точке, м: на карте — по сетке 1 м с площадками под постройками, за краем — кайма.</summary>
    public float HeightAt(float x, float z)
    {
        if (fine.Length == 0)
            return 0f;
        if (x < 0f || z < 0f || x > side || z > side)
            return shape.OuterHeight(x, z, FineAt);
        return FineAt(x, z);
    }

    /// <summary>Природная высота земли в точке, м — без площадок: место постройки и сверка «окно = ядро».</summary>
    public float NaturalAt(float x, float z)
    {
        Prepare();
        if (x < 0f || z < 0f || x > side || z > side)
            return shape.OuterHeight(x, z, (a, b) => Sample(natural, a, b));
        return Sample(natural, x, z);
    }

    float[] FineHeights()
    {
        int w = side + 1;
        var h = new float[w * w];
        for (int gz = 0; gz <= side; gz++)
            for (int gx = 0; gx <= side; gx++)
                h[gz * w + gx] = shape.MapHeight(gx, gz) + (Fault == "height" ? 0.3f : 0f);
        SealEdges(h);
        return h;
    }

    /// <summary>Край карты — прямые между вершинами каймы: шаг каймы крупнее, и без этого между кусками были бы щели.</summary>
    void SealEdges(float[] h)
    {
        int w = side + 1;
        int[] edges = [0, side];
        for (int g = 0; g <= side; g++)
        {
            if (g % step == 0)
                continue;
            int a = g - g % step, b = a + step;
            float t = (g - a) / (float)step;
            foreach (int edge in edges)
            {
                h[edge * w + g] = Mathf.Lerp(h[edge * w + a], h[edge * w + b], t);   // север и юг
                h[g * w + edge] = Mathf.Lerp(h[a * w + edge], h[b * w + edge], t);   // запад и восток
            }
        }
    }

    float FineAt(float x, float z) => Sample(fine, x, z);

    float Sample(float[] h, float x, float z)
    {
        x = Math.Clamp(x, 0f, side);
        z = Math.Clamp(z, 0f, side);
        int i = Math.Min((int)x, side - 1), j = Math.Min((int)z, side - 1);
        float fx = x - i, fz = z - j;
        int w = side + 1;
        float top = Mathf.Lerp(h[j * w + i], h[j * w + i + 1], fx);
        float bottom = Mathf.Lerp(h[(j + 1) * w + i], h[(j + 1) * w + i + 1], fx);
        return Mathf.Lerp(top, bottom, fz);
    }

    /// <summary>Кайма — четыре полосы вокруг карты, шаг вершин крупнее; тени не отбрасывает.</summary>
    void AddMargin(Material material)
    {
        int m = (int)GroundShape.Margin, cols = (side + 2 * m) / step;
        (string Name, float X, float Z, int Cols, int Rows)[] bands =
        [
            ("margin_north", -m, -m, cols, m / step),
            ("margin_south", -m, side, cols, m / step),
            ("margin_west", -m, 0, m / step, side / step),
            ("margin_east", side, 0, m / step, side / step),
        ];
        foreach (var band in bands)
        {
            AddChild(new MeshInstance3D
            {
                Name = band.Name,
                Mesh = Grid(band.X, band.Z, band.Cols, band.Rows, step),
                MaterialOverride = material,
                CastShadow = GeometryInstance3D.ShadowCastingSetting.Off,
            });
        }
    }

    /// <summary>Кусок земли сеткой: cols × rows ячеек с шагом stride, м; высота и цвет — в каждой вершине.</summary>
    ArrayMesh Grid(float x0, float z0, int cols, int rows, int stride)
    {
        int w = cols + 1, count = w * (rows + 1);
        var verts = new Vector3[count];
        var normals = new Vector3[count];
        var colors = new Color[count];
        for (int j = 0; j <= rows; j++)
            for (int i = 0; i <= cols; i++)
            {
                float x = x0 + i * stride, z = z0 + j * stride;
                float y = HeightAt(x, z);
                // На краю карты нормаль — по шагу каймы у обоих кусков: свет по шву один (у сетки 1 м и каймы расходился до 11°).
                bool edge = x == 0f || z == 0f || x == side || z == side;
                int d = edge && !(Fault == "seam" && stride == 1) ? step : stride;
                var normal = new Vector3(HeightAt(x - d, z) - HeightAt(x + d, z), 2f * d, HeightAt(x, z - d) - HeightAt(x, z + d)).Normalized();
                int k = j * w + i;
                verts[k] = new Vector3(x, y, z);
                normals[k] = normal;
                colors[k] = shape.ColorAt(x, z, y - WaterLevel, normal.Y);
                if (edge && x >= 0f && z >= 0f && x <= side && z <= side)
                    (stride == 1 ? edgeFine : edgeMargin)[((int)x, (int)z)] = (y, normal);
            }
        var arrays = new Godot.Collections.Array();
        arrays.Resize((int)Mesh.ArrayType.Max);
        arrays[(int)Mesh.ArrayType.Vertex] = verts;
        arrays[(int)Mesh.ArrayType.Normal] = normals;
        arrays[(int)Mesh.ArrayType.Color] = colors;
        arrays[(int)Mesh.ArrayType.Index] = Quads(verts, cols, rows);
        var mesh = new ArrayMesh();
        mesh.AddSurfaceFromArrays(Mesh.PrimitiveType.Triangles, arrays);
        return mesh;
    }

    /// <summary>
    /// Два треугольника на ячейку; диагональ — между вершинами с более близкой высотой: на крутом берегу треугольники
    /// идут вдоль склона, а не поперёк, и бровка не режется пилой.
    /// </summary>
    static int[] Quads(Vector3[] verts, int cols, int rows)
    {
        int w = cols + 1, t = 0;
        var index = new int[cols * rows * 6];
        for (int j = 0; j < rows; j++)
            for (int i = 0; i < cols; i++)
            {
                int a = j * w + i, b = a + 1, c = a + w, d = c + 1;
                bool alongAd = MathF.Abs(verts[a].Y - verts[d].Y) < MathF.Abs(verts[b].Y - verts[c].Y);
                if (alongAd)
                {
                    index[t++] = a; index[t++] = b; index[t++] = d;
                    index[t++] = a; index[t++] = d; index[t++] = c;
                }
                else
                {
                    index[t++] = a; index[t++] = b; index[t++] = c;
                    index[t++] = b; index[t++] = d; index[t++] = c;
                }
            }
        return index;
    }

    static MeshInstance3D BuildWater(int side)
    {
        float extent = side + 2f * GroundShape.Margin;
        var water = new MeshInstance3D
        {
            Name = "water",
            Mesh = new PlaneMesh { Size = new Vector2(extent, extent) },
            MaterialOverride = new StandardMaterial3D
            {
                AlbedoColor = Color.FromHtml("#3F7D93"),
                Roughness = 0.12f,
                MetallicSpecular = 0.6f,
            },
            CastShadow = GeometryInstance3D.ShadowCastingSetting.Off,
        };
        water.Position = new Vector3(side / 2f, WaterLevel, side / 2f);
        return water;
    }
}
