using Votchina.Core;
using Votchina.Core.Maps;
using Votchina.Core.Sim;

namespace Votchina.Tests;

/// <summary>
/// Встречные по проверке core/physics 30.11 (механика 13.5, физика §16): никто не стоит вечно, сквозь не проходят, новый
/// путь снимает уступку, сторона — с обеих рук, где расходятся свободно, шаг в обочину не топчет мостовую. Таблицы, карта
/// и помощники — в MeetTests.cs.
/// </summary>
public static partial class MeetTests
{
    /// <summary>Все трое дошли до своих клеток за limit тиков; события — с тиком.</summary>
    static (bool Arrived, List<(long Tick, GameEvent E)> Events) Walk3(Game g, int limit, params (Resident R, int ToX)[] who)
    {
        var events = new List<(long, GameEvent)>();
        for (int t = 0; t < limit && who.Any(w => (w.R.X, w.R.Y) != (w.ToX, Row)); t++)
        {
            long tick = g.W.Tick;
            g.Tick();
            foreach (var e in g.DrainEvents()) events.Add((tick, e));
        }
        return (who.All(w => (w.R.X, w.R.Y) == (w.ToX, Row)), events);
    }

    [Probe("встречные: никто не стоит вечно")]
    [Test("13.5")]
    public static void Two_yielders_face_to_face_do_not_wait_for_each_other()
    {
        // проверка core/physics 30.11: E и A идут на восток гуськом (E — клеткой позади), B — навстречу; номера E < B < A.
        // A уступает B; E входит в клетку A и встречает B — B уступает E. A и B стоят лицом к лицу, оба в обочине, и прежде
        // ждали друг друга вечно. Уступивший — не встречный: мимо него проходят, его не ждут
        var g = Trail(60);
        var (e, b, a) = (g.W.Residents[0], g.W.Residents[1], g.W.Residents[2]);
        Assert.True(e.Id < b.Id && b.Id < a.Id, "номера E < B < A");
        (e.X, e.Y) = (2, Row);
        (a.X, a.Y) = (3, Row);
        (b.X, b.Y) = (19, Row);
        Assert.True(g.Submit($"cheat walk {a.Id} 21 {Row}").Ok, "A");
        Assert.True(g.Submit($"cheat walk {e.Id} 21 {Row}").Ok, "E");
        Assert.True(g.Submit($"cheat walk {b.Id} 1 {Row}").Ok, "B");
        var (arrived, events) = Walk3(g, 3000, (a, 21), (e, 21), (b, 1));
        string all = string.Join("; ", events.Select(x => $"{x.Tick} {x.E}"));
        Assert.True(arrived, $"все трое дошли: A ({a.X}, {a.Y}) стоит ещё {a.Hold}, B ({b.X}, {b.Y}) — {b.Hold}, E ({e.X}, {e.Y}); {all}");
        var y = events.Where(x => x.E.Kind == "уступил").Select(x => (x.E.Id, x.E.Other)).ToList();
        Assert.True(y.Contains((a.Id, b.Id)) && y.Contains((b.Id, e.Id)), "тот самый случай: A уступил B, потом B уступил E — " + all);
        ForecastsCameTrue(events);
    }

