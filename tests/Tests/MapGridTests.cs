using System.Reflection;
using Votchina.Core.Maps;

namespace Votchina.Tests;

/// <summary>
/// Сеточные помощники карты (Noise.cs, класс Grid): соседи, области, расстояния, срез обрывов, пятна, пороги —
/// на маленьких сетках, где ответ виден глазами. Grid внутренний, зовём его через отражение.
/// </summary>
public static class MapGridTests
{
    static readonly Type Grid = typeof(MapData).Assembly.GetType("Votchina.Core.Maps.Grid", throwOnError: true)!;

    static T Call<T>(string name, params object[] args) =>
        (T)Grid.GetMethod(name, BindingFlags.Public | BindingFlags.Static)!.Invoke(null, args)!;

    static readonly (int Dx, int Dy)[] Sides = [(1, 0), (-1, 0), (0, 1), (0, -1)];

    static bool[] Mask(string[] rows) => [.. string.Concat(rows).Select(c => c == '#')];

    [Test("3.3")]
    public static void Side_gives_four_neighbours_and_minus_one_past_the_edge()
    {
        foreach (int n in new[] { 4, 5, 8 })
            for (int i = 0; i < n * n; i++)
                for (int k = 0; k < 4; k++)
                {
                    int x = i % n + Sides[k].Dx, y = i / n + Sides[k].Dy;
                    int want = x >= 0 && x < n && y >= 0 && y < n ? y * n + x : -1;
                    Assert.Equal(want, Call<int>("Side", n, i, k), $"сетка {n}×{n}, клетка ({i % n}, {i / n}), сторона {k}");
                }
    }

    [Test("3.3")]
    public static void Label_joins_by_sides_only_not_by_corners_or_across_rows()
    {
        // конец строки и начало следующей — не соседи; касание углом — тоже
        string[] rows = ["##..#.", ".....#", "#.##..", ".#....", "...##.", "....##"];
        var sizes = new List<int>();
        var label = Call<int[]>("Label", 6, Mask(rows), sizes);
        Assert.Equal("0,2,1,1,1,2,1,4", string.Join(",", sizes), "размеры областей по порядку");
        Assert.Equal(3, label[1 * 6 + 5], "клетка (5, 1) — своя область");
        Assert.Equal(4, label[2 * 6 + 0], "клетка (0, 2) — своя область");
        Assert.Equal(0, label[1 * 6 + 0], "вне маски — 0");
    }

    [Test("3.3")]
    public static void Distance_is_5_a_side_7_a_corner_11_a_knight_move()
    {
        var source = new bool[25];
        source[12] = true;
        var d = Call<int[]>("Distance", 5, source);
        int[,] want = { { 0, 5, 10 }, { 5, 7, 11 }, { 10, 11, 14 } };
        for (int i = 0; i < 25; i++)
            Assert.Equal(want[Math.Abs(i / 5 - 2), Math.Abs(i % 5 - 2)], d[i], $"расстояние до середины 5×5 от ({i % 5}, {i / 5})");
        var none = Call<int[]>("Distance", 4, new bool[16]);
        Assert.True(none.All(v => v == Grid.GetField("Far")!.GetValue(null) as int?), "без источника — «далеко»");
    }

    [Test("3.3")]
    public static void Envelope_cuts_peaks_and_never_fills_pits()
    {
        var peak = new int[25];
        peak[12] = 500;
        var all = Enumerable.Repeat(true, 25).ToArray();
        Call<object?>("Envelope", 5, peak, all, 100);
        Assert.Equal(100, peak[12], "пик срезан до соседа + шаг");
        Assert.Equal(0, peak.Where((_, i) => i != 12).Max(), "остальное не тронуто");
        var pit = new int[25];
        pit[12] = -300;
        Call<object?>("Envelope", 5, pit, all, 100);
        Assert.Equal(-300, pit[12], "яма не засыпана");
        Assert.Equal(-200, pit[7], "сосед ямы — на шаг выше");
        Assert.Equal(-100, pit[0], "угол — на два шага выше");
    }

    [Test("3.3")]
    public static void Despeckle_drops_small_spots_and_fills_small_holes()
    {
        string[] rows = ["#.....", "......", "..###.", "..#.#.", "..###.", "......"];
        var mask = Mask(rows);
        Call<object?>("Despeckle", 6, mask, Enumerable.Repeat(true, 36).ToArray(), 2);
        Assert.False(mask[0], "одиночная клетка (0, 0) убрана");
        Assert.True(mask[3 * 6 + 3], "дыра (3, 3) в кольце залита");
        Assert.Equal(9, mask.Count(v => v), "кольцо с залитой серединой — 9 клеток");
    }

    [Test("3.3")]
    public static void Threshold_and_top_take_the_highest_scores()
    {
        int[] score = [0, 1, 2, 3, 4, 5, 6, 7, 8, 9];
        var cells = Enumerable.Range(0, 10).ToList();
        Assert.Equal(7, Call<int>("Threshold", score, cells, 300, 9), "30 % клеток с наибольшим счётом — от 7");
        var top = Call<List<int>>("Top", score, cells, 3, 9);
        Assert.Equal("7,8,9", string.Join(",", top), "три наибольших");
        int[] flat = [5, 5, 5, 5];
        Assert.Equal("0,1", string.Join(",", Call<List<int>>("Top", flat, Enumerable.Range(0, 4).ToList(), 2, 9)), "равные — по порядку списка");
    }
}
