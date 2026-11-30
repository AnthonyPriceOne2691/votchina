#!/bin/sh
# Проба лупы «Вотчины» (аниматор, 30.11.2026): отдельный маленький проект Godot 4.7.2, только GDScript, без сети.
#   art/anim/lupa/lupa.sh prep                  модели в assets/ (избы, амбар, фигура; убранство и позы — если уже есть) и импорт
#   art/anim/lupa/lupa.sh play [--night]        окно: L — лупа, N — день и ночь, колёсико — ближе и дальше, Q и E — поворот
#   art/anim/lupa/lupa.sh shots                 превью art/anim/previews/lupa_*.png; полные кадры — art/anim/out/lupa/shots/
#   art/anim/lupa/lupa.sh bench [--frames 300]  время кадра с открытой и закрытой избой — art/anim/out/lupa/bench.json
#   art/anim/lupa/lupa.sh movie [--night]       запись art/anim/out/lupa/lupa_hover[_night].avi, 960×540, 30 кадров/с
#   art/anim/lupa/lupa.sh light                 проверка «свет не идёт сквозь закрытое» с подсадкой — art/anim/out/lupa/light.json
#   art/anim/lupa/lupa.sh editor                редактор
# Встраивает в игру программист клиента; game/ проба не трогает. Сеть закрыта песочницей macOS, как у game/godot.sh.
# Лог — art/anim/out/lupa/log/; строка ERROR или WARNING в нём — провал.
set -eu
here="$(cd "$(dirname "$0")" && pwd)"
root="$(cd "$here/../../.." && pwd)"
out="$root/art/anim/out/lupa"
godot=/Applications/Godot_mono.app/Contents/MacOS/Godot
[ -x "$godot" ] || godot="$(command -v godot)"
nonet='(version 1)(allow default)(deny network-outbound (remote ip))'
esc=$(printf '\033')

run() {
  _name="$1"; shift
  mkdir -p "$out/log"
  _log="$out/log/$_name.log"
  _status=0
  sandbox-exec -p "$nonet" "$godot" --path "$here" "$@" > "$_log" 2>&1 || _status=$?
  sed -i '' -e "s/${esc}\[[0-9;]*m//g" "$_log"
  if grep -n -E 'ERROR|WARNING|SCRIPT ERROR' "$_log" >&2; then
    echo "$_name: в выводе Godot есть ошибки или предупреждения — art/anim/out/lupa/log/$_name.log" >&2
    return 1
  fi
  [ "$_status" -eq 0 ] || { echo "$_name: Godot вышел с кодом $_status — art/anim/out/lupa/log/$_name.log" >&2; return "$_status"; }
}

copy() {
  if [ -f "$1" ]; then cp -p "$1" "$2"; fi
}

prep() {
  a="$here/assets"
  mkdir -p "$a/tex"
  for m in bld_izba_s1 bld_izba_s2 bld_barn_s1; do
    for ext in .glb .json _stages.json; do copy "$root/art/out/$m$ext" "$a/"; done
  done
  cp -p "$root"/art/out/tex/*.png "$a/tex/"
  copy "$root/art/anim/out/chr_man.glb" "$a/"            # фигура, ходьба, ноша и позы дома — один файл, как в игре
  rm -f "$a/chr_poses_test.glb" "$a/chr_poses_test.glb.import"
  if [ -d "$root/art/anim/out/interior" ]; then
    mkdir -p "$a/interior/tex"
    cp -p "$root"/art/out/tex/*.png "$a/interior/tex/"
    cp -pR "$root/art/anim/out/interior/." "$a/interior/"
  fi
  run import --headless --import
  echo "prep: assets/ — $(cd "$a" && ls | tr '\n' ' ')"
}

case "${1:-help}" in
  prep) prep ;;
  play)
    shift; prep
    exec sandbox-exec -p "$nonet" "$godot" --path "$here" -- "$@" ;;
  shots)
    shift; prep
    run shots --windowed --resolution 1920x1080 --position 40,60 --always-on-top --disable-vsync -- --shots "$@"
    grep -h -E "убранство|снимки" "$out/log/shots.log" || true ;;
  bench)
    shift; prep
    run bench --maximized --disable-vsync -- --bench "$@"
    grep -h "замер" "$out/log/bench.log" || true ;;
  movie)
    shift; prep
    suffix=""
    for x in "$@"; do if [ "$x" = "--night" ]; then suffix="_night"; fi; done
    run movie --windowed --resolution 960x540 --position 40,60 --always-on-top --fixed-fps 30 \
      --write-movie "$out/lupa_hover$suffix.avi" -- --movie 3.8 "$@"
    echo "запись: art/anim/out/lupa/lupa_hover$suffix.avi ($(du -h "$out/lupa_hover$suffix.avi" | cut -f1))" ;;
  light)
    shift; prep
    run light --windowed --resolution 1280x720 --position 40,60 --always-on-top -- --light "$@"
    grep -h "свет:" "$out/log/light.log" || true ;;
  editor)
    prep
    exec sandbox-exec -p "$nonet" "$godot" --path "$here" -e ;;
  *)
    sed -n '2,10p' "$0" | sed 's/^# \{0,1\}//' ;;
esac