    [Test("13.5")]
    public static void A_crowd_on_a_real_map_all_arrive()
    {
        // проверка core/physics 30.11: толпа на карте 128 (зерно 7) с тропами старта — прежде четверть идущих вставала навечно.
        // 250 идущих в квадрате 45 × 45 у старта, цели — там же (при 80 и 150 старое правило ещё не вставало, при 250 стояли
        // четверо); предел тиков — с запасом на обходы и встречи
        var g = Game.New(T, new Settings(7, 128, Season.Summer));
        var map = g.W.Map;
        var proto = g.W.Residents[0];
        ulong seed = 99;
        int Next(int n)
        {
            seed = seed * 6364136223846793005UL + 1442695040888963407UL;
            return (int)((seed >> 33) % (ulong)n);
        }
        (int X, int Y) Pick() => (Math.Clamp(map.StartX - 22 + Next(45), 0, map.Size - 1), Math.Clamp(map.StartY - 22 + Next(45), 0, map.Size - 1));
        var walkers = new List<(Resident R, int X, int Y)>();
        int id = 100_000;
        for (int tries = 0; walkers.Count < 250 && tries < 1000; tries++)
        {
            var (x, y) = Pick();
            var r = new Resident { Id = id++, Settlement = proto.Settlement, Role = proto.Role, X = x, Y = y };
            g.W.Residents.Add(r);
            var (tx, ty) = Pick();
            if ((tx, ty) != (x, y) && g.Submit($"cheat walk {r.Id} {tx} {ty}").Ok) walkers.Add((r, tx, ty));
            else g.W.Residents.Remove(r);
        }
        Assert.Equal(250, walkers.Count, "250 идущих");
        int yields = 0;
        for (int t = 0; t < 9000 && walkers.Any(w => (w.R.X, w.R.Y) != (w.X, w.Y)); t++)
        {
            g.Tick();
            yields += g.DrainEvents().Count(e => e.Kind == "уступил");
        }
        var stuck = walkers.Where(w => (w.R.X, w.R.Y) != (w.X, w.Y)).ToList();
        Assert.True(yields > 0, "встречи были — проверка не пустая");
        Assert.Equal(0, stuck.Count, $"дошли все: стоят {string.Join(", ", stuck.Take(8).Select(w => $"№{w.R.Id} в ({w.R.X}, {w.R.Y}), уступка {w.R.Hold}"))}");
    }

    [Test("вопрос 9")]
    public static void New_path_while_yielding_drops_the_yield_and_the_save_loads()
    {
        // проверка core/physics 30.11: уступающему дали новый путь, а он пустой (послали на свою же клетку) — уступка
        // оставалась без пути, и сохранение не грузилось. Новый путь — новый ход: уступка снимается
        foreach (var (what, toX) in new[] { ("на свою же клетку — путь пустой", -1), ("назад, на восток", 22) })
        {
            var g = Trail(60);
            var (a, b) = Pair(g, 2, 19);
            Assert.True(g.Submit($"cheat walk {a.Id} 19 {Row}").Ok, "первый");
            Assert.True(g.Submit($"cheat walk {b.Id} 2 {Row}").Ok, "второй");
            for (int t = 0; t < 3000 && b.Hold == 0; t++) g.Tick();
            Assert.True(b.Hold > 1, what + ": второй уступает");
            Assert.True(g.Submit($"cheat walk {b.Id} {(toX < 0 ? b.X : toX)} {Row}").Ok, what);
            g.Tick();
            Assert.Equal(0, b.Hold, what + ": новый путь снял уступку");
            Game loaded;
            try { loaded = Game.Load(T, g.Save()); }
            catch (SaveException e) { throw new AssertException($"{what}: сохранение не грузится — «{e.Message}»"); }
            Assert.Equal(g.Hash(), loaded.Hash(), what + ": и это та же игра");
        }
    }

    /// <summary>Ряд y (x 0–31): деревья.</summary>
    static Action<MapData> Trees(int y) => m =>
    {
        for (int x = 0; x < 32; x++) m.TreeLayer[m.Index(x, y)] = (byte)TreeKind.Birch;
    };

    /// <summary>Ряд y (x 0–31): вода.</summary>
    static Action<MapData> Water(int y) => m =>
    {
        for (int x = 0; x < 32; x++) m.LandLayer[m.Index(x, y)] = (byte)Land.Water;
    };

