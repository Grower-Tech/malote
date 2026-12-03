# funções compartilhadas pelos scripts de captura e impressão (sourced, não executado)

# locale pedido; gera com localedef quando a imagem não tem (ex.: pt_BR.UTF-8)
locale_ok() { [ -z "$(LC_ALL="$1" locale 2>&1 >/dev/null)" ]; }

ensure_locale() {
  locale_ok "$1" && return 0
  case "$1" in *.*) charset=${1#*.}; charset=${charset%%@*} ;; *) charset=UTF-8 ;; esac
  input=${1%%.*}
  case "$1" in *@*) input="$input@${1#*@}" ;; esac
  localedef -i "$input" -f "$charset" "$1" >/tmp/localedef.log 2>&1 || true
  if ! locale_ok "$1"; then
    echo "locale $1 indisponível neste alvo"; cat /tmp/localedef.log
    return 1
  fi
}

# comando do app em APPCMD; com MALOTE_IBUS=1 sobe o ibus-daemon antes, na mesma sessão D-Bus
app_command() {
  if [ "${MALOTE_IBUS:-0}" = 1 ]; then
    export GTK_IM_MODULE=ibus QT_IM_MODULE=ibus XMODIFIERS=@im=ibus
    APPCMD="ibus-daemon --daemonize --replace --xim >/tmp/malote-ibus.log 2>&1; sleep 1; $*"
  else
    # sem isso o GTK escolhe o ibus sozinho quando o pacote está instalado
    export GTK_IM_MODULE=gtk-im-context-simple
    APPCMD="$*"
  fi
}

# antes de cada captura: as janelas ainda respondem? Se não, tira a pilha (MALOTE_FREEZE_TIMEOUT=0 desliga)
# $1 = tela, $2 = pid raiz do app; volta 1 quando congelou
check_responsive() {
  [ "${MALOTE_FREEZE_TIMEOUT:-0}" = 0 ] && return 0
  command -v python3 >/dev/null 2>&1 || return 0
  [ -n "$DISPLAY" ] || return 0
  python3 /tmp/malote-ping.py "$MALOTE_FREEZE_TIMEOUT" 2>&1
  [ $? = 1 ] || return 0
  echo "MALOTE_FROZEN screen=$1"
  sh /tmp/malote-stack.sh "$2"
  return 1
}

# ambiente fixo para telas reprodutíveis entre distros; só o idioma varia
fixed_env() {
  export LIBGL_ALWAYS_SOFTWARE=1 GSK_RENDERER=cairo NO_AT_BRIDGE=1 GTK_THEME=Adwaita
  export LANG="$1" LC_ALL="$1" LANGUAGE="${1%%.*}"
}
