using Godot;

namespace Votchina.Game;

/// <summary>Источник дыма: точка в мире, наружу из стены (у дымника — вверх), что за источник (0 дымник, 1 проём — окно или дверь).</summary>
public readonly record struct SmokeSource(Vector3 At, Vector3 Normal, int Kind);

/// <summary>
/// Дым курных изб (заявка техарта «деревья живые и ветер», п. 3; визуальный стиль §12, §14): комки одной пачкой — MultiMesh,
/// один вызов отрисовки на весь дым. Комок рождается у источника, поднимается, сносится ветром сцены, растёт и тает;
/// в тихую погоду — столбом, на ветру — шлейфом, порыв рвёт. Утром и вечером, когда топят, гуще.
/// Механика — окна, вид комка — техарта (smoke_puff.gdshader, когда будет). Шейдеру: COLOR.a — непрозрачность,
/// INSTANCE_CUSTOM = (доля жизни, случайное, источник: 0 дымник, 1 проём — окно или дверь, размер м).
/// Слово владельца 30.11 «объёмнее, сейчас как порошок»: комков меньше, они крупнее и мягче и наползают друг на друга;
/// прозрачность — смешиванием, пачка каждый кадр сортируется от дальнего к ближнему (растворение точками и давало «порошок»);
/// на ветру комки рождаются чаще — шлейф не рвётся на отдельные клубы.
/// Снимок (Frozen): дым прогревается на 12 с ровным шагом и стоит — кадр повторяется.
/// </summary>
public partial class Smoke : Node3D
{
    const int PerSource = 64;              // комков на источник не больше: живёт до 13 с, рождается до 4,6 в секунду
    const float WarmSeconds = 12f;
    const float Step = 1f / 60f;

    public Wind Wind { get; set; } = null!;
    public SunClock Clock { get; set; } = null!;
    public bool Frozen { get; set; }

    readonly List<SmokeSource> sources = [];
    readonly List<Puff> puffs = [];
    readonly List<int> order = [];
    float[] spawn = [];
    readonly RandomNumberGenerator rng = new() { Seed = 7 };
    MultiMesh multi = null!;

    struct Puff
    {
        public Vector3 At, Velocity;
        public float Age, Life, Seed;
        public int Kind;
    }

    public void Add(SmokeSource source) => sources.Add(source);

    public int Sources => sources.Count;

    public override void _Ready()
    {
        spawn = new float[sources.Count];
        multi = new MultiMesh
        {
            TransformFormat = MultiMesh.TransformFormatEnum.Transform3D,
            UseColors = true,
            UseCustomData = true,
            InstanceCount = Math.Max(1, sources.Count * PerSource),
            VisibleInstanceCount = 0,
            Mesh = new QuadMesh { Size = Vector2.One, Material = Look() },
        };
        AddChild(new MultiMeshInstance3D { Name = "puffs", Multimesh = multi, CastShadow = GeometryInstance3D.ShadowCastingSetting.Off });
        if (Frozen)
        {
            for (float t = 0f; t < WarmSeconds; t += Step)
                Simulate(Step);
            Upload();
        }
    }

    public override void _Process(double delta)
    {
        if (!Frozen)
            Simulate(Math.Min((float)delta, 0.1f));
        Upload();   // и на снимке: порядок комков — от камеры, а она могла сдвинуться
    }

    /// <summary>Вид комка техарта (smoke_puff.tres: к камере, свет шаром, край по шуму), а пока его нет — заглушка.</summary>
    static Material Look() =>
        ResourceLoader.Exists(PuffMaterial) ? GD.Load<Material>(PuffMaterial) : Placeholder();

    const string PuffMaterial = "res://art/materials/smoke_puff.tres";

