using Votchina.Core.Balance;

namespace Votchina.Core.Maps;

/// <summary>Деревья, предметы и породы (разведка 04, приложение Г, шаги 4–5; механика 3.3, 3.7).</summary>
internal sealed partial class MapBuilder
{
    // Шансы предметов — на 10 000 клеток своего вида (прикидка вида; честность добирает починка).
    const int BeeOdds = 220;          // борть — в глубине леса, на дереве
    const int MushroomOdds = 250;     // грибы — в лесу
    const int BerryOdds = 400;        // ягоды — на опушке, с обеих сторон
    const int ClayShoreOdds = 300;    // глина — у берега
    const int ClaySlopeOdds = 150;    // и на склоне
    const int BogOdds = 800;          // руда или клюква — на болоте
    const int StoneOdds = 1200;       // камень для ломки — на каменистой земле
    const int HillStoneOdds = 500;    // и на крутом склоне холма
    const int SpeciesScoreMax = 2047;

    // Соль бросков по клеткам: у каждого правила свой бросок, правка одного не двигает другие.
    const long SaltTree = 1, SaltItem = 2, SaltBog = 3, SaltJitter = 4;

    int Roll(int i, long salt, int bound) => Hash.Roll(Hash.Key(key, i, salt), bound);

    /// <summary>Одно дерево на клетку леса (3.7: forest_density), взрослое — рост 100. Порода — в конце, после починки.</summary>
    void PlantTrees()
    {
        long density = b.Map.Land.ForestDensity.Value.Raw;
        for (int i = 0; i < Map.Cells; i++)
        {
            if (Map.LandLayer[i] != (byte)Land.Forest || Roll(i, SaltTree, 1000) >= density) continue;
            Map.TreeLayer[i] = (byte)TreeKind.Spruce;
            Map.Growth[i] = 100;
        }
    }

    /// <summary>
    /// Предметы, одно на клетку: ягоды и грибы в лесу и у опушек; на болоте — что даёт болото края;
    /// глина у берегов и склонов; камень для ломки на каменистой земле и холме; борти — на деревьях в глубине леса;
    /// старые пепелища — на лугу или песке вне поляны. На площадке старта предметов нет.
    /// </summary>
    void PlaceItems()
    {
        var clump = Noise.Field(rng, n, [9, 4], [2, 1]);
        var notWood = new bool[n * n];
        var wood = new bool[n * n];
        for (int i = 0; i < wood.Length; i++)
        {
            wood[i] = Map.LandLayer[i] == (byte)Land.Forest;
            notWood[i] = !wood[i];
        }
        var inWood = Grid.Distance(n, notWood);
        var toWood = Grid.Distance(n, wood);
        var bog = BogItems(region);
        int pad2 = StartPadCells * StartPadCells;
        for (int i = 0; i < Map.Cells; i++)
        {
            if (Dist2Start(i) <= pad2) continue;
            int roll = Roll(i, SaltItem, 10_000);
            var item = OnHillSlope(i) && roll < HillStoneOdds && RockFits(i) ? Item.StoneDeposit : (Land)Map.LandLayer[i] switch
            {
                Land.Forest => WoodItem(i, roll, clump[i], inWood[i]),
                Land.Meadow or Land.Sand => OpenItem(i, roll, clump[i], toWood[i]),
                Land.Bog when bog.Length > 0 && roll < BogOdds => bog[Roll(i, SaltBog, bog.Length)],
                Land.Stone when roll < StoneOdds => Item.StoneDeposit,
                _ => Item.None,
            };
            Map.ItemLayer[i] = (byte)item;
        }
        PlaceAshSites();
    }

    bool OnHillSlope(int i) =>
        hillR16[i] != int.MaxValue && !OnHillTop(i) && slope[i] >= 120 && Map.LandLayer[i] != (byte)Land.Arable;

    /// <summary>
    /// Скала — во всю клетку, на твёрдой земле: не на клетку с деревом (физика: ничто не проходит сквозь другое; решение 02.12),
    /// не на воду и не на болото (06.12: по льду зимой ходят, а скала закрыла бы переход). Склон у воды нулевой, болото на холм
    /// не ложится — запрет держит и тогда, когда это сменится. Держит MapTests.No_rock_lies_on_water_or_bog.
    /// </summary>
    bool RockFits(int i) => Map.TreeLayer[i] == 0 && (Land)Map.LandLayer[i] is not (Land.Water or Land.Bog);

    Item WoodItem(int i, int roll, int clump, int edge)
    {
        if (Map.TreeLayer[i] != 0 && edge >= 10 && roll < BeeOdds) return Item.BeeTree;
        bool rim = edge <= 7;
        int odds = (rim ? BerryOdds : MushroomOdds) * clump / 512;
        if (roll >= 5000 && roll < 5000 + odds) return rim ? Item.Berries : Item.Mushrooms;
        return Item.None;
    }

