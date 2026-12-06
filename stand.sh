#!/bin/sh
# Стенд «Вотчины».
#   ./stand.sh check          сборка, тесты, слой 0 — в начале и в конце каждой сессии
#   ./stand.sh test [часть]   только тесты
#   ./stand.sh layer0         только слой 0, с путями отчётов
#   ./stand.sh docs           таблицы чисел в документах — заново из balance/*.json (блоки stand:table)
#   ./stand.sh diff <до> [<после>]  сверка отчётов layer0.json по каждой находке и метрике; пути от корня проекта;
#                             без «после» — с нынешним
#   ./stand.sh speed [карт] [суток] [повторов]  скорость ядра (замер; нечестная карта — «мимо»)
#   ./stand.sh maps [зёрен]   честность карт: по умолчанию 1000 зёрен × размеры × края (нечестная — «мимо»)
#   ./stand.sh play <зерно> [размер] [сезон] [файл]  партия для ботов и агентов; без файла — команды со входа
# Сеть не нужна: источников пакетов нет (nuget.config).
set -eu
cd "$(dirname "$0")"
command -v dotnet >/dev/null 2>&1 || PATH="/usr/local/share/dotnet:$PATH"
export DOTNET_CLI_TELEMETRY_OPTOUT=1 DOTNET_NOLOGO=1 DOTNET_CLI_WORKLOAD_UPDATE_NOTIFY_DISABLE=1 DOTNET_GENERATE_ASPNET_CERTIFICATE=false
build() { dotnet build Votchina.slnx -c Release -nologo -v quiet -tl:off -clp:ErrorsOnly; }

# Замок: сборка одна на всех сессии студии и на сборку окна (docs/студия.md, «Сборка») — tools/stand-lock.sh, его же
# берёт game/godot.sh: оба собирают ядро в общий artifacts/. Замок держит сторож; скрипт вышел или убит, даже kill -9, —
# замок снят, чистить нечего. Ctrl-C и kill останавливают прогон (замок снимает EXIT), а не идут дальше без замка;
# сторожа убили или .stand.flock удалили — held() перед каждым шагом, и прогон стоит. Проверка — StandScriptTests.
. ./tools/stand-lock.sh
held() { stand_lock_held; }
release() { stand_lock_release; }
trap release EXIT
trap 'exit 130' INT TERM # Ctrl-C — выход (замок снимет EXIT), а не дальше без замка
stand_lock_take "$PWD" "стенд" "стенд занят другим прогоном"
case "${1:-help}" in
  check)
    held
    build
    # Тесты красные — слой 0 всё равно идёт: его сводка (А1 с файлом, путём и текстом) нужна автору данных.
    # Тесты прерваны (код от 128: Ctrl-C, kill) — дальше не идём. Последняя строка при красных тестах — про них,
    # а не зелёная сводка слоя 0. Код выхода держит StandScriptTests: от него зависит гейт.
    tests=0
    held
    dotnet artifacts/bin/Tests/release/Votchina.Tests.dll || tests=$?
    [ "$tests" -lt 128 ] || exit "$tests"
    held
    layer0=0
    dotnet artifacts/bin/Tools/release/stand.dll check || layer0=$?
    if [ "$tests" != 0 ]; then
      echo "тесты красные — код $tests"
      exit "$tests"
    fi
    exit "$layer0" ;;
  test)
    held
    build
    shift
    dotnet artifacts/bin/Tests/release/Votchina.Tests.dll "$@" ;;
  play|maps|speed)
    # Партия может идти часами (агент на стандартном входе), maps и speed — десятки секунд и минуты (проверка 30.11:
    # maps держал замок 23–31 с): замок — только на сборку и на копию сборки во временную папку, прогон идёт из копии —
    # чужая сборка не подменит dll на ходу. exec: SIGTERM обвязки агента идёт прямо в dotnet, и код выхода — его
    # (проверка 30.11: без exec партию не останавливал обычный kill). Копия — stand-<команда>.<pid>: после exec pid тот же;
    # копии с мёртвым pid (после выхода, kill -9, упавшего cp) убираются здесь, под замком. Вывод сборки — в stderr:
    # в stdout у агента только партия. Проверка — StandScriptTests.
    held
    build >&2
    tmp="${TMPDIR:-/tmp}"
    tmp="${tmp%/}"
    for old in "$tmp"/stand-play.* "$tmp"/stand-maps.* "$tmp"/stand-speed.*; do
      [ -d "$old" ] || continue
      pid="${old##*.}"
      case "$pid" in ''|*[!0-9]*) continue ;; esac
      kill -0 "$pid" 2>/dev/null || rm -rf "$old"
    done
    run="$tmp/stand-$1.$$"
    rm -rf "$run"
    mkdir "$run"
    cp -R artifacts/bin/Tools/release/. "$run/"
    held
    release
    trap - EXIT INT TERM
    exec dotnet "$run/stand.dll" "$@" ;;
  *)
    held
    build
    held
    dotnet artifacts/bin/Tools/release/stand.dll "$@" ;;
esac
