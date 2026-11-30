namespace Votchina.Core.Maps;

/// <summary>Рельеф и виды земли (разведка 04, приложение Г, шаги 2–4).</summary>
internal sealed partial class MapBuilder
{
    const int BankCm = 30;          // суша у воды — на 30 см выше воды
    const int PlainCm = 120;        // равнина вдали от реки
    const int ReliefCm = 520;       // размах шума рельефа
    const int ValleyCells = 16;     // долина: от русла суша поднимается на 16 клеток
    const int CliffCm = 100;        // соседние клетки суши — без обрывов больше метра, кроме склонов холма
    const int PadSlopeCm = 70;      // от края площадки старта земля меняется не круче 70 см на клетку
    const int DepthCm = 40;         // дно: у берега −90 см, к середине глубже на 50 см с каждой клеткой, до −240
    const int DepthStepCm = 50;
    const int HillTopMin = 6;       // ровная вершина холма под детинец: радиус 6–8, поперёк 12–16 клеток
    const int HillTopMax = 8;
    const int HillSlopeCells = 7;   // склон холма
    const int HillCmMin = 900;      // вершина над водой: 9–12 м
    const int HillCmMax = 1200;
    const int BluffCm = 250;        // склон холма к воде — не круче 2,5 м на клетку, у самой воды — как берег: BankCm + CliffCm
    // ровная вершина — в стольких клетках от воды: склон к воде помещается на суше и вершину не срезает (с клеткой на округление)
    const int BluffGap = (HillCmMax - BankCm - CliffCm + BluffCm - 1) / BluffCm + 1;
    const int RoomyHillMax = 30;    // просторно: вершина холма сразу за кругом честности, но не дальше 30 клеток от старта
    const int Far = 1 << 24;        // «далеко от воды» для огибающей берега
    const int SandMaxCm = 220;      // песок — только у воды и невысоко
    const int BogFromStart = 12;    // болото не ближе к старту (разведка 04, шаг 4)
    const int BogMaxCm = 450;
    const int BogPermille = 45;     // доли земли: болото, камень, лес, пашня среди открытой земли
    const int StonePermille = 22;
    const int ForestPermille = 560;
    const int ArablePermille = 450;

    bool hasHill;
    int hillX, hillY, hillTop16, hillCm;

    /// <summary>
    /// Высота: шум 3 октавы, прижатый к воде долиной; обрывы срезаны; площадка старта ровная;
    /// холм с ровной вершиной у реки; вода — одна плоскость на 0, дно ниже. Берег — без обрывов: суша рядом с водой
    /// (8 соседей) не выше BankCm + CliffCm, дальше — не круче CliffCm на клетку (<see cref="BankCaps"/>); склон холма к воде —
    /// не круче BluffCm и у самой воды тоже не выше BankCm + CliffCm.
    /// </summary>
    void Heights()
    {
        var relief = Noise.Field(rng, n, [48, 20, 9], [4, 2, 1]);
        var land = new bool[n * n];
        for (int i = 0; i < land.Length; i++)
        {
            land[i] = !water[i];
            if (!land[i]) continue;
            int valley = Noise.Ramp(waterDist[i], 0, ValleyCells * 5);
            height[i] = BankCm + (PlainCm + relief[i] * ReliefCm / Noise.One) * valley / Noise.One;
        }
        var bank = BankCaps();
        Grid.Envelope(n, height, land, CliffCm);
        FlattenStart(land, bank);
        for (int i = 0; i < land.Length; i++)
            if (land[i]) height[i] = Math.Min(height[i], bank[i]);
        Grid.Envelope(n, height, land, CliffCm);
        RaiseHill(land);
        var shore = Grid.Distance(n, land);
        for (int i = 0; i < height.Length; i++)
        {
            if (water[i]) height[i] = -(DepthCm + DepthStepCm * Math.Min((shore[i] + 2) / 5, 4));
            Map.Height[i] = (short)height[i];
        }
        Slopes(land);
        Moisture();
    }

    /// <summary>
    /// Сколько может быть суше над водой: у самой воды (8 соседей) — BankCm + CliffCm, дальше — на CliffCm за клетку.
    /// Долина сама ниже этого, а площадку старта и конус вокруг неё (<see cref="FlattenStart"/>) это держит у воды.
    /// </summary>
    int[] BankCaps()
    {
        var cap = new int[n * n];
        var all = new bool[n * n];
        Array.Fill(all, true);
        for (int i = 0; i < cap.Length; i++) cap[i] = water[i] ? BankCm : Far;
        Grid.Envelope(n, cap, all, CliffCm);
        return cap;
    }

