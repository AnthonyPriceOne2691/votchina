using Votchina.Core.Balance;
using Votchina.Core.Maps;

namespace Votchina.Core.Sim;

/// <summary>
/// Кусок обвода на карте (физика, §12, 14.9): повёрнутый прямоугольник. Середина — в см × 2 × One (у навеса амбара z −5,82…−0,59 м
/// середина приходится на полсантиметра), стороны W и H — полные, в см, вдоль осей постройки u и n.
/// </summary>
internal readonly record struct Box(long X2, long Y2, long W, long H, int Angle)
{
    public long Ux => Trig.Cos(Angle);
    public long Uy => Trig.Sin(Angle);
    public long Nx => -Trig.Sin(Angle);
    public long Ny => Trig.Cos(Angle);
}

/// <summary>
/// Обвод основания постройки (физика: всё стоит на опоре, проход впускает тело; заявка «размеры по физике», 30.11): куски из
/// buildings.json или, без поля, участок size; ходовые куски — только для опоры, кучи стройки — только для суши под ними
/// (<see cref="Piles"/>). Опора — участок (<see cref="Footprint.Touched"/>), а перед ним — клетки под
/// передней полосой обвода (<see cref="Front"/>); кольцо — клетки, чьи середины ближе клетки к обводу (земля окна под
/// обводом — между их высотами: Катмулл — Ром с зажимом); занятые — середина ближе 0,3 м к обводу или внутри; закрытые
/// ходы — отрезок между серединами соседних клеток ближе 0,3 м к обводу. Всё в целых.
/// </summary>
internal static class Outline
{
    /// <summary>Запас на тело, см (производство §16: радиус около 0,3 м).</summary>
    public const int BodyCm = 30;

    /// <summary>
    /// Непроходимые куски обвода постройки на карте — по ним занятые клетки, закрытые ходы и кольцо перепада; ходовые
    /// (<see cref="OutlinePart.Walk"/>) тело пропускают, кучи стройки (<see cref="OutlinePart.Pile"/>) в готовую постройку не
    /// входят. Без поля outline — один кусок, участок size.
    /// </summary>
    public static Box[] Boxes(Footprint f, Building def, int cell)
    {
        if (def.Outline is not { } parts) return [new Box(2L * f.Cx * Trig.One, 2L * f.Cy * Trig.One, (long)f.W * cell, (long)f.H * cell, f.Angle)];
        return [.. parts.Where(p => !p.Walk && !p.Pile).Select(p => Piece(f, p))];
    }

    /// <summary>
    /// Обвод готовой постройки на карте — непроходимые и ходовые куски, без куч (решение геймдизайнера 06.12): на клетку скалы
    /// они не заходят глубже 1 мм — ни стены с концами брёвен, ни свес ниже 1,8 м, ни крыльцо и вымостка. Без поля outline —
    /// участок size.
    /// </summary>
    public static Box[] Standing(Footprint f, Building def, int cell) =>
        def.Outline is not { } parts ? Boxes(f, def, cell) : [.. parts.Where(p => !p.Pile).Select(p => Piece(f, p))];

    /// <summary>
    /// Кучи стройки на карте (механика 14.9, выбор 02.12): брёвна и тёс лежат на земле, под ними — суша (<see cref="Sites"/>).
    /// Без поля outline или без куч — пусто.
    /// </summary>
    public static Box[] Piles(Footprint f, Building def) =>
        def.Outline is not { } parts ? [] : [.. parts.Where(p => p.Pile).Select(p => Piece(f, p))];

    static Box Piece(Footprint f, OutlinePart p) => Piece(f, Cm(p.X[0]), Cm(p.X[1]), Cm(p.Z[0]), Cm(p.Z[1]));

