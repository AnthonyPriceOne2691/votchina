using Votchina.Core.Balance;

namespace Votchina.Core.Maps;

/// <summary>
/// Как строилась карта (механика 3.4): сколько попыток ушло, что чинили и что пошло не по плану.
/// Honest — отданная карта честна (3.5). Нет — это лучшая из нечестных попыток: партию на ней <c>Game.New</c> не начинает
/// (<see cref="DishonestMapException"/>), а стенд может её разглядывать.
/// </summary>
public sealed record MapReport(int Attempts, IReadOnlyList<string> Repairs, bool Honest);

/// <summary>
/// Генератор не дал честной карты и за <see cref="MapGen.MaxAttempts"/> попыток (механика 3.5): партию на ней не начинаем.
/// Окно и стенд берут другое зерно; в <see cref="Report"/> — что не сошлось в каждой попытке.
/// </summary>
public sealed class DishonestMapException(MapReport report, string message) : Exception(message)
{
    public MapReport Report { get; } = report;
}

/// <summary>
/// Генератор карты от старта по зерну (механика §3; разведка 04, приложение Г): старт у середины, русло через карту,
/// озёра, рельеф с холмом под детинец, виды земли правилами, лес и предметы. Потом — честность (3.5) и починка (3.4);
/// мало места под город — попытка заново с тем же зерном, просторнее: поток случайных чисел один, поэтому выходит уже
/// другая карта, а не прежняя с отодвинутой рекой; не помогло — новая попытка с зерном из ключа (зерно, номер попытки),
/// не больше <see cref="MaxAttempts"/>. Одно (зерно, размер, край, таблицы) — побайтно одна карта.
/// </summary>
public static class MapGen
{
    public const int MinSize = 32;
    public const int MaxSize = 256;
    /// <summary>Попыток не больше (разведка 04, приложение Г, шаг 8).</summary>
    public const int MaxAttempts = 8;

    public static (MapData Map, MapReport Report) Generate(BalanceData b, ulong seed, int size, string region)
    {
        ArgumentNullException.ThrowIfNull(b);
        ArgumentNullException.ThrowIfNull(region);
        if (size is < MinSize or > MaxSize)
            throw new ArgumentOutOfRangeException(nameof(size), size, $"карта от {MinSize} до {MaxSize} клеток");
        var reg = b.RegionOrThrow(region);
        var failed = new List<string>();
        (MapData Map, List<string> Notes, int Misses)? best = null;
        int attempts = 0;
        for (int attempt = 0; attempt < MaxAttempts; attempt++)
        {
            attempts++;
            var (map, notes, honesty) = Attempt(b, reg, AttemptSeed(seed, attempt), size);
            if (honesty.Ok) return (map, new MapReport(attempts, [.. failed, .. notes], Honest: true));
            failed.Add($"попытка {attempts} не честна: {honesty.Misses}");
            int misses = honesty.Lines.Count(l => !l.Ok);
            // первая попытка — лучшая, пока не нашлась с меньшим числом промахов
            if (best is null || misses < best.Value.Misses) best = (map, notes, misses);
        }
        var (bestMap, bestNotes, _) = best!.Value;
        failed.AddRange(bestNotes);
        return (bestMap, new MapReport(attempts, failed, Honest: false));
    }

    /// <summary>
    /// Одна попытка: карта, починка, честность. Мало места под город (3.5; строка есть, только когда в map.json есть
    /// honest.build_cells) — попытка заново и просторнее (<see cref="MapBuilder"/>, roomy): русло в 9–9,5 клетках от старта,
    /// озёра и болото — не в круге честности на стороне старта, холм — сразу за кругом, если влезет. Зерно то же, но поток
    /// случайных чисел один на всё: с первого же иначе брошенного числа это другая карта, а не прежняя с отодвинутой рекой.
    /// </summary>
    static (MapData Map, List<string> Notes, HonestyReport Honesty) Attempt(BalanceData b, Region reg, ulong seed, int size)
    {
        var builder = new MapBuilder(b, reg, seed, size, roomy: false);
        var notes = builder.Build();
        var honesty = Honesty.Check(builder.Map, b);
        if (honesty.Lines.FirstOrDefault(l => l.What == Honesty.Town) is not { Ok: false } town) return (builder.Map, notes, honesty);
        var roomy = new MapBuilder(b, reg, seed, size, roomy: true);
        var again = roomy.Build();
        again.Insert(0, $"место под город: {town.Have} из {town.Need} — карта заново, просторнее: русло в 9–9,5 клетках от старта, "
            + "озёра и болото — за кругом честности");
        return (roomy.Map, again, Honesty.Check(roomy.Map, b));
    }

