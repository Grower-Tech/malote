FROM {{BASE}}
ENV DEBIAN_FRONTEND=noninteractive
# a imagem mínima do Ubuntu descarta traduções (/usr/share/locale) dos pacotes instalados depois
RUN rm -f /etc/dpkg/dpkg.cfg.d/excludes \
 && apt-get update && apt-get install -y --no-install-recommends \
      xvfb openbox imagemagick x11-utils xdotool dbus dbus-x11 fonts-dejavu-core locales \
      fontconfig desktop-file-utils binutils procps libgl1-mesa-dri libegl-mesa0 libglx-mesa0 apt-file ca-certificates \
 && apt-file update
# impressão (CUPS + PDF), Wayland (cage + grim + XWayland), fixtures (socat), congelamento (ping X11, pilha), IBus
RUN apt-get install -y --no-install-recommends \
      cups printer-driver-cups-pdf cups-filters ghostscript poppler-utils cage grim xwayland socat python3-xlib elfutils ibus