    /// <summary>Стена — постройка на клетках ряда y (x 1–22): по ним не встать.</summary>
    static void Wall(Game g, int y)
    {
        int cell = g.CellCm;
        var shape = new Footprint(12 * cell + cell / 2, y * cell + cell / 2, 0, 1, 1);
        int[] cells = [.. Enumerable.Range(1, 22).Select(x => g.W.Map.Index(x, y))];
        g.W.Buildings.Add(new MapBuilding
        {
            Id = 9000, Settlement = 1, Type = "palisade", Shape = shape, Cells = cells, Support = cells,
            BaseCm = TestWorld.MidCm(g.W.Map, cells), Entry = (12, y - 1),
        });
    }

    [Test("13.5")]
    public static void Two_coming_in_step_both_meet_and_nobody_passes_through()
    {
        // навстречу первому идут двое в одной клетке, в ногу. Прежде встреча решалась только с первым из них, а сквозь
        // второго первый проходил без встречи (физика, §16): теперь встреча с каждым — на узкой оба уступают, на широкой
        // оба проходят плечом; все доходят
        foreach (var (passes, kind) in new[] { (60, "уступил"), (WideTrail, "встреча плечом") })
        {
            var g = Trail(passes);
            var (a, b) = Pair(g, 2, 19);
            var c = g.W.Residents[2];
            (c.X, c.Y) = (19, Row);
            Assert.True(b.Id < c.Id, "третий — с большим номером");
            Assert.True(g.Submit($"cheat walk {a.Id} 21 {Row}").Ok, "первый");
            Assert.True(g.Submit($"cheat walk {b.Id} 1 {Row}").Ok, "второй");
            Assert.True(g.Submit($"cheat walk {c.Id} 1 {Row}").Ok, "третий — в ногу со вторым");
            var (arrived, events) = Walk3(g, 3000, (a, 21), (b, 1), (c, 1));
            string all = string.Join("; ", events.Select(x => $"{x.Tick} {x.E}"));
            Assert.True(arrived, kind + ": все дошли — " + all);
            var y = events.Where(x => x.E.Kind == kind).ToList();
            Assert.Equal(2, y.Count, kind + ": встреча с каждым из двоих — " + all);
            Assert.Equal((b.Id, a.Id, c.Id, a.Id), (y[0].E.Id, y[0].E.Other, y[1].E.Id, y[1].E.Other), kind + ": второй и третий — с первым");
            Assert.Equal(y[0].Tick, y[1].Tick, kind + ": в один тик — встреча одна на троих");
            Assert.Equal(1, events.Select(x => x.E.Kind).Where(k => k is "уступил" or "встреча плечом").Distinct().Count(), kind + ": и только так — " + all);
            ForecastsCameTrue(events);
        }
    }

    [Test("13.5")]
    public static void Side_checks_both_hands_and_stands_in_place_when_both_are_closed()
    {
        // второй идёт на запад: справа от него север (ряд 9), слева — юг (ряд 11). Прежде «влево» шло без проверки левой
        // стороны — в воду; дерево и постройку справа не проверял ни один тест (выжили порчи M8 и M9 проверки 30.11)
        foreach (var (what, edit, wall, side) in new (string, Action<MapData>?, int, string)[]
        {
            ("дерево справа", Trees(Row - 1), 0, "влево"),
            ("постройка справа", null, Row - 1, "влево"),
            ("вода с обеих сторон", m => { Water(Row - 1)(m); Water(Row + 1)(m); }, 0, "на месте"),
            ("дерево справа, вода слева", m => { Trees(Row - 1)(m); Water(Row + 1)(m); }, 0, "на месте"),
            ("вода справа, постройка слева", Water(Row - 1), Row + 1, "на месте"),
        })
        {
            var g = Trail(60, edit: edit);
            if (wall != 0) Wall(g, wall);
            var (a, b) = Pair(g, 2, 19);
            var run = Go(g, a, 19, b, 2);
            var y = Of(run, "уступил");
            Assert.Equal(1, y.Count, what + ": одна уступка — " + string.Join("; ", run.Events.Select(x => $"{x.Tick} {x.E}")));
            Assert.Equal(b.Id, y[0].E.Id, what + ": уступает второй");
            Assert.Equal(side, y[0].E.Text, what);
            Assert.True(run.ArriveA > 0 && run.ArriveB > 0, what + ": оба дошли");
        }
    }

