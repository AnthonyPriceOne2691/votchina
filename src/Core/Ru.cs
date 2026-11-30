using System.Globalization;

namespace Votchina.Core;

/// <summary>Числа по-русски для отчётов: запятая, пробел в тысячах, «−». Без ICU.</summary>
public static class Ru
{
    public static string Num(decimal d, int decimals = 3)
    {
        string fmt = decimals <= 0 ? "0" : "0." + new string('#', decimals);
        string s = Math.Abs(d).ToString(fmt, CultureInfo.InvariantCulture);
        string[] parts = s.Split('.');
        string whole = parts[0];
        if (whole.Length > 4)
        {
            var sb = new System.Text.StringBuilder();
            for (int i = 0; i < whole.Length; i++)
            {
                if (i > 0 && (whole.Length - i) % 3 == 0) sb.Append(' ');
                sb.Append(whole[i]);
            }
            whole = sb.ToString();
        }
        string res = parts.Length > 1 ? whole + "," + parts[1] : whole;
        return d < 0 && res != "0" ? "−" + res : res;
    }

    public static string Num(long v) => Num((decimal)v, 0);

    /// <summary>Слово при числе: 1 клетка, 3 клетки, 5 клеток, 11 клеток, 21 клетка.</summary>
    public static string Plural(long n, string one, string few, string many)
    {
        long m100 = Math.Abs(n) % 100, m10 = m100 % 10;
        if (m100 is >= 11 and <= 14) return many;
        return m10 switch { 1 => one, >= 2 and <= 4 => few, _ => many };
    }
}