    /// <summary>
    /// Площадка старта ровная; от её края земля зажата конусом не круче PadSlopeCm на клетку. Площадка не выше, чем позволяет
    /// берег у самой её близкой к воде клетки (bank): иначе у реки она встала бы обрывом.
    /// </summary>
    void FlattenStart(bool[] land, int[] bank)
    {
        int sx = Map.StartX, sy = Map.StartY, h0 = height[sy * n + sx], pad2 = StartPadCells * StartPadCells;
        for (int y = Math.Max(0, sy - StartPadCells); y <= Math.Min(n - 1, sy + StartPadCells); y++)
            for (int x = Math.Max(0, sx - StartPadCells); x <= Math.Min(n - 1, sx + StartPadCells); x++)
                if (MapData.Dist2(x, y, sx, sy) <= pad2) h0 = Math.Min(h0, bank[y * n + x]);
        const int Box = 18;
        for (int y = Math.Max(0, sy - Box); y <= Math.Min(n - 1, sy + Box); y++)
            for (int x = Math.Max(0, sx - Box); x <= Math.Min(n - 1, sx + Box); x++)
            {
                int i = y * n + x;
                if (!land[i]) continue;
                int r16 = Noise.Sqrt(256L * MapData.Dist2(x, y, sx, sy));
                int lim = Math.Max(0, r16 - StartPadCells * 16) * PadSlopeCm / 16;
                height[i] = Math.Clamp(height[i], h0 - lim, h0 + lim);
            }
    }

    /// <summary>
    /// Холм под детинец — у реки, по ту же сторону, что старт, вдоль русла от старта; склон не задевает площадку старта,
    /// а к воде сходит на суше (<see cref="BluffGap"/>). Просторно (место под город) — сперва сразу за кругом честности: ровная
    /// вершина за кругом, вершина не дальше <see cref="RoomyHillMax"/> от старта; не влез — как обычно.
    /// Ставится сразу после русла, озёра его обходят. Не влез (малая карта) — карта без холма, строкой в отчёте.
    /// </summary>
    void PlaceHill()
    {
        int top = rng.Range(HillTopMin, HillTopMax);
        hillCm = rng.Range(HillCmMin, HillCmMax);
        int sign = rng.Next(2) == 0 ? -1 : 1;
        // не влез — вершина поменьше, но не меньше HillTopMin
        for (int t = top; t >= HillTopMin && !hasHill && roomy; t--)
            TryHill(t, sign, Behind(t) - BluffGap - 2, 1, RoomyHillMax - Behind(t) + BluffGap + 3, Behind(t), RoomyHillMax);
        bool behind = hasHill;
        for (int t = top; t >= HillTopMin && !hasHill; t--) TryHill(t, sign, NearAlong(t), 1, 20, 0, n * 2);
        if (!hasHill) SearchHill();
        if (!hasHill) notes.Add("холм под детинец не поместился: карта мала");
        else if (roomy) notes.Add(behind ? "просторно: холм сразу за кругом честности" : "просторно: за кругом холм не влез — стоит как обычно");
    }

    /// <summary>Запасной поиск: любая клетка по ту же сторону, что старт, где край вершины в BluffGap+1…+4 клетках от русла, потом до +8.</summary>
    void SearchHill()
    {
        var shore = Grid.Distance(n, river);
        int top = HillTopMin, outer = HillOuter(top * 16), edge = top * 5 / 4, offset = rng.Next(n * n);
        for (int s = 0; s < 2 * n * n && !hasHill; s++)
        {
            int i = (s + offset) % (n * n), x = i % n, y = i / n, gap = shore[i] / 5 - edge - BluffGap;
            if (gap < 1 || gap > (s < n * n ? 4 : 8) || !StartSide(x, y) || !HillFits(x, y, top, outer)) continue;
            hasHill = true;
            hillX = x;
            hillY = y;
            hillTop16 = top * 16;
        }
    }

    /// <summary>Обычно вершина вдоль русла не ближе этого: склон не задевает площадку старта.</summary>
    static int NearAlong(int top) => HillOuter(top * 16) + StartPadCells + 1;

    /// <summary>Просторно: вершина не ближе — ровная вершина (радиус top) за кругом честности с клеткой запаса.</summary>
    int Behind(int top) => Noise.Sqrt(room2) + top;

