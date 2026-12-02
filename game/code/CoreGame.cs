using System.Globalization;
using System.Text.Json.Nodes;
using Godot;
using Votchina.Core;
using Votchina.Core.Balance;
using Votchina.Core.Maps;
using Votchina.Core.Sim;
using Party = Votchina.Core.Sim.Game;

namespace Votchina.Game;

/// <summary>Новая партия и зёрна, по которым честной карты не вышло (их окно называет игроку).</summary>
public sealed record NewParty(Party Game, IReadOnlyList<ulong> Skipped);

/// <summary>
/// Ядро в окне: таблицы — из сборки игры (balance/*.json вшиты байт в байт, Game.csproj), партия — по зерну через
/// <see cref="Party.New(BalanceData, Settings)"/>: карту и старт строит ядро, оно же не начинает партию на нечестной карте.
/// Окно её только показывает.
/// </summary>
public static class CoreGame
{
    /// <summary>Сколько зёрен подряд пробовать, если по зерну честной карты нет (в 3000 картах ядра — ни разу).</summary>
    const int Tries = 16;

    /// <summary>Таблицы из сборки игры. Не загрузились — ошибка с перечнем: окно без таблиц не открывается.</summary>
    public static BalanceData Balance()
    {
        var result = BalanceLoader.Load(Read);
        if (result.Data is { } data)
            return data;
        var lines = result.Errors.Select(e => $"{e.File} {e.Path}: {e.Text}");
        throw new InvalidOperationException("таблицы balance/*.json из сборки игры не загрузились: " + string.Join("; ", lines));
    }

    /// <summary>
    /// Насколько окно подсыпает или срезает землю под постройкой, м: construction.level_max из buildings.json (геймдизайнер);
    /// пока числа в таблице нет — 0,5 м (слово ведущего 30.11: «срезать и подсыпать не больше 0,5 м»).
    /// </summary>
    public static float LevelMax()
    {
        if (levelMax is { } known)
            return known;
        var node = System.Text.Json.Nodes.JsonNode.Parse(Read("buildings"))?["construction"]?["level_max"]?["v"];
        levelMax = node is null ? 0.5f : (float)node.GetValue<double>();
        return levelMax.Value;
    }

    static float? levelMax;

    static string Read(string name)
    {
        using var stream = typeof(CoreGame).Assembly.GetManifestResourceStream($"balance/{name}.json")
            ?? throw new FileNotFoundException($"в сборке игры нет таблицы balance/{name}.json (Game.csproj, EmbeddedResource)");
        using var reader = new StreamReader(stream);
        return reader.ReadToEnd();
    }

    /// <summary>
    /// Новая партия лета: карта по зерну и размеру (null — обычная карта из map.json), старт на её поляне.
    /// Честной карты по зерну нет (DishonestMapException) — берём следующее зерно и запоминаем пропущенное
    /// (обещание журнала решений 30.11). dishonest — подсадка: зерно, которое считать нечестным.
    /// </summary>
    public static NewParty New(ulong seed, int? cells, ulong? dishonest = null)
    {
        var b = Balance();
        int size = cells ?? b.Map.Size.Normal.Value.Whole32;
        var skipped = new List<ulong>();
        for (int i = 0; i < Tries; i++)
        {
            try
            {
                if (seed == dishonest)
                    throw new DishonestMapException(new MapReport(MapGen.MaxAttempts, ["подсадка: зерно будто нечестное"], false), "подсадка");
                return new NewParty(Party.New(b, new Settings(seed, size, Season.Summer)), skipped);
            }
            catch (DishonestMapException e)
            {
                GD.Print($"по зерну {seed} честной карты нет ({e.Report.Attempts} попыток) — беру зерно {seed + 1}");
                skipped.Add(seed);
                seed++;
            }
        }
        throw new InvalidOperationException($"{Tries} зёрен подряд без честной карты (с {skipped[0]}) — это ошибка генератора, а не случай");
    }

    /// <summary>Что сказать игроку о пропущенных зёрнах; пусто — пропусков нет.</summary>
    public static string Notice(NewParty party)
    {
        ArgumentNullException.ThrowIfNull(party);
        if (party.Skipped.Count == 0)
            return "";
        string list = string.Join(", ", party.Skipped.Select(s => s.ToString(CultureInfo.InvariantCulture)));
        string what = party.Skipped.Count == 1 ? $"По зерну {list} честной карты нет" : $"По зёрнам {list} честных карт нет";
        return $"{what} — карта по зерну {party.Game.W.Settings.Seed}";
    }

    /// <summary>Что за карта — для json снимка: по этим числам снимок повторяется.</summary>
    public static JsonObject Describe(NewParty party)
    {
        ArgumentNullException.ThrowIfNull(party);
        var game = party.Game;
        var map = game.W.Map;
        int top = Array.IndexOf(map.Height, map.Height.Max());
        return new JsonObject
        {
            ["зерно"] = game.W.Settings.Seed,
            ["пропущено_зёрен"] = new JsonArray(party.Skipped.Select(s => (JsonNode)s).ToArray()),
            ["край"] = game.W.Settings.Region,
            ["клеток"] = map.Size,
            ["метров"] = map.Size * Ground.Cell,
            ["старт_x"] = map.StartX,
            ["старт_y"] = map.StartY,
            ["постройки"] = new JsonArray(game.W.Buildings.Select(b => (JsonNode)new JsonObject
            {
                ["тип"] = b.Type,
                ["x_м"] = b.Cx / 100.0,
                ["z_м"] = b.Cy / 100.0,
                ["угол_град"] = b.Angle,
                ["готова"] = b.Built,
            }).ToArray()),
            ["вершина_м"] = new JsonArray((top % map.Size + 0.5f) * Ground.Cell, (top / map.Size + 0.5f) * Ground.Cell, map.Height[top] / 100f),
            ["отпечаток_таблиц"] = game.B.Fingerprint,
        };
    }
}
