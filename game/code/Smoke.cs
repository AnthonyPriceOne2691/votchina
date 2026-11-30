using Godot;

namespace Votchina.Game;

/// <summary>Источник дыма: точка в мире, наружу из стены (у дымника — вверх), что за источник (0 дымник, 1 окно, 2 дверь).</summary>
public readonly record struct SmokeSource(Vector3 At, Vector3 Normal, int Kind);

/// <summary>
/// Дым курных изб (заявка техарта «деревья живые и ветер», п. 3; визуальный стиль §12, §14): комки одной пачкой — MultiMesh,
/// один вызов отрисовки на весь дым. Комок рождается у источника, поднимается, сносится ветром сцены, растёт и тает;
/// в тихую погоду — столбом, на ветру — шлейфом, порыв рвёт. Утром и вечером, когда топят, гуще.
/// Механика — окна, вид комка — техарта (smoke_puff.gdshader, когда будет). Шейдеру: COLOR.a — непрозрачность,
/// INSTANCE_CUSTOM = (доля жизни, случайное, источник: 0 дымник, 1 окно, 2 дверь, размер м).
/// Слово владельца 30.11 «объёмнее, сейчас как порошок»: клубы внахлёст (шаг вдоль шлейфа — не больше полрадиуса
/// молодого комка), прозрачность — смешиванием, пачка каждый кадр сортируется от дальнего к ближнему и грузится одним
/// буфером (MultiMesh.Buffer). Источник можно добавить и в партии — построили избу, у неё задымило.
/// Снимок (Frozen): дым прогревается на 12 с ровным шагом и стоит — кадр повторяется.
/// </summary>
public partial class Smoke : Node3D
{
    const int PerSource = 160;             // комков на источник не больше: рождается до ~30 в секунду, живёт 5–12 с
    const float Young = 0.7f;              // средний молодой комок у устья, м (0,5–0,9)
    const float WarmSeconds = 12f;
    const float Step = 1f / 60f;

    public Wind Wind { get; set; } = null!;
    public SunClock Clock { get; set; } = null!;
    public bool Frozen { get; set; }

    /// <summary>Подсадка upwind: дым сносит против ветра — проверка «дым по ветру» обязана поймать.</summary>
    public bool FaultUpwind { get; set; }

    readonly List<SmokeSource> sources = [];
    readonly List<Puff> puffs = [];
    readonly List<float> spawn = [];
    float[] buffer = [];
    float[] keys = [];
    int[] index = [];
    readonly RandomNumberGenerator rng = new() { Seed = 7 };
    MultiMesh multi = null!;

    struct Puff
    {
        public Vector3 At, Velocity, Origin;
        public float Age, Life, Seed;
        public int Kind;
    }

    /// <summary>Источник — и до показа, и в партии (новая изба): запас пачки растёт вместе с числом источников.</summary>
    public void Add(SmokeSource source)
    {
        sources.Add(source);
        spawn.Add(0f);
        if (multi is not null)
            Grow();
    }

    void Grow()
    {
        multi.InstanceCount = Math.Max(1, sources.Count * PerSource);
        buffer = new float[multi.InstanceCount * Stride];
    }

    /// <summary>
    /// Для проверки «дым по ветру»: средний снос комков от устья по земле, сколько их и средняя непрозрачность.
    /// </summary>
    public (Vector2 Drift, int Count, float Alpha) Stats()
    {
        var sum = Vector2.Zero;
        foreach (var p in puffs)
            sum += new Vector2(p.At.X - p.Origin.X, p.At.Z - p.Origin.Z);
        float alpha = 0f;
        for (int k = 0; k < puffs.Count; k++)
            alpha += buffer[k * Stride + 15];
        return puffs.Count == 0 ? (Vector2.Zero, 0, 0f) : (sum / puffs.Count, puffs.Count, alpha / puffs.Count);
    }

    const int Stride = 20;   // в буфере на комок: преобразование 12, цвет 4, свои данные 4

    public int Sources => sources.Count;