    /// <summary>
    /// Вершина вдоль русла от старта: steps шагов в клетку от from (step +1 — вдаль, −1 — к старту), в обе стороны;
    /// вершина — от near до far клеток от старта.
    /// </summary>
    void TryHill(int top, int sign, int from, int step, int steps, int near, int far)
    {
        int outer = HillOuter(top * 16);
        for (int t = 0; t < 2 * steps && !hasHill; t++)
        {
            int along = from + step * (t / 2), side = t % 2 == 0 ? sign : -sign;
            int k = Math.Clamp(zeroStep + side * along * 4, 0, offset16.Length - 1);
            // край вершины — в BluffGap + 1 клетках от воды: склон к воде помещается на суше
            long v16 = offset16[k] - half16[k] - top * 16 * 5 / 4 - (BluffGap + 1) * 16;
            long u16 = (k - zeroStep) * 4L;
            int x = (int)(Map.StartX * 16 + 8 + (u16 * dirCos - v16 * dirSin) / 1024) >> 4;
            int y = (int)(Map.StartY * 16 + 8 + (u16 * dirSin + v16 * dirCos) / 1024) >> 4;
            int d2 = MapData.Dist2(x, y, Map.StartX, Map.StartY);
            if (d2 < near * near || d2 > far * far || !HillFits(x, y, top, outer)) continue;
            hasHill = true;
            hillX = x;
            hillY = y;
            hillTop16 = top * 16;
        }
    }

    /// <summary>Докуда холм поднимает землю: вершина и склон с выступами края, клетки.</summary>
    static int HillOuter(int top16) => (top16 + HillSlopeCells * 16) * 5 / 4 / 16 + 1;

    /// <summary>Вершина — на карте, склон не задевает площадку старта, до воды от края вершины — не меньше BluffGap.</summary>
    bool HillFits(int x, int y, int top, int outer)
    {
        if (x < top + 1 || y < top + 1 || x > n - 2 - top || y > n - 2 - top) return false;
        int far = outer + StartPadCells + 1;
        if (MapData.Dist2(x, y, Map.StartX, Map.StartY) < far * far) return false;
        int dry = top * 5 / 4 + BluffGap;
        for (int yy = y - dry; yy <= y + dry; yy++)
            for (int xx = x - dry; xx <= x + dry; xx++)
                if (Map.In(xx, yy) && water[yy * n + xx] && MapData.Dist2(xx, yy, x, y) <= dry * dry) return false;
        return true;
    }

    /// <summary>Клетка там, куда достаёт холм (с запасом в 2 клетки): озеру туда нельзя.</summary>
    bool NearHill(int x, int y)
    {
        if (!hasHill) return false;
        int reach = HillOuter(hillTop16) + 2;
        return MapData.Dist2(x, y, hillX, hillY) <= reach * reach;
    }

    /// <summary>Вершина ровная (весь круг радиуса top и выступы от шума), склон — плавная ступень до окрестной земли.</summary>
    void RaiseHill(bool[] land)
    {
        var bulge = Noise.Field(rng, n, [7], [1]);
        if (!hasHill) return;
        int slope16 = HillSlopeCells * 16, outer = HillOuter(hillTop16);
        for (int y = Math.Max(0, hillY - outer); y <= Math.Min(n - 1, hillY + outer); y++)
            for (int x = Math.Max(0, hillX - outer); x <= Math.Min(n - 1, hillX + outer); x++)
            {
                int i = y * n + x;
                if (!land[i] || !StartSide(x, y)) continue;
                // выступы края: радиус сжимается до 4/5, вершина только растёт
                int r16 = (int)(Noise.Sqrt(256L * MapData.Dist2(x, y, hillX, hillY)) * (long)Noise.One / (Noise.One + Math.Max(0, bulge[i] - 512) / 2));
                if (r16 >= hillTop16 + slope16) continue;
                hillR16[i] = r16;
                int lift = r16 <= hillTop16 ? hillCm : hillCm * Noise.Ramp(hillTop16 + slope16 - r16, 0, slope16) / Noise.One;
                // к воде — не круче BluffCm на клетку, у самой воды (8 соседей) — как берег
                int bluff = BankCm + CliffCm + (int)Math.Min(Far, (long)BluffCm * Math.Max(0, waterDist[i] - 7) / 5);
                height[i] = Math.Max(height[i], Math.Min(lift, bluff));
            }
    }

    bool OnHillTop(int i) => hillR16[i] <= hillTop16;

    void Slopes(bool[] land)
    {
        for (int y = 0; y < n; y++)
            for (int x = 0; x < n; x++)
            {
                int i = y * n + x, most = 0;
                if (!land[i]) continue;
                for (int dy = -1; dy <= 1; dy++)
                    for (int dx = -1; dx <= 1; dx++)
                    {
                        int ax = x + dx, ay = y + dy;
                        if ((uint)ax >= (uint)n || (uint)ay >= (uint)n || !land[ay * n + ax]) continue;
                        most = Math.Max(most, Math.Abs(height[ay * n + ax] - height[i]));
                    }
                slope[i] = most;
            }
    }