    [Probe("встречные: свободно")]
    [Test("13.5")]
    public static void Road_paving_square_ice_and_meadow_let_them_pass_freely()
    {
        // механика 13.5 (выбор 01.12): на земляной дороге, мостовой, площади, льду и вне сети расходятся свободно — без уступки
        // и без события «встреча». Прежде мостовая, площадь, лёд и луг были «узкими» (проверка core/physics 30.11)
        static Action<MapData> Lay(Surface s) => m =>
        {
            for (int x = 1; x <= 22; x++) m.SurfaceLayer[m.Index(x, Row)] = (byte)s;
        };
        foreach (var (what, make) in new (string, Func<Game>)[]
        {
            ("луг без тропы", () => Trail(0)),
            ("земляная дорога", () => Trail(400)),
            ("мостовая", () => Trail(0, edit: Lay(Surface.Paved))),
            ("площадь", () => Trail(0, edit: Lay(Surface.Square))),
            ("лёд", () => Trail(0, edit: Water(Row), season: Season.Winter)),
        })
        {
            var alone = make();
            var (a0, b0) = Pair(alone, 2, 19);
            int soloA = Go(alone, a0, 19, b0, -1).ArriveA;
            var alone2 = make();
            var (a1, b1) = Pair(alone2, 2, 19);
            int soloB = Go(alone2, a1, -1, b1, 2).ArriveB;
            var g = make();
            var (a, b) = Pair(g, 2, 19);
            var run = Go(g, a, 19, b, 2);
            string all = string.Join("; ", run.Events.Select(x => $"{x.Tick} {x.E}"));
            Assert.True(soloA > 0 && soloB > 0, what + ": в одиночку оба доходят");
            Assert.Equal((soloA, soloB), (run.ArriveA, run.ArriveB), what + ": никто не ждёт — " + all);
            Assert.Equal(0, run.Events.Count(x => x.E.Kind is "уступил" or "встреча плечом" or "встреча скоро"), what + ": и события «встреча» нет — " + all);
        }
    }

    /// <summary>Двое на стыке клеток 10 и 11 лицом к лицу, первый идёт на восток; события до первой уступки, не дольше 200 тиков.</summary>
    static List<GameEvent> FaceToFace(Game g)
    {
        var (a, b) = Pair(g, 10, 11);
        Assert.True(g.Submit($"cheat walk {a.Id} 19 {Row}").Ok, "первый");
        Assert.True(g.Submit($"cheat walk {b.Id} 2 {Row}").Ok, "второй");
        var events = new List<GameEvent>();
        for (int t = 0; t < 200 && (a.X, a.Y) != (19, Row); t++)
        {
            g.Tick();
            events.AddRange(g.DrainEvents());
        }
        return events;
    }

