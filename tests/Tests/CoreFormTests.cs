using System.Collections;
using System.Collections.Immutable;
using System.Reflection;
using System.Reflection.Emit;
using System.Runtime.CompilerServices;
using Votchina.Core;

namespace Votchina.Tests;

/// <summary>
/// Устройство ядра (вопрос 8, разведка 03, приложение В): в Core нет double и float, нет часов, System.Random,
/// потоков и изменяемых статических полей. Ищем не в тексте, а в собранном коде: дробный литерал, Math.Sqrt
/// или «var x = 1.5» видны как команды IL с дробными числами, а запрещённое — как вызов чужого типа.
/// </summary>
public static class CoreFormTests
{
    static Type[] CoreTypes() => typeof(Fx).Assembly.GetTypes();

    [Test("вопрос 8")]
    public static void Core_has_no_floating_point_and_no_clocks()
    {
        var found = CodeScan.Scan(CoreTypes());
        Assert.True(found.Count == 0, "в ядре запрещённое:\n  " + string.Join("\n  ", found.Take(30)));
        Assert.True(CodeScan.MethodsSeen(CoreTypes()) > 100, "проверка что-то смотрит: методов ядра больше 100");
    }

    [Probe("ядро: нет дробных")]
    [Test("вопрос 8")]
    public static void Probe_scan_catches_planted_floats()
    {
        string Only(Type t) => string.Join("; ", CodeScan.Scan([t]));
        Assert.Contains("дробное", Only(typeof(Planted.HalfByDouble)), "умножение на 0,5");
        Assert.Contains("дробное", Only(typeof(Planted.SqrtCall)), "Math.Sqrt");
        Assert.Contains("дробное", Only(typeof(Planted.FloatField)), "поле float");
        Assert.Contains("дробное", Only(typeof(Planted.DecimalState)), "поле decimal — дробное состояние");
        Assert.Contains("дробное", Only(typeof(Planted.DoubleInLambda)), "double внутри лямбды");
        Assert.Equal(0, CodeScan.Scan([typeof(Planted.Clean)]).Count, "чистый код — без находок");
    }

    [Probe("ядро: нет часов и чужого случая")]
    [Test("разведка 03, приложение В")]
    public static void Probe_scan_catches_clocks_random_and_threads()
    {
        string Only(Type t) => string.Join("; ", CodeScan.Scan([t]));
        Assert.Contains("System.Random", Only(typeof(Planted.UsesRandom)), "System.Random");
        Assert.Contains("DateTime", Only(typeof(Planted.UsesClock)), "DateTime.Now");
        Assert.Contains("Stopwatch", Only(typeof(Planted.UsesStopwatch)), "Stopwatch");
        Assert.Contains("Monitor", Only(typeof(Planted.UsesLock)), "lock");
        Assert.Contains("GetHashCode", Only(typeof(Planted.UsesStringHash)), "string.GetHashCode");
        Assert.Contains("RandomNumberGenerator", Only(typeof(Planted.UsesCryptoRandom)), "RandomNumberGenerator.GetInt32");
        Assert.Contains("GetHashCode", Only(typeof(Planted.UsesComparerHash)), "StringComparer.Ordinal.GetHashCode");
        Assert.Contains("GetHashCode", Only(typeof(Planted.UsesRuntimeHash)), "RuntimeHelpers.GetHashCode");
        Assert.Contains("ThreadPool", Only(typeof(Planted.UsesThreadPool)), "ThreadPool.QueueUserWorkItem");
        Assert.Contains("Environment", Only(typeof(Planted.UsesEnvironment)), "Environment.ProcessorCount");
        Assert.Contains("Process", Only(typeof(Planted.UsesProcess)), "Process — диагностика классом, а не списком");
        Assert.Contains("System.GC", Only(typeof(Planted.UsesGc)), "GC.GetTotalMemory");
        Assert.Contains("GetRandomFileName", Only(typeof(Planted.UsesTempName)), "Path.GetRandomFileName");
        Assert.Contains("ImmutableHashSet", Only(typeof(Planted.UsesImmutableHashSet)), "ImmutableHashSet — обход по хэшу процесса");
        Assert.Contains("ImmutableDictionary", Only(typeof(Planted.UsesImmutableMap)), "ImmutableDictionary");
        Assert.Contains("Concurrent", Only(typeof(Planted.UsesConcurrent)), "ConcurrentDictionary");
        Assert.Contains("Frozen", Only(typeof(Planted.UsesFrozen)), "FrozenSet");
        Assert.Contains("GetHashCode", Only(typeof(Planted.HashInLocalFunction)), "GetHashCode в локальной функции");
        Assert.Contains("Environment", Only(typeof(Planted.ThreadIdInLambda)), "номер потока в лямбде");
        Assert.Contains("Environment", Only(typeof(Planted.ThreadIdInIterator)), "номер потока в теле итератора — это наш код");
        Assert.Contains("Hashtable", Only(typeof(Planted.UsesHashtable)), "Hashtable — порядок от хэша процесса");
        Assert.Contains("StringDictionary", Only(typeof(Planted.UsesStringMap)), "StringDictionary");
        Assert.Contains("HybridDictionary", Only(typeof(Planted.UsesHybridMap)), "HybridDictionary");
        Assert.Contains("Shuffle", Only(typeof(Planted.UsesShuffle)), "Enumerable.Shuffle — Random.Shared");
    }

