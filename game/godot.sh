#!/bin/sh
# Окно «Вотчины»: проект Godot 4.7.2 .NET в game/. Все запуски Godot на этом проекте — только отсюда.
#   game/godot.sh build                 сборка C# (Debug)
#   game/godot.sh import                импорт ресурсов без окна (новые модели, картинки, шейдеры)
#   game/godot.sh check                 сборка, импорт, 120 кадров сцены и самопроверка камеры без окна;
#                                       ошибка или предупреждение — провал; подсадки pan и zoom самопроверка обязана поймать
#   game/godot.sh snap ИМЯ [ключи]      снимок PNG: окно открывается, ждёт прогрева, сохраняет кадр и закрывается само
#                                       ключи игры после имени: --view mid|izba|far|close  --hour 16  --seed 1
#                                       --shadows 1|2|4  --keep (малая копия в game/snapshots — владельцу, в git)
#   game/godot.sh compare A.png B.png   отличие двух снимков: среднеквадратичное и наибольшее, из 255
#   game/godot.sh play [ключи]          окно игры; журнал ввода — game/out/input/
#   game/godot.sh editor                редактор
#   game/godot.sh tool res://art/tools/ИМЯ.gd [ключи]   скрипт GDScript без окна (проверки техарта), лог строгий
#   game/godot.sh relock                пересобрать lock-файлы пакетов нарочно (сменились пакеты — и строка в docs/пакеты.md)
# Сеть закрыта песочницей macOS: выход по IP запрещён всем запускам (сборке, импорту, игре, редактору).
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
    for config in Debug; do
      nonet dotnet restore Game.csproj -nologo -v quiet -p:Configuration="$config" -p:VotchinaRelock=true --force-evaluate
      echo "lock-файл: game/packages.$config.lock.json"
    done ;;
  tool)
    [ $# -ge 2 ] || { echo "нужен скрипт: game/godot.sh tool res://art/tools/ИМЯ.gd [ключи]" >&2; exit 2; }
    script="$2"; shift 2
    take_lock; import
    strict "tool-$(basename "$script" .gd)" "$godot" --headless --path . --script "$script" -- "$@"
    grep -v -E '^Godot Engine|^$' "$log_dir/tool-$(basename "$script" .gd).log" || true ;;
  snap)
    [ $# -ge 2 ] || { echo "нужно имя снимка: game/godot.sh snap ИМЯ [ключи]" >&2; exit 2; }
    name="$2"; shift 2
    take_lock; build; import
    strict "snap-$name" "$godot" --path . --windowed --resolution 1920x1080 --position 40,60 --always-on-top \
      --disable-vsync --fixed-fps 60 -- --snap "$name" "$@"
    echo "снимок: game/out/snap/$name.png и $name.json" ;;
  compare)
    [ $# -eq 3 ] || { echo "нужно два файла: game/godot.sh compare A.png B.png" >&2; exit 2; }
    mkdir -p "$log_dir"
    _code=0
    nonet "$godot" --headless --path . -- --compare "$2" "$3" > "$log_dir/compare.log" 2>&1 || _code=$?
    sed -e "s/${esc}\[[0-9;]*m//g" "$log_dir/compare.log" | grep -v -E '^Godot Engine|^$' || true
    exit "$_code" ;;
  play)
    shift
    take_lock; build; import; drop_lock
    exec sandbox-exec -p "$nonet" "$godot" --path . -- --journal "$@" ;;
  editor)
    take_lock; build; drop_lock
    exec sandbox-exec -p "$nonet" "$godot" --path . -e ;;
  *)
    sed -n '2,16p' "$0" | sed 's/^# \{0,1\}//' ;;
esac
