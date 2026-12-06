using System.Text.Json.Nodes;
using Godot;

namespace Votchina.Game;

/// <summary>
/// Лупа у одной постройки (механика 6.8; проба аниматора art/anim/lupa, перенос lupa_cut.gd). Узел — ребёнок модели
/// постройки (начало — середина основания, перед +Z, Y вверх). Навели — за 0,4 с дизерингом уходят кровля и ближняя к
/// камере половина сруба (пенёк 0,5 м и крыльцо остаются), внутри — убранство и свет печи и лучины; увели — закрывается,
/// на миг соскочили с края — не мигает (0,15 с). Числа выреза — у каждого экземпляра свои (instance uniform шейдера
/// выреза техарта); пока шейдер их не объявил — окно их не ставит. Данные — из json стадий и описания модели.
/// </summary>
public partial class LupaCut : Node3D
{
    const float OpenSeconds = 0.4f;
    const float CloseDelay = 0.15f;
    const float DoorSeconds = 1.2f;
    const float Stub = 0.5f;           // пенёк ближней стены, м
    const float CeilInside = 0.25f;    // убранство выше «верх стен − 0,25 м» срезано целиком
    const float NoStub = 99f;
    static readonly Color Glow = Color.FromHtml("#FFC870");   // свет лучины в окне (визуальный стиль §4)
    internal const string WoodPath = "res://art/materials/wood_izba.tres";
    const string WoodLupaPath = "res://art/materials/wood_izba_lupa.tres";     // изнанка среза (cull_disabled) — только у открытой
    internal const string WoodDonePath = "res://art/materials/wood_done.tres";          // готовая постройка: выреза не знает — у открытой тот же wood_izba_lupa
    const string GlowCardPath = "res://art/materials/lupa_glow_card.tres";

    public bool Hovered { get; set; }
    public bool Night { get; set; }

    /// <summary>Часы огня — часы ветра (wind_time): на снимке стоят, и кадр повторяется (проба аниматора — так же).</summary>
    public Func<float> Time { get; set; } = () => 0f;

    /// <summary>Снимок и проверка: люди в избе стоят в позах.</summary>
    public bool Frozen { get; set; }

    /// <summary>Сколько сеток постройки знают вырез (шейдер объявил lupa_open) — для самопроверки: у избы не ноль.</summary>
    public int CutMeshCount => shellCut.Count;

    /// <summary>Сетки постройки с вырезом — для самопроверки: дошёл ли lupa_open до шейдера.</summary>
    public IReadOnlyList<MeshInstance3D> CutMeshes => shellCut;

    /// <summary>
    /// Вырез рисуется: у каждой сетки с вырезом — материал открытой (wood_izba_lupa). Готовая постройка (wood_done) свой
    /// вырез не рисует вовсе, стройка без него — без изнанки среза.
    /// </summary>
    public bool CutDrawn => woodLupa is not null && shellCut.Count > 0 && shellCut.All(m => m.MaterialOverride == woodLupa) && CutBlind.Count == 0;

    /// <summary>
    /// Сетки, которым Inside поставил материал открытой, а параметров выреза они не получают (их нет среди сеток выреза):
    /// постройка открыта, а у такой сетки срез не делается. Счёт «вырез знает хоть одна сетка» этого не видит: у готовой
    /// избы его держит одна дверь (досмотр 06.12). Подсадка lupashell.
    /// </summary>
    public IReadOnlyList<string> CutBlind => drawnOpen.Where(m => !shellCut.Contains(m)).Select(m => m.Name.ToString()).ToList();

    /// <summary>Сетки, которые сейчас рисуются материалом открытой (поставил Inside).</summary>
    public IReadOnlyList<MeshInstance3D> OpenMeshes => drawnOpen;

    /// <summary>Насколько открыта, 0–1 (до сглаживания).</summary>
    public float Openness => open;

    /// <summary>Убранство загружено (при первом наведении и только у этой постройки).</summary>
    public bool InteriorLoaded => interior is not null;

