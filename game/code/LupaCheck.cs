using System.Globalization;
using Godot;

namespace Votchina.Game;

/// <summary>
/// Самопроверка лупы (проверка кода 30.11; механика 6.8 «открыта одна»): лупа ведётся синхронно, ровным шагом 1/60 с,
/// до первого кадра сцены — по избам с вырезом по очереди, потом «быстрым курсором» (каждые 2 кадра — другая изба),
/// потом курсор уводят. Мимо, если:
/// - больше наполовину открыто две постройки сразу (на переходе прежняя не отпущена без задержки);
/// - наведённая не открылась, отведённая не закрылась;
/// - убранство загружено не только у тех, на кого наводили (оно грузится при первом наведении);
/// - с экраном: lupa_open открытой постройки не дошёл до шейдера её сеток (без экрана Godot его назад не отдаёт);
/// - огонь постройки (дверь, печь, лучина) без тени — светит сквозь стены (правило физики 5).
/// Подсадки lupatwo, lupadelay, lupastuck, lupaload, lupaparam, lantern — самопроверка обязана сказать «мимо».
/// </summary>
public static class LupaCheck
{
    const float Dt = 1f / 60f;

    public static List<string> Run(Lupa lupa, bool renderer)
    {
        ArgumentNullException.ThrowIfNull(lupa);
        var bad = new List<string>();
        var houses = lupa.Cuts.Where(c => c.CutMeshCount > 0).Take(4).ToList();
        if (houses.Count < 2)
            return ["лупу не проверить: построек с вырезом меньше двух"];
        int most = 0;
        float least = 1f, others = 0f;   // запас: наведённая открыта не меньше, прочие — не больше
        foreach (var target in houses)
        {
            most = Math.Max(most, Drive(lupa, target, 0.8f));
            least = MathF.Min(least, target.Openness);
            others = MathF.Max(others, lupa.Cuts.Where(c => c != target).Select(c => c.Openness).DefaultIfEmpty(0f).Max());
            if (target.Openness < 0.99f)
                bad.Add($"лупа: {Name(target)} не открылась — открыта на {target.Openness:0.##}");
            else if (target.CutBlind is { Count: > 0 } blind)
                bad.Add($"лупа: {Name(target)} открыта, а сетки {string.Join(", ", blind)} рисуются открытыми и параметров выреза не получают — срез у них не делается");
            else if (!target.CutDrawn)
                bad.Add($"лупа: {Name(target)} открыта, а вырез не рисуется — у сеток нет материала открытой (wood_izba_lupa)");
            foreach (var other in lupa.Cuts.Where(c => c != target && c.Openness > 0.01f))
                bad.Add(string.Create(CultureInfo.InvariantCulture, $"лупа: {Name(other)} не закрывается — открыта на {other.Openness:0.##}, наведена {Name(target)}"));
            if (renderer && !Reached(target))
                bad.Add($"lupa_open не доходит до шейдера: {Name(target)} открыта, а у её сеток вырез закрыт");
        }
        for (int k = 0; k < 40; k++)
            most = Math.Max(most, Drive(lupa, houses[k % houses.Count], 2 * Dt));
        if (most > 1)
            bad.Add($"лупа: открыты две — больше наполовину открыто {most} построек сразу");
        Drive(lupa, null, 0.8f);
        float left = lupa.Cuts.Select(c => c.Openness).DefaultIfEmpty(0f).Max();
        foreach (var cut in lupa.Cuts.Where(c => c.Openness > 0.01f))
            bad.Add(string.Create(CultureInfo.InvariantCulture, $"лупа: {Name(cut)} не закрывается — курсор увели, открыта на {cut.Openness:0.##}"));
        // правило физики 5: свет не идёт сквозь закрытое — у каждого огня постройки (дверь, печь, лучина) есть тень
        foreach (var cut in lupa.Cuts)
            foreach (var light in cut.Lights.Where(l => !l.ShadowEnabled))
                bad.Add($"свет без тени: {Name(cut)}, {light.Name} — светит сквозь стены");
        int loaded = lupa.Cuts.Count(c => c.InteriorLoaded), hovered = houses.Count(c => c.InteriorLoaded);
        if (loaded > hovered)
            bad.Add($"убранство загружено сразу у всех: у {loaded} построек, наводили на {houses.Count}");
        foreach (var cut in lupa.Cuts)
            cut.Force(0f);
        GD.Print(string.Create(CultureInfo.InvariantCulture,
            $"лупа: наведённая открыта не меньше {least:0.###}, прочие не больше {others:0.###}, после ухода курсора не больше {left:0.###} (пороги 0.99, 0.01)"));
        GD.Print($"лупа: проверено {houses.Count} изб, больше наполовину открыто сразу не больше {most}, убранство загружено у {loaded}" +
            (renderer ? ", lupa_open в шейдерах сверен" : ", lupa_open без экрана не сверить"));
        return bad;
    }

    /// <summary>Ведёт лупу на target (null — курсор увели) seconds секунд; ответ — сколько больше наполовину открыто сразу.</summary>
    static int Drive(Lupa lupa, LupaCut? target, float seconds)
    {
        int most = 0;
        for (float t = 0f; t < seconds - 1e-4f; t += Dt)
        {
            lupa.Assign(target);
            foreach (var cut in lupa.Cuts)
                cut.Step(Dt);
            most = Math.Max(most, lupa.Cuts.Count(c => c.Openness > 0.5f));
        }
        return most;
    }

    /// <summary>
    /// lupa_open открытой постройки дошёл до каждой её сетки с вырезом и до каждой, что рисуется открытой (значение — из
    /// сервера отрисовки): сетка с материалом открытой без параметра — тоже «не дошёл».
    /// </summary>
    static bool Reached(LupaCut cut) =>
        cut.CutMeshes.Concat(cut.OpenMeshes).Distinct()
            .All(m => m.GetInstanceShaderParameter("lupa_open") is { VariantType: Variant.Type.Float } v && v.AsSingle() > 0.99f);

    static string Name(LupaCut cut) => cut.GetParent()?.Name.ToString() ?? cut.Name.ToString();
}
