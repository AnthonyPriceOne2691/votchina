#!/bin/sh
# Стенд «Вотчины».
#   ./stand.sh check          сборка, тесты, слой 0 — в начале и в конце каждой сессии
#   ./stand.sh test [часть]   только тесты
#   ./stand.sh layer0         только слой 0, с путями отчётов
#   ./stand.sh docs           таблицы чисел в документах — заново из balance/*.json (блоки stand:table)
# Сеть не нужна: источников пакетов нет (nuget.config).
set -eu
cd "$(dirname "$0")"
command -v dotnet >/dev/null 2>&1 || PATH="/usr/local/share/dotnet:$PATH"
export DOTNET_CLI_TELEMETRY_OPTOUT=1 DOTNET_NOLOGO=1 DOTNET_CLI_WORKLOAD_UPDATE_NOTIFY_DISABLE=1 DOTNET_GENERATE_ASPNET_CERTIFICATE=false
build() { dotnet build Votchina.slnx -c Release -nologo -v quiet -tl:off -clp:ErrorsOnly; }
case "${1:-help}" in
  check)
    build
    dotnet artifacts/bin/Tests/release/Votchina.Tests.dll
    dotnet artifacts/bin/Tools/release/stand.dll check ;;
  test)
    build
    shift
    dotnet artifacts/bin/Tests/release/Votchina.Tests.dll "$@" ;;
  *)
    build
    dotnet artifacts/bin/Tools/release/stand.dll "$@" ;;
esac
