using System.Globalization;
using System.Security.Cryptography;
using System.Text.Json.Nodes;

namespace Votchina.Game;

/// <summary>
/// Пороги самопроверки окна — из stand/checks.json, раздел window: под отпечатками судьи (решение
/// 2026-12-01-раздел-окна), меняет их только судья. Файл вшит в сборку игры (Game.csproj, как balance/*.json), поэтому
/// окно судит по тем числам, с которыми собрано, — отпечаток файла идёт в отчёт проверки. Нет файла, раздела или ключа —
/// «мимо» с причиной (Error), а не прежние числа молча.
/// </summary>
public static class WindowLimits
{
    static readonly string[] Keys = ["p95_m", "max_m", "near_water_max_m", "smoke_inside_m", "pad_m", "gap_slack_m"];
    static Dictionary<string, float>? values;

    /// <summary>Подсадка limits: ключ window.pad_m будто пропал — проверка обязана сказать «мимо» с причиной.</summary>
    public static bool FaultMissing { get; set; }

    /// <summary>Почему порогов нет; пусто — прочитаны.</summary>
    public static string Error { get; private set; } = "";

    /// <summary>Отпечаток вшитого stand/checks.json (SHA-256, первые 12 знаков) — с какими порогами собрано окно.</summary>
    public static string Fingerprint { get; private set; } = "";

    /// <summary>Высота в серединах клеток вдали от воды, p95, м.</summary>
    public static float P95 => Get("p95_m");

    /// <summary>То же, наибольшее, м.</summary>
    public static float Max => Get("max_m");

    /// <summary>Высота у воды, наибольшее, м.</summary>
    public static float NearWater => Get("near_water_max_m");

    /// <summary>Шар комка глубже этого в постройке или в земле — «сквозь», м.</summary>
    public static float SmokeInside => Get("smoke_inside_m");

    /// <summary>Земля под контуром основания выше основания — не больше, м.</summary>
    public static float Pad => Get("pad_m");

    /// <summary>Низ опоры над землёй больше этого — зазор, м.</summary>
    public static float GapSlack => Get("gap_slack_m");

    /// <summary>Прочитать раздел (один раз); ответ — прочитан ли. Нет — причина в Error.</summary>
    public static bool Ready()
    {
        if (values is not null)
            return Error.Length == 0;
        values = [];
        try
        {
            using var stream = typeof(WindowLimits).Assembly.GetManifestResourceStream("stand/checks.json")
                ?? throw new InvalidOperationException("в сборке игры нет stand/checks.json (Game.csproj, EmbeddedResource)");
            using var memory = new MemoryStream();
            stream.CopyTo(memory);
            byte[] bytes = memory.ToArray();
            Fingerprint = Convert.ToHexString(SHA256.HashData(bytes))[..12].ToLowerInvariant();
            var window = JsonNode.Parse(bytes)?["window"] as JsonObject
                ?? throw new InvalidOperationException("в stand/checks.json нет раздела window");
            foreach (string key in Keys)
            {
                if (FaultMissing && key == "pad_m")
                    throw new InvalidOperationException($"в stand/checks.json нет ключа window.{key}");
                var node = window[key] ?? throw new InvalidOperationException($"в stand/checks.json нет ключа window.{key}");
                if ((string?)node["unit"] != "м" || node["v"] is not JsonValue v || !v.TryGetValue(out double number) || number < 0)
                    throw new InvalidOperationException($"window.{key} в stand/checks.json — не число в метрах не меньше нуля");
                values[key] = (float)number;
            }
        }
        catch (Exception e) when (e is InvalidOperationException or System.Text.Json.JsonException)
        {
            Error = "пороги окна не прочитаны: " + e.Message;
        }
        return Error.Length == 0;
    }

    /// <summary>Строка отчёта: откуда пороги и какие.</summary>
    public static string Report() => Ready()
        ? string.Create(CultureInfo.InvariantCulture,
            $"пороги окна: stand/checks.json, отпечаток {Fingerprint}; высоты {P95}/{Max}/{NearWater} м, дым {SmokeInside} м, опора {Pad}/{GapSlack} м")
        : Error;

    static float Get(string key) =>
        Ready() && values!.TryGetValue(key, out float v) ? v : throw new InvalidOperationException(Error);
}
