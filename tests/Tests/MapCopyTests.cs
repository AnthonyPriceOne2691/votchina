using System.Collections;
using System.Reflection;
using System.Runtime.CompilerServices;
using Votchina.Core;
using Votchina.Core.Maps;
using Votchina.Core.Sim;

namespace Votchina.Tests;

/// <summary>
/// Партия берёт карту копией (Game.New): правила меняют слои карты — натоптанность, покрытие, рыбу, — и две партии на одной
/// карте мешали бы друг другу. Так тест поля к амбару мерил 1019 тиков против 781 (находка геймдизайнера 02.12).
/// </summary>
public static class MapCopyTests
{
    /// <summary>
    /// Чем копия делит что-то с картой или расходится с ней: строка на поле. Поля берутся отражением, все, и закрытые тоже:
    /// новый слой, который Clone забыл, тест назовёт. Неизвестный вид поля — тоже строка: дополни Clone и эту сверку.
    /// </summary>
    static List<string> Differences(MapData a, MapData b)
    {
        var bad = new List<string>();
        foreach (var f in typeof(MapData).GetFields(BindingFlags.Instance | BindingFlags.Public | BindingFlags.NonPublic))
        {
            string name = f.Name.StartsWith('<') ? f.Name[1..f.Name.IndexOf('>', StringComparison.Ordinal)] : f.Name;
            object? x = f.GetValue(a), y = f.GetValue(b);
            if (f.FieldType.IsValueType)
            {
                if (!Equals(x, y)) bad.Add($"{name}: {x} против {y}");
            }
            else if (x is Array ax && y is Array ay)
            {
                if (ReferenceEquals(ax, ay)) bad.Add($"{name}: общий массив");
                else if (!StructuralComparisons.StructuralEqualityComparer.Equals(ax, ay)) bad.Add($"{name}: не те числа");
            }
            else if (x is List<WaterBody> wx && y is List<WaterBody> wy)
            {
                if (ReferenceEquals(wx, wy)) bad.Add($"{name}: общий список");
                else if (wx.Count != wy.Count) bad.Add($"{name}: {wx.Count} против {wy.Count}");
                else
                    for (int i = 0; i < wx.Count; i++)
                        if (ReferenceEquals(wx[i], wy[i])) bad.Add($"{name}[{i}]: общий водоём");
                        else if ((wx[i].Id, wx[i].River, wx[i].Cells, wx[i].Fish) != (wy[i].Id, wy[i].River, wy[i].Cells, wy[i].Fish))
                            bad.Add($"{name}[{i}]: не тот водоём");
            }
            else bad.Add($"{name}: неизвестный вид поля {f.FieldType.Name} — дополни Clone и эту сверку");
        }
        return bad;
    }

    /// <summary>Карта, где в каждом слое — свои ненулевые числа, два водоёма с рыбой и поднятая версия покрытия: пустые слои сверка не отличила бы.</summary>
    static MapData Filled()
    {
        var m = new MapData(16) { StartX = 5, StartY = 9 };
        foreach (var f in typeof(MapData).GetFields(BindingFlags.Instance | BindingFlags.Public | BindingFlags.NonPublic))
            if (f.GetValue(m) is Array arr)
                for (int i = 0; i < arr.Length; i++)
                    arr.SetValue(Convert.ChangeType(i % 7 + 1, arr.GetType().GetElementType()!, System.Globalization.CultureInfo.InvariantCulture), i);
        m.SetSurface(0, Surface.Road);
        m.Waters.Add(new WaterBody { Id = 1, River = true, Cells = 12, Fish = Fx.Of(30) });
        m.Waters.Add(new WaterBody { Id = 2, River = false, Cells = 7, Fish = Fx.Of(5) });
        return m;
    }

    [Probe("карта: копия партии")]
    [Test("закон 5")]
    public static void Clone_shares_nothing_and_copies_every_layer()
    {
        var m = Filled();
        Assert.True(m.SurfaceVersion > 0, "версия покрытия поднята — сверка её видит");
        var c = m.Clone();
        var diff = Differences(m, c);
        Assert.Equal(0, diff.Count, "копия — та же карта, но своя: " + string.Join("; ", diff));
        // подсадки: копия «как есть» (те же массивы и список) и копия, забывшая слой
        var shallow = (MapData)RuntimeHelpers.GetUninitializedObject(typeof(MapData));
        foreach (var f in typeof(MapData).GetFields(BindingFlags.Instance | BindingFlags.Public | BindingFlags.NonPublic))
            f.SetValue(shallow, f.GetValue(m));
        var same = Differences(m, shallow);
        Assert.True(same.Exists(s => s.StartsWith("Wear: общий", StringComparison.Ordinal)) && same.Exists(s => s.StartsWith("Waters: общий", StringComparison.Ordinal)),
            "подсадка — копия без копирования: " + string.Join("; ", same));
        var forgot = m.Clone();
        Array.Clear(forgot.Wear);
        Assert.True(Differences(m, forgot).SequenceEqual(["Wear: не те числа"]), "подсадка — копия забыла натоптанность");
        var fish = m.Clone();
        fish.Waters[1].Fish = Fx.Of(4);
        Assert.True(Differences(m, fish).SequenceEqual(["Waters[1]: не тот водоём"]), "подсадка — в копии другая рыба");
    }

    [Test("закон 5")]
    public static void Two_games_on_one_map_do_not_share_it()
    {
        var m = PathTests.Meadow();
        var before = m.Clone();
        var a = PathTests.New(m);
        var b = PathTests.New(m);
        Assert.False(ReferenceEquals(a.W.Map, m) || ReferenceEquals(b.W.Map, m) || ReferenceEquals(a.W.Map, b.W.Map), "у каждой партии своя карта");
        long wearB = b.W.Map.Wear.Sum(w => (long)w);
        PathTests.Walk(a, (2, 5), (22, 5));
        for (int t = 0; t < 400; t++) a.Tick();
        Assert.True(a.W.Map.Wear.Sum(w => (long)w) > wearB, "в первой партии натоптали");
        Assert.Equal(wearB, b.W.Map.Wear.Sum(w => (long)w), "во второй партии натоптанность прежняя");
        Assert.Equal(0, Differences(before, m).Count, "карта того, кто звал, — как была: " + string.Join("; ", Differences(before, m)));
    }
}
