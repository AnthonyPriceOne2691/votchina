using System.IO.Compression;
using System.Text;
using Votchina.Core.Balance;
using Votchina.Core.Maps;

namespace Votchina.Tests;

/// <summary>
/// Превью карт для глаз владельца и техарта: artifacts/maps/map-размер-зерно.png, 4 точки на клетку.
/// Цвета — из палитры «визуального стиля» (§4); песок, болото и дуб в палитре не названы — свои, приглушённые.
/// Свет с северо-запада по рельефу, деревья точками по породе, предметы метками, круги поляны и честности.
/// </summary>
public static class MapPreview
{
    const int Px = 4;

    // Палитра (визуальный стиль §4).
    const uint Meadow = 0x759A52, WoodFloor = 0x5E7F45, Arable = 0x6B5140, Stone = 0xADA8A0;
    const uint Water = 0x3F7D93, Shallow = 0x6FA6B3, Linen = 0xEDE6D6, Accent = 0xB23A2E;
    const uint Needles = 0x3E6B4A, BirchLeaf = 0x9BBF6A, Ochre = 0xC9893B, Rye = 0xDBA83A;
    const uint Plinth = 0xB56A4C, Iron = 0x6E7378, WhiteStone = 0xDAD6CC, Night = 0x1E2A44;
    // Своё: в палитре нет.
    const uint Sand = 0xD9C79E, Bog = 0x5E7A6C, BogWet = 0x557F86, Spruce = 0x2C4A34, Oak = 0x4D6B2F;

    [Test]
    public static void Previews_are_written()
    {
        var b = MapTests.Data;
        string dir = Path.Combine(Repo.Root, "artifacts", "maps");
        Directory.CreateDirectory(dir);
        foreach (int size in MapTests.Sizes(b))
            foreach (ulong seed in new ulong[] { 1, 7 })
            {
                var (map, _) = MapGen.Generate(b, seed, size, MapTests.North);
                string path = Path.Combine(dir, $"map-{size}-{seed}.png");
                Png.Write(path, size * Px, size * Px, Render(map, b));
                Assert.True(new FileInfo(path).Length > 1000, $"превью {path} записано");
            }
    }

    [Test]
    public static void Png_checksum_matches_the_standard()
    {
        // У каждого PNG последний кусок IEND с одной и той же суммой AE 42 60 82.
        Assert.Equal(0xAE426082u, Png.Crc32(Encoding.ASCII.GetBytes("IEND"), []), "CRC-32 куска IEND");
    }

    static byte[] Render(MapData m, BalanceData b)
    {
        int n = m.Size, w = n * Px;
        var rgb = new byte[w * w * 3];
        for (int y = 0; y < n; y++)
            for (int x = 0; x < n; x++)
            {
                uint ground = Shade(Ground(m, x, y), Light(m, x, y) - (Contour(m, x, y) ? 12 : 0));
                Fill(rgb, w, x * Px, y * Px, Px, ground);
                if (m.LandAt(x, y) == Land.Bog) { Put(rgb, w, x * Px + 1, y * Px, BogWet); Put(rgb, w, x * Px + 3, y * Px + 2, BogWet); }
                var tree = m.TreeAt(x, y);
                if (tree != TreeKind.None) Fill(rgb, w, x * Px + 1, y * Px + 1, 2, Shade(TreeColor(tree), Light(m, x, y)));
                var item = m.ItemAt(x, y);
                if (item != Item.None) Fill(rgb, w, x * Px + 1, y * Px + 1, 2, ItemColor(item));
            }
        int cx = m.StartX * Px + Px / 2, cy = m.StartY * Px + Px / 2;
        Ring(rgb, w, cx, cy, b.Map.Honest.StartClearingCells.Value.Whole32 * Px, Linen, 1);
        Ring(rgb, w, cx, cy, b.Map.Honest.Radius.Value.Whole32 * Px, Linen, 3);
        for (int d = -3; d <= 3; d++)
        {
            Put(rgb, w, cx + d, cy, Accent);
            Put(rgb, w, cx, cy + d, Accent);
        }
        return rgb;
    }

    static uint Ground(MapData m, int x, int y) => m.LandAt(x, y) switch
    {
        Land.Meadow => Meadow,
        Land.Forest => WoodFloor,
        Land.Arable => Shade(Arable, 112 - (int)(m.FertilityAt(x, y).Raw - 400) * 24 / 800),
        Land.Sand => Sand,
        Land.Bog => Bog,
        Land.Stone => Stone,
        _ => NearLand(m, x, y) ? Shallow : Water,
    };

    /// <summary>Горизонталь через каждые 2 м: клетка, у соседа справа или снизу которой другая ступень высоты.</summary>
    static bool Contour(MapData m, int x, int y)
    {
        if (m.LandAt(x, y) == Land.Water) return false;
        int band = m.HeightAt(x, y) / 200;
        foreach (var (dx, dy) in new[] { (1, 0), (0, 1) })
            if (m.In(x + dx, y + dy) && m.LandAt(x + dx, y + dy) != Land.Water && m.HeightAt(x + dx, y + dy) / 200 != band) return true;
        return false;
    }