    /// <summary>
    /// Зерно попытки: первая — само зерно, дальше — бросок по ключу. Не «зерно + номер»: тогда вторая попытка зерна 5
    /// совпала бы с первой попыткой зерна 6, и среди постоянных карт стенда были бы двойники.
    /// </summary>
    public static ulong AttemptSeed(ulong seed, int attempt) => attempt == 0 ? seed : Hash.Key(seed, 0x6d6170 /* «map» */, attempt);
}

/// <summary>
/// Одна попытка построить карту. Служебные слои (разведка 04, шаг 3) — расстояние до воды, уклон, влага, холм —
/// живут здесь и в карту не идут. Числа формы ниже — вид, а не баланс; кандидаты в map.json — в записке.
/// </summary>
internal sealed partial class MapBuilder
{
    /// <summary>Площадка старта: амбар 3×2 и две избы 2×2 — земля под стройку, без предметов, ровная.</summary>
    internal const int StartPadCells = 5;
    const int BankMin16 = 96;        // ближний берег русла от старта: 6…8,5 клетки (в 1/16 клетки)
    const int BankMax16 = 136;
    const int RiverMin16 = 48;       // ширина русла 3…6 клеток
    const int RiverMax16 = 96;
    const int MeanderLong = 44;      // изгибы русла: длинная волна, клетки
    const int MeanderShort = 17;     // и короткая
    const int MeanderCells = 14;     // размах изгибов вдали от старта
    const int WidthWave = 40;        // ширина меняется плавно: волна, клетки
    const int LakeMin16 = 48;        // озеро: радиус 3…6 клеток
    const int LakeMax16 = 96;
    const int LakeFromStart = 12;    // озеро не ближе к старту, клетки
    const int LakeGap = 15;          // от озера до другой воды — 3 клетки (5 на клетку)
    // просторно (место под город): ближний берег — 9…9,5 клетки тем же броском, изгибы не ближе 9. Шире нельзя: ближняя клетка
    // русла и так бывает в 10 клетках, а правило — 6–10
    const int RoomyBank16 = 144;
    const int RoomyBankMax16 = 152;

    // 16 направлений через 22,5°: косинус и синус ×1024.
    static ReadOnlySpan<int> DirCos => [1024, 946, 724, 392, 0, -392, -724, -946, -1024, -946, -724, -392, 0, 392, 724, 946];
    static ReadOnlySpan<int> DirSin => [0, 392, 724, 946, 1024, 946, 724, 392, 0, -392, -724, -946, -1024, -946, -724, -392];

    readonly BalanceData b;
    readonly Region region;
    readonly Rng rng;
    readonly ulong key;
    readonly int n;
    readonly int clearCells;
    /// <summary>Просторно (место под город, 3.5): русло в RoomyBank16…RoomyBankMax16; озёра и болото — не на стороне старта в круге room2; холм за кругом.</summary>
    readonly bool roomy;
    readonly int room2;
    readonly List<string> notes = [];
    readonly bool[] river;
    readonly bool[] water;
    readonly int[] height;
    readonly int[] slope;
    readonly int[] moist;
    readonly int[] fertility;
    readonly int[] hillR16;
    int[] waterDist = [];
    int dirCos, dirSin, zeroStep;
    int[] offset16 = [];
    int[] half16 = [];

    public MapData Map { get; }

    public MapBuilder(BalanceData b, Region region, ulong seed, int size, bool roomy)
    {
        this.b = b;
        this.region = region;
        this.roomy = roomy;
        n = size;
        int room = b.Map.Honest.Radius.Value.Whole32 + 1;
        room2 = room * room;
        rng = Rng.Create(seed, "map");
        key = Hash.Mix(seed ^ Hash.Str("map-cells"));
        clearCells = b.Map.Honest.StartClearingCells.Value.Whole32;
        Map = new MapData(size);
        int cells = size * size;
        river = new bool[cells];
        water = new bool[cells];
        height = new int[cells];
        slope = new int[cells];
        moist = new int[cells];
        fertility = new int[cells];
        hillR16 = new int[cells];
        Array.Fill(hillR16, int.MaxValue);
    }

