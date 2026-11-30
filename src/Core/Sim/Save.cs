using System.Buffers.Binary;
using System.Globalization;
using System.Security.Cryptography;
using System.Text.Json;
using System.Text.Json.Serialization;
using Votchina.Core.Balance;
using Votchina.Core.Maps;

namespace Votchina.Core.Sim;

/// <summary>Сохранение не прочитать: старый формат, другие таблицы, испорченный файл. Текст — для человека.</summary>
public sealed class SaveException(string message) : Exception(message);

/// <summary>Запись и чтение сохранения, хэш состояния.</summary>

internal static partial class SaveIO
{
    static readonly JsonSerializerOptions SaveOptions = MakeSaveOptions(indent: true);
    static readonly JsonSerializerOptions HashOptions = MakeSaveOptions(indent: false);

    static JsonSerializerOptions MakeSaveOptions(bool indent)
    {
        var o = new JsonSerializerOptions
        {
            PropertyNamingPolicy = JsonNamingPolicy.SnakeCaseLower,
            UnmappedMemberHandling = JsonUnmappedMemberHandling.Disallow,
            RespectNullableAnnotations = true,
            RespectRequiredConstructorParameters = true,
            AllowDuplicateProperties = false,
            WriteIndented = indent,
            Encoder = System.Text.Encodings.Web.JavaScriptEncoder.UnsafeRelaxedJsonEscaping,
        };
        o.Converters.Add(new FxJsonConverter());
        o.Converters.Add(new JsonStringEnumConverter<EvKind>(namingPolicy: null, allowIntegerValues: false));
        o.Converters.Add(new JsonStringEnumConverter<Why>(namingPolicy: null, allowIntegerValues: false));
        o.MakeReadOnly(populateMissingResolver: true);
        return o;
    }

    /// <summary>
    /// Хэш состояния (закон 5): SHA-256 по каноническому сохранению состояния, первые 16 знаков.
    /// Учёт для книги, события показа и сверка законов в хэш не входят.
    /// </summary>
    public static string Hash(Game g) => HashOf(StateToDto(g));

    static string HashOf(StateDto state) =>
        Convert.ToHexStringLower(SHA256.HashData(JsonSerializer.SerializeToUtf8Bytes(state, HashOptions)))[..16];

    /// <summary>Сохранение — JSON; первое поле — номер формата.</summary>
    public static string Save(Game g)
    {
        var state = StateToDto(g);
        var file = new SaveFile
        {
            Format = SaveFormat.Number,
            Head = new SaveHead
            {
                Tables = g.B.Fingerprint, Region = g.W.Settings.Region, Season = g.W.Settings.Season.Key(), Size = g.W.Settings.Size,
                Time = g.Clock.Show(g.W.Tick), People = g.W.Residents.Count,
                Hash = HashOf(state),
            },
            State = state,
            Stats = StatsToDto(g),
        };
        return JsonSerializer.Serialize(file, SaveOptions);
    }

    /// <summary>
    /// Загрузить партию. Старый формат — отказ с прямым текстом (вопрос 9). Другие таблицы — отказ, если не разрешено явно.
    /// После загрузки хэш сверяется со шапкой: потерянное поле видно сразу, а не через сотню суток.
    /// </summary>
    public static Game Load(BalanceData b, string json, bool otherTables = false)
    {
        int format = ReadFormat(json);
        if (format != SaveFormat.Number)
            throw new SaveException(format < SaveFormat.Number
                ? $"сохранение от старой версии игры (формат {format}, сейчас {SaveFormat.Number}) — такие сохранения игра не загружает"
                : $"сохранение от более новой версии игры (формат {format}, сейчас {SaveFormat.Number})");
        SaveFile file;
        try { file = JsonSerializer.Deserialize<SaveFile>(json, SaveOptions) ?? throw new SaveException("пустое сохранение"); }
        catch (JsonException e) { throw new SaveException($"сохранение испорчено: {BalanceLoader.Translate(e.Message)} (путь {e.Path})"); }
        SaveNulls.Check(file);
        if (file.Head.Tables != b.Fingerprint && !otherTables)
            throw new SaveException($"сохранение сделано на других таблицах баланса ({file.Head.Tables}, сейчас {b.Fingerprint})");
        Game g;
        try
        {
            g = FromDto(b, file.State);
            StatsFromDto(g, file.Stats);
        }
        catch (Exception e) when (e is ArgumentException or KeyNotFoundException or IndexOutOfRangeException or OverflowException
                                      or InvalidOperationException or FormatException)
        {
            // порча файла — отказ с текстом, а не падение кода (проверка ядра 30.11)
            throw new SaveException($"сохранение испорчено: {e.Message}");
        }
        string hash = Hash(g);
        if (hash != file.Head.Hash)
            throw new SaveException($"после загрузки хэш {hash}, а в шапке {file.Head.Hash}: сохранение испорчено или схема разошлась");
        return g;
    }