    Item OpenItem(int i, int roll, int clump, int toWood)
    {
        if (waterDist[i] <= 10 && roll < ClayShoreOdds) return Item.Clay;
        if (slope[i] >= 60 && roll < ClaySlopeOdds) return Item.Clay;
        if (toWood <= 7 && roll >= 5000 && roll < 5000 + BerryOdds * clump / 512) return Item.Berries;
        return Item.None;
    }

    /// <summary>Что даёт болото края (regions.json, bog): ore — болотная руда, forage — клюква (ягоды).</summary>
    static Item[] BogItems(Region region) =>
        [.. region.Bog.Ids.Select(id => id switch
        {
            "ore" => Item.Ore,
            "forage" => Item.Berries,
            _ => throw new InvalidOperationException($"край «{region.Id}»: болото даёт «{id}», а такого предмета карта не знает"),
        })];

    /// <summary>Старые пепелища (механика §16): ash_sites штук из map.json, на лугу или песке, вне поляны старта.</summary>
    void PlaceAshSites()
    {
        var ash = b.Map.Land.AshSites;
        int count = rng.Range(ash.LoValue.Whole32, ash.HiValue.Whole32), clear2 = clearCells * clearCells;
        for (int tries = 0; tries < 20_000 && count > 0; tries++)
        {
            int i = rng.Next(Map.Cells);
            var k = (Land)Map.LandLayer[i];
            if (k is not (Land.Meadow or Land.Sand) || Map.ItemLayer[i] != 0 || Dist2Start(i) <= clear2) continue;
            Map.ItemLayer[i] = (byte)Item.AshSite;
            count--;
        }
        if (count > 0) notes.Add($"пепелищ не хватило места: без {count}");
    }

    /// <summary>
    /// Породы (3.3) — в конце, когда лес уже починен: доли по карте ровно как у края (regions.json, forest),
    /// а места — по условиям: дуб — плодородно у реки, берёза — опушки, сосна — песок и сухо, ель — остальное, сыро и низко.
    /// Пятна шума дают рощи одной породы, мелкий бросок — смесь на их краях.
    /// </summary>
    void AssignSpecies()
    {
        var cells = new List<int>();
        var open = new bool[n * n];
        var sand = new bool[n * n];
        for (int i = 0; i < Map.Cells; i++)
        {
            if (Map.TreeLayer[i] != 0) cells.Add(i);
            open[i] = Map.LandLayer[i] != (byte)Land.Forest;
            sand[i] = Map.LandLayer[i] == (byte)Land.Sand;
        }
        var edge = Grid.Distance(n, open);
        var toSand = Grid.Distance(n, sand);
        var oakSpots = Noise.Field(rng, n, [13, 6], [2, 1]);
        var birchSpots = Noise.Field(rng, n, [11, 5], [2, 1]);
        var pineSpots = Noise.Field(rng, n, [17, 7], [2, 1]);
        var f = region.Forest;
        long oak = f.Oak.Value.Raw, birch = f.Birch.Value.Raw, pine = f.Pine.Value.Raw, sum = oak + birch + pine + f.Spruce.Value.Raw;
        if (sum <= 0) throw new InvalidOperationException($"край «{region.Id}»: доли пород в сумме не больше нуля");
        int total = cells.Count;
        var score = new int[n * n];
        foreach (int i in cells)
            score[i] = (Noise.One - Noise.Ramp(waterDist[i], 0, 60)) * 2 / 3 + oakSpots[i] / 3 + (moist[i] > 850 ? -200 : 0) + Roll(i, SaltJitter, 64);
        cells = Take(cells, score, Share(total, oak, sum), TreeKind.Oak);
        foreach (int i in cells)
            score[i] = (Noise.One - Noise.Ramp(edge[i], 5, 25)) * 2 / 3 + birchSpots[i] / 3 + Roll(i, SaltJitter + 1, 64);
        cells = Take(cells, score, Share(total, birch, sum), TreeKind.Birch);
        foreach (int i in cells)
            score[i] = (Noise.Ramp(waterDist[i], 10, 80) + 1023 - moist[i]) / 3 + (toSand[i] <= 14 ? 300 : 0) + pineSpots[i] / 3 + Roll(i, SaltJitter + 2, 64);
        cells = Take(cells, score, Share(total, pine, sum), TreeKind.Pine);
        foreach (int i in cells) Map.TreeLayer[i] = (byte)TreeKind.Spruce;
    }

    static int Share(int total, long part, long sum) => (int)((total * part * 2 + sum) / (2 * sum));

    List<int> Take(List<int> cells, int[] score, int count, TreeKind kind)
    {
        var taken = new bool[n * n];
        foreach (int i in Grid.Top(score, cells, count, SpeciesScoreMax))
        {
            taken[i] = true;
            Map.TreeLayer[i] = (byte)kind;
        }
        return cells.Where(i => !taken[i]).ToList();
    }
}