    [Probe("встречные: тело в клетке")]
    [Test("13.5")]
    public static void A_trunk_stone_or_clay_in_either_cell_makes_the_meeting_narrow()
    {
        // механика 13.5 (решение геймдизайнера 02.12): тело в клетке, по которой ходят, — ствол, камень, глина — оставляет
        // рядом проход 0,8 м; встреча там всегда «узко», при любой тропе, хоть тело и в одной из двух клеток стыка. Прежде
        // дерево на лугу было «свободно», а широкая тропа под деревом — «плечом»
        static Action<MapData> Put(int x, Action<MapData, int> put) => m => put(m, m.Index(x, Row));
        static void Tree(MapData m, int i) => m.TreeLayer[i] = (byte)TreeKind.Birch;
        static void Stone(MapData m, int i) => m.ItemLayer[i] = (byte)Item.StoneDeposit;
        static void Clay(MapData m, int i) => m.ItemLayer[i] = (byte)Item.Clay;
        foreach (var (what, make) in new (string, Func<Game>)[]
        {
            ("луг, дерево в клетке первого", () => Trail(0, edit: Put(10, Tree))),
            ("луг, дерево в клетке второго", () => Trail(0, edit: Put(11, Tree))),
            ("широкая тропа, дерево", () => Trail(WideTrail, edit: Put(11, Tree))),
            ("луг, камень", () => Trail(0, edit: Put(10, Stone))),
            ("луг, глина", () => Trail(0, edit: Put(11, Clay))),
        })
        {
            var events = FaceToFace(make());
            string all = string.Join("; ", events);
            Assert.Equal(1, events.Count(e => e.Kind == "уступил"), what + ": узко — одна уступка: " + all);
            Assert.Equal(0, events.Count(e => e.Kind == "встреча плечом"), what + ": не плечом: " + all);
        }
        // не тело: грибное место, ягодник, пепелище — на лугу по-прежнему свободно, и ровный луг тоже
        foreach (var item in new[] { Item.None, Item.Mushrooms, Item.Berries, Item.AshSite })
        {
            var events = FaceToFace(Trail(0, edit: Put(11, (m, i) => m.ItemLayer[i] = (byte)item)));
            Assert.Equal(0, events.Count(e => e.Kind is "уступил" or "встреча плечом"), $"{item}: свободно — " + string.Join("; ", events));
        }
    }

    [Test("13.5")]
    public static void At_the_mouth_of_a_narrow_trail_they_yield_and_paving_takes_no_wear()
    {
        // узкая тропа x 1–10, за ней мостовая или луг x 11–22; двое — на стыке, лицом к лицу. Встретились в устье тропы —
        // узко, кто бы ни шагнул первым; уступает больший номер, и шаг в обочину топчет только тропу: мостовую не топчут
        // (14.7; проверка core/physics 30.11). С луга в тропу шаг короче, чем с тропы на луг, — первым шагает тот, кто на лугу
        static Action<MapData> Paved() => m =>
        {
            for (int x = 11; x <= 22; x++) m.SurfaceLayer[m.Index(x, Row)] = (byte)Surface.Paved;
        };
        foreach (var (ax, bx, onTrail, paved) in new[] { (10, 11, false, true), (11, 10, true, true), (11, 10, true, false) })
        {
            var g = paved ? Trail(60, edit: Paved()) : Trail(60, toX: 10);
            Assert.Equal(paved ? Surface.Paved : Surface.Grass, (Surface)g.W.Map.SurfaceLayer[g.W.Map.Index(11, Row)], "за устьем тропы");
            var (a, b) = Pair(g, ax, bx);
            int at = g.W.Map.Index(bx, Row);
            int before = g.W.Map.Wear[at];
            Assert.True(g.Submit($"cheat walk {a.Id} {(ax < bx ? 19 : 2)} {Row}").Ok, "первый");
            Assert.True(g.Submit($"cheat walk {b.Id} {(ax < bx ? 2 : 19)} {Row}").Ok, "второй");
            var events = new List<GameEvent>();
            for (int t = 0; t < 200 && events.All(e => e.Kind != "уступил"); t++)
            {
                g.Tick();
                events.AddRange(g.DrainEvents());
            }
            var y = events.Where(e => e.Kind == "уступил").ToList();
            string where = (onTrail ? "уступающий на тропе" : "уступающий на мостовой") + (paved ? "" : ", второй — с луга");
            Assert.Equal(1, y.Count, where + ": узко — уступка: " + string.Join("; ", events));
            Assert.Equal((b.Id, bx), (y[0].Id, y[0].X), where + ": уступает второй, в своей клетке");
            int tread = onTrail && (a.X, a.Y) == (bx, Row) ? 1000 : 0; // первый в тот же тик вошёл в клетку уступившего — его шаг
            Assert.Equal(onTrail ? before + 1000 + tread : 0, g.W.Map.Wear[at], where + (onTrail ? ": тропе +1 проход за обочину" : ": мостовую не топчут"));
        }
    }
}
