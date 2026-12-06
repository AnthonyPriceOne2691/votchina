using System.Globalization;

namespace Votchina.Game;

/// <summary>Ключи запуска после «--» (game/godot.sh передаёт их сам).</summary>
public sealed class Launch
{
    /// <summary>--snap ИМЯ: снять кадр в game/out/snap и выйти.</summary>
    public string? Snap { get; private set; }

    /// <summary>--keep: малую копию снимка — в game/snapshots (для владельца, идёт в git).</summary>
    public bool Keep { get; private set; }

    /// <summary>--view: точка камеры для снимка — mid, izba, far, close, near (лупа вблизи), eave (у стрехи сбоку).</summary>
    public string View { get; private set; } = "mid";

    /// <summary>--yaw ГРАДУСЫ: поворот камеры вместо поворота вида; 0 — на север, азимут взгляда = −поворот.</summary>
    public float? Yaw { get; private set; }

    /// <summary>--pitch: наклон камеры от горизонта, градусы — только снимок и проверка (низкий вид сбоку: дым у стрехи, постройка на склоне).</summary>
    public float? Pitch { get; private set; }

    /// <summary>--at X Z: камера смотрит на эту точку карты, м (x — восток, z — юг), а не на избу старта.</summary>
    public (float X, float Z)? At { get; private set; }

    /// <summary>--wind ОТКУДА СИЛА: ветер до ветра ядра — откуда дует, градусы (0 — север, 90 — восток), сила 0–2.</summary>
    public (float From, float Force) WindSetting { get; private set; } = (270f, 1f);

    /// <summary>--smoke puffs|fog|both|none: дым комками (по умолчанию), объёмным туманом Godot, тем и другим или без дыма.</summary>
    public string SmokeMode { get; private set; } = "puffs";

    /// <summary>--lupa-open: первая изба открыта лупой (снимок и замер «изба открыта»).</summary>
    public bool LupaOpen { get; private set; }

    /// <summary>--hour: местное солнечное время, часы.</summary>
    public float Hour { get; private set; } = 16f;

    /// <summary>--seed: зерно карты ядра.</summary>
    public ulong Seed { get; private set; } = 1;

    /// <summary>--map КЛЕТОК: сторона карты в клетках (32–256); без ключа — обычная карта из balance/map.json.</summary>
    public int? MapCells { get; private set; }

    /// <summary>--shadows: каскадов у солнца — 1, 2 или 4.</summary>
    public int Shadows { get; private set; } = 2;

    /// <summary>--sweep N: самопроверка «окно = ядро» на картах зёрен 1…N подряд, без кадров; код 1 — хоть одна мимо.</summary>
    public int Sweep { get; private set; }

    /// <summary>--check N: прогнать N кадров без окна и выйти.</summary>
    public int CheckFrames { get; private set; }

    /// <summary>--frames N: предел ожидания прогрева перед снимком.</summary>
    public int MaxFrames { get; private set; } = 600;

    /// <summary>--journal: журнал ввода (проба «Жесты»).</summary>
    public bool Journal { get; private set; }

    /// <summary>--selftest: самопроверка камеры и ввода без окна, потом выход.</summary>
    public bool SelfTest { get; private set; }

    /// <summary>
    /// --fault pan|zoom|dishonest: подсадка. pan, zoom — сломать одно правило ввода, самопроверка обязана поймать;
    /// dishonest — первое зерно будто без честной карты, окно обязано сказать об этом и взять другое;
    /// wind — ветер не доходит до шейдеров, проверка в окне обязана поймать; angle, transpose, height, from — порча
    /// постройки (знак угла, Cx и Cy местами), земли (+0,3 м), сплайна (bspline, unclamped), шва (seam), «откуда дует»
    /// и дыма против ветра (upwind): самопроверка «окно = ядро» обязана поймать.
    /// </summary>
    public string? Fault { get; private set; }

    /// <summary>--bench СЕКУНД: проба «Нагрев» — пролёт камеры и время каждого кадра.</summary>
    public double BenchSeconds { get; private set; }

    /// <summary>--bench-name ИМЯ: имя файлов замера в game/out/bench.</summary>
    public string BenchName { get; private set; } = "bench";

    /// <summary>--aa: сглаживание (RenderModes): msaa4, msaa4_spatial75, temporal75, temporal100, none.</summary>
    public string Aa { get; private set; } = "msaa4";

    /// <summary>--panel: панель вида открыта с самого начала (снимок панели, проба).</summary>
    public bool Panel { get; private set; }

    /// <summary>--sheet ВЫХОД A B …: лист снимков для владельца (последний ключ в строке).</summary>
    public IReadOnlyList<string>? Sheet { get; private set; }

    /// <summary>--village N: для замеров — N изб сеткой вокруг поляны (самая тяжёлая сцена до города из ядра).</summary>
    public int Village { get; private set; }

    /// <summary>--still: в замере камера стоит на виде, а не летает.</summary>
    public bool Still { get; private set; }

    /// <summary>--screen ШИРИНА A B ВЫХОД: два снимка как их покажет экран этой ширины, лист и отличие.</summary>
    public IReadOnlyList<string>? Screen { get; private set; }

    /// <summary>--compare A B: сравнить два снимка и выйти.</summary>
    public string? CompareA { get; private set; }

    /// <summary>Второй снимок для --compare.</summary>
    public string? CompareB { get; private set; }

