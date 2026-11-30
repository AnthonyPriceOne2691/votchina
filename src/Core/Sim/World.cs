using Votchina.Core.Maps;

namespace Votchina.Core.Sim;

/// <summary>
/// Настройки партии — выбираются до старта и не меняются (сезон карты — закон 13). Зерно — одна и та же карта и игра.
/// </summary>
public sealed record Settings(ulong Seed, int Size, Season Season, string Region = "north", bool Hunger = true, bool Disease = true);

/// <summary>
/// Состояние партии — всё, что входит в сохранение и хэш (разведка 03, приложение Б). Кэши сюда не кладём:
/// они пересобираются и не должны менять ход игры. Между сущностями — номера, а не ссылки.
/// </summary>
public sealed class World
{
    public required Settings Settings { get; init; }
    /// <summary>Сколько тиков прошло с полуночи первых суток.</summary>
    public long Tick { get; internal set; }
    /// <summary>Следующий номер сущности: номера общие у построек и жителей, не повторяются.</summary>
    public int NextId { get; internal set; } = 1;
    /// <summary>Следующий порядковый номер события.</summary>
    public long NextSeq { get; internal set; } = 1;
    /// <summary>Поток случайности мира («world»); у карты свой поток, он нужен только при создании.</summary>
    public required Rng Rng { get; init; }
    public required MapData Map { get; init; }
    /// <summary>Поселения по номеру: Settlements[i].Id == i + 1.</summary>
    public List<Settlement> Settlements { get; } = [];
    /// <summary>Постройки и стройки по возрастанию номера.</summary>
    public BuildingList Buildings { get; } = new();
    /// <summary>Жители по возрастанию номера.</summary>
    public List<Resident> Residents { get; } = [];
    public Agenda Events { get; } = new();
    /// <summary>Очередь запросов пути по порядку подачи (механика 13.7): её разбирает тик с бюджетом в узлах.</summary>
    public List<PathRequest> PathRequests { get; } = [];
}

/// <summary>Событие для показа и звука: «стройка заложена», «отказ». Правила о нём не знают, в хэш оно не входит.</summary>
/// <remarks>Other — второй участник (встречный), At — тик, к которому событие (у «встреча скоро» — когда начнётся уступка).</remarks>
public readonly record struct GameEvent(string Kind, int Id, int X, int Y, string Text, int Other = 0, long At = 0);