    /// <summary>
    /// Подсадки самопроверки лупы (SceneParts.Faults): lupastuck — открытая не закрывается; lupaparam — lupa_open не
    /// уходит в шейдер; lupaload — убранство грузится сразу у всех построек; lantern — прежний фонарь у двери без тени;
    /// lupadone — готовой постройке материал открытой не ставится (вырез не рисуется); lupashell — корпус готовой не среди
    /// сеток выреза (будто wood_done без lupa_open), а материал открытой получает; doorbox — рамки отсева у сеток свои,
    /// по закрытой двери; doorframe — у каждой сетки своя рамка с ходом двери, а не рамка постройки.
    /// </summary>
    public static string Fault { get; set; } = "";

    /// <summary>Рамка постройки в её осях — по ней лупа ловит луч через курсор.</summary>
    public Aabb Box { get; private set; }

    readonly List<MeshInstance3D> meshes = [];
    List<MeshInstance3D> shellCut = [];                    // сетки постройки, чей шейдер знает вырез, — один раз при Setup
    List<MeshInstance3D> insideCut = [];                   // то же у убранства — один раз при загрузке
    readonly List<MeshInstance3D> drawnOpen = [];          // сетки постройки, которым Inside поставил материал открытой
    (float E, float Door, Vector3 Eye, int Inside) sent = (-1f, -1f, Vector3.Zero, -1);   // что уже ушло в шейдеры
    string interiorPath = "";
    JsonNode? interiorInfo;
    LupaInterior? interior;
    float wallTop = 2.4f, top = 5f, doorWidth;
    Vector3 doorCenter;
    Vector2 doorPieces = new(-10f, -10f), windowPieces = new(-10f, -10f);
    float open, doorOpen, doorGoal = 1f, sinceLeave = 999f;
    double clock;
    readonly FastNoiseLite noise = new() { Frequency = 1f };
    SpotLight3D? lamp;                                     // свет из-под двери на крыльцо — узкий прожектор с тенью
    OmniLight3D? lantern;                                  // подсадка lantern: прежний фонарь 3 м без тени
    MeshInstance3D? card;
    readonly List<MeshInstance3D> strips = [];             // щели вокруг закрытой двери — светятся сами, ничего не освещают
    List<MeshInstance3D> camCut = [];                      // сетки, чей шейдер знает lupa_cam (тень огня без среза)
    float doorHeight = 1.5f;
    bool inside;
    bool pendingLoad;
    Material? woodLupa;

    /// <summary>Модель и её данные: stages — json стадий, info — описание модели (params), interior — убранство (пусто — нет).</summary>
    public void Setup(Node3D model, JsonNode? stages, JsonNode? info, string interior, JsonNode? interiorJson)
    {
        ArgumentNullException.ThrowIfNull(model);
        foreach (var mi in model.FindChildren("*", "MeshInstance3D", true, false).OfType<MeshInstance3D>())
            meshes.Add(mi);
        var inv = model.GlobalTransform.AffineInverse();
        Box = meshes.Count == 0 ? new Aabb(Vector3.Zero, Vector3.One)
            : meshes.Skip(1).Aggregate((inv * meshes[0].GlobalTransform) * meshes[0].GetAabb(), (b, m) => b.Merge((inv * m.GlobalTransform) * m.GetAabb()));
        top = Box.End.Y;
        if (Fault == "lupaload")
            pendingLoad = true;
        shellCut = meshes.Where(m => StartBuildings.Declares(m, "lupa_open") && !(Fault == "lupashell" && Uses(m, WoodDonePath))).ToList();
        camCut = shellCut.Where(m => StartBuildings.Declares(m, "lupa_cam")).ToList();
        ReadSizes(info?["params"] ?? stages?["params"]);
        ReadDoor(stages);
        FrameParts(inv);
        interiorPath = interior;
        interiorInfo = interiorJson;
        noise.Seed = (int)(GD.Hash(model.Name) & 0x7fffffff);
        if (interiorPath.Length > 0)
            AddDoorLamp();
        Push(0f, 1f);
    }

    /// <summary>Верх стен и высота двери — из params описания модели (нет — 0,45 высоты рамки); материал изнанки.</summary>
    void ReadSizes(JsonNode? p)
    {
        wallTop = p?["height"] is { } h ? (float)h.GetValue<double>() : Box.Size.Y * 0.45f;
        if (p?["door_courses"] is { } dc && p["courses"] is { } cs)
            doorHeight = (float)dc.GetValue<double>() * wallTop / (float)cs.GetValue<double>();
        woodLupa = ResourceLoader.Exists(WoodLupaPath) ? Res.Load<Material>(WoodLupaPath) : null;
    }

