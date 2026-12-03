#!/bin/sh
# uso: stack.sh PID — pilha das threads de PID e dos descendentes (o app que travou)
# .NET: dotnet-stack avulso (copiado pelo malote em /tmp/malote-dotnet-stack); outros: eu-stack ou gdb
descendants() {
  echo "$1"
  for child in $(ps -o pid= --ppid "$1" 2>/dev/null); do descendants "$child"; done
}

echo "MALOTE_STACK_BEGIN"
for pid in $(descendants "$1"); do
  [ -r "/proc/$pid/cmdline" ] || continue
  cmd=$(tr '\0' ' ' < "/proc/$pid/cmdline" | cut -c1-200)
  case "$cmd" in sh\ -c*|dbus-*|cage\ *|"") continue ;; esac
  echo "--- pid $pid: $cmd"
  if grep -q libcoreclr.so "/proc/$pid/maps" 2>/dev/null && [ -x /tmp/malote-dotnet-stack ]; then
    DOTNET_SYSTEM_GLOBALIZATION_INVARIANT=1 timeout 60 /tmp/malote-dotnet-stack report -p "$pid" 2>&1 | head -n 400
  elif command -v eu-stack >/dev/null 2>&1; then
    timeout 60 eu-stack -p "$pid" 2>&1 | head -n 400
  elif command -v gdb >/dev/null 2>&1; then
    timeout 60 gdb -batch -p "$pid" -ex "thread apply all bt" 2>&1 | head -n 400
  else
    echo "(sem dotnet-stack, eu-stack ou gdb no alvo)"
  fi
done
echo "MALOTE_STACK_END"
