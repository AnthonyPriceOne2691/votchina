#!/bin/sh
# Окно «Вотчины»: проект Godot 4.7.2 .NET в game/. Все запуски Godot на этом проекте — только отсюда.
#   game/godot.sh build                 сборка C# (Debug)
#   game/godot.sh import                импорт ресурсов без окна (новые модели, картинки, шейдеры)
#   game/godot.sh check                 сборка, импорт, 120 кадров сцены и самопроверка камеры без окна;
#                                       ошибка или предупреждение — провал; подсадки pan и zoom самопроверка обязана поймать,
#                                       на подсадке dishonest (нечестное зерно) окно обязано взять другое зерно;
#                                       потом окно на пару секунд: ветер доходит до шейдеров, подсадку wind ловит
#   game/godot.sh snap ИМЯ [ключи]      снимок PNG: окно открывается, ждёт прогрева, сохраняет кадр и закрывается само
#                                       ключи игры после имени: --view mid|izba|far|close|near|eave  --at X Z  --hour 16  --seed 1  --map КЛЕТОК
#                                       --wind ОТКУДА СИЛА (градусы от севера, 0–2; на снимке ветер стоит)
#                                       --shadows 1|2|4  --aa РЕЖИМ  --yaw Г  --pitch Г (наклон: низкий вид сбоку)  --village N
#                                       --view eave — у стрехи избы сбоку; --keep (малая копия в game/snapshots)
#                                       --full сразу после имени — окно во весь экран, кадр в настоящих пикселях
#   game/godot.sh compare A.png B.png   отличие двух снимков: среднеквадратичное и наибольшее, из 255
#   game/godot.sh sheet ВЫХОД.png A.png B.png …   лист для владельца: середины снимков по два в ряд
#   game/godot.sh screen ШИРИНА A.png B.png ВЫХОД.png   два кадра, ужатые до ширины экрана: лист и отличие
#   game/godot.sh play [ключи]          окно игры; журнал ввода — game/out/input/
#   game/godot.sh bench СЕКУНД [--uncapped]  проба «Нагрев»: пролёт камеры во весь экран, время кадров — game/out/bench/
#   game/godot.sh editor                редактор
#   game/godot.sh tool res://art/tools/ИМЯ.gd [ключи]   скрипт GDScript без окна (проверки техарта), лог строгий
#   game/godot.sh relock                пересобрать lock-файлы пакетов нарочно (сменились пакеты — и строка в docs/пакеты.md)
#   game/godot.sh templates TPZ SUMS    свой шаблон экспорта arm64 из официальных шаблонов 4.7.2 (сумма SHA-512 сверяется)
#   game/godot.sh fetch                 один раз и с сетью: пакет среды .NET osx-arm64 для экспорта (nuget.org)
#   game/godot.sh export                Вотчина.app в game/out/export: только arm64, подпись ad-hoc, проверка codesign
# Сеть закрыта песочницей macOS: выход по IP запрещён всем запускам (сборке, импорту, игре, редактору, экспорту);
# с сетью только fetch — разовая загрузка пакета по правилу пакетов (CLAUDE.md, «Безопасность»).
# Замок: сборка и импорт пишут в game/.godot — два прогона разом его портят, второй ждёт первого.
# Второй замок — стенда, один с ./stand.sh (tools/stand-lock.sh, .stand.flock в корне копии): сборка окна собирает
# и ядро в общий artifacts/, поэтому dotnet build, restore и экспорт ждут ./stand.sh и он их (docs/студия.md, «Сборка»).
set -eu
here="$(cd "$(dirname "$0")" && pwd)"
cd "$here"
command -v dotnet >/dev/null 2>&1 || PATH="/usr/local/share/dotnet:$PATH"
export DOTNET_CLI_TELEMETRY_OPTOUT=1 DOTNET_NOLOGO=1 DOTNET_CLI_WORKLOAD_UPDATE_NOTIFY_DISABLE=1 DOTNET_GENERATE_ASPNET_CERTIFICATE=false
# Пакет среды ASP.NET Core «на всякий случай» не просит и ядро (src/Core): переменная среды — свойство MSBuild
# для всех проектов сборки, и для dotnet publish, который зовёт экспорт Godot. У game/ оно и в Directory.Build.props.
export DisableTransitiveFrameworkReferenceDownloads=true
godot=/Applications/Godot_mono.app/Contents/MacOS/Godot
nonet='(version 1)(allow default)(deny network-outbound (remote ip))'
nonet() { sandbox-exec -p "$nonet" "$@"; }