    /// <summary>Номер формата — первое поле, читаем его раньше всего остального.</summary>
    static int ReadFormat(string json)
    {
        try
        {
            var r = new Utf8JsonReader(System.Text.Encoding.UTF8.GetBytes(json));
            if (r.Read() && r.TokenType == JsonTokenType.StartObject && r.Read() && r.TokenType == JsonTokenType.PropertyName
                && r.ValueTextEquals("format") && r.Read() && r.TokenType == JsonTokenType.Number && r.TryGetInt32(out int n))
                return n;
        }
        catch (JsonException) { }
        throw new SaveException("это не сохранение «Вотчины»: первое поле файла — не номер формата");
    }

    static StateDto StateToDto(Game g) => new()
    {
        Settings = new SettingsDto
        {
            Seed = g.W.Settings.Seed.ToString("x16", CultureInfo.InvariantCulture), Size = g.W.Settings.Size, Season = g.W.Settings.Season.Key(),
            Region = g.W.Settings.Region, Hunger = g.W.Settings.Hunger, Disease = g.W.Settings.Disease,
        },
        Tick = g.W.Tick, NextId = g.W.NextId, NextSeq = g.W.NextSeq, Rng = g.W.Rng.State,
        Events = [.. g.W.Events.InOrder().Select(e => new EvDto { Tick = e.Tick, Seq = e.Seq, Kind = e.Kind, A = e.A, B = e.B })],
        Map = MapToDto(g.W.Map),
        Settlements = [.. g.W.Settlements.Select(s => new SettlementDto { Id = s.Id, Kuna = s.Kuna })],
        Buildings = [.. g.W.Buildings.Select(x => new BuildingDto
        {
            Id = x.Id, Settlement = x.Settlement, Type = x.Type, Cx = x.Cx, Cy = x.Cy, Angle = x.Angle, Built = x.Built, Base = x.BaseCm,
            Stock = x.Stock is { } inv ? StockToDto(g, inv) : null,
        })],
        Residents = [.. g.W.Residents.Select(r => new ResidentDto
        {
            Id = r.Id, Settlement = r.Settlement, Role = r.Role, House = r.House, X = r.X, Y = r.Y,
            Training = r.Training, Service = r.Service, Gear = [.. r.Gear],
            Path = [.. r.Path], PathAt = r.PathAt, Progress = r.Progress, Target = r.Target, TargetBuilding = r.TargetBuilding, Free = r.Free, PathSeq = r.PathSeq, Hold = r.Hold,
        })],
        PathRequests = [.. g.W.PathRequests.Select(q => new PathRequestDto { Seq = q.Seq, Resident = q.Resident, To = q.To, Free = q.Free, Building = q.Building })],
    };

    static Dictionary<string, Fx> StockToDto(Game g, Inventory inv)
    {
        var d = new Dictionary<string, Fx>(StringComparer.Ordinal);
        for (int i = 0; i < inv.Goods; i++)
            if (inv[i].Raw != 0) d[g.B.Goods.Goods[i].Id] = inv[i];
        return d;
    }

    static MapDto MapToDto(MapData m) => new()
    {
        Size = m.Size, StartX = m.StartX, StartY = m.StartY,
        Height = B64(m.Height), Land = Convert.ToBase64String(m.LandLayer), Fertility = B64(m.Fertility),
        Trees = Convert.ToBase64String(m.TreeLayer), Growth = Convert.ToBase64String(m.Growth),
        Items = Convert.ToBase64String(m.ItemLayer), Water = Convert.ToBase64String(m.WaterLayer),
        Surface = Convert.ToBase64String(m.SurfaceLayer), Wear = B64(m.Wear),
        Waters = [.. m.Waters.Select(w => new WaterDto { Id = w.Id, River = w.River, Cells = w.Cells, Fish = w.Fish })],
    };

    static string B64(short[] a)
    {
        var bytes = new byte[a.Length * 2];
        for (int i = 0; i < a.Length; i++) BinaryPrimitives.WriteInt16LittleEndian(bytes.AsSpan(2 * i), a[i]);
        return Convert.ToBase64String(bytes);
    }

    static string B64(int[] a)
    {
        var bytes = new byte[a.Length * 4];
        for (int i = 0; i < a.Length; i++) BinaryPrimitives.WriteInt32LittleEndian(bytes.AsSpan(4 * i), a[i]);
        return Convert.ToBase64String(bytes);
    }

    static void FromB64(string s, int[] into, string what)
    {
        byte[] bytes = Bytes(s, into.Length * 4, what);
        for (int i = 0; i < into.Length; i++) into[i] = BinaryPrimitives.ReadInt32LittleEndian(bytes.AsSpan(4 * i));
    }

    static void FromB64(string s, short[] into, string what)
    {
        byte[] bytes = Bytes(s, into.Length * 2, what);
        for (int i = 0; i < into.Length; i++) into[i] = BinaryPrimitives.ReadInt16LittleEndian(bytes.AsSpan(2 * i));
    }

    static byte[] Bytes(string s, int length, string what)
    {
        byte[] bytes;
        try { bytes = Convert.FromBase64String(s); }
        catch (FormatException) { throw new SaveException($"слой карты «{what}» не base64"); }
        return bytes.Length == length ? bytes : throw new SaveException($"слой карты «{what}»: {bytes.Length} байт, а нужно {length}");
    }

