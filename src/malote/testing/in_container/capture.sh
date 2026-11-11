#!/bin/sh
# uso: capture.sh LARGURAxALTURA ESPERA saida.png comando...
SIZE=$1; WAIT=$2; OUT=$3; shift 3

Xvfb :99 -screen 0 "${SIZE}x24" -nolisten tcp >/tmp/xvfb.log 2>&1 &
export DISPLAY=:99
for _ in $(seq 50); do xdpyinfo >/dev/null 2>&1 && break; sleep 0.1; done
if ! xdpyinfo >/dev/null 2>&1; then echo "Xvfb não subiu"; cat /tmp/xvfb.log; exit 3; fi
# sem decoração e fixo em (0,0): a barra de título usa a fonte da distro e deslocaria a janela inteira
cat > /tmp/openbox-rc.xml <<'EOF'
<?xml version="1.0" encoding="UTF-8"?>
<openbox_config xmlns="http://openbox.org/3.4/rc">
  <applications>
    <application class="*">
      <decor>no</decor>
      <position force="yes"><x>0</x><y>0</y></position>
    </application>
  </applications>
</openbox_config>
EOF
openbox --config-file /tmp/openbox-rc.xml >/tmp/openbox.log 2>&1 &
sleep 0.5

# renderização por software e ambiente fixo pra screenshots reprodutíveis entre distros
export LIBGL_ALWAYS_SOFTWARE=1 GSK_RENDERER=cairo NO_AT_BRIDGE=1 LANG=C.UTF-8 LC_ALL=C.UTF-8 GTK_THEME=Adwaita

if command -v dbus-run-session >/dev/null 2>&1; then
  dbus-run-session -- sh -c "$*" >/tmp/app.log 2>&1 &
else
  sh -c "$*" >/tmp/app.log 2>&1 &
fi
APP=$!
sleep "$WAIT"

if ! kill -0 "$APP" 2>/dev/null; then
  wait "$APP"; code=$?
  echo "app encerrou antes da captura (código $code)"
  cat /tmp/app.log
  exit 2
fi
import -window root "$OUT"
kill "$APP" 2>/dev/null
cat /tmp/app.log