    [Test("разведка 03, приложение В")]
    public static void Scan_spares_only_record_members_and_iterators()
    {
        Assert.Equal(0, CodeScan.Scan([typeof(Planted.RecordPair)]).Count, "хэш в членах записи от компилятора — можно: " + string.Join("; ", CodeScan.Scan([typeof(Planted.RecordPair)])));
        Assert.Equal(0, CodeScan.Scan([typeof(Planted.RecordStructPair)]).Count, "и у записи-структуры");
        Assert.Equal(0, CodeScan.Scan([typeof(Planted.Iterator)]).Count, "номер потока в машине итератора — можно: " + string.Join("; ", CodeScan.Scan([typeof(Planted.Iterator)])));
        Assert.Equal(0, CodeScan.Scan([typeof(Planted.OrderedCollections)]).Count, "ImmutableArray, HashSet и Dictionary — можно");
        // у безымянного типа Equals и GetHashCode тоже от компилятора, но он не запись: хэш его строки — от процесса
        string anon = string.Join("; ", CodeScan.Scan([Planted.AnonymousPair.Make().GetType()]));
        Assert.Contains("GetHashCode", anon, "безымянный тип — не запись, его хэш считается");
        Assert.Contains("GetHashCode", string.Join("; ", CodeScan.Scan([typeof(Planted.FakeGenerated)])),
            "пометка «от компилятора» в обычном классе — не член записи: ею запрет не обойти");
    }

    [Test("разведка 03, приложение В")]
    public static void Core_has_no_mutable_statics()
    {
        var found = CodeScan.MutableStatics(CoreTypes());
        Assert.True(found.Count == 0, "изменяемые статические поля в ядре (скрытое состояние, мешают гонять карты потоками):\n  " + string.Join("\n  ", found));
    }

    [Probe("ядро: нет изменяемых статических полей")]
    [Test("разведка 03, приложение В")]
    public static void Probe_statics_catches_planted_fields()
    {
        Assert.Equal(1, CodeScan.MutableStatics([typeof(Planted.StaticCounter)]).Count, "static int");
        Assert.Equal(1, CodeScan.MutableStatics([typeof(Planted.StaticArray)]).Count, "static readonly int[] — содержимое меняется");
        Assert.Equal(0, CodeScan.MutableStatics([typeof(Planted.Clean)]).Count, "const и readonly строка — можно");
    }
}

/// <summary>Сканер собранного кода: команды IL, подписи методов, поля и локальные переменные.</summary>
public static class CodeScan
{
    const BindingFlags All = BindingFlags.Public | BindingFlags.NonPublic | BindingFlags.Static | BindingFlags.Instance | BindingFlags.DeclaredOnly;

    static readonly (OpCode[] One, OpCode[] Two) Ops = BuildOps();

    static (OpCode[], OpCode[]) BuildOps()
    {
        var one = new OpCode[256];
        var two = new OpCode[256];
        foreach (var f in typeof(OpCodes).GetFields(BindingFlags.Public | BindingFlags.Static))
        {
            var op = (OpCode)f.GetValue(null)!;
            ushort v = unchecked((ushort)op.Value);
            if (op.Size == 1) one[v] = op;
            else two[v & 0xff] = op;
        }
        return (one, two);
    }

