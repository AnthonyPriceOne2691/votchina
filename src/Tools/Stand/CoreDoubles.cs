using Votchina.Core;
using Votchina.Core.Balance;

namespace Votchina.Tools.Stand;

// Дробные числа — только в стенде: в Core нет double и float (вопрос 8, журнал решений 29.11).
// Расширения C# 14 с прежними именами ядра, поэтому вызовы стенда и тестов не меняются; пока член
// ядра есть, он сильнее расширения. Код — заявка программиста ядра «double из ядра» (29.11).
// По одному блоку extension на класс: несколько блоков в одном классе анализатор CA1708 принимает
// за имена, что отличаются только регистром (служебные имена блоков), — ложное срабатывание.

/// <summary>Fx → double для бумажной модели и отчётов.</summary>
public static class FxDoubles
{
    extension(Fx x)
    {
        public double ToDouble() => x.Raw / (double)Fx.Scale;
    }
}

/// <summary>Число таблицы → double.</summary>
public static class PDoubles
{
    extension(P p)
    {
        public double D => p.Value.ToDouble();
    }
}

/// <summary>Число по сезону → double.</summary>
public static class PSDoubles
{
    extension(PS p)
    {
        public double D(Season s) => p[s].ToDouble();
    }
}

/// <summary>Промежуток → края в double.</summary>
public static class PRDoubles
{
    extension(PR p)
    {
        public double DLo => p.LoValue.ToDouble();
        public double DHi => p.HiValue.ToDouble();
    }
}

/// <summary>Печать double по-русски — для отчётов стенда.</summary>
public static class RuDoubles
{
    extension(Ru)
    {
        public static string Num(double d, int decimals = 2) =>
            double.IsFinite(d) ? Ru.Num((decimal)Math.Round(d, decimals), decimals) : "∞";

        public static string Range(double lo, double hi, int decimals = 1) =>
            Math.Abs(lo - hi) < 1e-9 ? Ru.Num(lo, decimals) : $"{Ru.Num(lo, decimals)}–{Ru.Num(hi, decimals)}";

        public static string Pct(double share, int decimals = 1) => Ru.Num(share * 100, decimals) + " %";
    }
}
