using System.Reflection;
using System.Text.Json;

namespace Votchina.Core.Sim;

/// <summary>
/// null на месте элемента массива («buildings»: [null]): схема (RespectNullableAnnotations) элементы массивов не проверяет,
/// и порча падала позже NullReferenceException (вторая проверка ядра 30.11: 13 путей). Обходим файл сами — отказ с путём.
/// </summary>
internal static class SaveNulls
{
    public static void Check(SaveFile file) => Walk(file, "");

    static void Walk(object dto, string path)
    {
        foreach (var p in dto.GetType().GetProperties(BindingFlags.Public | BindingFlags.Instance))
        {
            if (p.GetIndexParameters().Length > 0 || p.GetValue(dto) is not { } value) continue;
            string at = path.Length == 0 ? Snake(p.Name) : $"{path}.{Snake(p.Name)}";
            if (value is Array items)
            {
                for (int i = 0; i < items.Length; i++)
                {
                    if (items.GetValue(i) is not { } item) throw new SaveException($"сохранение испорчено: {at}[{i}] — пусто (null)");
                    if (IsDto(item)) Walk(item, $"{at}[{i}]");
                }
            }
            else if (IsDto(value)) Walk(value, at);
        }
    }

    /// <summary>Классы файла сохранения — из этого же пространства имён ядра; строки, словари и числа не обходим.</summary>
    static bool IsDto(object o) => o.GetType() is { IsClass: true } t && t.Namespace == typeof(SaveFile).Namespace && t.Assembly == typeof(SaveFile).Assembly;

    static string Snake(string name) => JsonNamingPolicy.SnakeCaseLower.ConvertName(name);
}