    /// <summary>Дверь (середина, ширина) и куски двери и окошка (по UV2.x) — из json стадий.</summary>
    void ReadDoor(JsonNode? stages)
    {
        if (stages?["door"]?["center"] is JsonArray c && c.Count == 3)
        {
            doorCenter = new Vector3((float)c[0]!.GetValue<double>(), (float)c[1]!.GetValue<double>(), (float)c[2]!.GetValue<double>());
            doorWidth = stages["door"]?["width_m"] is { } w ? (float)w.GetValue<double>() : 1f;
        }
        foreach (var st in stages?["stages"]?.AsArray() ?? [])
            if (st?["pieces"] is JsonArray pc && pc.Count == 2)
            {
                var span = new Vector2((float)pc[0]!.GetValue<double>(), (float)pc[1]!.GetValue<double>());
                if ((string?)st["key"] == "door") doorPieces = span;
                if ((string?)st["key"] == "window") windowPieces = span;
            }
    }

    /// <summary>Наибольший поворот двери на петле, °: шейдер стройки (lupa_door_open = 1) — наружу на 100°.</summary>
    internal const float DoorSwingDeg = 100f;

    /// <summary>Петля двери в осях модели, (x, z): то же, что уходит шейдеру в lupa_door.xy (json стадий: door).</summary>
    public Vector2 DoorHinge => new(doorCenter.X - doorWidth * 0.5f, doorCenter.Z);

    /// <summary>
    /// Рамка отсева — одна на все сетки модели: рамка постройки (Box, все сетки) вместе с ходом двери 0…100° на петле, как
    /// её поворачивает шейдер стройки. У готовой избы дверь — отдельный узел с рамкой закрытой створки, и на стыке каскадов
    /// тени солнца (blend splits) Godot не клал её в дальний каскад: на крыльце пропадала часть её тени (70 м — 643 точки,
    /// до 12 из 255; разбор с техартом 06.12). Рамки по одному ходу створки мало (опыт: та же створка +0,5 м — те же 643
    /// точки): части постройки отсекаются вместе, как у стройки одной сеткой. inv — обратное к месту модели.
    /// </summary>
    void FrameParts(Transform3D inv)
    {
        if (Fault == "doorbox" || meshes.Count == 0)
            return;
        var frame = Box;
        foreach (var mi in meshes)
            if (Swing(mi) is { } swing)
                frame = frame.Merge((inv * mi.GlobalTransform) * swing);
        foreach (var mi in meshes)
            mi.CustomAabb = Fault == "doorframe"   // подсадка: у каждой сетки своя рамка с ходом двери — не постройки
                ? (Swing(mi) is { } own ? mi.GetAabb().Merge(own) : mi.GetAabb()).Grow(0.01f)
                : ((inv * mi.GlobalTransform).AffineInverse() * frame).Grow(0.01f);
    }

    /// <summary>Ход двери сетки — рамка кусков двери, повёрнутых на петле на 0…100° через 1° (дуга отходит от хорды меньше
    /// 0,1 мм), в осях сетки, как VERTEX у шейдера; кусков двери в сетке нет — null.</summary>
    Aabb? Swing(MeshInstance3D mi)
    {
        if (doorWidth <= 0f || DoorVertices(mi, doorPieces) is not { Count: > 0 } door)
            return null;
        var hinge = DoorHinge;
        var box = new Aabb(door[0], Vector3.Zero);
        for (int deg = 0; deg <= (int)DoorSwingDeg; deg++)
        {
            float a = Mathf.DegToRad(deg), c = MathF.Cos(a), s = MathF.Sin(a);
            foreach (var v in door)
            {
                float x = v.X - hinge.X, z = v.Z - hinge.Y;
                box = box.Expand(new Vector3(hinge.X + c * x - s * z, v.Y, hinge.Y + s * x + c * z));
            }
        }
        return box;
    }