    /// <summary>Влага 0…1023: у воды сыро, в низинах сыро, плюс пятна шума.</summary>
    void Moisture()
    {
        var wet = Noise.Field(rng, n, [36, 14], [2, 1]);
        for (int i = 0; i < moist.Length; i++)
        {
            if (water[i]) { moist[i] = 1023; continue; }
            int nearWater = Noise.One - Noise.Ramp(waterDist[i], 0, 50);
            int low = Noise.One - Noise.Ramp(height[i], 0, 800);
            moist[i] = Math.Min(1023, (nearWater * 2 + wet[i] * 2 + low) / 5);
        }
    }

    /// <summary>Виды земли правилами по порядку (шаг 4): вода, песок, болото, камень, пашенная земля, луг, лес.</summary>
    void Lands()
    {
        var kind = Map.LandLayer;
        for (int i = 0; i < kind.Length; i++) kind[i] = (byte)(water[i] ? Land.Water : Land.Meadow);
        MarkSand(kind);
        MarkBog(kind);
        MarkStone(kind);
        MarkWoods(kind);
        MarkFields(kind);
        Despeck(kind);
        Despeck(kind);
        ClearStart(kind);
        for (int i = 0; i < kind.Length; i++)
            Map.Fertility[i] = (short)(kind[i] == (byte)Land.Arable ? fertility[i] : 0);
    }

    static List<int> Cells(byte[] kind, Func<int, bool> fits)
    {
        var cells = new List<int>();
        for (int i = 0; i < kind.Length; i++)
            if (kind[i] == (byte)Land.Meadow && fits(i)) cells.Add(i);
        return cells;
    }

    /// <summary>Песок у берегов полосой 0–2 клетки по шуму: где-то пляж, где-то трава до воды.</summary>
    void MarkSand(byte[] kind)
    {
        var width = Noise.Field(rng, n, [16, 7], [2, 1]);
        foreach (int i in Cells(kind, c => height[c] <= SandMaxCm && !OnHillTop(c)))
        {
            int w = width[i] < 430 ? 0 : width[i] < 650 ? 1 : 2;
            if (w > 0 && waterDist[i] <= 7 * w) kind[i] = (byte)Land.Sand;
        }
    }

    /// <summary>Болото — в сырых низинах, не ближе 12 клеток к старту и не на холме; пятна без крапинок. Просторно — не в круге (<see cref="Crowds"/>).</summary>
    void MarkBog(byte[] kind)
    {
        var spots = Noise.Field(rng, n, [30, 12], [2, 1]);
        int far2 = BogFromStart * BogFromStart;
        var cells = Cells(kind, c => Dist2Start(c) >= far2 && hillR16[c] == int.MaxValue && height[c] <= BogMaxCm && !Crowds(c));
        var score = new int[n * n];
        foreach (int i in cells) score[i] = (spots[i] * 3 + moist[i]) / 4;
        Pick(kind, cells, score, BogPermille, 1023, Land.Bog, 6);
    }

    /// <summary>Камень — на высоком и крутом, пятнами; не на поляне старта и не на вершине холма.</summary>
    void MarkStone(byte[] kind)
    {
        var rock = Noise.Field(rng, n, [11, 5], [2, 1]);
        int clear2 = clearCells * clearCells;
        var cells = Cells(kind, c => Dist2Start(c) > clear2 && !OnHillTop(c));
        var score = new int[n * n];
        foreach (int i in cells) score[i] = (rock[i] * 2 + Math.Min(1023, height[i] * Noise.One / 1300)) / 3 + Math.Min(slope[i], 200);
        Pick(kind, cells, score, StonePermille, 1300, Land.Stone, 4);
    }

    /// <summary>Лес по шуму; у старта лес реже — опушка поляны своя, а не по циркулю.</summary>
    void MarkWoods(byte[] kind)
    {
        var wood = Noise.Field(rng, n, [40, 16, 7], [4, 2, 1]);
        int near = clearCells * clearCells, far = (clearCells + 7) * (clearCells + 7);
        var cells = Cells(kind, _ => true);
        var score = new int[n * n];
        foreach (int i in cells)
            score[i] = Math.Max(0, wood[i] - 450 * (Noise.One - Noise.Ramp(Dist2Start(i), near, far)) / Noise.One);
        Pick(kind, cells, score, ForestPermille, 1023, Land.Forest, 6, smooth: 2);
    }

