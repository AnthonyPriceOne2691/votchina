using Godot;

namespace Votchina.Game;

/// <summary>
/// Ресурсы Godot у окна — сильными ссылками на всё время работы. Обёртка C# у ресурса из кэша ResourceLoader, ставшая
/// мусором, освобождает свою ручку в потоке финализатора; если главный поток в тот же миг снова берёт этот ресурс
/// (Load, Instantiate сцены с ним внутри), Godot меняет ручку, а её уже нет: «Handle is not initialized»
/// (ScriptManagerBridge.SwapGCHandleForType; прогон 24 карт после core/honest2, 30.11 — после 16-й и после 21-й карты).
/// Поэтому сцены, материалы, сетки и шейдеры окно берёт отсюда, и их обёртки не становятся мусором. Подсадки нет: это
/// гонка по времени, у клиента не вылезла ни в 13 прогонах, ни стрессом «взять — бросить — собрать» под нагрузкой 70.
/// </summary>
public static class Res
{
    static readonly Dictionary<string, Resource> Loaded = new(StringComparer.Ordinal);
    static readonly HashSet<GodotObject> Kept = [];

    /// <summary>Ресурс по пути — один раз; дальше та же обёртка.</summary>
    public static T Load<T>(string path) where T : Resource
    {
        ArgumentNullException.ThrowIfNull(path);
        if (Loaded.TryGetValue(path, out var known) && known is T same)
            return same;
        var loaded = GD.Load<T>(path);
        Loaded[path] = loaded;
        return loaded;
    }

    /// <summary>Обёртку, полученную не загрузкой (материал поверхности, сетка узла), — держать живой.</summary>
    public static T? Keep<T>(T? item) where T : GodotObject
    {
        if (item is not null)
            Kept.Add(item);
        return item;
    }

    /// <summary>Сколько обёрток держим живыми (для сводки прогона: между картами не копится).</summary>
    public static int KeptCount => Kept.Count;

    /// <summary>
    /// Безопасная точка: сборка мусора и финализаторы — сейчас, пока главный поток ждёт, а не наперегонки с ним
    /// (между картами прогона и после освобождения сцены). Обёртки прошлой карты отпускаются здесь же: их объекты
    /// освобождены, а живые общие ресурсы следующая карта возьмёт заново.
    /// </summary>
    public static void Settle()
    {
        Kept.Clear();
        GC.Collect();
        GC.WaitForPendingFinalizers();
        GC.Collect();
    }
}