    /// <summary>
    /// Заглушка вида до шейдера техарта: серый круглый комок к камере, мягкий к краю (круговой градиент),
    /// растворение без сортировки (alpha hash); цвет и прозрачность — из пачки.
    /// </summary>
    static StandardMaterial3D Placeholder()
    {
        var gradient = new Gradient();
        gradient.SetColor(0, new Color(1f, 1f, 1f, 1f));
        gradient.SetColor(1, new Color(1f, 1f, 1f, 0f));
        gradient.SetOffset(0, 0.25f);
        var round = new GradientTexture2D
        {
            Gradient = gradient,
            Fill = GradientTexture2D.FillEnum.Radial,
            FillFrom = new Vector2(0.5f, 0.5f),
            FillTo = new Vector2(0.5f, 0f),
            Width = 64,
            Height = 64,
        };
        return new StandardMaterial3D
        {
            AlbedoColor = Color.FromHtml("#B9B4AA"),
            AlbedoTexture = round,
            VertexColorUseAsAlbedo = true,
            Transparency = BaseMaterial3D.TransparencyEnum.Alpha,
            BillboardMode = BaseMaterial3D.BillboardModeEnum.Enabled,
            BillboardKeepScale = true,
            Roughness = 1f,
            MetallicSpecular = 0f,
        };
    }

    /// <summary>Топят утром и вечером: тогда дым гуще; днём меньше, ночью едва.</summary>
    static float Heating(float hour) => hour switch
    {
        >= 5f and < 9f => 1f,
        >= 17f and < 21f => 1f,
        >= 9f and < 17f => 0.35f,
        _ => 0.15f,
    };

    void Simulate(float dt)
    {
        // Комков в секунду: в тишь — один, на ветру больше (шаг между комками вдоль шлейфа — около 2 м); утром и вечером — гуще.
        float rate = (0.6f + 0.4f * Wind.Speed) * Heating(Clock.Hour);
        for (int s = 0; s < sources.Count; s++)
        {
            spawn[s] += rate * dt;
            while (spawn[s] >= 1f)
            {
                spawn[s] -= 1f;
                Born(sources[s]);
            }
        }
        var air = new Vector3(Wind.Dir.X, 0f, Wind.Dir.Y) * Wind.Speed * (0.55f + 0.45f * Wind.Gust);
        for (int i = puffs.Count - 1; i >= 0; i--)
        {
            var p = puffs[i];
            p.Age += dt;
            if (p.Age >= p.Life)
            {
                puffs.RemoveAt(i);
                continue;
            }
            float life = p.Age / p.Life;
            float rise = 1.1f * MathF.Sqrt(1f - life) + 0.15f;
            float follow = 1f - MathF.Exp(-dt * 0.8f);
            var target = new Vector3(air.X, rise, air.Z);
            p.Velocity += (target - p.Velocity) * follow;
            p.At += p.Velocity * dt;
            puffs[i] = p;
        }
    }

    void Born(SmokeSource source)
    {
        if (puffs.Count >= multi.InstanceCount)
            return;
        var jitter = new Vector3(rng.RandfRange(-0.12f, 0.12f), 0f, rng.RandfRange(-0.12f, 0.12f));
        puffs.Add(new Puff
        {
            At = source.At + jitter,
            Velocity = source.Normal * (source.Kind == 1 ? 0.35f : 0.6f),
            Life = rng.RandfRange(9f, 13f),
            Seed = rng.Randf(),
            Kind = source.Kind,
        });
    }

    /// <summary>
    /// Комки — в пачку от дальнего к ближнему (смешивание без ошибок порядка): размер растёт от 0,9 до 4,6 м,
    /// непрозрачность — появляется за секунду и тает со второй половины жизни.
    /// </summary>
    void Upload()
    {
        var eye = GetViewport()?.GetCamera3D()?.GlobalPosition ?? Vector3.Zero;
        order.Clear();
        for (int i = 0; i < puffs.Count; i++)
            order.Add(i);
        order.Sort((a, b) => puffs[b].At.DistanceSquaredTo(eye).CompareTo(puffs[a].At.DistanceSquaredTo(eye)));
        multi.VisibleInstanceCount = puffs.Count;
        for (int i = 0; i < order.Count; i++)
        {
            var p = puffs[order[i]];
            float life = p.Age / p.Life;
            float size = Mathf.Lerp(0.9f, 4.6f, MathF.Sqrt(life)) * (0.85f + 0.3f * p.Seed);
            float alpha = Mathf.SmoothStep(0f, 1f, p.Age) * (1f - Mathf.SmoothStep(0.5f, 1f, life)) * 0.7f;
            multi.SetInstanceTransform(i, new Transform3D(Basis.Identity.Scaled(Vector3.One * size), p.At));
            multi.SetInstanceColor(i, new Color(1f, 1f, 1f, alpha));
            multi.SetInstanceCustomData(i, new Color(life, p.Seed, p.Kind, size));
        }
    }
}