    static StatsDto StatsToDto(Game g) => new()
    {
        Settlements = [.. g.W.Settlements.Select(s => new FlowsDto
        {
            Settlement = s.Id,
            HourStart = HourStartToDto(g, s.Flows),
            Hour = FlowsToDto(g, s.Flows.Hour),
            Day = FlowsToDto(g, s.Flows.Day),
            Yesterday = FlowsToDto(g, s.Flows.Yesterday),
        })],
    };

    static string RowName(Game g, int row) => row < g.GoodCount ? g.B.Goods.Goods[row].Id : "kuna";

    static int RowOf(Game g, string name) => name == "kuna" ? g.GoodCount : g.Good(name) is >= 0 and var i ? i : throw new SaveException($"в учёте товар «{name}», которого нет в таблицах");

    static Dictionary<string, Fx> HourStartToDto(Game g, Flows f)
    {
        var d = new Dictionary<string, Fx>(StringComparer.Ordinal);
        for (int row = 0; row <= f.Goods; row++)
            if (f.HourStart[row] != 0) d[RowName(g, row)] = new Fx(f.HourStart[row]);
        return d;
    }

    static FlowDto[] FlowsToDto(Game g, long[,] t)
    {
        var list = new List<FlowDto>();
        for (int row = 0; row < t.GetLength(0); row++)
            for (int w = 1; w < t.GetLength(1); w++)
                if (t[row, w] != 0) list.Add(new FlowDto { Good = RowName(g, row), Why = (Why)w, Amount = new Fx(t[row, w]) });
        return [.. list];
    }

    static void FlowsFromDto(Game g, FlowDto[] list, long[,] into)
    {
        foreach (var x in list) into[RowOf(g, x.Good), (int)x.Why] = x.Amount.Raw;
    }

    /// <summary>
    /// Учёт для книги в хэш не входит, поэтому сверяется здесь: закон 1 на начало загрузки — начало часа плюс движения часа
    /// равно запасу, по каждому товару и по кунам; причина и знак движения сходятся. Иначе — порча файла.
    /// </summary>
    static void StatsFromDto(Game g, StatsDto s)
    {
        var seen = new HashSet<int>();
        foreach (var f in s.Settlements)
        {
            if (f.Settlement < 1 || f.Settlement > g.W.Settlements.Count)
                throw new SaveException($"учёт поселения {f.Settlement}: такого поселения нет");
            if (!seen.Add(f.Settlement)) throw new SaveException($"учёт поселения {f.Settlement} записан дважды");
            var flows = g.Settlement(f.Settlement).Flows;
            foreach (var (name, v) in f.HourStart) flows.HourStart[RowOf(g, name)] = v.Raw;
            FlowsFromDto(g, f.Hour, flows.Hour);
            FlowsFromDto(g, f.Day, flows.Day);
            FlowsFromDto(g, f.Yesterday, flows.Yesterday);
            CheckHour(g, g.Settlement(f.Settlement));
        }
        if (seen.Count != g.W.Settlements.Count) throw new SaveException("учёт есть не у всех поселений");
    }

    static void CheckHour(Game g, Settlement st)
    {
        var f = st.Flows;
        CheckSigns(g, st, f.Day, "за сутки");
        CheckSigns(g, st, f.Yesterday, "за вчера");
        for (int row = 0; row <= f.Goods; row++)
        {
            long net = 0;
            for (int w = 1; w <= Whys.Count; w++)
            {
                long v = f.Hour[row, w];
                if (!SignFits(w, v))
                    throw new SaveException($"учёт поселения {st.Id}, {RowName(g, row)}: «{((Why)w).Ru()}» с обратным знаком");
                net = checked(net + v);
            }
            long now = row < f.Goods ? Ledger.Total(g, st.Id, row) : st.Kuna.Raw;
            if (checked(f.HourStart[row] + net) != now)
                throw new SaveException($"учёт поселения {st.Id}, {RowName(g, row)}: начало часа {new Fx(f.HourStart[row])} и движения {new Fx(net)} не дают запас {new Fx(now)}");
        }
    }

    /// <summary>Движение с причиной знака sign (приход +, расход −) не бывает с обратным знаком; у причин без знака — любое.</summary>
    static bool SignFits(int why, long v)
    {
        int sign = ((Why)why).Sign();
        return v == 0 || sign == 0 || Math.Sign(v) == sign;
    }

    /// <summary>Знаки в таблицах за сутки и за вчера — по тому же правилу, что за час: учёт для показа тоже не врёт.</summary>
    static void CheckSigns(Game g, Settlement st, long[,] table, string when)
    {
        for (int row = 0; row < table.GetLength(0); row++)
            for (int w = 1; w <= Whys.Count; w++)
                if (!SignFits(w, table[row, w]))
                    throw new SaveException($"учёт поселения {st.Id} {when}, {RowName(g, row)}: «{((Why)w).Ru()}» с обратным знаком");
    }
}