    public override void _Ready()
    {
        multi = new MultiMesh
        {
            TransformFormat = MultiMesh.TransformFormatEnum.Transform3D,
            UseColors = true,
            UseCustomData = true,
            VisibleInstanceCount = 0,
            Mesh = new QuadMesh { Size = Vector2.One, Material = Look() },
        };
        Grow();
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
        ResourceLoader.Exists(PuffMaterial) ? Res.Load<Material>(PuffMaterial) : Placeholder();

    const string PuffMaterial = "res://art/materials/smoke_puff.tres";

    /// <summary>
    /// Заглушка вида до шейдера техарта: серый круглый комок к камере, мягкий к краю (круговой градиент),
    /// прозрачность смешиванием (пачка отсортирована от дальнего к ближнему); цвет и прозрачность — из пачки.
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

    /// <summary>Топят утром и вечером: тогда дым гуще; днём 0,35 от утреннего, ночью едва.</summary>
    static float Heating(float hour) => hour switch
    {
        >= 5f and < 9f => 1f,
        >= 17f and < 21f => 1f,
        >= 9f and < 17f => 0.35f,
        _ => 0.15f,
    };

    void Simulate(float dt)
    {
        // Внахлёст (проба техарта, принятая владельцем): шаг вдоль шлейфа — не больше полрадиуса молодого комка, поэтому
        // комков в секунду = скорость струи / (0,25 × молодой комок). Струя у устья уже несёт полветра (иначе ветер потом
        // разгоняет комки вшестеро, и шаг растягивается в «диски»); дальше комок добирает ветер не больше чем вдвое.
        var air = Air();
        for (int s = 0; s < sources.Count; s++)
        {
            spawn[s] += (Mouth(sources[s]) + air * 0.5f).Length() / (0.25f * Young) * dt;
            while (spawn[s] >= 1f)
            {
                spawn[s] -= 1f;
                Born(sources[s]);
            }
        }
        for (int i = puffs.Count - 1; i >= 0; i--)
        {
            var p = puffs[i];
            p.Age += dt;
            if (p.Age >= p.Life)
            {
                puffs[i] = puffs[^1];   // порядок не важен — пачка сортируется при загрузке
                puffs.RemoveAt(puffs.Count - 1);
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

    /// <summary>Ветер у дыма: по направлению ветра сцены, порыв гуще (подсадка upwind — против ветра).</summary>
    Vector3 Air() =>
        new Vector3(Wind.Dir.X, 0f, Wind.Dir.Y) * Wind.Speed * (0.55f + 0.45f * Wind.Gust) * (FaultUpwind ? -1f : 1f);

    /// <summary>Жизнь комка: шлейф около 28 м — в тишь 12 с, на ветру короче, не меньше 5 с; разброс ±15 %.</summary>
    float Life() => Math.Clamp(28f / MathF.Max(Air().Length(), 1f), 5f, 12f) * rng.RandfRange(0.85f, 1.15f);

    /// <summary>Струя у устья: дымник — вверх; окно — наружу и вверх по стене; дверь — жирнее, из верхней трети проёма.</summary>
    static Vector3 Mouth(SmokeSource source) => source.Kind switch
    {
        0 => source.Normal * 0.6f,
        2 => source.Normal * 0.8f + Vector3.Up * 0.5f,
        _ => source.Normal * 0.6f + Vector3.Up * 0.4f,
    };

    void Born(SmokeSource source)
    {
        if (puffs.Count >= multi.InstanceCount)
            return;
        var jitter = new Vector3(rng.RandfRange(-0.12f, 0.12f), 0f, rng.RandfRange(-0.12f, 0.12f));
        puffs.Add(new Puff
        {
            At = source.At + jitter,
            Origin = source.At,
            Velocity = Mouth(source) + Air() * 0.5f,
            Life = Life(),
            Seed = rng.Randf(),
            Kind = source.Kind,
        });
    }

    /// <summary>
    /// Комки — в пачку от дальнего к ближнему (смешивание без ошибок порядка): молодой у устья 0,5–0,9 м, к концу жизни
    /// около 1,5 м, рост как корень из времени. Утром и вечером, когда топят, гуще, днём тоньше (0,35 от утреннего),
    /// ночью ещё тоньше — через непрозрачность, а не числом комков: редкие комки и давали «порошок» и диски.
    /// </summary>
    void Upload()
    {
        float thick = Heating(Clock.Hour);
        var eye = GetViewport()?.GetCamera3D()?.GlobalPosition ?? Vector3.Zero;
        int count = puffs.Count;
        if (keys.Length < count)
        {
            keys = new float[count * 2];
            index = new int[count * 2];
        }
        for (int i = 0; i < count; i++)
        {
            keys[i] = -puffs[i].At.DistanceSquaredTo(eye);   // от дальнего к ближнему
            index[i] = i;
        }
        Array.Sort(keys, index, 0, count);
        for (int k = 0; k < count; k++)
            Write(k, puffs[index[k]], thick);
        multi.Buffer = buffer;
        multi.VisibleInstanceCount = count;
    }

    void Write(int k, in Puff p, float thick)
    {
        float life = p.Age / p.Life;
        float young = 0.5f + 0.4f * p.Seed;
        float size = Mathf.Lerp(young, 1.5f * (0.9f + 0.2f * p.Seed), MathF.Sqrt(life));
        float alpha = Mathf.SmoothStep(0f, 0.6f, p.Age) * (1f - Mathf.SmoothStep(0.5f, 1f, life)) * 0.22f * thick;   // внахлёст ~6
        int o = k * Stride;
        buffer[o] = size; buffer[o + 1] = 0f; buffer[o + 2] = 0f; buffer[o + 3] = p.At.X;
        buffer[o + 4] = 0f; buffer[o + 5] = size; buffer[o + 6] = 0f; buffer[o + 7] = p.At.Y;
        buffer[o + 8] = 0f; buffer[o + 9] = 0f; buffer[o + 10] = size; buffer[o + 11] = p.At.Z;
        buffer[o + 12] = 1f; buffer[o + 13] = 1f; buffer[o + 14] = 1f; buffer[o + 15] = alpha;
        buffer[o + 16] = life; buffer[o + 17] = p.Seed; buffer[o + 18] = p.Kind; buffer[o + 19] = size;
    }
}
