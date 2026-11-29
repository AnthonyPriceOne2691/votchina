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
        "System.MathF", "System.TimeProvider", "System.Guid",
    };

    /// <summary>Отдельные члены: системные часы и хэш строки, который меняется от запуска к запуску.</summary>
    static readonly HashSet<string> BannedMembers = new(StringComparer.Ordinal)
    {
        "System.DateTime.get_Now", "System.DateTime.get_UtcNow", "System.DateTime.get_Today",
        "System.DateTimeOffset.get_Now", "System.DateTimeOffset.get_UtcNow",
        "System.Environment.get_TickCount", "System.Environment.get_TickCount64",
        "System.String.GetHashCode", "System.Object.GetHashCode",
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
        if (il is not null)
            ScanIl(t, m, il, where, found, generated: m.IsDefined(typeof(CompilerGeneratedAttribute), false),
                machine: t.IsDefined(typeof(CompilerGeneratedAttribute), false));
    }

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
                // итератор (yield) — машина состояний компилятора — спрашивает номер потока; на ход игры это не влияет
                if (machine && mb.DeclaringType == typeof(Environment) && mb.Name == "get_CurrentManagedThreadId") break;
                CheckOwner(mb.DeclaringType, mb.Name, where, found);
                // хэш процесса меняется от запуска к запуску; записи (record) зовут его в сгенерированных методах — их не считаем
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
        if (BannedTypes.Contains(full) || BannedByClass(ns, owner.Name)) found.Add($"{where}: запрещено — {full}");
        else if (member.Length > 0 && BannedMembers.Contains($"{full}.{member}")) found.Add($"{where}: запрещено — {full}.{member}");
    }

    /// <summary>
    /// Запреты классами, а не списком (проверка ядра 30.11: список пропустил 4 из 5): всё про потоки, всякий генератор
    /// «Random», переменные среды и часы процесса, диагностика (кроме атрибутов анализа).
    /// </summary>
    static bool BannedByClass(string ns, string name) =>
        ns == "System.Threading" || ns.StartsWith("System.Threading.", StringComparison.Ordinal)
        || name.Contains("Random", StringComparison.Ordinal)
        || (ns == "System" && name == "Environment")
        || ((ns == "System.Diagnostics" || ns.StartsWith("System.Diagnostics.", StringComparison.Ordinal)) && !ns.StartsWith("System.Diagnostics.CodeAnalysis", StringComparison.Ordinal));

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