_stand_root="$(cd "$here/.." && pwd)"
. "$_stand_root/tools/stand-lock.sh"
# Команда целиком под замком стенда; замок снимается и при ошибке. Замок потерян за время шага (убит сторож, удалён
# .stand.flock) — стоп: рядом мог собирать стенд, и сборке нельзя верить.
standing() {
  stand_lock_take "$_stand_root" "сборка окна" "сборка окна: ядро собирает другой прогон"
  _st=0; "$@" || _st=$?
  stand_lock_held
  stand_lock_release
  return "$_st"
}

lock="$here/.godot/run.lock"
take_lock() {
  mkdir -p "$here/.godot"
  while ! mkdir "$lock" 2>/dev/null; do
    owner=$(cat "$lock/pid" 2>/dev/null || true)
    if [ -n "$owner" ] && ! kill -0 "$owner" 2>/dev/null; then
      rm -f "$lock/pid"; rmdir "$lock" 2>/dev/null || true
      continue
    fi
    [ -n "${waited:-}" ] || echo "game/ занят другим прогоном Godot (pid ${owner:-?}) — жду…" >&2
    waited=1
    sleep 1
  done
  echo $$ > "$lock/pid"
  trap 'stand_lock_release; rm -f "$lock/pid"; rmdir "$lock" 2>/dev/null || true' EXIT
  trap 'exit 130' INT TERM # Ctrl-C и kill — выход (замки снимет EXIT), как у stand.sh, а не следующий шаг без замков
}
drop_lock() { rm -f "$lock/pid"; rmdir "$lock" 2>/dev/null || true; trap - EXIT INT TERM; }

