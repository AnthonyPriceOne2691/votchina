namespace Votchina.Tools.Stand;

/// <summary>
/// Число со словом в нужном падеже: 1 товар, 2 товара, 5 товаров, 11 товаров, 21 товар. Тексты стенда пишут
/// «товаров 32» (слово впереди) или через Count — «32 товара»; число перед словом без Count — ошибка падежа.
/// </summary>
public static class RuWords
{
    public static string Count(long n, string one, string few, string many)
    {
        long m100 = Math.Abs(n) % 100, m10 = m100 % 10;
        string w = m100 is >= 11 and <= 14 ? many : m10 == 1 ? one : m10 is >= 2 and <= 4 ? few : many;
        return $"{n} {w}";
    }
}
