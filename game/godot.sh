#!/bin/sh
# Окно «Вотчины»: проект Godot 4.7.2 .NET в game/. Все запуски Godot на этом проекте — только отсюда.
#   game/godot.sh build                 сборка C# (Debug)
#   game/godot.sh import                импорт ресурсов без окна (новые модели, картинки, шейдеры)
#   game/godot.sh check                 сборка, импорт, 120 кадров сцены и самопроверка камеры без окна;
#                                       ошибка или предупреждение — провал; подсадки pan и zoom самопроверка обязана поймать
#   game/godot.sh snap ИМЯ [ключи]      снимок PNG: окно открывается, ждёт прогрева, сохраняет кадр и закрывается само
#                                       ключи игры после имени: --view mid|izba|far|close  --hour 16  --seed 1
#                                       --shadows 1|2|4  --aa РЕЖИМ  --yaw Г  --village N  --keep (малая копия в game/snapshots)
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
set -eu
here="$(cd "$(dirname "$0")" && pwd)"
cd "$here"
command -v dotnet >/dev/null 2>&1 || PATH="/usr/local/share/dotnet:$PATH"
export DOTNET_CLI_TELEMETRY_OPTOUT=1 DOTNET_NOLOGO=1 DOTNET_CLI_WORKLOAD_UPDATE_NOTIFY_DISABLE=1 DOTNET_GENERATE_ASPNET_CERTIFICATE=false
godot=/Applications/Godot_mono.app/Contents/MacOS/Godot
nonet='(version 1)(allow default)(deny network-outbound (remote ip))'
nonet() { sandbox-exec -p "$nonet" "$@"; }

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
  trap 'rm -f "$lock/pid"; rmdir "$lock" 2>/dev/null || true' EXIT INT TERM
}
drop_lock() { rm -f "$lock/pid"; rmdir "$lock" 2>/dev/null || true; trap - EXIT INT TERM; }

# Вывод Godot: цветные коды убираем, строки ERROR и WARNING — провал (кроме известных и безвредных, их нет).
log_dir="$here/out/log"
esc=$(printf '\033')
# Переменные функции — с подчёркиванием: в sh они общие со всем скриптом.
strict() {
  _log="$log_dir/$1.log"; _what="$1"; shift
  mkdir -p "$log_dir"
  _status=0
  nonet "$@" > "$_log" 2>&1 || _status=$?
  sed -i '' -e "s/${esc}\[[0-9;]*m//g" "$_log"
  if grep -n -E 'ERROR|WARNING|SCRIPT ERROR|Unhandled exception|USER ERROR' "$_log" >&2; then
    echo "$_what: в выводе Godot есть ошибки или предупреждения — out/log/$_what.log" >&2
    return 1
  fi
  [ "$_status" -eq 0 ] || { echo "$_what: Godot вышел с кодом $_status — out/log/$_what.log" >&2; return "$_status"; }
}

build() { nonet dotnet build Game.slnx -c Debug -nologo -v quiet -tl:off -clp:ErrorsOnly; }
import() { strict import "$godot" --headless --path . --import; }

case "${1:-help}" in
  build)  take_lock; build ;;
  import) take_lock; import ;;
  check)
    take_lock; build; import
    strict check "$godot" --headless --path . -- --check 120
    strict selftest "$godot" --headless --path . -- --selftest
    grep -h "самопроверка" "$log_dir/selftest.log"
    for fault in pan zoom; do
      if nonet "$godot" --headless --path . -- --selftest --fault "$fault" > "$log_dir/fault-$fault.log" 2>&1; then
        echo "подсадка $fault: самопроверка её не поймала — out/log/fault-$fault.log" >&2
        exit 1
      fi
    done
    echo "check: сборка, импорт, 120 кадров и самопроверка без окна — чисто; подсадки pan и zoom пойманы" ;;
  relock)
    take_lock
    nonet dotnet restore Game.csproj -nologo -v quiet -p:Configuration=Debug -p:VotchinaRelock=true --force-evaluate
    nonet dotnet restore Game.csproj -nologo -v quiet -p:Configuration=ExportRelease -r osx-arm64 -p:VotchinaRelock=true --force-evaluate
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
    dotnet restore Game.csproj -nologo -p:Configuration=ExportRelease -r osx-arm64 -p:VotchinaRelock=true \
      --configfile out/export/nuget.fetch.config
    pack=$(ls -d "${NUGET_PACKAGES:-$HOME/.nuget/packages}"/microsoft.netcore.app.runtime.osx-arm64/*/ | tail -1)
    dotnet nuget verify --all "$pack"*.nupkg
    echo "пакет среды: $pack" ;;
  export)
    [ -f out/export/macos_arm64.zip ] || { echo "нет своего шаблона arm64: сначала game/godot.sh templates …" >&2; exit 1; }
    take_lock; build; import
    app="$here/out/export/Вотчина.app"
    rm -rf "$app"
    strict export "$godot" --headless --path . --export-release "macOS" "$app"
    codesign --verify --deep --strict --verbose=2 "$app"
    for f in "$app/Contents/MacOS/"*; do printf '%s: ' "$(basename "$f")"; lipo -archs "$f"; done
    echo "экспорт: game/out/export/Вотчина.app ($(du -sh "$app" | cut -f1))" ;;
  tool)
    [ $# -ge 2 ] || { echo "нужен скрипт: game/godot.sh tool res://art/tools/ИМЯ.gd [ключи]" >&2; exit 2; }
    script="$2"; shift 2
    take_lock; import
    strict "tool-$(basename "$script" .gd)" "$godot" --headless --path . --script "$script" -- "$@"
    grep -v -E '^Godot Engine|^$' "$log_dir/tool-$(basename "$script" .gd).log" || true ;;
  snap)
    [ $# -ge 2 ] || { echo "нужно имя снимка: game/godot.sh snap ИМЯ [ключи]" >&2; exit 2; }
    name="$2"; shift 2
    window="--windowed --resolution 1920x1080 --position 40,60"
    if [ "${1:-}" = "--full" ]; then window="--maximized"; shift; fi   # во весь экран, в настоящих пикселях окна
    take_lock; build; import
    strict "snap-$name" "$godot" --path . $window --always-on-top \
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
    strict "bench-$stamp" "$godot" --path . --maximized $vsync -- --bench "$seconds" --bench-name "$stamp" "$@"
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
    sed -n '2,25p' "$0" | sed 's/^# \{0,1\}//' ;;
esac