    /// <summary>Вершины кусков двери (UV2.x от pieces.X до pieces.Y) в осях сетки; кусков нет — пусто.</summary>
    internal static List<Vector3> DoorVertices(MeshInstance3D mi, Vector2 pieces)
    {
        var list = new List<Vector3>();
        if (pieces.X < 0f || Res.Keep(mi.Mesh) is not { } mesh)   // обёртку сетки — живой (Res): гонка финализатора
            return list;
        float lo = MathF.Round(pieces.X), hi = MathF.Round(pieces.Y);
        for (int s = 0; s < mesh.GetSurfaceCount(); s++)
        {
            var arrays = mesh.SurfaceGetArrays(s);
            if (arrays[(int)Mesh.ArrayType.TexUV2].VariantType == Variant.Type.Nil)
                continue;
            var verts = arrays[(int)Mesh.ArrayType.Vertex].AsVector3Array();
            var uv2 = arrays[(int)Mesh.ArrayType.TexUV2].AsVector2Array();
            for (int k = 0; k < verts.Length; k++)
            {
                float piece = MathF.Round(uv2[k].X);
                if (piece >= lo && piece <= hi)
                    list.Add(verts[k]);
            }
        }
        return list;
    }

    /// <summary>Снимок и замер: сразу открыта или закрыта, без растворения; дверь — как велит время суток.</summary>
    public void Force(float value)
    {
        open = value;
        sinceLeave = value > 0f ? 0f : 999f;
        doorOpen = doorGoal;
        if (value > 0f)
            EnsureInterior();
    }

    /// <summary>Навели на другую постройку — эта закрывается сразу, без задержки 0,15 с: открыта одна (проверка кода 30.11).</summary>
    public void Release() => sinceLeave = MathF.Max(sinceLeave, CloseDelay);

    public override void _Process(double delta) => Step((float)delta);

    /// <summary>Шаг выреза: открытие и закрытие, дверь, убранство, свет; самопроверка ведёт его сама, ровным шагом.</summary>
    public void Step(float dt)
    {
        clock = Time();
        doorGoal = Night ? 0f : 1f;
        sinceLeave = Hovered ? 0f : sinceLeave + dt;
        float goal = sinceLeave < CloseDelay || (Fault == "lupastuck" && open > 0f) ? 1f : 0f;
        if (pendingLoad)
        {
            pendingLoad = false;
            EnsureInterior();
        }
        if (goal > 0f)
            EnsureInterior();
        open = Mathf.MoveToward(open, goal, dt / OpenSeconds);
        doorOpen = Mathf.MoveToward(doorOpen, doorGoal, dt / DoorSeconds);
        float e = Mathf.SmoothStep(0f, 1f, open);
        Inside(e > 0f);
        Push(e, Mathf.SmoothStep(0f, 1f, doorOpen));
        interior?.SetOpen(e, Night, clock);
        float flick = 1f + 0.12f * noise.GetNoise1D((float)clock * 7f) + 0.06f * noise.GetNoise1D((float)clock * 19f + 40f);
        DoorLight(e, flick);
    }

    /// <summary>
    /// Свет двери (правило физики 5: свет не идёт сквозь закрытое; правка аниматора 7b18178): днём — отсвет печи в
    /// открытом проёме, ночью — светящиеся щели у закрытой двери; на крыльцо — узкий прожектор с тенью. Открыли лупой —
    /// гаснет: свет даёт само убранство.
    /// </summary>
    void DoorLight(float e, float flick)
    {
        float energy = (Night ? 3f : 0.3f) * flick * (1f - e);
        if (card is not null)
        {
            card.Visible = energy > 0.01f;
            card.SetInstanceShaderParameter("glow_energy", energy);
        }
        foreach (var s in strips)
        {
            s.Visible = energy > 0.01f && doorOpen < 0.5f;   // щели — только у закрытой двери
            s.SetInstanceShaderParameter("glow_energy", energy);
        }
        if (lamp is not null)
        {
            lamp.LightEnergy = (Night ? 0.6f : 0.2f) * flick * (1f - e);
            lamp.Visible = lamp.LightEnergy > 0.005f;
        }
        if (lantern is not null)
        {
            lantern.LightEnergy = 1.1f * flick * (1f - e);
            lantern.Visible = lantern.LightEnergy > 0.005f;
        }
    }

    /// <summary>
    /// Изнанка среза — материалом техарта только у открытой постройки; закрылась — снова обычный материал. У готовой
    /// (wood_done) он же рисует и сам вырез: номера кусков, петля и окошко в её сетке те же (техарт 250d885).
    /// </summary>
    void Inside(bool on)
    {
        if (on == inside || woodLupa is null)
            return;
        inside = on;
        drawnOpen.Clear();
        foreach (var mi in meshes)
            if (on && (Uses(mi, WoodPath) || (Fault != "lupadone" && Uses(mi, WoodDonePath))))
            {
                mi.MaterialOverride = woodLupa;
                drawnOpen.Add(mi);
            }
            else if (!on && mi.MaterialOverride == woodLupa)
                mi.MaterialOverride = null;
    }

