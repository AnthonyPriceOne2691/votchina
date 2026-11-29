using System.Globalization;
using Godot;

namespace Votchina.Game;

/// <summary>
/// Сравнение двух снимков (проба «Снимок»: два снимка подряд почти не отличаются — разведка 02 предлагает
/// среднеквадратичное отличие меньше 0,5 из 255). Считаем сами по байтам RGB, без готовых метрик движка.
/// Картинка отличий (в 16 раз ярче) — рядом с первым снимком: ИМЯ.diff.png.
/// </summary>
public static class SnapCompare
{
    public const double Limit = 0.5;

    /// <summary>Код выхода: 0 — почти одинаковые, 1 — отличаются, 2 — не сравнить.</summary>
    public static int Run(string a, string b)
    {
        Image? first = Image.LoadFromFile(a), second = Image.LoadFromFile(b);
        if (first is null || second is null || first.IsEmpty() || second.IsEmpty())
        {
            GD.PrintErr($"сравнение: не прочитан {a} или {b}");
            return 2;
        }
        if (first.GetSize() != second.GetSize())
        {
            GD.PrintErr($"сравнение: разный размер {first.GetSize()} и {second.GetSize()}");
            return 2;
        }
        first.Convert(Image.Format.Rgb8);
        second.Convert(Image.Format.Rgb8);
        byte[] x = first.GetData(), y = second.GetData();
        var diff = new byte[x.Length];
        double sum = 0;
        int max = 0;
        long changed = 0;
        for (int i = 0; i < x.Length; i++)
        {
            int d = Math.Abs(x[i] - y[i]);
            sum += d * d;
            max = Math.Max(max, d);
            diff[i] = (byte)Math.Min(255, d * 16);
        }
        for (int i = 0; i < x.Length; i += 3)
            if (Math.Max(diff[i], Math.Max(diff[i + 1], diff[i + 2])) >= 48)
                changed++;
        double rms = Math.Sqrt(sum / x.Length);
        long pixels = x.Length / 3;
        Image.CreateFromData(first.GetWidth(), first.GetHeight(), false, Image.Format.Rgb8, diff)
            .SavePng(Path.ChangeExtension(a, ".diff.png"));
        GD.Print(string.Create(CultureInfo.InvariantCulture,
            $"отличие: среднеквадратичное {rms:0.###} из 255 (порог {Limit}), наибольшее {max}, " +
            $"точек с отличием от 3 и больше: {changed} из {pixels} ({100.0 * changed / pixels:0.###} %)"));
        return rms < Limit ? 0 : 1;
    }
}
