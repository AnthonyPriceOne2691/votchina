using Godot;

namespace Votchina.Game;

/// <summary>
/// ВРЕМЕННО: земля по зерну до генератора карты ядра (заявка «проект Godot», шаг 5).
/// Карта 128×128 клеток по 3 м; пологие холмы, река на востоке, поляна в середине под избу.
/// Куски по 16 клеток (разведка 02), шаг вершин 1 м, цвет — в вершинах, из палитры §4.
/// Вид земли (шейдер слоёв, следы) — техарта; здесь только рельеф и простой материал.
/// </summary>
public partial class TempGround : Node3D
{
    public const float Size = 384f;      // 128 клеток × 3 м
    const int Grid = 384;                // вершин на сторону минус одна, шаг 1 м
    const int Chunk = 48;                // 16 клеток
    const float WaterLevel = 0f;

    public int Seed { get; set; } = 1;

    /// <summary>Середина поляны, где стоит изба.</summary>
    public static Vector3 Clearing => new(Size / 2f, 0f, Size / 2f);

    float[] heights = [];

    public override void _Ready()
    {
        heights = BuildHeights(Seed);
        var material = new StandardMaterial3D
        {
            VertexColorUseAsAlbedo = true,
            VertexColorIsSrgb = true,
            Roughness = 1f,
            MetallicSpecular = 0.2f,
        };
        var tint = Noise(Seed + 7, 0.045f, 2);
        for (int cz = 0; cz < Grid / Chunk; cz++)
            for (int cx = 0; cx < Grid / Chunk; cx++)
                AddChild(new MeshInstance3D { Name = $"ground_{cx}_{cz}", Mesh = BuildChunk(cx, cz, tint), MaterialOverride = material });
        AddChild(BuildWater());
    }

    /// <summary>Высота земли в точке, м (билинейно по сетке).</summary>
    public float HeightAt(float x, float z)
    {
        if (heights.Length == 0)
            return 0f;
        x = Mathf.Clamp(x, 0f, Grid - 0.001f);
        z = Mathf.Clamp(z, 0f, Grid - 0.001f);
        int i = (int)x, j = (int)z;
        float fx = x - i, fz = z - j;
        float a = H(i, j), b = H(i + 1, j), c = H(i, j + 1), d = H(i + 1, j + 1);
        return Mathf.Lerp(Mathf.Lerp(a, b, fx), Mathf.Lerp(c, d, fx), fz);
    }

    float H(int i, int j) => heights[j * (Grid + 1) + i];

    static FastNoiseLite Noise(int seed, float frequency, int octaves) => new()
    {
        Seed = seed,
        NoiseType = FastNoiseLite.NoiseTypeEnum.SimplexSmooth,
        Frequency = frequency,
        FractalOctaves = octaves,
    };

    static float[] BuildHeights(int seed)
    {
        var hills = Noise(seed, 0.008f, 4);
        var h = new float[(Grid + 1) * (Grid + 1)];
        Vector2 center = new(Clearing.X, Clearing.Z);
        float centerHeight = 1.6f + 2.2f * hills.GetNoise2D(center.X, center.Y);
        for (int j = 0; j <= Grid; j++)
            for (int i = 0; i <= Grid; i++)
            {
                float x = i, z = j;
                float y = 1.6f + 2.2f * hills.GetNoise2D(x, z);
                // Поляна: ровное место под избу и двор.
                float clear = Mathf.SmoothStep(42f, 22f, new Vector2(x, z).DistanceTo(center));
                y = Mathf.Lerp(y, centerHeight, clear);
                // Река с востока: русло ниже воды, берега пологие.
                float riverX = 300f + 16f * Mathf.Sin(z / 47f) + 7f * Mathf.Sin(z / 19f + 1.3f);
                float fromRiver = Mathf.Abs(x - riverX);
                float bed = Mathf.SmoothStep(16f, 7f, fromRiver);
                y = Mathf.Lerp(y, WaterLevel - 1.6f, bed);
                h[j * (Grid + 1) + i] = y;
            }
        return h;
    }

    ArrayMesh BuildChunk(int cx, int cz, FastNoiseLite tint)
    {
        int n = Chunk + 1;
        var verts = new Vector3[n * n];
        var normals = new Vector3[n * n];
        var colors = new Color[n * n];
        var index = new int[Chunk * Chunk * 6];
        for (int j = 0; j < n; j++)
            for (int i = 0; i < n; i++)
            {
                int gi = cx * Chunk + i, gj = cz * Chunk + j;
                float y = H(gi, gj);
                int k = j * n + i;
                verts[k] = new Vector3(gi, y, gj);
                float dx = H(Math.Max(gi - 1, 0), gj) - H(Math.Min(gi + 1, Grid), gj);
                float dz = H(gi, Math.Max(gj - 1, 0)) - H(gi, Math.Min(gj + 1, Grid));
                normals[k] = new Vector3(dx, 2f, dz).Normalized();
                colors[k] = GroundColor(y, normals[k].Y, tint.GetNoise2D(gi, gj));
            }
        int t = 0;
        for (int j = 0; j < Chunk; j++)
            for (int i = 0; i < Chunk; i++)
            {
                int a = j * n + i, b = a + 1, c = a + n, d = c + 1;
                index[t++] = a; index[t++] = b; index[t++] = c;
                index[t++] = b; index[t++] = d; index[t++] = c;
            }
        var arrays = new Godot.Collections.Array();
        arrays.Resize((int)Mesh.ArrayType.Max);
        arrays[(int)Mesh.ArrayType.Vertex] = verts;
        arrays[(int)Mesh.ArrayType.Normal] = normals;
        arrays[(int)Mesh.ArrayType.Color] = colors;
        arrays[(int)Mesh.ArrayType.Index] = index;
        var mesh = new ArrayMesh();
        mesh.AddSurfaceFromArrays(Mesh.PrimitiveType.Triangles, arrays);
        return mesh;
    }

    /// <summary>Палитра §4: трава летом #759A52, в тени #5E7F45, земля #9C7C58, дно — пашня #6B5140.</summary>
    static Color GroundColor(float height, float flatness, float tint)
    {
        Color grass = Color.FromHtml("#759A52").Lerp(Color.FromHtml("#7FA05A"), Mathf.Clamp(0.5f + tint, 0f, 1f));
        grass = grass.Lerp(Color.FromHtml("#5E7F45"), Mathf.Clamp((0.985f - flatness) * 12f, 0f, 0.6f));
        Color bank = Color.FromHtml("#9C7C58");
        Color bed = Color.FromHtml("#6B5140");
        float toBank = Mathf.SmoothStep(0.9f, 0.25f, height - WaterLevel);
        Color c = grass.Lerp(bank, toBank);
        return c.Lerp(bed, Mathf.SmoothStep(0f, -0.5f, height - WaterLevel));
    }

    static MeshInstance3D BuildWater()
    {
        var water = new MeshInstance3D
        {
            Name = "water",
            Mesh = new PlaneMesh { Size = new Vector2(Size, Size) },
            MaterialOverride = new StandardMaterial3D
            {
                AlbedoColor = Color.FromHtml("#3F7D93"),
                Roughness = 0.12f,
                MetallicSpecular = 0.6f,
            },
            CastShadow = GeometryInstance3D.ShadowCastingSetting.Off,
        };
        water.Position = new Vector3(Size / 2f, WaterLevel, Size / 2f);
        return water;
    }
}