# Вывод Godot: цветные коды убираем, строки ERROR и WARNING — провал (кроме известных и безвредных, их нет).
log_dir="$here/out/log"
esc=$(printf '\033')
# Переменные функции — с подчёркиванием: в sh они общие со всем скриптом.
# Сторож: прогон, который закрывается сам, не висит вечно — через LIMIT секунд Godot останавливается (код 143).
# Сторож снимается вместе со своим sleep: чужой pid позже не тронет. guarded LIMIT LOG команда… — код команды.
guarded() {
  _glim="$1"; _glog="$2"; shift 2
  _gstatus=0
  sandbox-exec -p "$nonet" "$@" > "$_glog" 2>&1 &
  _pid=$!
  ( sleep "$_glim" && kill "$_pid" 2>/dev/null ) 2>/dev/null &
  _dog=$!
  # Ctrl+C: фоновый Godot в sh сигнал прерывания не получает — гасим его сами и сторожа с его sleep (иначе тот позже
  # пошлёт kill по старому номеру, а номер может оказаться чужим); выход потом снимает замки.
  trap 'kill "$_pid" 2>/dev/null || true; pkill -P "$_dog" 2>/dev/null || true; kill "$_dog" 2>/dev/null || true; exit 130' INT TERM
  { wait "$_pid" || _gstatus=$?; } 2>/dev/null
  trap 'exit 130' INT TERM
  pkill -P "$_dog" 2>/dev/null || true; kill "$_dog" 2>/dev/null || true
  { wait "$_dog" || true; } 2>/dev/null
  sed -i '' -e "s/${esc}\[[0-9;]*m//g" "$_glog"
  return "$_gstatus"
}
# Строки «мимо» лога: ERROR: … (окно ≠ ядро, самопроверка камеры, ветер в окне) и «зерно N: окно ≠ ядро — …» (24 карты).
# Строки отчёта — «запас окна», «опора: …», «дым: …» — сюда не входят: слово в отчёте подсадку не засчитывает.
misses() { grep -E '^(ERROR: |зерно [0-9]+: окно ≠ ядро)' "$1" || true; }
# Подсадка: прогон обязан провалиться сам (код не 0 и не 143 — не сторож) и сказать своё «мимо» строкой «мимо» (misses):
# упасть по другой причине или найти слово в отчёте — не значит поймать (досмотр 06.12: crowded, level, shore держались
# на коде выхода и на словах «запаса окна»). Слов несколько через | — каждое обязано быть. caught ИМЯ СТРОКА команда…
caught() {
  _what="$1"; _want="$2"; shift 2
  _cstatus=0
  guarded 300 "$log_dir/fault-$_what.log" "$@" || _cstatus=$?
  _lost=""; _rest="$_want"
  while [ -n "$_rest" ]; do
    _one="${_rest%%|*}"
    if [ "$_one" = "$_rest" ]; then _rest=""; else _rest="${_rest#*|}"; fi
    misses "$log_dir/fault-$_what.log" | grep -q -- "$_one" || _lost="$_lost «${_one}»"
  done
  if [ "$_cstatus" -eq 0 ] || [ "$_cstatus" -eq 143 ] || [ -n "$_lost" ]; then
    echo "подсадка ${_what}: проверка её не поймала (код ${_cstatus}; в строках «мимо» нет:${_lost:- —}) — out/log/fault-${_what}.log" >&2
    exit 1
  fi
}
# _limit — предел прогона в секундах (ставит вызывающий; без него — час).
strict() {
  _log="$log_dir/$1.log"; _what="$1"; shift
  _lim="${_limit:-3600}"; _limit=""
  mkdir -p "$log_dir"
  _status=0
  guarded "$_lim" "$_log" "$@" || _status=$?
  if [ "$_status" -eq 143 ]; then
    echo "$_what: Godot не закрылся сам за $_lim с — остановлен сторожем; out/log/$_what.log" >&2
    return 1
  fi
  if grep -n -E 'ERROR|WARNING|SCRIPT ERROR|Unhandled exception|USER ERROR' "$_log" >&2; then
    echo "$_what: в выводе Godot есть ошибки или предупреждения — out/log/$_what.log" >&2
    return 1
  fi
  [ "$_status" -eq 0 ] || { echo "$_what: Godot вышел с кодом $_status — out/log/$_what.log" >&2; return "$_status"; }
}

build() { standing nonet dotnet build Game.slnx -c Debug -nologo -v quiet -tl:off -clp:ErrorsOnly; }
import() { _limit=900; strict import "$godot" --headless --path . --import; }