    /// <summary>Чужие типы, которых в правилах быть не должно: часы, чужой случай, потоки, хэш процесса.</summary>
    static readonly HashSet<string> BannedTypes = new(StringComparer.Ordinal)
    {
        "System.Random", "System.Diagnostics.Stopwatch", "System.Threading.Thread", "System.Threading.Tasks.Task",
        "System.Threading.Tasks.Task`1", "System.Threading.Tasks.ValueTask", "System.Threading.Tasks.Parallel",
        "System.Threading.Monitor", "System.Threading.Interlocked", "System.Threading.Timer", "System.HashCode",
        "System.MathF", "System.TimeProvider", "System.Guid", "System.GC",
    };

    /// <summary>Отдельные члены: системные часы и хэш строки, который меняется от запуска к запуску.</summary>
    static readonly HashSet<string> BannedMembers = new(StringComparer.Ordinal)
    {
        "System.DateTime.get_Now", "System.DateTime.get_UtcNow", "System.DateTime.get_Today",
        "System.DateTimeOffset.get_Now", "System.DateTimeOffset.get_UtcNow",
        "System.Environment.get_TickCount", "System.Environment.get_TickCount64",
        "System.String.GetHashCode", "System.Object.GetHashCode",
        "System.IO.Path.GetRandomFileName", "System.IO.Path.GetTempFileName", "System.IO.Path.GetTempPath",
        "System.Linq.Enumerable.Shuffle",
    };

    public static int MethodsSeen(IEnumerable<Type> types) => WithNested(types).Sum(t => Methods(t).Count());

    static IEnumerable<MethodBase> Methods(Type t) =>
        t.GetMethods(All).Cast<MethodBase>().Concat(t.GetConstructors(All));

    /// <summary>Типы и все вложенные в них — там живут лямбды и замыкания (класс «&lt;&gt;c»).</summary>
    static List<Type> WithNested(IEnumerable<Type> types)
    {
        var seen = new HashSet<Type>();
        var list = new List<Type>();
        void Add(Type t)
        {
            if (!seen.Add(t)) return;
            list.Add(t);
            foreach (var n in t.GetNestedTypes(BindingFlags.Public | BindingFlags.NonPublic)) Add(n);
        }
        foreach (var t in types) Add(t);
        return list;
    }

    public static List<string> Scan(IEnumerable<Type> types)
    {
        var found = new List<string>();
        foreach (var t in WithNested(types))
        {
            foreach (var f in t.GetFields(All))
            {
                if (IsFloat(f.FieldType) || f.FieldType == typeof(decimal))
                    found.Add($"{Name(t)}.{f.Name}: дробное поле {f.FieldType.Name}");
            }
            foreach (var m in Methods(t)) ScanMethod(t, m, found);
        }
        return found;
    }

    static void ScanMethod(Type t, MethodBase m, List<string> found)
    {
        string where = $"{Name(t)}.{m.Name}";
        if (m is MethodInfo mi && IsFloat(mi.ReturnType)) found.Add($"{where}: дробное — возвращает {mi.ReturnType.Name}");
        foreach (var p in m.GetParameters())
            if (IsFloat(p.ParameterType)) found.Add($"{where}: дробное — параметр {p.Name}: {p.ParameterType.Name}");
        var body = m.GetMethodBody();
        if (body is null) return;
        foreach (var local in body.LocalVariables)
            if (IsFloat(local.LocalType)) found.Add($"{where}: дробное — локальная {local.LocalType.Name}");
        byte[]? il = body.GetILAsByteArray();
        if (il is not null) ScanIl(t, m, il, where, found, generated: IsRecordMember(t, m), machine: IsIteratorSetup(t, m));
    }

    /// <summary>Члены записи (record), что пишет компилятор: им можно звать GetHashCode полей. Локальным функциям и лямбдам — нельзя.</summary>
    static readonly HashSet<string> RecordMembers = new(StringComparer.Ordinal)
    {
        "GetHashCode", "Equals", "ToString", "PrintMembers", "op_Equality", "op_Inequality", "<Clone>$", "get_EqualityContract",
    };

    static bool IsRecordMember(Type t, MethodBase m) =>
        m.IsDefined(typeof(CompilerGeneratedAttribute), false) && RecordMembers.Contains(m.Name)
        && t.GetMethod("PrintMembers", All) is { } pm && pm.IsDefined(typeof(CompilerGeneratedAttribute), false);

