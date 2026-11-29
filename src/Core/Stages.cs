namespace Votchina.Core;

/// <summary>Этапы плана по порядку («Ступени и этапы»). Буквы — кириллица.</summary>
public static class Stages
{
    public static readonly string[] Order = ["0а", "0б", "0в", "1", "2", "2а", "2б", "3", "4", "5", "6", "7", "8"];

    public static bool IsKnown(string? s) => s is not null && Array.IndexOf(Order, s) >= 0;

    public static int Index(string s)
    {
        int i = Array.IndexOf(Order, s);
        if (i >= 0) return i;
        string hint = s.Any(c => c is 'a' or 'b' or 'v') ? " (латинская буква вместо кириллицы?)" : "";
        throw new ArgumentException($"нет такого этапа: «{s}»{hint}");
    }

    public static string Later(string a, string b) => Index(a) >= Index(b) ? a : b;
    public static bool AtMost(string s, string limit) => Index(s) <= Index(limit);
}