    /// <summary>Куски двери постройки (UV2.x, от и до) — из json стадий; двери нет — (−10, −10).</summary>
    public Vector2 DoorPieces => doorPieces;

    /// <summary>Сетка рисуется материалом path (у поверхности или поверх неё).</summary>
    internal static bool Uses(MeshInstance3D mi, string path)
    {
        if (Res.Keep(mi.Mesh) is not { } mesh)
            return false;
        for (int i = 0; i < mesh.GetSurfaceCount(); i++)   // обёртки — живыми (Res): гонка финализатора
            if (Res.Keep(mesh.SurfaceGetMaterial(i))?.ResourcePath == path || Res.Keep(mi.GetSurfaceOverrideMaterial(i))?.ResourcePath == path)
                return true;
        return false;
    }

    /// <summary>Убранство — при первом наведении и только у этой постройки.</summary>
    void EnsureInterior()
    {
        if (interior is not null || interiorPath.Length == 0)
            return;
        interior = new LupaInterior { Name = "interior", Frozen = Frozen };
        AddChild(interior);
        interior.Build(interiorPath, interiorInfo);
        insideCut = interior.CutMeshes.Where(m => StartBuildings.Declares(m, "lupa_open")).ToList();
        // и убранству — место камеры: без него lupa_cam стоит в (0, 1e6, 0), и главная камера сойдёт за «тень огня» (техарт)
        camCut.AddRange(insideCut.Where(m => StartBuildings.Declares(m, "lupa_cam")));
    }

    /// <summary>Числа выреза в каждую сетку: плоскость — к камере по (x, z), высоты — верх стен, пенёк, верх постройки.</summary>
    void Push(float e, float door)
    {
        // слать только перемены: закрытая постройка и стоящая камера — ни одного вызова (проверка кода 30.11, п. 7)
        var camera = GetViewport()?.GetCamera3D()?.GlobalPosition ?? Vector3.Zero;
        var key = (e, door, e > 0f ? camera : Vector3.Zero, insideCut.Count);
        if (key == sent)
            return;
        sent = key;
        var eye = GetViewport()?.GetCamera3D()?.GlobalPosition ?? GlobalPosition + new Vector3(0f, 10f, 10f);
        float glow = (Night && interiorPath.Length > 0 ? 6f : 0f) * (1f - e);
        foreach (var (mi, shell) in shellCut.Select(m => (m, true)).Concat(insideCut.Select(m => (m, false))))
        {
            var inv = mi.GlobalTransform.AffineInverse();
            Vector3 c = inv * GlobalPosition, eyeLocal = inv * eye;
            var n = new Vector2(eyeLocal.X - c.X, eyeLocal.Z - c.Z);
            n = n.Length() > 0.001f ? n.Normalized() : new Vector2(0f, 1f);
            if (Fault != "lupaparam")
                mi.SetInstanceShaderParameter("lupa_open", e);
            mi.SetInstanceShaderParameter("lupa_plane", new Vector4(n.X, n.Y, n.Dot(new Vector2(c.X, c.Z)), 0f));
            if (camCut.Contains(mi))   // место камеры игры: в проходе тени огня срез не делаем — свет печи наружу не идёт
                mi.SetInstanceShaderParameter("lupa_cam", new Vector4(eye.X, eye.Y, eye.Z, 0f));
            bool soot = !shell && mi.Name.ToString().Contains("soot", StringComparison.Ordinal);
            if (!shell && !soot)
            {
                mi.SetInstanceShaderParameter("lupa_heights", new Vector4(c.Y + wallTop - CeilInside, c.Y + NoStub, c.Y + top, 0f));
                continue;
            }
            mi.SetInstanceShaderParameter("lupa_heights", new Vector4(c.Y + wallTop, c.Y + Stub, c.Y + top, 0f));
            if (soot)
                continue;
            mi.SetInstanceShaderParameter("lupa_door", new Vector4(DoorHinge.X, DoorHinge.Y, doorPieces.X, doorPieces.Y));
            mi.SetInstanceShaderParameter("lupa_door_open", door);
            mi.SetInstanceShaderParameter("lupa_glow", new Vector4(windowPieces.X, windowPieces.Y, glow, 0f));
        }
    }

