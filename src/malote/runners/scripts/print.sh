#!/bin/sh
# uso: print.sh LOCALE TIMEOUT PASTA_SAIDA comando...
# Sobe o CUPS com uma impressora virtual "PDF" (cups-pdf) como padrão, roda o comando que imprime
# e confere que saiu um PDF não vazio. Grava PASTA_SAIDA/print.pdf e PASTA_SAIDA/page.png (1ª página).
LOC=$1; TIMEOUT=$2; OUT=$3; shift 3
. /tmp/malote-common.sh
ensure_locale "$LOC" || exit 4

SPOOL=/tmp/malote-print
mkdir -p "$SPOOL" "$OUT" && chmod 777 "$SPOOL"
rm -f "$SPOOL"/*.pdf "$OUT"/print.pdf "$OUT"/page.png
CONF=/etc/cups/cups-pdf.conf
if [ ! -f "$CONF" ]; then echo "cups-pdf não instalado neste alvo"; exit 5; fi
grep -q "^Out $SPOOL" "$CONF" || printf '\nOut %s\nAnonDirName %s\n' "$SPOOL" "$SPOOL" >> "$CONF"

if ! lpstat -r 2>/dev/null | grep -q 'is running'; then
  cupsd
  for _ in $(seq 50); do lpstat -r 2>/dev/null | grep -q 'is running' && break; sleep 0.2; done
fi
if ! lpstat -p PDF >/dev/null 2>&1; then
  ppd=$(find /usr/share/cups/model /usr/share/ppd -iname '*cups-pdf*.ppd*' 2>/dev/null | sort | head -n1)
  if [ -z "$ppd" ]; then echo "PPD do cups-pdf não encontrado"; exit 5; fi
  lpadmin -p PDF -v cups-pdf:/ -E -P "$ppd" 2>/dev/null || { echo "lpadmin falhou"; exit 5; }
fi
lpoptions -d PDF >/dev/null
export PRINTER=PDF

# X virtual para app que imprime pela interface
if command -v Xvfb >/dev/null 2>&1; then
  rm -f /tmp/.X98-lock
  Xvfb :98 -screen 0 1280x800x24 -nolisten tcp >/tmp/xvfb-print.log 2>&1 &
  XVFB=$!
  trap 'kill "$XVFB" 2>/dev/null' EXIT
  export DISPLAY=:98
  for _ in $(seq 50); do xdpyinfo >/dev/null 2>&1 && break; sleep 0.1; done
fi
fixed_env "$LOC"

timeout "$TIMEOUT" sh -c "$*" >/tmp/print-app.log 2>&1
code=$?
cat /tmp/print-app.log
[ "$code" = 124 ] && echo "malote: comando de impressão excedeu ${TIMEOUT}s e foi encerrado"
[ "$code" != 0 ] && [ "$code" != 124 ] && echo "malote: comando de impressão saiu com código $code"

# espera a fila esvaziar e o cups-pdf gravar o arquivo
for _ in $(seq 120); do [ -z "$(lpstat -o 2>/dev/null)" ] && break; sleep 0.5; done
for _ in $(seq 20); do ls "$SPOOL"/*.pdf >/dev/null 2>&1 && break; sleep 0.5; done
pdf=$(ls -t "$SPOOL"/*.pdf 2>/dev/null | head -n1)
if [ -z "$pdf" ] || [ ! -s "$pdf" ]; then
  echo "malote: nenhum PDF gerado pela impressora virtual"
  tail -n 20 /var/log/cups/error_log 2>/dev/null
  exit 6
fi
cp "$pdf" "$OUT/print.pdf"
pages=$(pdfinfo "$pdf" 2>/dev/null | awk '/^Pages:/ {print $2}')
pdftoppm -png -r 60 -f 1 -l 1 -singlefile "$pdf" "$OUT/page" 2>/dev/null
echo "MALOTE_PRINT pages=${pages:-?} bytes=$(wc -c < "$pdf")"
[ "$code" = 0 ] || [ "$code" = 124 ]
