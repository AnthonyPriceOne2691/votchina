using Godot;

namespace Votchina.Game;

/// <summary>
/// Источник дыма: точка в мире, наружу из стены (у дымника — вверх), что за источник (0 дымник, 1 окно, 2 дверь),
/// земля под постройкой (Base) и высота конька над ней (Ridge) — для ветра по высоте и клубов во дворе.
/// Reach — вынос кровли от точки перед проёмом (свес), SpanLo…SpanHi — где кончается стена вдоль неё от точки,
/// Wall — насколько точка уже снаружи наружной плоскости стены.
/// </summary>
public readonly record struct SmokeSource(
    Vector3 At, Vector3 Normal, int Kind, float Base = 0f, float Ridge = 5.2f, float Reach = 0f, float SpanLo = -1000f, float SpanHi = 1000f,
    float Wall = 0f);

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
/// Кровля — тело столкновения (слово владельца 30.11 «дым идёт сквозь крышу — править физикой»; правило физики 1;
/// правило обхода — как у техарта, art/blender/vroof.py и vsmoke.window_smoke): комок — шар, радиус растёт с
/// возрастом; рождается снаружи стены, на радиус от неё; под кровлей (поднимись на 0,25 м — заденет) вверх ему
/// нельзя — ползёт наружу по нормали проёма не медленнее 0,5 м/с, упёрся изнутри в причелину — стекает под неё; у
/// наветренной стены ветер в стену поворачивает вверх; задел кровлю или сруб — выходит наружу, скорость внутрь снята.
/// </summary>
public partial class Smoke : Node3D
{
    const int PerSource = 200;             // комков на источник не больше: рождается до ~15 в секунду, живёт до 14 с
    const float WarmSeconds = 12f;
    const float Step = 1f / 60f;
    const float Sink = 0.3f;               // м/с: упёрся под кровлей в причелину изнутри — стекает вниз и выходит под ней

    public Wind Wind { get; set; } = null!;
    public SunClock Clock { get; set; } = null!;
    public bool Frozen { get; set; }

    /// <summary>Тела кровли построек сцены; нет — дым идёт как раньше, сквозь всё (и охрана скажет «мимо»).</summary>
    public Roofs? Roofs { get; set; }

    /// <summary>Высота земли в точке (x, z): комок не ниже земли плюс радиус — на подъёме по ветру шлейф не уходит в склон.</summary>
    public Func<float, float, float>? Ground { get; set; }

    /// <summary>Подсадка upwind: дым сносит против ветра — проверка «дым по ветру» обязана поймать.</summary>
    public bool FaultUpwind { get; set; }

    /// <summary>Подсадка roof: столкновения с постройками и землёй нет — охрана «дым не сквозь постройки» обязана поймать.</summary>
    public bool FaultNoRoof { get; set; }

    /// <summary>Подсадка sink: дым тяжелее воздуха и земли не знает — охрана «дым не в земле» обязана поймать.</summary>
    public bool FaultSink { get; set; }

    /// <summary>Подсадка wallbirth: прежнее рождение — 0,5 м внутрь стены и разброс ±0,12 м по осям мира.</summary>
    public bool FaultWallBirth { get; set; }

    /// <summary>
    /// Охрана по ходу прогрева (самопроверка окна): где родился шар (до столкновения) — не в срубе; середина за шаг не
    /// проходит сквозь доску; каждый 6-й шаг — шары не в постройках и не в земле. Счёт — в RoofCheck.
    /// </summary>
    public bool Audit { get; set; }

    int bornInWall, crossedSteps, warmInside, warmSamples;
    float bornDepth, warmDepth;

    readonly List<SmokeSource> sources = [];
    readonly List<Puff> puffs = [];
    readonly List<float> spawn = [];
    float[] buffer = [];
    float[] keys = [];
    int[] index = [];
    readonly RandomNumberGenerator rng = new() { Seed = 7 };
    MultiMesh multi = null!;
    int touches;

    struct Puff
    {
        public Vector3 At, Flow, Origin;   // Flow — снос ветром по земле
        public float Age, Life, Seed, U0, Cap, Spread;
        public Contact Touch;              // касание кровли на прошлом шаге
        public float Below;                // сколько секунд подряд под кровлей
        public int Kind, Source;
    }

    /// <summary>Радиус шара комка — он же половина квадрата, что рисует шейдер: у устья ~0,25 м, к концу жизни ~0,75 м.</summary>
    static float Radius(in Puff p)
    {
        float r0 = SmokeAir.YoungRadius, r1 = SmokeAir.OldRadius;
        return MathF.Sqrt(r0 * r0 + (r1 * r1 - r0 * r0) * (p.Age / p.Life)) * (0.9f + 0.2f * p.Seed) * p.Spread;
    }