    /// <summary>Шаги приложения Г по порядку; ответ — заметки о починке и отступлениях.</summary>
    public List<string> Build()
    {
        PlaceStart();
        CarveRiver();
        PlaceHill();
        PlaceLakes();
        waterDist = Grid.Distance(n, water);
        Heights();
        Lands();
        PlantTrees();
        PlaceItems();
        NumberWaters();
        notes.AddRange(new Fixer(Map, b, region, key).Run());
        AssignSpecies();
        return notes;
    }

    int Dist2Start(int i) => MapData.Dist2(i % n, i / n, Map.StartX, Map.StartY);

    /// <summary>Старт у середины карты со сдвигом по зерну до 1/10 размера.</summary>
    void PlaceStart()
    {
        int shift = n / 10;
        Map.StartX = n / 2 + rng.Range(-shift, shift);
        Map.StartY = n / 2 + rng.Range(-shift, shift);
    }

    /// <summary>
    /// Русло через всю карту. В осях русла (u — вдоль, v — поперёк, старт в нуле) середина русла — v(u):
    /// у старта прямая на расстоянии берега 6–8,5 клетки, дальше — изгибы двумя волнами шума.
    /// Русло тянется на полторы карты в обе стороны, поэтому вход и выход — на краях.
    /// </summary>
    void CarveRiver()
    {
        int dir = rng.Next(16);
        dirCos = DirCos[dir];
        dirSin = DirSin[dir];
        int reach = 3 * n / 2, steps = 8 * reach + 1;
        zeroStep = 4 * reach;
        var bendLong = Noise.Curve(rng, steps, 4 * MeanderLong);
        var bendShort = Noise.Curve(rng, steps, 4 * MeanderShort);
        var widthWave = Noise.Curve(rng, steps, 4 * WidthWave);
        int bank16 = rng.Range(BankMin16, BankMax16);
        // просторно — тот же бросок, пересчитанный в RoomyBank16…RoomyBankMax16: разброс по зерну есть, чисел брошено столько же
        if (roomy) bank16 = RoomyBank16 + (bank16 - BankMin16) * (RoomyBankMax16 - RoomyBank16) / (BankMax16 - BankMin16);
        int amp16 = 16 * Math.Min(MeanderCells, n / 6);
        offset16 = new int[steps];
        half16 = new int[steps];
        for (int k = 0; k < steps; k++)
            half16[k] = Math.Clamp((RiverMin16 + RiverMax16) / 2 + widthWave[k] * (RiverMax16 - RiverMin16) / 600, RiverMin16, RiverMax16) / 2;
        int middle = bank16 + half16[zeroStep];
        for (int k = 0; k < steps; k++)
        {
            long u16 = (k - zeroStep) * 4L;
            int calm = Noise.Ramp(Math.Abs(u16), 2 * 16, 24 * 16);
            // шум 1D почти весь в ±0,3 своего размаха: растягиваем вдвое, чтобы русло петляло
            int bend = Math.Clamp((bendLong[k] * 2 + bendShort[k]) * 2 / 3, -512, 512);
            int v = middle + (int)((long)bend * amp16 / 512 * calm / Noise.One);
            // ни одна клетка русла не ближе 6 клеток к старту (просторно — 9)
            long keep = (roomy ? RoomyBank16 : BankMin16) + half16[k];
            long need = keep * keep - u16 * u16;
            if (need > 0) v = Math.Max(v, Noise.Sqrt(need) + 1);
            offset16[k] = v;
            Stamp(RiverX16(k), RiverY16(k), half16[k]);
        }
    }

    int RiverX16(int k) => Map.StartX * 16 + 8 + (int)(((k - zeroStep) * 4L * dirCos - (long)offset16[k] * dirSin) / 1024);
    int RiverY16(int k) => Map.StartY * 16 + 8 + (int)(((k - zeroStep) * 4L * dirSin + (long)offset16[k] * dirCos) / 1024);

    /// <summary>Круг русла радиусом r16 (1/16 клетки) с серединой (ax, ay) в 1/16 клетки.</summary>
    void Stamp(int ax, int ay, int r16)
    {
        int x0 = Math.Max(0, (ax - r16) >> 4), x1 = Math.Min(n - 1, (ax + r16) >> 4);
        int y0 = Math.Max(0, (ay - r16) >> 4), y1 = Math.Min(n - 1, (ay + r16) >> 4);
        long rr = (long)r16 * r16;
        for (int y = y0; y <= y1; y++)
            for (int x = x0; x <= x1; x++)
            {
                long dx = x * 16 + 8 - ax, dy = y * 16 + 8 - ay;
                if (dx * dx + dy * dy > rr) continue;
                river[y * n + x] = true;
                water[y * n + x] = true;
            }
    }