    /// <summary>
    /// Машина состояний итератора (yield) — тип компилятора, который сам перечисляет (замыкание лямбды — не она), —
    /// и только её конструктор и GetEnumerator: там компилятор спрашивает номер потока. В MoveNext — наш код, его проверяем.
    /// </summary>
    static bool IsIteratorSetup(Type t, MethodBase m) =>
        t.IsDefined(typeof(CompilerGeneratedAttribute), false) && typeof(IEnumerator).IsAssignableFrom(t)
        && (m is ConstructorInfo || m.Name.EndsWith("GetEnumerator", StringComparison.Ordinal));

    static void ScanIl(Type t, MethodBase m, byte[] il, string where, List<string> found, bool generated, bool machine)
    {
        var typeArgs = t.IsGenericType ? t.GetGenericArguments() : null;
        var methodArgs = m.IsGenericMethod ? m.GetGenericArguments() : null;
        int i = 0;
        while (i < il.Length)
        {
            OpCode op = il[i] == 0xFE ? Ops.Two[il[i + 1]] : Ops.One[il[i]];
            i += op.Size;
            string name = op.Name ?? "";
            if (name.EndsWith(".r4", StringComparison.Ordinal) || name.EndsWith(".r8", StringComparison.Ordinal)
                || name is "conv.r.un" or "ckfinite")
                found.Add($"{where}: дробное — команда {name}");
            if (op.OperandType is OperandType.InlineMethod or OperandType.InlineField or OperandType.InlineType or OperandType.InlineTok)
                CheckToken(m.Module, BitConverter.ToInt32(il, i), typeArgs, methodArgs, where, found, generated, machine);
            i += OperandSize(op.OperandType, il, i);
        }
    }

    static void CheckToken(Module module, int token, Type[]? typeArgs, Type[]? methodArgs, string where, List<string> found, bool generated, bool machine)
    {
        MemberInfo? member;
        try { member = module.ResolveMember(token, typeArgs, methodArgs); }
        catch (ArgumentException) { return; }
        switch (member)
        {
            case MethodBase mb:
                // итератор (yield) — машина состояний компилятора — спрашивает номер потока; на ход игры это не влияет.
                // Только итератор: лямбда тоже живёт в типе компилятора, но её код пишем мы (проверка ядра 30.11)
                if (machine && mb.DeclaringType == typeof(Environment) && mb.Name == "get_CurrentManagedThreadId") break;
                CheckOwner(mb.DeclaringType, mb.Name, where, found);
                // хэш процесса меняется от запуска к запуску; записи (record) зовут его в своих членах от компилятора — их не считаем,
                // а локальные функции и лямбды, хоть тоже от компилятора, — считаем
                if (mb.Name == "GetHashCode" && !generated) found.Add($"{where}: запрещено — GetHashCode ({Name(mb.DeclaringType)})");
                if (mb is MethodInfo mi && IsFloat(mi.ReturnType)) found.Add($"{where}: дробное — вызов {Name(mb.DeclaringType)}.{mb.Name}");
                else if (mb.GetParameters().Any(p => IsFloat(p.ParameterType))) found.Add($"{where}: дробное — вызов {Name(mb.DeclaringType)}.{mb.Name}");
                break;
            case FieldInfo fi:
                CheckOwner(fi.DeclaringType, fi.Name, where, found);
                if (IsFloat(fi.FieldType)) found.Add($"{where}: дробное — поле {Name(fi.DeclaringType)}.{fi.Name}");
                break;
            case Type ty:
                if (IsFloat(ty)) found.Add($"{where}: дробное — тип {ty.Name}");
                CheckOwner(ty, "", where, found);
                break;
        }
    }

    static void CheckOwner(Type? owner, string member, string where, List<string> found)
    {
        if (owner is null) return;
        string full = owner.IsGenericType ? owner.GetGenericTypeDefinition().FullName ?? "" : owner.FullName ?? "";
        string ns = owner.Namespace ?? "";
        if (BannedTypes.Contains(full) || BannedByClass(owner, ns, full)) found.Add($"{where}: запрещено — {full}");
        else if (member.Length > 0 && BannedMembers.Contains($"{full}.{member}")) found.Add($"{where}: запрещено — {full}.{member}");
    }

