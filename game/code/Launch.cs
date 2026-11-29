using System.Globalization;

namespace Votchina.Game;

/// <summary>Ключи запуска после «--» (game/godot.sh передаёт их сам).</summary>
public sealed class Launch
{
    /// <summary>--snap ИМЯ: снять кадр в game/out/snap и выйти.</summary>
    public string? Snap { get; private set; }

    /// <summary>--keep: малую копию снимка — в game/snapshots (для владельца, идёт в git).</summary>
    public bool Keep { get; private set; }

    /// <summary>--view: точка камеры для снимка — mid, izba, far, close.</summary>
    public string View { get; private set; } = "mid";

    /// <summary>--hour: местное солнечное время, часы.</summary>
    public float Hour { get; private set; } = 16f;

    /// <summary>--seed: зерно временной земли.</summary>
    public int Seed { get; private set; } = 1;

    /// <summary>--shadows: каскадов у солнца — 1, 2 или 4.</summary>
    public int Shadows { get; private set; } = 2;

    /// <summary>--check N: прогнать N кадров без окна и выйти.</summary>
    public int CheckFrames { get; private set; }

    /// <summary>--frames N: предел ожидания прогрева перед снимком.</summary>
    public int MaxFrames { get; private set; } = 600;

    /// <summary>--journal: журнал ввода (проба «Жесты»).</summary>
    public bool Journal { get; private set; }

    /// <summary>--selftest: самопроверка камеры и ввода без окна, потом выход.</summary>
    public bool SelfTest { get; private set; }

    /// <summary>--fault pan|zoom: подсадка — сломать одно правило ввода, самопроверка обязана поймать.</summary>
    public string? Fault { get; private set; }

    /// <summary>--compare A B: сравнить два снимка и выйти.</summary>
    public string? CompareA { get; private set; }

    /// <summary>Второй снимок для --compare.</summary>
    public string? CompareB { get; private set; }

    static readonly string[] Views = ["mid", "izba", "far", "close"];

    public static Launch Parse(IReadOnlyList<string> args)
    {
        ArgumentNullException.ThrowIfNull(args);
        var l = new Launch();
        for (int i = 0; i < args.Count; i++)
        {
            string a = args[i];
            string Next() => i + 1 < args.Count ? args[++i] : throw new ArgumentException($"после {a} нужно значение");
            switch (a)
            {
                case "--snap": l.Snap = Next(); break;
                case "--keep": l.Keep = true; break;
                case "--view":
                    l.View = Next();
                    if (Array.IndexOf(Views, l.View) < 0)
                        throw new ArgumentException($"вид {l.View} неизвестен, есть: {string.Join(", ", Views)}");
                    break;
                case "--hour": l.Hour = float.Parse(Next(), CultureInfo.InvariantCulture); break;
                case "--seed": l.Seed = int.Parse(Next(), CultureInfo.InvariantCulture); break;
                case "--shadows":
                    l.Shadows = int.Parse(Next(), CultureInfo.InvariantCulture);
                    if (l.Shadows is not (1 or 2 or 4))
                        throw new ArgumentException("каскадов у солнца бывает 1, 2 или 4");
                    break;
                case "--check": l.CheckFrames = int.Parse(Next(), CultureInfo.InvariantCulture); break;
                case "--frames": l.MaxFrames = int.Parse(Next(), CultureInfo.InvariantCulture); break;
                case "--journal": l.Journal = true; break;
                case "--selftest": l.SelfTest = true; break;
                case "--fault":
                    l.Fault = Next();
                    if (l.Fault is not ("pan" or "zoom"))
                        throw new ArgumentException("подсадки есть: pan, zoom");
                    break;
                case "--compare": l.CompareA = Next(); l.CompareB = Next(); break;
                default: throw new ArgumentException($"ключ {a} неизвестен (game/godot.sh без ключей — подсказка)");
            }
        }
        return l;
    }
}
