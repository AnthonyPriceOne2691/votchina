#!/bin/sh
# Стенд «Вотчины».
#   ./stand.sh check          сборка, тесты, слой 0 — в начале и в конце каждой сессии
#   ./stand.sh test [часть]   только тесты
#   ./stand.sh layer0         только слой 0, с путями отчётов
#   ./stand.sh docs           таблицы чисел в документах — заново из balance/*.json (блоки stand:table)
#   ./stand.sh diff <до> [<после>]  сверка отчётов layer0.json по каждой находке и метрике; пути от корня проекта;
#                             без «после» — с нынешним
#   ./stand.sh speed [карт] [суток] [повторов]  скорость ядра (замер; нечестная карта — «мимо»)
#   ./stand.sh play <зерно> [размер] [сезон] [файл]  партия для ботов и агентов; без файла — команды со входа
# Сеть не нужна: источников пакетов нет (nuget.config).
set -eu
cd "$(dirname "$0")"
command -v dotnet >/dev/null 2>&1 || PATH="/usr/local/share/dotnet:$PATH"
export DOTNET_CLI_TELEMETRY_OPTOUT=1 DOTNET_NOLOGO=1 DOTNET_CLI_WORKLOAD_UPDATE_NOTIFY_DISABLE=1 DOTNET_GENERATE_ASPNET_CERTIFICATE=false
build() { dotnet build Votchina.slnx -c Release -nologo -v quiet -tl:off -clp:ErrorsOnly; }

# Замок: сборка одна на всех сессии студии (docs/студия.md, «Сборка»). mkdir атомарен; замок умершего прогона снимается.
lock="$PWD/.stand.lock"
while ! mkdir "$lock" 2>/dev/null; do
  owner=$(cat "$lock/pid" 2>/dev/null || true)
  if [ -n "$owner" ] && ! kill -0 "$owner" 2>/dev/null; then
    rm -f "$lock/pid"; rmdir "$lock" 2>/dev/null || true
    continue
  fi
  [ -n "${waited:-}" ] || echo "стенд занят другим прогоном (pid ${owner:-?}) — жду…" >&2
  waited=1
  sleep 1
done
echo $$ > "$lock/pid"
trap 'rm -f "$lock/pid"; rmdir "$lock" 2>/dev/null || true' EXIT
trap 'exit 130' INT TERM # Ctrl-C — выход (замок снимет EXIT), а не дальше без замка
case "${1:-help}" in
  check)
    build
    # Тесты красные — слой 0 всё равно идёт: его сводка (А1 с файлом, путём и текстом) нужна автору данных.
    # Тесты прерваны (код от 128: Ctrl-C, kill) — дальше не идём. Последняя строка при красных тестах — про них,
    # а не зелёная сводка слоя 0. Код выхода держит StandScriptTests: от него зависит гейт.
    tests=0
    dotnet artifacts/bin/Tests/release/Votchina.Tests.dll || tests=$?
    [ "$tests" -lt 128 ] || exit "$tests"
    layer0=0
    dotnet artifacts/bin/Tools/release/stand.dll check || layer0=$?
    if [ "$tests" != 0 ]; then
      echo "тесты красные — код $tests"
      exit "$tests"
    fi
    exit "$layer0" ;;
  test)
    build
    shift
    dotnet artifacts/bin/Tests/release/Votchina.Tests.dll "$@" ;;
  play)
    # Партия может идти часами (агент на стандартном входе): замок — только на сборку и на копию сборки во временную
    # папку, партия идёт из копии — чужая сборка не подменит dll на ходу (проверка 30.11). Вывод сборки — в stderr,
    # чтобы в stdout у агента была только партия.
    build >&2
    run=$(mktemp -d "${TMPDIR:-/tmp}/stand-play.XXXXXX")
    cp -R artifacts/bin/Tools/release/. "$run/"
    rm -f "$lock/pid"; rmdir "$lock" 2>/dev/null || true
    trap 'rm -rf "$run"' EXIT
    trap 'exit 130' INT TERM
    dotnet "$run/stand.dll" "$@" ;;
  *)
    build
    dotnet artifacts/bin/Tools/release/stand.dll "$@" ;;
esac
