#!/bin/sh
# uso: capture-wayland.sh ESPERA PASTA_SAIDA LOCALE PLANO comando...
# Captura num compositor Wayland headless (cage) com XWayland disponível, como um desktop Wayland.
# A saída tem o tamanho padrão do wlroots headless (1280x720) e o cage maximiza o app.
WAIT=$1; OUT=$2; LOC=$3; PLAN=$4; shift 4
. /tmp/malote-common.sh

# o cage antigo (Debian 12) não roda como root, e num desktop o app também não roda: usuário 1000
if [ "$(id -u)" = 0 ]; then
  ensure_locale "$LOC" || exit 4
  getent passwd 1000 >/dev/null || echo 'malote:x:1000:1000:malote:/tmp/malote-home:/bin/sh' >> /etc/passwd
  mkdir -p /tmp/malote-home /tmp/malote-xdg "$OUT"
  chown 1000:1000 /tmp/malote-home /tmp/malote-xdg "$OUT"
  chmod 700 /tmp/malote-xdg
  rm -f /tmp/malote-xdg/wayland-*
  exec setpriv --reuid=1000 --regid=1000 --clear-groups sh "$0" "$WAIT" "$OUT" "$LOC" "$PLAN" "$@"
fi

export HOME=/tmp/malote-home XDG_RUNTIME_DIR=/tmp/malote-xdg
export WLR_BACKENDS=headless WLR_LIBINPUT_NO_DEVICES=1 WLR_RENDERER=pixman WLR_HEADLESS_OUTPUTS=1
unset DISPLAY WAYLAND_DISPLAY
fixed_env "$LOC"
app_command "$@"

cleanup() { [ -n "$APP" ] && kill "$APP" 2>/dev/null && wait "$APP" 2>/dev/null; }
trap cleanup EXIT

# o cage encerra quando o app encerra: o pid dele serve para saber se o app está vivo
if command -v dbus-run-session >/dev/null 2>&1; then
  cage -- dbus-run-session -- sh -c "$APPCMD" >/tmp/app-wayland.log 2>&1 &
else
  cage -- sh -c "$APPCMD" >/tmp/app-wayland.log 2>&1 &
fi
APP=$!
for _ in $(seq 100); do ls "$XDG_RUNTIME_DIR"/wayland-? >/dev/null 2>&1 && break; sleep 0.1; done
sock=$(ls "$XDG_RUNTIME_DIR"/wayland-? 2>/dev/null | head -n1)
if [ -z "$sock" ]; then echo "compositor Wayland (cage) não subiu"; APP=; cat /tmp/app-wayland.log; exit 3; fi
export WAYLAND_DISPLAY=${sock##*/}

shot() {
  if ! kill -0 "$APP" 2>/dev/null; then
    wait "$APP"; code=$?
    APP=
    echo "app encerrou antes da tela $1 (código $code)"
    cat /tmp/app-wayland.log
    exit 2
  fi
  # só dá para pingar clientes X11 (XWayland); app nativo em Wayland não é verificado
  if ! DISPLAY=$(xwayland_display) check_responsive "$1" "$APP"; then
    grim "$OUT/$1.png"
    cat /tmp/app-wayland.log
    exit 7
  fi
  grim "$OUT/$1.png"
}

xwayland_display() {
  xsock=$(ls -t /tmp/.X11-unix 2>/dev/null | grep -v -e '^X99$' -e '^X98$' | head -n1)
  [ -n "$xsock" ] && echo ":${xsock#X}"
}

sleep "$WAIT"
. "$PLAN"

# o app abriu nativo em Wayland ou foi pelo XWayland?
xd=$(xwayland_display)
clients=$([ -n "$xd" ] && DISPLAY="$xd" xlsclients 2>/dev/null)
if [ -n "$clients" ]; then
  echo "malote: app conectado via XWayland ($(echo "$clients" | awk '{print $2}' | sort -u | tr '\n' ' '))"
else
  echo "malote: app nativo em Wayland (nenhum cliente X11)"
fi
cat /tmp/app-wayland.log