    /// <summary>
    /// Передняя полоса обвода (физика: всё стоит на опоре; решение геймдизайнера 02.12): куски обвода перед участком и в его
    /// ширину — и непроходимые, и ходовые: там на землю встают крыльцо, ступени, вымостка, изгородь, грядка, нижний венец, и
    /// под ними нужна суша. Концы брёвен и свесы сбоку, сзади и на передних углах, за шириной участка, опоры не требуют. Свес
    /// ниже 1,8 м — в обводе вместе со стенами: у нынешних построек он не выходит за первый ряд клеток перед стеной, где опора
    /// и так нужна; выйдет дальше — завести ему пометку «опоры не надо» (имя части у техарта — «свес кровли ниже 1,8 м»).
    /// Кучи стройки — не здесь: под ними суша везде, а не только перед участком (<see cref="Piles"/>).
    /// Без поля outline — пусто: обвод и есть участок.
    /// </summary>
    public static Box[] Front(Footprint f, Building def, int cell)
    {
        if (def.Outline is not { } parts) return [];
        long hw = (long)f.W * cell / 2, hh = (long)f.H * cell / 2;
        var list = new List<Box>();
        foreach (var p in parts.Where(q => !q.Pile))
        {
            long x0 = Math.Max(Cm(p.X[0]), -hw), x1 = Math.Min(Cm(p.X[1]), hw), z0 = Math.Max(Cm(p.Z[0]), hh), z1 = Cm(p.Z[1]);
            if (x0 < x1 && z0 < z1) list.Add(Piece(f, x0, x1, z0, z1));
        }
        return [.. list];
    }

    /// <summary>Кусок x0…x1, z0…z1 (см от середины участка, в осях постройки) на карте.</summary>
    static Box Piece(Footprint f, long x0, long x1, long z0, long z1)
    {
        var probe = new Box(0, 0, 0, 0, f.Angle);
        long mx = x0 + x1, mz = z0 + z1; // середина куска, удвоенные см
        return new Box(2L * f.Cx * Trig.One + mx * probe.Ux + mz * probe.Nx, 2L * f.Cy * Trig.One + mx * probe.Uy + mz * probe.Ny, x1 - x0, z1 - z0, f.Angle);
    }

    static long Cm(Fx metres) => (metres * 100L).Whole32;

    /// <summary>
    /// Клетки под кусками: кусок заходит в квадрат клетки глубже 1 мм (решение геймдизайнера 06.12: стык ровно по краю клетки —
    /// не в счёт, и доля миллиметра от округления синусов под углом — тоже); кусков нет — пусто.
    /// </summary>
    public static int[] Touched(MapData map, int cell, Box[] boxes) => boxes.Length == 0 ? [] : Near(map, cell, boxes, cell, closed: false, MmDeep);

    /// <summary>
    /// 1 мм в единицах разделяющих осей (удвоенные см × One): 0,2 × 65 536 = 13 107,2. Перекрытие тени глубже 1 мм — больше
    /// 13 107,2, а в целых — больше 13 107: так и сравниваем.
    /// </summary>
    const long MmDeep = Trig.One / 5;

    /// <summary>Кольцо: середина клетки ближе клетки (по осям карты, включительно) к обводу — по нему перепад и основание.</summary>
    public static int[] Ring(MapData map, int cell, Box[] boxes) => Near(map, cell, boxes, 2L * cell, closed: true, 0);

    /// <summary>
    /// Клетки, чей квадрат с удвоенной половиной стороны s (см) перекрывается с обводом: на каждой разделяющей оси тени заходят
    /// друг в друга больше чем на deep (единицы осей); closed — и касание в счёт.
    /// </summary>
    static int[] Near(MapData map, int cell, Box[] boxes, long s, bool closed, long deep)
    {
        var (x0, y0, x1, y1) = Bounds(map, cell, boxes, s);
        var list = new List<int>();
        for (int y = y0; y <= y1; y++)
            for (int x = x0; x <= x1; x++)
            {
                long px = (2L * x * cell + cell) * Trig.One, py = (2L * y * cell + cell) * Trig.One;
                foreach (var b in boxes)
                    if (Overlap(b, px, py, s, closed, deep))
                    {
                        list.Add(y * map.Size + x);
                        break;
                    }
            }
        return [.. list];
    }

