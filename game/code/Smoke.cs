using Godot;

namespace Votchina.Game;

/// <summary>
/// Источник дыма: точка в мире, наружу из стены (у дымника — вверх), что за источник (0 дымник, 1 окно, 2 дверь),
/// земля под постройкой (Base) и высота конька над ней (Ridge) — для ветра по высоте и клубов во дворе.
/// </summary>
public readonly record struct SmokeSource(Vector3 At, Vector3 Normal, int Kind, float Base = 0f, float Ridge = 5.2f);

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
    const int PerSource = 200;             // комков на источник не больше: рождается до ~15 в секунду, живёт до 14 с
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
        public Vector3 At, Flow, Origin;   // Flow — снос ветром по земле
        public float Age, Life, Seed, U0, Cap, Spread;
        public int Kind, Source;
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
        ResourceLoader.Exists(PuffMaterial) ? GD.Load<Material>(PuffMaterial) : Placeholder();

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

    /// <summary>
    /// Шаг дыма по правилу техарта (SmokeAir): шаг рождения — не больше полрадиуса молодого комка (внахлёст), по скорости
    /// струи у проёма; наветренный проём при ветре у него от 1,7 м/с не дымит — ветер дует внутрь.
    /// </summary>
    void Simulate(float dt)
    {
        float hour = Clock.Hour;
        var dir = Wind.Dir * (FaultUpwind ? -1f : 1f);
        var flow = new Vector3(dir.X, 0f, dir.Y);
        for (int s = 0; s < sources.Count; s++)
        {
            var src = sources[s];
            float u0 = SmokeAir.WindAt(Wind.Speed, src.At.Y - src.Base, hour);
            if (src.Kind != 0 && SmokeAir.Facing(src.Normal, dir) < -0.3f && u0 >= 1.7f)
                continue;
            var jet = src.Normal * SmokeAir.Push(src.Kind, 0f) + Vector3.Up * SmokeAir.Rise(src.Kind, 0f, u0) + flow * u0;
            spawn[s] += jet.Length() / (0.5f * SmokeAir.YoungRadius) * dt;
            while (spawn[s] >= 1f)
            {
                spawn[s] -= 1f;
                Born(s, u0, flow, hour);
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
            Move(ref p, sources[p.Source], flow, dir, hour, dt);
            puffs[i] = p;
        }
    }

    /// <summary>
    /// Комок за шаг: снос — ветром на его высоте (набирает за 0,45 с), толчок наружу из проёма, подъём горячего дыма;
    /// за подветренным проёмом ветер от 2 м/с прижимает дым во двор, пока он ниже конька и ближе 2,5 высоты конька;
    /// утром и вечером выше крышки инверсии не поднимается и расплывается вбок до 2,5 раза.
    /// </summary>
    void Move(ref Puff p, SmokeSource src, Vector3 flow, Vector2 dir, float hour, float dt)
    {
        float z = p.At.Y - src.Base;
        float u = SmokeAir.WindAt(Wind.Speed, z, hour);
        p.Flow += (flow * u - p.Flow) * SmokeAir.Follow(dt);
        float vz = SmokeAir.Rise(p.Kind, p.Age, p.U0);
        var off = new Vector2(p.At.X - src.At.X, p.At.Z - src.At.Z);
        if (p.Kind != 0 && SmokeAir.Facing(src.Normal, dir) > 0.3f && u >= 2f && z < src.Ridge && off.Length() < 2.5f * src.Ridge)
            vz -= 0.2f * u;
        if (p.Cap > 0f && p.At.Y - src.At.Y >= p.Cap)
        {
            vz = MathF.Min(vz, 0f);
            p.Spread = MathF.Min(2.5f, p.Spread + dt * 0.6f);
        }
        p.At += (p.Flow + src.Normal * SmokeAir.Push(p.Kind, p.Age) + Vector3.Up * vz) * dt;
    }

    void Born(int s, float u0, Vector3 flow, float hour)
    {
        if (puffs.Count >= multi.InstanceCount)
            return;
        var src = sources[s];
        var jitter = new Vector3(rng.RandfRange(-0.06f, 0.06f), 0f, rng.RandfRange(-0.06f, 0.06f));
        puffs.Add(new Puff
        {
            At = src.At + jitter,
            Origin = src.At,
            Flow = flow * u0,
            Life = SmokeAir.Life(src.Kind, u0, hour) * rng.RandfRange(0.9f, 1.1f),
            Seed = rng.Randf(),
            Kind = src.Kind,
            Source = s,
            U0 = u0,
            Cap = SmokeAir.Cap(u0, hour),
            Spread = 1f,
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
        float r0 = SmokeAir.YoungRadius, r1 = SmokeAir.OldRadius;
        float size = 2f * MathF.Sqrt(r0 * r0 + (r1 * r1 - r0 * r0) * life) * (0.9f + 0.2f * p.Seed) * p.Spread;
        // внахлёст ~8 комков: на каждый — малая непрозрачность; доля проёма (окно 0,5, дверь 0,75); расплылся — жиже
        float alpha = Mathf.SmoothStep(0f, 0.4f, p.Age) * (1f - Mathf.SmoothStep(0.5f, 1f, life)) * 0.145f
            * SmokeAir.Density(p.Kind) * thick / p.Spread;
        int o = k * Stride;
        buffer[o] = size; buffer[o + 1] = 0f; buffer[o + 2] = 0f; buffer[o + 3] = p.At.X;
        buffer[o + 4] = 0f; buffer[o + 5] = size; buffer[o + 6] = 0f; buffer[o + 7] = p.At.Y;
        buffer[o + 8] = 0f; buffer[o + 9] = 0f; buffer[o + 10] = size; buffer[o + 11] = p.At.Z;
        buffer[o + 12] = 1f; buffer[o + 13] = 1f; buffer[o + 14] = 1f; buffer[o + 15] = alpha;
        buffer[o + 16] = life; buffer[o + 17] = p.Seed; buffer[o + 18] = p.Kind; buffer[o + 19] = size;
    }
}
