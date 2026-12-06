using System.Text.Json.Nodes;
using Votchina.Core;
using Votchina.Core.Balance;
using Votchina.Core.Maps;
using Votchina.Core.Sim;

namespace Votchina.Tests;

/// <summary>
/// Ручная карта для тестов мира: правила проверяются на известной земле, а не на удаче генератора.
/// 32×32, луг; озеро с рыбой в левом верхнем углу (0–5, 0–5); ельник справа (x 20–31); болото слева внизу (0–3, 26–31);
/// камень внизу (8–10, 28–31); одинокая сосна у старта (13, 20); старт в (16, 16).
/// </summary>
public static class TestWorld
{
    /// <summary>Настоящие таблицы — только чистые: .Ok, а не .Data (данные с ошибками тесты мира не берут).</summary>
    public static BalanceData B { get; } = Load();

    static BalanceData Load()
    {
        var r = BalanceLoader.LoadDir(Repo.Balance);
        return r.Ok ? r.Data! : throw new InvalidOperationException("таблицы не загрузились: " + string.Join("; ", r.Errors.Select(e => $"{e.File} {e.Path}: {e.Text}")));
    }

    /// <summary>
    /// Настоящие таблицы без куч стройки в обводах (Building.Outline, куски pile). Кучи клеток не занимают, ходов не закрывают
    /// и входа не двигают — с ними и без них у постройки те же клетки, ходы и вход (OutlineTests); они только просят сушу под
    /// собой (14.9). На этих таблицах — сценарии с картой впритык к воде, где куча брёвен слева от входа легла бы в воду: так
    /// они проверяют своё правило, а не место кучи. Кучи держат OutlineTests, RockTests и место под город (MapTownTests).
    /// </summary>
    public static BalanceData NoPiles { get; } = Patched("buildings", root =>
    {
        foreach (var b in root["buildings"]!.AsArray())
            if (b!["outline"] is JsonArray parts)
                foreach (var pile in parts.Where(q => q!["pile"] is not null).ToList()) parts.Remove(pile);
    });

    /// <summary>
    /// Таблицы с прежней полосой: gap 3 м — по 1,5 м со всех сторон, без front_margin, side_margin, сдвига двери и обводов у
    /// всех построек; размеры — как в таблицах. На них — тесты мест и входов, чьи клетки посчитаны до полос 14.9, сдвига двери 14.5 и
    /// размеров по физике: числа — прикидка геймдизайнера и будут двигаться, а эти тесты держат правила, а не числа. Полосы и
    /// сдвиг держат DoorTests, обвод и опору — SupportTests и OutlineTests на своих таблицах.
    /// </summary>
    public static BalanceData Gap3 { get; } = Patched("buildings", root =>
    {
        var c = root["construction"]!.AsObject();
        c.Remove("front_margin");
        c.Remove("side_margin");
        c["gap"] = new JsonObject { ["name"] = "прежний зазор", ["v"] = 3, ["unit"] = "м", ["st"] = "прикидка" };
        Plain(root);
    });

    /// <summary>Постройки без чисел физики: без сдвига двери, обвода и конька. Размеры — как в таблицах (амбар 3×4 с 02.12).</summary>
    public static void Plain(JsonNode buildingsRoot)
    {
        ArgumentNullException.ThrowIfNull(buildingsRoot);
        foreach (var b in buildingsRoot["buildings"]!.AsArray())
        {
            var o = b!.AsObject();
            o.Remove("door_offset");
            o.Remove("outline");
            o.Remove("ridge");
        }
    }

    /// <summary>Настоящие таблицы с правкой одного файла; не загрузились — исключение с ошибками.</summary>
    /// <summary>
    /// Карта без троп (правка map.json): снять раздел tracks, а с ним и meet — встречным нужен tracks, без него таблицы не
    /// грузятся (LoadChecks.Meet). Одно место на все тесты «без троп».
    /// </summary>
    public static void NoTracks(JsonNode mapRoot)
    {
        ArgumentNullException.ThrowIfNull(mapRoot);
        var o = mapRoot.AsObject();
        o.Remove("tracks");
        o.Remove("meet");
    }

    public static BalanceData Patched(string file, Action<JsonNode> patch)
    {
        var r = BalanceLoader.Load(n =>
        {
            string text = Repo.ReadBalance(n);
            if (n != file) return text;
            var root = JsonNode.Parse(text)!;
            patch(root);
            return root.ToJsonString();
        });
        return r.Ok ? r.Data! : throw new InvalidOperationException("таблицы с правкой не загрузились: " + string.Join("; ", r.Errors.Select(e => $"{e.File} {e.Path}: {e.Text}")));
    }

    /// <summary>
    /// Основание постройки, которую тест сажает руками в обход закладки: середина высшей и низшей земли по клеткам, см. Закладка
    /// ядра считает его по кольцу вокруг обвода (Sites.Make); тестам, что сажают постройку мимо закладки и партию не сохраняют,
    /// хватает этого.
    /// </summary>
    public static int MidCm(MapData map, IEnumerable<int> cells)
    {
        int lo = int.MaxValue, hi = int.MinValue;
        foreach (int i in cells) (lo, hi) = (Math.Min(lo, map.Height[i]), Math.Max(hi, map.Height[i]));
        return lo > hi ? 0 : lo + (hi - lo) / 2;
    }

    public static MapData Map()
    {
        var m = new MapData(32) { StartX = 16, StartY = 16 };
        void Set(int x0, int y0, int x1, int y1, Land land, TreeKind tree = TreeKind.None, byte water = 0)
        {
            for (int y = y0; y <= y1; y++)
                for (int x = x0; x <= x1; x++)
                {
                    int i = m.Index(x, y);
                    m.LandLayer[i] = (byte)land;
                    m.TreeLayer[i] = (byte)tree;
                    m.Growth[i] = tree == TreeKind.None ? (byte)0 : (byte)100;
                    m.WaterLayer[i] = water;
                    m.Height[i] = land == Land.Water ? (short)-150 : (short)100;
                }
        }
        Set(0, 0, 31, 31, Land.Meadow);
        Set(0, 0, 5, 5, Land.Water, water: 1);
        m.Waters.Add(new WaterBody { Id = 1, River = false, Cells = 36, Fish = B.Map.Nature.FishStock.Value });
        Set(20, 0, 31, 31, Land.Forest, TreeKind.Spruce);
        Set(0, 26, 3, 31, Land.Bog);
        Set(8, 28, 10, 31, Land.Stone);
        Set(13, 20, 13, 20, Land.Meadow, TreeKind.Pine);
        return m;
    }

    /// <summary>Партия на ручной карте: таблицы — настоящие или свои (<see cref="Gap3"/>).</summary>
    public static Game New(Season season = Season.Summer, ulong seed = 1, BalanceData? b = null) =>
        Game.New(b ?? B, new Settings(seed, 32, season), Map());

    /// <summary>Команда стройки по клеткам: постройка без поворота, левый верхний угол — клетка (x, y); середина — в см.</summary>
    public static string Build(string type, int x, int y, int angle = 0)
    {
        var def = B.BuildingOrThrow(type);
        int cell = 300;
        string a = angle == 0 ? "" : $" {angle}";
        return $"build {type} {x * cell + def.Size[0] * cell / 2} {y * cell + def.Size[1] * cell / 2}{a}";
    }
}
