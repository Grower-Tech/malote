#!/bin/sh
# uso: capture.sh LARGURAxALTURA ESPERA PASTA_SAIDA LOCALE PLANO comando...
# PLANO é um script sh com as ações; cada `shot NOME` grava PASTA_SAIDA/NOME.png
SIZE=$1; WAIT=$2; OUT=$3; LOC=$4; PLAN=$5; shift 5
mkdir -p "$OUT"

cleanup() {
  [ -n "$APP" ] && kill "$APP" 2>/dev/null
  [ -n "$WM" ] && kill "$WM" 2>/dev/null
  [ -n "$XVFB" ] && kill "$XVFB" 2>/dev/null && wait "$XVFB" 2>/dev/null
}
trap cleanup EXIT

. /tmp/malote-common.sh
ensure_locale "$LOC" || exit 4

rm -f /tmp/.X99-lock
Xvfb :99 -screen 0 "${SIZE}x24" -nolisten tcp >/tmp/xvfb.log 2>&1 &
XVFB=$!
export DISPLAY=:99
for _ in $(seq 50); do xdpyinfo >/dev/null 2>&1 && break; sleep 0.1; done
if ! xdpyinfo >/dev/null 2>&1; then echo "Xvfb não subiu"; cat /tmp/xvfb.log; exit 3; fi
# sem decoração e fixo em (0,0): a barra de título usa a fonte da distro e deslocaria a janela inteira;
# sem keepBorder o openbox mantém a borda do tema da distro mesmo sem decoração (linha de 1 px no Fedora)
cat > /tmp/openbox-rc.xml <<'EOF'
<?xml version="1.0" encoding="UTF-8"?>
<openbox_config xmlns="http://openbox.org/3.4/rc">
  <theme><keepBorder>no</keepBorder></theme>
  <applications>
    <application class="*">
      <decor>no</decor>
      <position force="yes"><x>0</x><y>0</y></position>
    </application>
  </applications>
</openbox_config>
EOF
openbox --config-file /tmp/openbox-rc.xml >/tmp/openbox.log 2>&1 &
WM=$!
sleep 0.5

# renderização por software e ambiente fixo pra screenshots reprodutíveis entre distros;
# só o idioma varia, para que bugs de locale apareçam
fixed_env "$LOC"
app_command "$@"

# sessão D-Bus como num desktop (e IBus com MALOTE_IBUS=1)
if command -v dbus-run-session >/dev/null 2>&1; then
  dbus-run-session -- sh -c "$APPCMD" >/tmp/app.log 2>&1 &
else
  sh -c "$APPCMD" >/tmp/app.log 2>&1 &
fi
APP=$!

shot() {
  if ! kill -0 "$APP" 2>/dev/null; then
    wait "$APP"; code=$?
    APP=
    echo "app encerrou antes da tela $1 (código $code)"
    cat /tmp/app.log
    exit 2
  fi
  if ! check_responsive "$1" "$APP"; then
    import -window root "$OUT/$1.png"  # a tela congelada também vai para o relatório
    cat /tmp/app.log
    exit 7
  fi
  import -window root "$OUT/$1.png"
}

sleep "$WAIT"
. "$PLAN"
cat /tmp/app.log