case "${1:-help}" in
  build)  take_lock; build ;;
  import) take_lock; import ;;
  check)
    take_lock; build; import
    _limit=300; strict check "$godot" --headless --path . -- --check 120
    _limit=300; strict selftest "$godot" --headless --path . -- --selftest
    grep -h "самопроверка" "$log_dir/selftest.log"
    mkdir -p "$log_dir"
    grep -h "окно = ядро\|пороги окна" "$log_dir/check.log"
    # «Окно = ядро» на 24 картах: постройки, углы, высоты в серединах клеток, вода и суша по своим сторонам.
    _limit=600; strict sweep "$godot" --headless --path . -- --sweep 24
    grep -h "на 24 картах" "$log_dir/sweep.log"
    for fault in pan zoom; do
      caught "$fault" "самопроверка камеры, мимо" "$godot" --headless --path . -- --selftest --fault "$fault"
    done
    # Подсадки «окно = ядро» — каждая со своей причиной «мимо» (не просто «окно ≠ ядро»): знак угла, Cx и Cy местами,
    # земля выше, «откуда» за «куда», веса B-сплайна, сплайн без ограничения, нормали шва по шагу 1 м, дым против ветра,
    # постройка без площадки по середине (footing), площадка без предела подсыпки (level), площадка у берега по
    # растушёвке, а не по суше (shore).
    for pair in "angle|перед смотрит" "transpose|середина" "height|высоты отходят" "from|ветер откуда" \
      "bspline|высоты отходят" "unclamped|узлов сетки вне" "seam|шов у" "upwind|дым сносит не по ветру" \
      "footing|не на опоре: опора над землёй|в земле: земля выше основания" "level|подсыпано за предел" \
      "shore|срезано за позволенное" "limits|пороги окна не прочитаны" \
      "nosite|не нашлось места: 5 из 5 — под 37°: проверено" \
      "nostakes|колышки (stakes_until) не получила" "nocut|вырез лупы не знает" "prefix|объявление шейдера сверено неверно" \
      "lupatwo|открыты две" "lupadelay|открыты две" "lupastuck|не закрывается" "lupaload|убранство загружено сразу" \
      "lantern|свет без тени" "oldwind|уровень ветра" "overlap|дым сквозь доску за шаг" "crowded|обводы соседей ближе" \
      "nodone|готовая, а нарисована сеткой стройки" "doneall|стройка, а нарисована готовой сеткой" "donedoor|дверь готовой рисует wood_done" "nodoor|у готовой нет двери сеткой стройки" "doorbox|выходит за рамку отсева" "doorframe|рамкой уже постройки" \
      "lupadone|вырез не рисуется" "lupashell|параметров выреза не получают"; do
      caught "${pair%%|*}" "${pair#*|}" "$godot" --headless --path . -- --check 5 --fault "${pair%%|*}"
    done
    # Дым и постройки (правило физики 1): после прогрева ни один комок не заходит ни в одну постройку и не ниже земли —
    # 3 м/с днём (прогон check выше), штиль утром, 8,5 м/с утром под 37°; постройки под углами 37, 90, 180, 271.
    # Подсадка roof — дым без столкновения: «дым сквозь постройки»; sink — тяжёлый дым без земли: «дым в земле».
    _limit=300; strict roof-calm "$godot" --headless --path . -- --check 5 --hour 8 --wind 270 0
    _limit=300; strict roof-strong "$godot" --headless --path . -- --check 5 --hour 8 --wind 37 2
    grep -h "дым и постройки\|дым по ходу прогрева" "$log_dir/check.log" "$log_dir/roof-calm.log" "$log_dir/roof-strong.log"
    caught roof "дым сквозь постройки" "$godot" --headless --path . -- --check 5 --hour 8 --wind 270 0 --fault roof
    caught sink "дым в земле" "$godot" --headless --path . -- --check 5 --fault sink
    # Охрана по ходу прогрева (проверка кода 30.11): из-под ската вверх сквозь доску (pushup), прежнее рождение в стене
    # (wallbirth), изба s2 без тела постройки (nobody).
    caught pushup "сквозь доску за шаг" "$godot" --headless --path . -- --check 5 --hour 8 --wind 270 0 --fault pushup
    caught wallbirth "рождается в стене" "$godot" --headless --path . -- --check 5 --fault wallbirth
    caught nobody "нет тела постройки" "$godot" --headless --path . -- --check 5 --fault nobody
    # Подсадка dishonest: первое зерно будто без честной карты — окно обязано сказать игроку и открыть карту по другому зерну.
    _limit=300; strict dishonest "$godot" --headless --path . -- --check 30 --fault dishonest
    if ! grep -q "игроку: По зерну 1 честной карты нет — карта по зерну 2" "$log_dir/dishonest.log" \
      || ! grep -q "карта 96×96 клеток, зерно 2;" "$log_dir/dishonest.log"; then
      echo "подсадка dishonest: окно не сказало о нечестном зерне или не взяло другое — out/log/dishonest.log" >&2
      exit 1
    fi
    # Окно на пару секунд: ветер доходит до шейдеров — без экрана у Godot нет видеокарты, проверить нечем.
    # Нет экрана (вход не в Aqua, например по ssh) — так и пишем: ветер не проверен, а не «чисто».
    windline="ветер в окне — чисто, подсадка wind поймана"
    if [ "$(launchctl managername 2>/dev/null)" = "Aqua" ]; then
      small="--windowed --resolution 640x360 --position 40,60 --always-on-top"
      _limit=120; strict wind "$godot" --path . $small -- --check 60 --wind 90 2
      grep -q "ветер: в шейдерах как задано" "$log_dir/wind.log" \
        || { echo "ветер: проверка в окне не сказала «как задано» — out/log/wind.log" >&2; exit 1; }
      caught wind "ветер не дошёл до шейдеров" "$godot" --path . $small -- --check 60 --wind 90 2 --fault wind
      # lupa_open назад из шейдера Godot отдаёт только с экраном: подсадка lupaparam — в окне
      grep -q "lupa_open в шейдерах сверен" "$log_dir/wind.log" \
        || { echo "лупа: в окне lupa_open не сверен — out/log/wind.log" >&2; exit 1; }
      caught lupaparam "lupa_open не доходит до шейдера" "$godot" --path . $small -- --check 60 --wind 90 2 --fault lupaparam
    else
      windline="нет экрана — ветер не проверен"
      echo "$windline" >&2
    fi
    echo "check: сборка, импорт, 120 кадров и самопроверка без окна, окно = ядро — чисто; $windline; дым не в постройках и не в земле при штиле, 3 и 8,5 м/с; подсадки pan, zoom, angle, transpose, height, from, bspline, unclamped, seam, upwind, footing, level, shore, limits, nosite, nostakes, nocut, prefix, lupatwo, lupadelay, lupastuck, lupaload, lupaparam, lantern, oldwind, overlap, crowded, nodone, doneall, donedoor, nodoor, lupadone, lupashell, doorbox, doorframe, roof, sink, pushup, wallbirth, nobody пойманы, нечестное зерно заменено" ;;
  relock)
    take_lock
    standing nonet dotnet restore Game.csproj -nologo -v quiet -p:Configuration=Debug -p:VotchinaRelock=true --force-evaluate
    # Restore под osx-arm64 просит пакет среды .NET; пока его нет в кэше (до fetch), restore падает на нём одном,
    # а lock-файл экспорта уже записан — пакеты среды в lock-файлы не входят.
    _pack="${NUGET_PACKAGES:-$HOME/.nuget/packages}/microsoft.netcore.app.runtime.osx-arm64"
    if [ -d "$_pack" ]; then
      standing nonet dotnet restore Game.csproj -nologo -v quiet -p:Configuration=ExportRelease -r osx-arm64 -p:VotchinaRelock=true --force-evaluate
    else
      standing nonet dotnet restore Game.csproj -nologo -v quiet -p:Configuration=ExportRelease -r osx-arm64 -p:VotchinaRelock=true --force-evaluate \
        > "$here/out/relock-export.log" 2>&1 || true
      if grep -v -q -E 'Microsoft\.NETCore\.App\.Runtime\.osx-arm64|^\s*$' "$here/out/relock-export.log"; then
        cat "$here/out/relock-export.log" >&2; exit 1
      fi
      echo "пакета среды .NET в кэше ещё нет (game/godot.sh fetch) — restore экспорта пройдёт после него, lock-файл записан"
    fi
    # Итог restore (project.assets.json) — снова обычной сборки, закреплённый: его читает тест пакетов стенда.
    standing nonet dotnet restore Game.csproj -nologo -v quiet -p:Configuration=Debug
    echo "lock-файлы: game/packages.Debug.lock.json, game/packages.ExportRelease.lock.json" ;;
  templates)
    # Свой шаблон arm64 из официальных шаблонов 4.7.2 (развилка «свой шаблон arm64», журнал решений).
    # Архив и файл сумм качаются руками с релиза 4.7.2-stable на github.com/godotengine/godot, каждый в пустую папку.
    [ $# -eq 3 ] || { echo "нужно: game/godot.sh templates ПУТЬ/Godot_v4.7.2-stable_mono_export_templates.tpz ПУТЬ/SHA512-SUMS.txt" >&2; exit 2; }
    tpz="$2"; sums="$3"
    want=$(awk -v f="$(basename "$tpz")" '$2 == f { print $1 }' "$sums")
    [ -n "$want" ] || { echo "в файле сумм нет строки для $(basename "$tpz")" >&2; exit 1; }
    [ "$want" = "$(shasum -a 512 "$tpz" | cut -d' ' -f1)" ] || { echo "сумма SHA-512 не сошлась — стоп, архив не открываю" >&2; exit 1; }
    work="$here/out/export/work"
    rm -rf "$work"; mkdir -p "$work/app"
    unzip -q -j "$tpz" templates/macos.zip templates/version.txt -d "$work"
    [ "$(cat "$work/version.txt")" = "4.7.2.stable.mono" ] || { echo "в архиве не 4.7.2.stable.mono: $(cat "$work/version.txt")" >&2; exit 1; }
    (cd "$work/app" && unzip -q ../macos.zip)
    bin="$work/app/macos_template.app/Contents/MacOS"
    for kind in release debug; do
      lipo -thin arm64 "$bin/godot_macos_$kind.universal" -output "$bin/godot_macos_$kind.arm64"
      rm "$bin/godot_macos_$kind.universal"
    done
    rm -f "$here/out/export/macos_arm64.zip"
    (cd "$work/app" && zip -q -r -y "$here/out/export/macos_arm64.zip" macos_template.app)
    rm -rf "$work"
    echo "свой шаблон arm64: game/out/export/macos_arm64.zip ($(du -h "$here/out/export/macos_arm64.zip" | cut -f1))" ;;
  fetch)
    # Один раз на машину и с сетью: пакет среды .NET под osx-arm64 для экспорта — только он и только с nuget.org,
    # пакеты Godot — по-прежнему из приложения. Дальше экспорт берёт его из кэша без сети. Сверка — dotnet nuget verify.
    take_lock
    mkdir -p out/export
    cat > out/export/nuget.fetch.config <<'XML'
