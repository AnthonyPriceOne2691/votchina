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

    public static string Num(double d, int decimals = 2) =>
        double.IsFinite(d) ? Num((decimal)Math.Round(d, decimals), decimals) : "∞";

    public static string Range(double lo, double hi, int decimals = 1) =>
        Math.Abs(lo - hi) < 1e-9 ? Num(lo, decimals) : $"{Num(lo, decimals)}–{Num(hi, decimals)}";

    public static string Pct(double share, int decimals = 1) => Num(share * 100, decimals) + " %";
}