    /// <summary>Просторно — клетка в круге честности (с клеткой запаса под избу) на стороне старта: озеру и болоту туда нельзя.</summary>
    bool Crowds(int i) => roomy && Dist2Start(i) <= room2 && StartSide(i % n, i / n);

    /// <summary>Клетка по ту же сторону русла, что и старт.</summary>
    bool StartSide(int x, int y)
    {
        long dx16 = (x - Map.StartX) * 16L, dy16 = (y - Map.StartY) * 16L;
        long u16 = (dx16 * dirCos + dy16 * dirSin) / 1024;
        long v16 = (dy16 * dirCos - dx16 * dirSin) / 1024;
        int k = (int)Math.Clamp(zeroStep + u16 / 4, 0, offset16.Length - 1);
        return v16 < offset16[k];
    }

    /// <summary>Одно-два озера пятнами: круг с пятном-спутником, край волнистый от шума. Не ближе 12 клеток к старту; просторно — не в круге (<see cref="Crowds"/>).</summary>
    void PlaceLakes()
    {
        int count = n < 64 ? 1 : 1 + rng.Next(2);
        var wobble = Noise.Field(rng, n, [9, 4], [2, 1]);
        for (int l = 0; l < count; l++)
        {
            var near = Grid.Distance(n, water);
            for (int attempt = 0; attempt < 24; attempt++)
                if (TryLake(wobble, near)) break;
        }
    }

    bool TryLake(int[] wobble, int[] near)
    {
        int r16 = rng.Range(LakeMin16, n <= 64 ? (LakeMin16 + LakeMax16) / 2 : LakeMax16);
        int reach = r16 * 3 / 32 + 2;
        if (2 * reach + 2 >= n) return false;
        int cx = rng.Range(reach, n - 1 - reach), cy = rng.Range(reach, n - 1 - reach);
        int sat = rng.Next(16), satR16 = r16 * rng.Range(5, 8) / 10, satShift = r16 * 7 / 10;
        int mx = cx * 16 + 8, my = cy * 16 + 8;
        int satX = mx + DirCos[sat] * satShift / 1024, satY = my + DirSin[sat] * satShift / 1024;
        var cells = new List<int>();
        for (int y = cy - reach; y <= cy + reach; y++)
            for (int x = cx - reach; x <= cx + reach; x++)
            {
                int i = y * n + x;
                if (!InBlob(x, y, mx, my, r16, wobble[i]) && !InBlob(x, y, satX, satY, satR16, wobble[i])) continue;
                if (Dist2Start(i) < LakeFromStart * LakeFromStart || near[i] < LakeGap || NearHill(x, y) || Crowds(i)) return false;
                cells.Add(i);
            }
        if (cells.Count < 9) return false;
        foreach (int i in cells) water[i] = true;
        return true;
    }

    static bool InBlob(int x, int y, int cx16, int cy16, int r16, int wobble)
    {
        long dx = x * 16 + 8 - cx16, dy = y * 16 + 8 - cy16;
        return (dx * dx + dy * dy) * Noise.One <= (long)r16 * r16 * (760 + wobble / 2);
    }

    /// <summary>Водоёмы — области воды по 4 соседям, номера подряд с 1 по порядку клеток; у каждого — запас рыбы.</summary>
    void NumberWaters()
    {
        var sizes = new List<int>();
        var label = Grid.Label(n, water, sizes);
        if (sizes.Count > byte.MaxValue) throw new InvalidOperationException($"водоёмов {sizes.Count - 1}: номер не влезает в слой");
        var isRiver = new bool[sizes.Count];
        for (int i = 0; i < label.Length; i++)
        {
            if (river[i]) isRiver[label[i]] = true;
            Map.WaterLayer[i] = (byte)label[i];
        }
        Map.Waters.Clear();
        var fish = b.Map.Nature.FishStock.Value;
        for (int id = 1; id < sizes.Count; id++)
            Map.Waters.Add(new WaterBody { Id = id, River = isRiver[id], Cells = sizes[id], Fish = fish });
    }
}
