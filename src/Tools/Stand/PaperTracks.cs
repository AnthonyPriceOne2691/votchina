using Votchina.Core.Balance;

namespace Votchina.Tools.Stand;

/// <summary>
/// Тропы и встречные в бумажной модели (механика 13.10, 13.5, 14.6) — выводы этапа 1 для документа: имена и формулы —
/// заявка геймдизайнера 02.12, хвост досмотра tracksnum (порчу new_path 45 и decay 0,99 стенд не ловил).
/// Натоптанность клетки по часам — как в ядре (Sim/Tracks.cs, Game: событие «час»): за час r проходов, на бое часов × decay,
/// ступень — после него: n(h + 1) = (n(h) + r) × decay. Ширина — как Trails.WidthCm, но в дробях, без тысячных прохода и
/// сантиметров. Нет раздела — метрик нет, путь раздела — в недостающих.
/// </summary>
public sealed partial class Paper
{
    const string TrackStage = "1";

    void TracksM()
    {
        if (b.Map.Tracks is not { } t)
        {
            Missing.Add(("tracks", "map.tracks", TrackStage));
            return;
        }
        Try("tracks", TrackStage, () =>
        {
            double h = b.Time.Clock.DayHours.D, d = t.Decay.D, keep = t.Keep.D, path = t.PathFrom.D, road = t.RoadFrom.D, cap = t.Cap.D, fresh = t.NewPath.D;
            // за сколько суток натоптанность без ходьбы падает до доли share от себя; decay 1 — не падает никогда
            double Days(double share) => d >= 1 ? double.PositiveInfinity : Math.Log(share) / Math.Log(d) / h;
            Put("tracks.half_days", Days(0.5), "сутки", "натоптанность без ходьбы падает вдвое", TrackStage, "ln 0,5 ÷ ln decay ÷ часов в сутках");
            // с ходьбой: после k-го боя часов n = r × decay × (1 − decay^k) ÷ (1 − decay), предел — r × decay ÷ (1 − decay)
            Put("tracks.path_day_passes", d >= 1 ? path : path * h * (1 - d) / (d * (1 - Math.Pow(d, h))), "раз", "проходов в сутки, чтобы тропа встала за сутки",
                TrackStage, "с нуля на последнем бое часов суток — path_from: path_from × часов × (1 − decay) ÷ (decay × (1 − decay^часов))");
            Put("tracks.road_rise_passes", road * h * (1 - d) / d, "раз", "проходов в сутки, чтобы встала дорога", TrackStage,
                "предел после боя часов — road_from: road_from × часов × (1 − decay) ÷ decay");
            Put("tracks.road_keep_passes", keep * road * h * (1 - d) / d, "раз", "проходов в сутки, чтобы дорога держалась", TrackStage,
                "предел после боя часов — keep × road_from: keep × road_from × часов × (1 − decay) ÷ decay");
            Put("tracks.road_drop_days", Days(keep * road / cap), "сутки", "брошенная дорога сходит в тропу", TrackStage, "без ходьбы от cap до keep × road_from");
            Put("tracks.road_grass_days", Days(path / road), "сутки", "сошедшая в тропу дорога зарастает", TrackStage, "без ходьбы от keep × road_from до keep × path_from");
            Put("tracks.path_grass_days", Days(keep), "сутки", "свежая тропа зарастает", TrackStage, "без ходьбы от path_from до keep × path_from");
            Put("tracks.new_path_grass_days", Days(keep * path / fresh), "сутки", "тропа к новой постройке (14.6) зарастает", TrackStage,
                "без ходьбы от new_path до keep × path_from");
            Put("tracks.new_path_width_m", TrackWidth(t, fresh), "м", "ширина тропы к новой постройке (14.6)", TrackStage,
                "ширина при new_path проходов — по прямой между точками (path_from; width_path), (road_from; width_road), (cap; width_max)");
            Put("tracks.width_max_cells", t.WidthMax.D / b.Map.Size.CellM.D, "клетка", "ширина на пределе натоптанности в клетках", TrackStage, "width_max ÷ размер клетки");
        });
    }

    void MeetM()
    {
        if (b.Map.Meet is not { } m || b.Map.Tracks is not { } t)
        {
            Missing.Add(("meet", b.Map.Meet is null ? "map.meet" : "map.tracks", TrackStage));
            return;
        }
        Try("meet", TrackStage, () =>
        {
            Put("meet.yield_seconds", m.YieldTicks.D * b.Time.Clock.TickSeconds.D, "с", "уступка на ×1", TrackStage, "yield_ticks × длина тика");
            Put("meet.abreast_passes", AbreastPasses(t, m.AbreastFrom.D), "раз", "натоптанность, с которой встречные проходят плечом", TrackStage,
                "ширина доросла до abreast_from — обратно по прямой между точками ширины (13.10)");
        });
    }

    /// <summary>
    /// Ширина тропы при натоптанности w от path_from, м — как Trails.WidthCm в ядре, но в дробях: по прямой между точками
    /// (path_from; width_path), (road_from; width_road), (cap; width_max). Тропа к постройке не ниже порога тропы — проверка
    /// при загрузке. Ядро ещё держит ширину в пределах ступени клетки — ступень там отстаёт до боя часов и у дерева не выше
    /// тропы; здесь ступень — по самой w, и прямая из своих пределов не выходит.
    /// </summary>
    static double TrackWidth(TracksSection t, double w)
    {
        double p0 = t.PathFrom.D, p1 = t.RoadFrom.D, p2 = t.Cap.D, c0 = t.WidthPath.D, c1 = t.WidthRoad.D, c2 = t.WidthMax.D;
        return w >= p2 ? c2 : w <= p1 ? c0 + (c1 - c0) * (w - p0) / (p1 - p0) : c1 + (c2 - c1) * (w - p1) / (p2 - p1);
    }

    /// <summary>
    /// С какой натоптанности ширина не меньше abreast — обратная к <see cref="TrackWidth"/>: уже тропы — с порога тропы,
    /// шире предела — никогда.
    /// </summary>
    static double AbreastPasses(TracksSection t, double abreast)
    {
        double p0 = t.PathFrom.D, p1 = t.RoadFrom.D, p2 = t.Cap.D, c0 = t.WidthPath.D, c1 = t.WidthRoad.D, c2 = t.WidthMax.D;
        if (abreast <= c0) return p0;
        if (abreast <= c1) return p0 + (abreast - c0) / (c1 - c0) * (p1 - p0);
        if (abreast <= c2) return p1 + (abreast - c1) / (c2 - c1) * (p2 - p1);
        return double.PositiveInfinity;
    }
}
