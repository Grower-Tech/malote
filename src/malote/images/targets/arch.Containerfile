FROM {{BASE}}
# a imagem não extrai /usr/share/locale nem /usr/share/i18n; reinstalar glibc traz as fontes de locale
RUN sed -i 's/^NoExtract/#NoExtract/' /etc/pacman.conf \
 && pacman -Syu --noconfirm glibc xorg-server-xvfb openbox imagemagick xorg-xdpyinfo xdotool dbus \
      ttf-dejavu fontconfig desktop-file-utils binutils procps-ng mesa \
 && pacman -Fy --noconfirm