    /// <summary>
    /// Квадрат с серединой (px, py) — см × 2 × One — и удвоенной половиной стороны s см и кусок b: разделяющие оси. Глубина
    /// захода прямоугольников — наименьшее перекрытие теней по четырём осям, поэтому deep вычитаем на каждой.
    /// </summary>
    static bool Overlap(Box b, long px, long py, long s, bool closed, long deep)
    {
        long ax = Math.Abs(b.Ux), ay = Math.Abs(b.Uy), bx = Math.Abs(b.Nx), by = Math.Abs(b.Ny);
        long dx = px - b.X2, dy = py - b.Y2;
        long rx = b.W * ax + b.H * bx + s * Trig.One - deep, ry = b.W * ay + b.H * by + s * Trig.One - deep;
        if (Apart(Math.Abs(dx), rx, closed) || Apart(Math.Abs(dy), ry, closed)) return false;
        // на осях куска: проекция × One, переводим разность в те же единицы делением на One
        long du = (dx * b.Ux + dy * b.Uy) / Trig.One, dn = (dx * b.Nx + dy * b.Ny) / Trig.One;
        return !Apart(Math.Abs(du), b.W * Trig.One + s * (ax + ay) - deep, closed) && !Apart(Math.Abs(dn), b.H * Trig.One + s * (bx + by) - deep, closed);
    }

    static bool Apart(long d, long r, bool closed) => closed ? d > r : d >= r;

    /// <summary>Клетки вокруг обвода, где искать: рамка кусков плюс s и клетка запаса, в пределах карты.</summary>
    static (int X0, int Y0, int X1, int Y1) Bounds(MapData map, int cell, Box[] boxes, long s)
    {
        long lo = long.MaxValue, hi = long.MinValue, top = long.MaxValue, bottom = long.MinValue;
        foreach (var b in boxes)
        {
            long rx = (b.W * Math.Abs(b.Ux) + b.H * Math.Abs(b.Nx)) / Trig.One + s, ry = (b.W * Math.Abs(b.Uy) + b.H * Math.Abs(b.Ny)) / Trig.One + s;
            long cx = b.X2 / Trig.One, cy = b.Y2 / Trig.One; // удвоенные см
            lo = Math.Min(lo, cx - rx);
            hi = Math.Max(hi, cx + rx);
            top = Math.Min(top, cy - ry);
            bottom = Math.Max(bottom, cy + ry);
        }
        long c2 = 2L * cell;
        return ((int)Math.Max(0, Footprint.FloorDiv(lo, c2) - 1), (int)Math.Max(0, Footprint.FloorDiv(top, c2) - 1),
            (int)Math.Min(map.Size - 1, Footprint.FloorDiv(hi, c2) + 1), (int)Math.Min(map.Size - 1, Footprint.FloorDiv(bottom, c2) + 1));
    }

    /// <summary>Середины клеток ближе BodyCm к обводу или внутри — заняты для ходьбы.</summary>
    public static int[] Blocked(MapData map, int cell, Box[] boxes)
    {
        var (x0, y0, x1, y1) = Bounds(map, cell, boxes, 2L * BodyCm);
        var list = new List<int>();
        for (int y = y0; y <= y1; y++)
            for (int x = x0; x <= x1; x++)
            {
                long px = 2L * x * cell + cell, py = 2L * y * cell + cell; // удвоенные см
                foreach (var b in boxes)
                    if (PointDist2(b, px, py) < 4L * BodyCm * BodyCm)
                    {
                        list.Add(y * map.Size + x);
                        break;
                    }
            }
        return [.. list];
    }

    /// <summary>Точка (px, py) в удвоенных см — в осях куска, удвоенные см.</summary>
    static (long U, long N) Local(Box b, long px, long py)
    {
        long dx = px * Trig.One - b.X2, dy = py * Trig.One - b.Y2;
        return (Footprint.FloorDiv(dx * b.Ux + dy * b.Uy, (long)Trig.One * Trig.One), Footprint.FloorDiv(dx * b.Nx + dy * b.Ny, (long)Trig.One * Trig.One));
    }

    /// <summary>Квадрат расстояния от точки до куска, удвоенные см²; внутри — 0.</summary>
    static long PointDist2(Box b, long px, long py)
    {
        var (u, n) = Local(b, px, py);
        long ou = Math.Max(0, Math.Abs(u) - b.W), on = Math.Max(0, Math.Abs(n) - b.H);
        return ou * ou + on * on;
    }