    /// <summary>Замер по ходу прогрева: сколько шаров сейчас в постройках или в земле глубже допуска.</summary>
    void SampleWarm()
    {
        if (Roofs is null)
            return;
        warmSamples++;
        foreach (var p in puffs)
        {
            float r = Radius(p), d = Roofs.Depth(p.At, r);
            if (Ground is not null)
                d = MathF.Max(d, Ground(p.At.X, p.At.Z) - (p.At.Y - r));
            if (d <= WindowLimits.SmokeInside && !Roofs.Inside(p.At))
                continue;
            warmInside++;
            warmDepth = MathF.Max(warmDepth, d);
        }
    }

    /// <summary>
    /// Охрана по ходу прогрева: рождений в срубе (и глубже всего), шагов сквозь доску, шаров в постройках и земле за
    /// замеры каждого 6-го шага (и глубже всего), замеров; источников дыма без тела постройки.
    /// </summary>
    public (int BornInWall, float BornDepth, int Crossed, int WarmInside, float WarmDepth, int Samples, int Bodiless) AuditReport() =>
        (bornInWall, bornDepth, crossedSteps, warmInside, warmDepth, warmSamples, Roofs is null ? sources.Count : sources.Count(s => !Roofs.Covers(s.At)));

    /// <summary>
    /// Охрана «дым не сквозь постройки и землю»: сколько комков заходят в треугольники построек (глубже 1 см),
    /// насколько глубже всего, сколько касаний кровли было за прогон, сколько построек с телом кровли и сколько комков
    /// сейчас под кровлей, сколько дольше всех пробыл под ней подряд (не застрял ли дым под стрехой) и сколько в земле.
    /// </summary>
    public (int Crossing, float Depth, int Touches, int Bodies, int Under, float UnderAge, int InGround) RoofCheck()
    {
        int crossing = 0, under = 0, inGround = 0;
        float worst = 0f, oldest = 0f;
        if (Roofs is not null)
            foreach (var p in puffs)
            {
                float d = Roofs.Depth(p.At, Radius(p));
                if (d > WindowLimits.SmokeInside || Roofs.Inside(p.At))   // и шар целиком внутри чужого сруба (наложенные тела)
                    crossing++;
                worst = MathF.Max(worst, d);
                if (Ground is not null && p.At.Y - Radius(p) < Ground(p.At.X, p.At.Z) - WindowLimits.SmokeInside)
                    inGround++;
                if (!Roofs.Under(p.At, Radius(p)))
                    continue;
                under++;
                oldest = MathF.Max(oldest, p.Below);
            }
        return (crossing, worst, touches, Roofs?.Count ?? 0, under, oldest, inGround);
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
            int step = 0;
            for (float t = 0f; t < WarmSeconds; t += Step)
            {
                Simulate(Step);
                if (Audit && ++step % 6 == 0)
                    SampleWarm();
            }
            Upload();
        }
    }

    public override void _Process(double delta)
    {
        if (!Frozen)
        {
            // шаг не длиннее 1/60 с: за длинный кадр середина комка проскочила бы тонкую доску (проверка кода 30.11)
            float total = Math.Min((float)delta, 0.1f);
            int parts = Math.Max(1, (int)MathF.Ceiling(total / Step - 1e-4f));
            for (int i = 0; i < parts; i++)
                Simulate(total / parts);
        }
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
    /// у построек — обход кровли и сруба (Guard), потом столкновение с их телами (Roofs).
    /// </summary>
    void Move(ref Puff p, SmokeSource src, Vector3 flow, Vector2 dir, float hour, float dt)
    {
        var before = p.At;
        Advance(ref p, src, flow, dir, hour, dt);
        if (Audit && Roofs is not null && Roofs.Crosses(before, p.At))
            crossedSteps++;
    }

    void Advance(ref Puff p, SmokeSource src, Vector3 flow, Vector2 dir, float hour, float dt)
    {
        float r = Radius(p);
        float z = p.At.Y - src.Base;
        float u = SmokeAir.WindAt(Wind.Speed, z, hour);
        p.Flow += (flow * u - p.Flow) * SmokeAir.Follow(dt);
        var v = p.Flow + src.Normal * SmokeAir.Push(p.Kind, p.Age) + Vector3.Up * (FaultSink ? -0.5f : Lift(ref p, src, dir, u, z, dt));
        if (Roofs is null || FaultNoRoof)
        {
            p.At += v * dt;
            return;
        }
        p.At += Guard(ref p, src, v, r, dt) * dt;
        p.Touch = Roofs.Collide(ref p.At, ref p.Flow, r, src.Normal);
        if (p.Touch.Any)
            touches++;
        if (Ground is not null && !FaultSink)
            p.At.Y = MathF.Max(p.At.Y, Ground(p.At.X, p.At.Z) + r);
    }

    /// <summary>
    /// Обход кровли и сруба (техарт, vsmoke.window_smoke с телом постройки):
    /// - у своей стены, ближе выноса свеса, ветер к стене не прижимает: вдоль стены 0,55, наружу 0,6, к стене 0;
    /// - под кровлей (поднимись на 0,25 м — заденет) вверх нельзя: наружу по нормали проёма не медленнее 0,5 м/с, к
    ///   краю свеса; упёрся изнутри сбоку против выхода (причелина) — стекает вниз и выходит под ней;
    /// - иначе ветер в стену у сруба (ближе 1,5 м) поворачивает вверх: его доля к стене уходит в подъём ×0,7.
    /// </summary>
    Vector3 Guard(ref Puff p, SmokeSource src, Vector3 v, float r, float dt)
    {
        var n = new Vector3(src.Normal.X, 0f, src.Normal.Z);
        if (n.LengthSquared() < 0.25f || Roofs is null)
            return v;
        n = n.Normalized();
        var side = new Vector3(-n.Z, 0f, n.X);
        var rel = p.At - src.At;
        float lat = rel.Dot(side);
        var vh = new Vector3(v.X, 0f, v.Z);
        if (rel.Dot(n) < src.Reach + 0.05f && lat >= src.SpanLo - 0.1f && lat <= src.SpanHi + 0.1f)
            vh = side * (vh.Dot(side) * 0.55f) + n * (MathF.Max(vh.Dot(n), 0f) * 0.6f);
        float vn = vh.Dot(n);
        bool under = Roofs.Under(p.At, r);
        p.Below = under ? p.Below + dt : 0f;
        if (under)
            return vh - n * vn + n * MathF.Max(vn, 0.5f) + Vector3.Up * (p.Touch.Blocked ? -Sink : MathF.Min(v.Y, 0f));
        float k = vn < 0f ? MathF.Max(0f, 1f - Roofs.PlanGap(p.At) / 1.5f) : 0f;
        return vh - n * (vn * k) + Vector3.Up * (v.Y - vn * k * 0.7f);
    }

    /// <summary>
    /// Подъём комка: горячий дым всплывает (слабеет с возрастом и с ветром у проёма); за
    /// подветренным проёмом ветер от 2 м/с прижимает дым во двор, пока он ниже конька и ближе 2,5 высоты конька;
    /// утром и вечером выше крышки инверсии не поднимается и расплывается вбок до 2,5 раза.
    /// </summary>
    static float Lift(ref Puff p, SmokeSource src, Vector2 dir, float u, float z, float dt)
    {
        float vz = SmokeAir.Rise(p.Kind, p.Age, p.U0);
        var off = new Vector2(p.At.X - src.At.X, p.At.Z - src.At.Z);
        if (p.Kind != 0 && SmokeAir.Facing(src.Normal, dir) > 0.3f && u >= 2f && z < src.Ridge && off.Length() < 2.5f * src.Ridge)
            vz -= 0.2f * u;
        if (p.Cap > 0f && p.At.Y - src.At.Y >= p.Cap)
        {
            vz = MathF.Min(vz, 0f);
            p.Spread = MathF.Min(2.5f, p.Spread + dt * 0.6f);
        }
        return vz;
    }

    /// <summary>
    /// Комок рождается снаружи стены, на свой радиус от её наружной плоскости (в стене — никогда; точка дыма техарта с
    /// 30.11 уже на 0,28 м снаружи — тогда в ней), чуть вразброс вдоль стены.
    /// </summary>
    void Born(int s, float u0, Vector3 flow, float hour)
    {
        if (puffs.Count >= multi.InstanceCount)
            return;
        var src = sources[s];
        float seed = rng.Randf();
        var nh = new Vector3(src.Normal.X, 0f, src.Normal.Z);
        var side = nh.LengthSquared() > 0.25f ? new Vector3(-nh.Z, 0f, nh.X).Normalized() : Vector3.Right;
        float r = SmokeAir.YoungRadius * (0.9f + 0.2f * seed);
        var at = FaultWallBirth
            ? src.At - src.Normal * 0.5f + new Vector3(rng.RandfRange(-0.12f, 0.12f), 0f, rng.RandfRange(-0.12f, 0.12f))
            : src.At + src.Normal * MathF.Max(0f, r + 0.02f - src.Wall) + side * rng.RandfRange(-0.06f, 0.06f);
        if (Audit && Roofs is not null && Roofs.Depth(at, r, wallOnly: true) is var wall && wall > WindowLimits.SmokeInside)
        {
            bornInWall++;
            bornDepth = MathF.Max(bornDepth, wall);
        }
        puffs.Add(new Puff
        {
            At = at,
            Origin = src.At,
            Flow = flow * u0,
            Life = SmokeAir.Life(src.Kind, u0, hour) * rng.RandfRange(0.9f, 1.1f),
            Seed = seed,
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
        float size = 2f * Radius(p);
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