    static readonly string[] Views = ["mid", "izba", "far", "close", "near", "eave"];
    static readonly string[] Faults = ["pan", "zoom", "dishonest", "wind", "angle", "transpose", "height", "from", "bspline", "unclamped", "seam", "upwind", "roof", "footing", "sink", "level", "shore", "limits", "pushup", "wallbirth", "nobody", "nostakes", "nocut", "prefix", "lupatwo", "lupaload", "lupastuck", "lupadelay", "lupaparam", "nosite", "lantern", "oldwind", "overlap", "crowded", "nodone", "doneall", "donedoor", "nodoor", "lupadone", "lupashell", "doorbox", "doorframe"];

    /// <summary>Ключи со значением и без: таблица, а не ветвление, — разбор не растёт с каждым ключом.</summary>
    static readonly Dictionary<string, Action<Launch, Func<string>>> Keys = new(StringComparer.Ordinal)
    {
        ["--snap"] = (l, next) => l.Snap = next(),
        ["--keep"] = (l, _) => l.Keep = true,
        ["--view"] = (l, next) => l.View = OneOf(next(), Views, "вид"),
        ["--hour"] = (l, next) => l.Hour = Float(next()),
        ["--yaw"] = (l, next) => l.Yaw = Float(next()),
        ["--pitch"] = (l, next) => l.Pitch = Math.Clamp(Float(next()), 2f, 89f),
        ["--seed"] = (l, next) => l.Seed = Number(next(), "--seed", (string v, out ulong r) => ulong.TryParse(v, NumberStyles.None, CultureInfo.InvariantCulture, out r)),
        ["--map"] = (l, next) => l.MapCells = Int(next()),
        ["--at"] = (l, next) => l.At = (Float(next()), Float(next())),
        ["--wind"] = (l, next) => l.WindSetting = (Float(next()), Float(next())),
        ["--smoke"] = (l, next) => l.SmokeMode = OneOf(next(), ["puffs", "fog", "both", "none"], "дым"),
        ["--shadows"] = (l, next) => l.Shadows = int.Parse(OneOf(next(), ["1", "2", "4"], "каскадов у солнца"), CultureInfo.InvariantCulture),
        ["--check"] = (l, next) => l.CheckFrames = Int(next()),
        ["--sweep"] = (l, next) => l.Sweep = Int(next()),
        ["--frames"] = (l, next) => l.MaxFrames = Int(next()),
        ["--journal"] = (l, _) => l.Journal = true,
        ["--selftest"] = (l, _) => l.SelfTest = true,
        ["--fault"] = (l, next) => l.Fault = OneOf(next(), Faults, "подсадка"),
        ["--panel"] = (l, _) => l.Panel = true,
        ["--village"] = (l, next) => l.Village = Int(next()),
        ["--still"] = (l, _) => l.Still = true,
        ["--lupa-open"] = (l, _) => l.LupaOpen = true,
        ["--aa"] = (l, next) => l.Aa = OneOf(next(), RenderModes.All.Select(m => m.Key), "сглаживание"),
        ["--bench"] = (l, next) => l.BenchSeconds = Float(next()),
        ["--bench-name"] = (l, next) => l.BenchName = next(),
        ["--compare"] = (l, next) => { l.CompareA = next(); l.CompareB = next(); },
        ["--screen"] = (l, next) => l.Screen = [Int(next()).ToString(CultureInfo.InvariantCulture), next(), next(), next()],
    };

    public static Launch Parse(IReadOnlyList<string> args)
    {
        ArgumentNullException.ThrowIfNull(args);
        var l = new Launch();
        for (int i = 0; i < args.Count; i++)
        {
            string a = args[i];
            if (a == "--sheet")
            {
                l.Sheet = args.Skip(i + 1).ToList();
                if (l.Sheet.Count < 2)
                    throw new ArgumentException("для листа нужно: выход и хотя бы один снимок");
                break;
            }
            if (!Keys.TryGetValue(a, out var apply))
                throw new ArgumentException($"ключ {a} неизвестен (game/godot.sh без ключей — подсказка)");
            try
            {
                apply(l, () => i + 1 < args.Count ? args[++i] : throw new ArgumentException($"после {a} нужно значение"));
            }
            catch (ArgumentException e) when (!e.Message.StartsWith(a, StringComparison.Ordinal))
            {
                throw new ArgumentException($"{a}: {e.Message}", e);
            }
        }
        return l;
    }

    delegate bool TryParse<T>(string v, out T result);

    /// <summary>Число ключа; не число — ошибка ключа (ArgumentException), а не исключение разбора: окно закроется с подсказкой.</summary>
    static T Number<T>(string v, string what, TryParse<T> parse) =>
        parse(v, out var r) ? r : throw new ArgumentException($"{what}: «{v}» — не число (ключ и каждое число — отдельным словом)");

    static int Int(string v) => Number(v, "целое", (string s, out int r) => int.TryParse(s, NumberStyles.Integer, CultureInfo.InvariantCulture, out r));

    static float Float(string v) => Number(v, "число", (string s, out float r) => float.TryParse(s, NumberStyles.Float, CultureInfo.InvariantCulture, out r));

    static string OneOf(string v, IEnumerable<string> allowed, string what) =>
        allowed.Contains(v) ? v : throw new ArgumentException($"{what}: {v} — нет такого, есть: {string.Join(", ", allowed)}");
}