    /// <summary>
    /// Закрытые ходы: отрезок между серединами соседних открытых клеток ближе BodyCm к обводу. Код хода — клетка × 8 + номер
    /// соседа (<see cref="PathFinder.Dx"/>); закрыт в обе стороны. blocked — занятые клетки этой постройки по возрастанию.
    /// </summary>
    public static int[] Shut(MapData map, int cell, Box[] boxes, int[] blocked)
    {
        var (x0, y0, x1, y1) = Bounds(map, cell, boxes, 2L * BodyCm + 2L * cell);
        var list = new List<int>();
        int n = map.Size;
        for (int y = y0; y <= y1; y++)
            for (int x = x0; x <= x1; x++)
            {
                int c = y * n + x;
                if (Array.BinarySearch(blocked, c) >= 0) continue;
                for (int k = 0; k < 8; k++)
                {
                    int nx = x + PathFinder.Dx[k], ny = y + PathFinder.Dy[k];
                    if (!map.In(nx, ny) || Array.BinarySearch(blocked, ny * n + nx) >= 0 || ny * n + nx < c) continue; // пара — один раз
                    long px = 2L * x * cell + cell, py = 2L * y * cell + cell, qx = 2L * nx * cell + cell, qy = 2L * ny * cell + cell;
                    foreach (var b in boxes)
                        if (SegmentNear(b, px, py, qx, qy))
                        {
                            list.Add(c * 8 + k);
                            list.Add((ny * n + nx) * 8 + PathFinder.Back(k));
                            break;
                        }
                }
            }
        list.Sort();
        return [.. list];
    }

    /// <summary>Отрезок PQ (удвоенные см) проходит ближе BodyCm к куску: пересекает его или концы и углы ближе запаса.</summary>
    static bool SegmentNear(Box b, long px, long py, long qx, long qy)
    {
        var (pu, pn) = Local(b, px, py);
        var (qu, qn) = Local(b, qx, qy);
        long m2 = 4L * BodyCm * BodyCm;
        if (Crosses(pu, pn, qu, qn, b.W, b.H)) return true;
        if (BoxDist2(pu, pn, b.W, b.H) < m2 || BoxDist2(qu, qn, b.W, b.H) < m2) return true;
        foreach (var (cu, cn) in new[] { (-b.W, -b.H), (b.W, -b.H), (-b.W, b.H), (b.W, b.H) })
            if (SegDist2Below(pu, pn, qu, qn, cu, cn, m2)) return true;
        return false;
    }

    static long BoxDist2(long u, long n, long w, long h)
    {
        long ou = Math.Max(0, Math.Abs(u) - w), on = Math.Max(0, Math.Abs(n) - h);
        return ou * ou + on * on;
    }

    /// <summary>Отрезок пересекает прямоугольник [−w, w] × [−h, h]: тени на оси прямоугольника и на нормаль отрезка.</summary>
    static bool Crosses(long pu, long pn, long qu, long qn, long w, long h)
    {
        if (Math.Max(pu, qu) < -w || Math.Min(pu, qu) > w || Math.Max(pn, qn) < -h || Math.Min(pn, qn) > h) return false;
        long nu = -(qn - pn), nn = qu - pu; // нормаль отрезка
        long c = pu * nu + pn * nn, r = Math.Abs(nu) * w + Math.Abs(nn) * h;
        return Math.Abs(c) <= r;
    }

    /// <summary>Квадрат расстояния от точки V до отрезка PQ меньше m2 — в целых, без деления.</summary>
    static bool SegDist2Below(long pu, long pn, long qu, long qn, long vu, long vn, long m2)
    {
        long du = qu - pu, dn = qn - pn, len2 = du * du + dn * dn;
        long t = (vu - pu) * du + (vn - pn) * dn;
        if (t <= 0 || t >= len2) return false; // ближе всего конец — его проверили отдельно
        long cross = (vu - pu) * dn - (vn - pn) * du;
        return (Int128)cross * cross < (Int128)m2 * len2;
    }

    /// <summary>Самая низкая и самая высокая суша по клеткам, см; клеток нет — (0, 0).</summary>
    public static (int Lo, int Hi) Range(MapData map, int[] cells)
    {
        if (cells.Length == 0) return (0, 0);
        int lo = int.MaxValue, hi = int.MinValue;
        foreach (int i in cells)
        {
            int h = map.LandCm(i);
            lo = Math.Min(lo, h);
            hi = Math.Max(hi, h);
        }
        return (lo, hi);
    }
}