    /// <summary>
    /// Запреты классами, а не списком (проверка ядра 30.11: список пропустил 4 из 5): всё про потоки, всякий генератор
    /// «Random», переменные среды и часы процесса, диагностика (кроме атрибутов анализа). И коллекции, чей порядок обхода
    /// идёт от хэша процесса: ImmutableHashSet, ImmutableDictionary, Frozen, Concurrent, старые без обобщений и «особые»
    /// (Hashtable, StringDictionary, HybridDictionary; их интерфейсы можно — их реализует и машина итератора).
    /// HashSet и Dictionary можно, но с правилом: их обходят по истории вставок и удалений, и живой словарь после удаления
    /// и он же после загрузки дают разный порядок. Поэтому в состоянии мира словари и множества не обходят — только списки
    /// или отсортированные ключи (сейчас в World их нет; кэши вне состояния — можно).
    /// </summary>
    static bool BannedByClass(Type owner, string ns, string full) =>
        ns == "System.Threading" || ns.StartsWith("System.Threading.", StringComparison.Ordinal)
        || owner.Name.Contains("Random", StringComparison.Ordinal)
        || (ns == "System.Collections" && !owner.IsInterface) || ns == "System.Collections.Specialized"
        || (ns == "System" && owner.Name == "Environment")
        || ((ns == "System.Diagnostics" || ns.StartsWith("System.Diagnostics.", StringComparison.Ordinal)) && !ns.StartsWith("System.Diagnostics.CodeAnalysis", StringComparison.Ordinal))
        || ns is "System.Collections.Concurrent" or "System.Collections.Frozen"
        || full.StartsWith("System.Collections.Immutable.ImmutableHashSet", StringComparison.Ordinal)
        || full.StartsWith("System.Collections.Immutable.ImmutableDictionary", StringComparison.Ordinal);

    static int OperandSize(OperandType t, byte[] il, int at) => t switch
    {
        OperandType.InlineNone => 0,
        OperandType.ShortInlineBrTarget or OperandType.ShortInlineI or OperandType.ShortInlineVar => 1,
        OperandType.InlineVar => 2,
        OperandType.InlineI8 or OperandType.InlineR => 8,
        OperandType.InlineSwitch => 4 + 4 * BitConverter.ToInt32(il, at),
        _ => 4,
    };

    /// <summary>float, double, Half — и они же внутри массива, ссылки, указателя или обобщённого типа (double?, List&lt;double&gt;).</summary>
    public static bool IsFloat(Type t)
    {
        if (t == typeof(float) || t == typeof(double) || t == typeof(Half)) return true;
        if (t.HasElementType) return IsFloat(t.GetElementType()!);
        return t.IsGenericType && !t.IsGenericTypeDefinition && t.GetGenericArguments().Any(IsFloat);
    }

    /// <summary>Статические поля, которые можно поменять: не readonly, или readonly-массив (меняется содержимое).</summary>
    public static List<string> MutableStatics(IEnumerable<Type> types)
    {
        var found = new List<string>();
        foreach (var t in types.Where(t => !t.IsDefined(typeof(CompilerGeneratedAttribute), false)))
            foreach (var f in t.GetFields(BindingFlags.Public | BindingFlags.NonPublic | BindingFlags.Static | BindingFlags.DeclaredOnly))
            {
                if (f.IsLiteral || f.Name.StartsWith('<') || f.IsDefined(typeof(CompilerGeneratedAttribute), false)) continue;
                if (!f.IsInitOnly) found.Add($"{Name(t)}.{f.Name}: static без readonly");
                else if (f.FieldType.IsArray) found.Add($"{Name(t)}.{f.Name}: static readonly массив — содержимое можно поменять (ImmutableArray или ReadOnlySpan)");
            }
        return found;
    }

    static string Name(Type? t) => t is null ? "?" : t.DeclaringType is { } d ? Name(d) + "+" + t.Name : t.Name;
}