    /// <summary>Свет у двери: днём — отсвет топящейся печи в открытом проёме, ночью — в щелях у закрытой двери.</summary>
    void AddDoorLamp()
    {
        if (doorWidth <= 0f)
            return;
        // свет из-под двери на крыльцо: узкий прожектор наружу и вниз, с тенью; стена у двери — позади его конуса
        lamp = new SpotLight3D
        {
            LightColor = Glow, SpotRange = 1.3f, SpotAngle = 35f, SpotAttenuation = 1.5f, ShadowEnabled = true,
            Position = doorCenter + new Vector3(0f, 0.04f, 0.05f),
        };
        AddChild(lamp);
        lamp.LookAt(lamp.GlobalPosition + (GlobalBasis * new Vector3(0f, -0.55f, 0.8f)), Vector3.Up);
        if (Fault == "lantern")
        {
            lantern = new OmniLight3D
            {
                LightColor = Glow, OmniRange = 3f, OmniAttenuation = 1.6f, ShadowEnabled = false,
                Position = doorCenter + new Vector3(0f, 1.2f, 0.9f),
            };
            AddChild(lantern);
        }
        if (!ResourceLoader.Exists(GlowCardPath))
            return;
        var glow = Res.Load<Material>(GlowCardPath);
        card = new MeshInstance3D
        {
            Mesh = new QuadMesh { Size = new Vector2(doorWidth + 0.12f, doorHeight) },
            MaterialOverride = glow,
            CastShadow = GeometryInstance3D.ShadowCastingSetting.Off,
            Position = doorCenter + new Vector3(0f, doorHeight * 0.5f, -0.3f),
        };
        AddChild(card);
        // щели вокруг закрытой двери: полоски по 2 см по краям полотна, на 3 см перед ним (в сетке техарта щелей нет)
        const float W = 0.02f;
        float half = doorWidth * 0.5f, front = doorCenter.Z + 0.03f, y0 = doorCenter.Y;
        (Vector3 At, Vector2 Size)[] specs =
        [
            (new(doorCenter.X - half + W * 0.5f, y0 + doorHeight * 0.5f, front), new(W, doorHeight)),
            (new(doorCenter.X + half - W * 0.5f, y0 + doorHeight * 0.5f, front), new(W, doorHeight)),
            (new(doorCenter.X, y0 + doorHeight - W * 0.5f, front), new(doorWidth, W)),
            (new(doorCenter.X, y0 + W * 0.5f, front), new(doorWidth, W)),
        ];
        foreach (var (at, size) in specs)
        {
            var strip = new MeshInstance3D
            {
                Mesh = new QuadMesh { Size = size }, MaterialOverride = glow,
                CastShadow = GeometryInstance3D.ShadowCastingSetting.Off, Position = at, Visible = false,
            };
            AddChild(strip);
            strips.Add(strip);
        }
    }

    /// <summary>Огни постройки (дверь и убранство) — для охраны «свет не сквозь закрытое»: у каждого должна быть тень.</summary>
    public IEnumerable<Light3D> Lights => FindChildren("*", "Light3D", true, false).OfType<Light3D>();

    /// <summary>Луч (в мировых осях) попадает в рамку постройки: расстояние до входа, иначе бесконечность.</summary>
    public float Hit(Vector3 origin, Vector3 dir)
    {
        var inv = GetParent<Node3D>().GlobalTransform.AffineInverse();
        Vector3 o = inv * origin, d = inv.Basis * dir;
        float near = 0f, far = float.MaxValue;
        for (int a = 0; a < 3; a++)
        {
            float lo = Box.Position[a], hi = Box.End[a];
            if (MathF.Abs(d[a]) < 1e-6f)
            {
                if (o[a] < lo || o[a] > hi)
                    return float.PositiveInfinity;
                continue;
            }
            float t1 = (lo - o[a]) / d[a], t2 = (hi - o[a]) / d[a];
            near = MathF.Max(near, MathF.Min(t1, t2));
            far = MathF.Min(far, MathF.Max(t1, t2));
        }
        return near <= far ? near : float.PositiveInfinity;
    }
}
