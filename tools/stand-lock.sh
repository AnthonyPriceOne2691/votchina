# Замок сборки копии — один на ./stand.sh и game/godot.sh: оба собирают ядро в общий artifacts/ и ждут друг друга
# (находка 02.12: сборка окна держала прежний .stand.lock, а stand.sh с 30.11 — .stand.flock, и друг друга они не ждали).
# flock через /usr/bin/lockf на <корень копии>/.stand.flock, свой у каждой копии и у папки гейта. Замок держит сторож —
# lockf, а под ним цикл, что ждёт смерти скрипта, взявшего замок. Скрипт вышел или убит, даже kill -9, — сторож уходит,
# и замок снимает система: застрявших замков не бывает, чистить нечего. Дети сторожа замок не держат (lockf не отдаёт
# его по наследству). Сигналы — самому скрипту: Ctrl-C и kill останавливают его, а не сторожа. Сторожа убили или
# .stand.flock удалили — замок потерян: stand_lock_held перед каждым шагом, и скрипт стоит.
# Подключать «. <корень>/tools/stand-lock.sh» (POSIX sh); переменные — _sl_*, чтобы не задеть переменные скрипта.
#   stand_lock_take КОРЕНЬ КТО ЖДУ — взять замок; КТО — начало строк об ошибке («стенд», «сборка окна»), ЖДУ — строка
#                                     ожидания, к ней припишется «(pid …) — жду…»;
#   stand_lock_held                 — замок ещё наш, иначе выход с кодом 1;
#   stand_lock_release              — снять (можно из ловушки выхода; без замка — ничего).
# Проверка — StandScriptTests.
_SL_LOCKF=/usr/bin/lockf
_sl_guard=""
_sl_lock=""
_sl_who="замок"

stand_lock_take() {
  _sl_lock="$1/.stand.flock"
  _sl_who="$2"
  _sl_wait="$3"
  [ -x "$_SL_LOCKF" ] || { echo "$_sl_who: нет $_SL_LOCKF (он из macOS) — замок не взять" >&2; exit 1; }
  _sl_flag="$_sl_lock.$$"
  rm -f "$_sl_flag"
  "$_SL_LOCKF" -k "$_sl_lock" /bin/sh -c 'touch "$1"; while kill -0 "$2" 2>/dev/null; do sleep 0.2; done' сторож "$_sl_flag" "$$" </dev/null >/dev/null 2>&1 &
  _sl_guard=$!
  _sl_waits=0
  while [ ! -e "$_sl_flag" ]; do
    kill -0 "$_sl_guard" 2>/dev/null || { echo "$_sl_who: замок $(basename "$_sl_lock") не взять" >&2; exit 1; }
    _sl_waits=$((_sl_waits + 1))
    if [ "$_sl_waits" = 3 ]; then
      _sl_others=$(/usr/sbin/lsof -t -- "$_sl_lock" 2>/dev/null | grep -vx "$_sl_guard" | tr '\n' ' ' || true)
      echo "$_sl_wait (pid ${_sl_others% }) — жду…" >&2
    fi
    sleep 0.1
  done
  rm -f "$_sl_flag"
}

# Замок ещё наш: сторож жив и держит нынешний файл замка — его не убили, а .stand.flock не удаляли и не подменяли.
stand_lock_held() {
  /usr/sbin/lsof -a -p "$_sl_guard" -- "$_sl_lock" >/dev/null 2>&1 ||
    { echo "$_sl_who: замок потерян (убит сторож или удалён $(basename "$_sl_lock")) — стоп" >&2; exit 1; }
}

stand_lock_release() {
  [ -n "$_sl_guard" ] || return 0
  pkill -P "$_sl_guard" 2>/dev/null || true
  kill "$_sl_guard" 2>/dev/null || true
  wait "$_sl_guard" 2>/dev/null || true
  rm -f "$_sl_flag"
  _sl_guard=""
}