    /// <summary>
    /// Пашенная земля — среди открытой: хорошая почва, ровно, не мокро; у старта и у реки — чаще и плодороднее.
    /// Плодородие — от lo до hi из map.json (механика 3.3).
    /// </summary>
    void MarkFields(byte[] kind)
    {
        var soil = Noise.Field(rng, n, [28, 11], [2, 1]);
        var rich = Noise.Field(rng, n, [22, 9], [2, 1]);
        int r = b.Map.Honest.Radius.Value.Whole32;
        long lo = b.Map.Land.Fertility.LoValue.Raw, hi = b.Map.Land.Fertility.HiValue.Raw;
        var cells = Cells(kind, _ => true);
        var score = new int[n * n];
        // плодородие — у всех клеток: сглаживание потом может сделать пашней соседнюю клетку
        for (int i = 0; i < kind.Length; i++)
        {
            int home = Noise.One - Noise.Ramp(Dist2Start(i), r * r * 2 / 5, r * r * 6 / 5);
            int silt = Noise.One - Noise.Ramp(waterDist[i], 0, 40);
            int penalty = (slope[i] > 60 ? 200 : 0) + (moist[i] > 800 ? 150 : 0);
            score[i] = Math.Clamp(soil[i] + 260 * home / Noise.One + 100 * silt / Noise.One - penalty, 0, 1500);
            int f = Math.Clamp(rich[i] + 150 * home / Noise.One + 120 * silt / Noise.One, 0, 1023);
            fertility[i] = (int)(lo + (hi - lo) * f / 1023);
        }
        Pick(kind, cells, score, ArablePermille, 1500, Land.Arable, 4);
    }

    /// <summary>Отметить долю клеток с наибольшим score видом what; сгладить большинством и убрать мелкие пятна и дыры.</summary>
    void Pick(byte[] kind, List<int> cells, int[] score, int permille, int max, Land what, int minSpot, int smooth = 1)
    {
        int t = Grid.Threshold(score, cells, permille, max);
        var mask = new bool[n * n];
        var allowed = new bool[n * n];
        foreach (int i in cells)
        {
            allowed[i] = true;
            mask[i] = score[i] >= t;
        }
        for (int s = 0; s < smooth; s++) Grid.Majority(n, mask, allowed);
        Grid.Despeckle(n, mask, allowed, minSpot);
        foreach (int i in cells)
            if (mask[i]) kind[i] = (byte)what;
    }

    /// <summary>Одиночная клетка без соседей своего вида (по стороне) берёт вид, которого вокруг больше всего.</summary>
    void Despeck(byte[] kind)
    {
        var was = (byte[])kind.Clone();
        var votes = new int[8];
        for (int i = 0; i < kind.Length; i++)
        {
            if (was[i] == (byte)Land.Water || SameSide(was, i)) continue;
            Array.Clear(votes);
            int x = i % n, y = i / n;
            for (int dy = -1; dy <= 1; dy++)
                for (int dx = -1; dx <= 1; dx++)
                {
                    int ax = x + dx, ay = y + dy;
                    if ((dx | dy) == 0 || (uint)ax >= (uint)n || (uint)ay >= (uint)n) continue;
                    byte k = was[ay * n + ax];
                    if (k != (byte)Land.Water) votes[k]++;
                }
            int best = was[i];
            for (int k = 0; k < votes.Length; k++)
                if (votes[k] > votes[best]) best = k;
            kind[i] = (byte)best;
        }
    }

    bool SameSide(byte[] kind, int i)
    {
        for (int k = 0; k < 4; k++)
        {
            int j = Grid.Side(n, i, k);
            if (j >= 0 && kind[j] == kind[i]) return true;
        }
        return false;
    }

    /// <summary>Поляна старта (3.6) — без леса; площадка — под стройку; болота нет ближе 12 клеток.</summary>
    void ClearStart(byte[] kind)
    {
        int clear2 = clearCells * clearCells, pad2 = StartPadCells * StartPadCells, bog2 = BogFromStart * BogFromStart;
        for (int i = 0; i < kind.Length; i++)
        {
            int d2 = Dist2Start(i);
            var k = (Land)kind[i];
            bool unfit = (d2 <= pad2 && k is Land.Stone or Land.Bog or Land.Forest)
                || (d2 <= clear2 && k is Land.Forest or Land.Stone)
                || (d2 < bog2 && k == Land.Bog);
            if (unfit) kind[i] = (byte)Land.Meadow;
        }
    }
}
