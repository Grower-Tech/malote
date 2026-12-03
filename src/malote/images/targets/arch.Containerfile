FROM {{BASE}}
# a imagem não extrai /usr/share/locale nem /usr/share/i18n; reinstalar glibc traz as fontes de locale
RUN sed -i 's/^NoExtract/#NoExtract/' /etc/pacman.conf \
 && pacman -Syu --noconfirm glibc xorg-server-xvfb openbox imagemagick xorg-xdpyinfo xdotool dbus \
      ttf-dejavu fontconfig desktop-file-utils binutils procps-ng mesa \
 && pacman -Fy --noconfirm
# impressão (CUPS + PDF), Wayland (cage + grim + XWayland), fixtures (socat), congelamento (ping X11, pilha), IBus
RUN pacman -S --noconfirm --needed cups cups-pdf cups-filters ghostscript poppler cage grim xorg-xwayland \
      xorg-xlsclients socat python-xlib elfutils ibus