<?xml version="1.0" encoding="utf-8"?>
<configuration>
  <packageSources>
    <clear />
    <add key="godot-app" value="/Applications/Godot_mono.app/Contents/Resources/GodotSharp/Tools/nupkgs" />
    <add key="nuget.org" value="https://api.nuget.org/v3/index.json" />
  </packageSources>
  <packageSourceMapping>
    <packageSource key="godot-app"><package pattern="Godot*" /></packageSource>
    <packageSource key="nuget.org"><package pattern="Microsoft.NETCore.App.Runtime.osx-arm64" /></packageSource>
  </packageSourceMapping>
  <auditSources><clear /></auditSources>
</configuration>
XML
    standing dotnet restore Game.csproj -nologo -p:Configuration=ExportRelease -r osx-arm64 -p:VotchinaRelock=true \
      --configfile out/export/nuget.fetch.config
    pack=$(ls -d "${NUGET_PACKAGES:-$HOME/.nuget/packages}"/microsoft.netcore.app.runtime.osx-arm64/*/ | tail -1)
    dotnet nuget verify --all "$pack"*.nupkg
    echo "пакет среды: $pack" ;;
  export)
    [ -f out/export/macos_arm64.zip ] || { echo "нет своего шаблона arm64: сначала game/godot.sh templates …" >&2; exit 1; }
    take_lock; build; import
    app="$here/out/export/Вотчина.app"
    rm -rf "$app"
    _limit=1800; standing strict export "$godot" --headless --path . --export-release "macOS" "$app"   # экспорт сам собирает C# и ядро
    codesign --verify --deep --strict --verbose=2 "$app"
    for f in "$app/Contents/MacOS/"*; do printf '%s: ' "$(basename "$f")"; lipo -archs "$f"; done
    echo "экспорт: game/out/export/Вотчина.app ($(du -sh "$app" | cut -f1))" ;;
  tool)
    [ $# -ge 2 ] || { echo "нужен скрипт: game/godot.sh tool res://art/tools/ИМЯ.gd [ключи]" >&2; exit 2; }
    script="$2"; shift 2
    take_lock; import
    _limit=900; strict "tool-$(basename "$script" .gd)" "$godot" --headless --path . --script "$script" -- "$@"
    grep -v -E '^Godot Engine|^$' "$log_dir/tool-$(basename "$script" .gd).log" || true ;;
  snap)
    [ $# -ge 2 ] || { echo "нужно имя снимка: game/godot.sh snap ИМЯ [ключи]" >&2; exit 2; }
    name="$2"; shift 2
    window="--windowed --resolution 1920x1080 --position 40,60"
    if [ "${1:-}" = "--full" ]; then window="--maximized"; shift; fi   # во весь экран, в настоящих пикселях окна
    take_lock; build; import
    _limit=180; strict "snap-$name" "$godot" --path . $window --always-on-top \
      --disable-vsync --fixed-fps 60 -- --snap "$name" "$@"
    echo "снимок: game/out/snap/$name.png и $name.json" ;;
  compare)
    [ $# -eq 3 ] || { echo "нужно два файла: game/godot.sh compare A.png B.png" >&2; exit 2; }
    mkdir -p "$log_dir"
    _code=0
    nonet "$godot" --headless --path . -- --compare "$2" "$3" > "$log_dir/compare.log" 2>&1 || _code=$?
    sed -e "s/${esc}\[[0-9;]*m//g" "$log_dir/compare.log" | grep -v -E '^Godot Engine|^$' || true
    exit "$_code" ;;
  bench)
    [ $# -ge 2 ] || { echo "нужно секунд: game/godot.sh bench СЕКУНД [--uncapped] (проба «Нагрев» — 1200 и больше)" >&2; exit 2; }
    seconds="$2"; shift 2
    vsync=""
    if [ "${1:-}" = "--uncapped" ]; then vsync="--disable-vsync"; shift; fi
    stamp=$(date +%Y-%m-%d_%H-%M-%S)
    take_lock; build; import; drop_lock
    mkdir -p "$log_dir"
    pmset -g therm > "$log_dir/bench-$stamp-therm-before.txt" 2>&1 || true
    _limit=$(( ${seconds%.*} + 300 )); strict "bench-$stamp" "$godot" --path . --maximized $vsync -- --bench "$seconds" --bench-name "$stamp" "$@"
    pmset -g therm > "$log_dir/bench-$stamp-therm-after.txt" 2>&1 || true
    grep -h "нагрев" "$log_dir/bench-$stamp.log"
    echo "замер: game/out/bench/$stamp.csv и .json; тепло до и после — game/out/log/bench-$stamp-therm-*.txt" ;;
  screen)
    [ $# -eq 5 ] || { echo "нужно: game/godot.sh screen ШИРИНА A.png B.png ВЫХОД.png — как покажет экран" >&2; exit 2; }
    shift
    mkdir -p "$log_dir"
    _code=0
    nonet "$godot" --headless --path . -- --screen "$@" > "$log_dir/screen.log" 2>&1 || _code=$?
    sed -e "s/${esc}\[[0-9;]*m//g" "$log_dir/screen.log" | grep -v -E '^Godot Engine|^$' || true
    exit "$_code" ;;
  sheet)
    [ $# -ge 3 ] || { echo "нужно: game/godot.sh sheet ВЫХОД.png A.png [B.png …]" >&2; exit 2; }
    shift
    mkdir -p "$log_dir"
    _code=0
    nonet "$godot" --headless --path . -- --sheet "$@" > "$log_dir/sheet.log" 2>&1 || _code=$?
    sed -e "s/${esc}\[[0-9;]*m//g" "$log_dir/sheet.log" | grep -v -E '^Godot Engine|^$' || true
    exit "$_code" ;;
  play)
    shift
    take_lock; build; import; drop_lock
    exec sandbox-exec -p "$nonet" "$godot" --path . -- --journal "$@" ;;
  editor)
    take_lock; build; drop_lock
    exec sandbox-exec -p "$nonet" "$godot" --path . -e ;;
  *)
    sed -n '2,28p' "$0" | sed 's/^# \{0,1\}//' ;;
esac