/// <summary>Подсадки для сканера: каждый класс — одна нарочная ошибка своего класса.</summary>
public static class Planted
{
    public static class HalfByDouble { public static long Half(long x) => (long)(x * 0.5); }
    public static class SqrtCall { public static long Root(long x) => (long)Math.Sqrt(x); }
    public sealed class FloatField { public float Speed { get; set; } }
    public sealed class DecimalState { public decimal Kuna { get; set; } }
    public static class DoubleInLambda { public static Func<long, long> Make() => x => (long)(x / 3.0); }
    public static class UsesRandom { public static int Roll() => new Random(1).Next(6); }
    public static class UsesClock { public static long Now() => DateTime.Now.Ticks; }
    public static class UsesStopwatch { public static long Ms() => System.Diagnostics.Stopwatch.GetTimestamp(); }
    public static class UsesStringHash { public static int H(string s) => s.GetHashCode(StringComparison.Ordinal); }
    public static class UsesCryptoRandom { public static int Roll() => System.Security.Cryptography.RandomNumberGenerator.GetInt32(6); }
    public static class UsesComparerHash { public static int H(string s) => StringComparer.Ordinal.GetHashCode(s); }
    public static class UsesRuntimeHash { public static int H(object o) => RuntimeHelpers.GetHashCode(o); }
    public static class UsesThreadPool { public static bool Go() => ThreadPool.QueueUserWorkItem(_ => { }); }
    public static class UsesEnvironment { public static int Cores() => Environment.ProcessorCount; }
    public static class UsesProcess { public static string Name() => System.Diagnostics.Process.GetCurrentProcess().ProcessName; }
    public static class UsesGc { public static long Bytes() => GC.GetTotalMemory(false); }
    public static class UsesTempName { public static string Name() => System.IO.Path.GetRandomFileName(); }
    public static class UsesImmutableHashSet { public static int N() => ImmutableHashSet.Create(1, 2).Count; }
    public static class UsesImmutableMap { public static int N() => ImmutableDictionary<int, int>.Empty.Add(1, 2).Count; }
    public static class UsesConcurrent { public static int N() => new System.Collections.Concurrent.ConcurrentDictionary<int, int>().Count; }
    public static class UsesFrozen { public static int N() => System.Collections.Frozen.FrozenSet.ToFrozenSet([1, 2]).Count; }
    public static class HashInLocalFunction
    {
        public static int H(string s)
        {
            return Inner();
            int Inner() => EqualityComparer<string>.Default.GetHashCode(s);
        }
    }
    public static class ThreadIdInLambda { public static Func<int> Make() => () => Environment.CurrentManagedThreadId; }
    public static class ThreadIdInIterator
    {
        public static IEnumerable<int> Ids()
        {
            yield return Environment.CurrentManagedThreadId;
        }
    }
    public static class UsesHashtable { public static int N() => new System.Collections.Hashtable { [1] = 2 }.Count; }
    public static class UsesStringMap { public static int N() => new System.Collections.Specialized.StringDictionary { ["a"] = "b" }.Count; }
    public static class UsesHybridMap { public static int N() => new System.Collections.Specialized.HybridDictionary { [1] = 2 }.Count; }
    public static class UsesShuffle
    {
        static readonly int[] Items = [1, 2, 3];
        public static int First() => Items.Shuffle().First();
    }
    public static class AnonymousPair { public static object Make() => new { A = 1, B = "b" }; }

    /// <summary>Метод с пометкой «от компилятора» в обычном классе (без PrintMembers): исключение для записей его не покрывает.</summary>
    public sealed class FakeGenerated
    {
        [CompilerGenerated]
        public override int GetHashCode() => EqualityComparer<string>.Default.GetHashCode("x");

        public override bool Equals(object? obj) => ReferenceEquals(this, obj);
    }
    public sealed record RecordPair(int A, string B);
    public readonly record struct RecordStructPair(int A, long B);
    public static class Iterator
    {
        public static IEnumerable<int> Count(int n)
        {
            for (int i = 0; i < n; i++) yield return i;
        }
    }
    public static class OrderedCollections
    {
        public static int N()
        {
            var set = new HashSet<int> { 1, 2 };
            var map = new Dictionary<string, int>(StringComparer.Ordinal) { ["a"] = 1 };
            return ImmutableArray.Create(1, 2).Length + set.Count + map.Count;
        }
    }
    public static class StaticCounter { static int count; public static int Next() => ++count; }
    public static class StaticArray { public static readonly int[] Table = [1, 2, 3]; }

    public static class UsesLock
    {
        static readonly object Gate = new();
        public static int Locked(int x) { lock (Gate) { return x + 1; } }
    }

    public static class Clean
    {
        public const int Answer = 42;
        public static readonly string Title = "чисто";
        public static long Twice(long x) => x * 2 + Answer + Title.Length;
    }
}