    static bool NearLand(MapData m, int x, int y)
    {
        foreach (var (dx, dy) in new[] { (1, 0), (-1, 0), (0, 1), (0, -1) })
            if (m.In(x + dx, y + dy) && m.LandAt(x + dx, y + dy) != Land.Water) return true;
        return false;
    }

    /// <summary>Свет с северо-запада: склон к свету светлее, от света темнее; проценты.</summary>
    static int Light(MapData m, int x, int y)
    {
        if (m.LandAt(x, y) == Land.Water) return 100;
        int a = m.HeightAt(Math.Max(0, x - 1), Math.Max(0, y - 1));
        int c = m.HeightAt(Math.Min(m.Size - 1, x + 1), Math.Min(m.Size - 1, y + 1));
        return 100 - Math.Clamp((a - c) / 4, -30, 30);
    }

    static uint TreeColor(TreeKind t) => t switch
    {
        TreeKind.Spruce => Spruce,
        TreeKind.Pine => Needles,
        TreeKind.Birch => BirchLeaf,
        _ => Oak,
    };

    static uint ItemColor(Item item) => item switch
    {
        Item.Berries => Accent,
        Item.Mushrooms => Ochre,
        Item.BeeTree => Rye,
        Item.Clay => Plinth,
        Item.Ore => Iron,
        Item.StoneDeposit => WhiteStone,
        _ => Night,
    };

    static uint Shade(uint c, int pct)
    {
        uint r = (uint)Math.Clamp((int)(c >> 16 & 0xFF) * pct / 100, 0, 255);
        uint g = (uint)Math.Clamp((int)(c >> 8 & 0xFF) * pct / 100, 0, 255);
        uint b = (uint)Math.Clamp((int)(c & 0xFF) * pct / 100, 0, 255);
        return r << 16 | g << 8 | b;
    }

    static void Fill(byte[] rgb, int w, int x0, int y0, int side, uint c)
    {
        for (int y = y0; y < y0 + side; y++)
            for (int x = x0; x < x0 + side; x++) Put(rgb, w, x, y, c);
    }

    static void Put(byte[] rgb, int w, int x, int y, uint c)
    {
        if ((uint)x >= (uint)w || (uint)y >= (uint)w) return;
        int k = (y * w + x) * 3;
        rgb[k] = (byte)(c >> 16);
        rgb[k + 1] = (byte)(c >> 8);
        rgb[k + 2] = (byte)c;
    }

    /// <summary>Окружность толщиной в точку; dash — каждая какая точка по кругу (1 — сплошная).</summary>
    static void Ring(byte[] rgb, int w, int cx, int cy, int r, uint c, int dash)
    {
        for (int y = cy - r - 1; y <= cy + r + 1; y++)
            for (int x = cx - r - 1; x <= cx + r + 1; x++)
            {
                int d2 = (x - cx) * (x - cx) + (y - cy) * (y - cy);
                if (Math.Abs(d2 - r * r) > r || (x + y) % dash != 0) continue;
                Put(rgb, w, x, y, c);
            }
    }
}

/// <summary>Свой писатель PNG: RGB, 8 бит, без фильтров; сжатие — ZLibStream из .NET, CRC-32 — свой. Пакетов нет.</summary>
public static class Png
{
    public static void Write(string path, int width, int height, byte[] rgb)
    {
        using var file = File.Create(path);
        file.Write([0x89, (byte)'P', (byte)'N', (byte)'G', 0x0D, 0x0A, 0x1A, 0x0A]);
        var head = new byte[13];
        BigEndian(head, 0, (uint)width);
        BigEndian(head, 4, (uint)height);
        head[8] = 8;   // бит на канал
        head[9] = 2;   // RGB
        Chunk(file, "IHDR", head);
        using var packed = new MemoryStream();
        using (var z = new ZLibStream(packed, CompressionLevel.Optimal, leaveOpen: true))
            for (int y = 0; y < height; y++)
            {
                z.WriteByte(0);
                z.Write(rgb, y * width * 3, width * 3);
            }
        Chunk(file, "IDAT", packed.ToArray());
        Chunk(file, "IEND", []);
    }

    static void Chunk(Stream s, string type, byte[] data)
    {
        var buf = new byte[4];
        BigEndian(buf, 0, (uint)data.Length);
        s.Write(buf);
        byte[] name = Encoding.ASCII.GetBytes(type);
        s.Write(name);
        s.Write(data);
        BigEndian(buf, 0, Crc32(name, data));
        s.Write(buf);
    }

    static void BigEndian(byte[] a, int at, uint v)
    {
        a[at] = (byte)(v >> 24);
        a[at + 1] = (byte)(v >> 16);
        a[at + 2] = (byte)(v >> 8);
        a[at + 3] = (byte)v;
    }

    /// <summary>CRC-32 (многочлен 0xEDB88320, как в PNG и zip) по двум кускам подряд.</summary>
    public static uint Crc32(byte[] first, byte[] second)
    {
        uint c = 0xFFFFFFFFu;
        foreach (byte x in first) c = Step(c, x);
        foreach (byte x in second) c = Step(c, x);
        return ~c;
    }

    static uint Step(uint c, byte x)
    {
        c ^= x;
        for (int k = 0; k < 8; k++) c = (c & 1) != 0 ? 0xEDB88320u ^ (c >> 1) : c >> 1;
        return c;
    }
}
