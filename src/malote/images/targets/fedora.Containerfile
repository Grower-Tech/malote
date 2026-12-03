FROM {{BASE}}
# a imagem limita as traduções instaladas a C.utf8 (%_install_langs)
RUN rm -f /etc/rpm/macros.image-language-conf \
 && dnf install -y xorg-x11-server-Xvfb openbox ImageMagick xdpyinfo xdotool dbus-daemon dbus-x11 \
      glibc-locale-source dejavu-sans-fonts fontconfig desktop-file-utils binutils procps-ng findutils mesa-dri-drivers mesa-libEGL mesa-libGL \
 && dnf makecache
# impressão (CUPS + PDF), Wayland (cage + grim + XWayland), fixtures (socat), congelamento (ping X11, pilha), IBus
RUN dnf install -y cups cups-pdf cups-filters ghostscript poppler-utils cage grim xorg-x11-server-Xwayland \
      xlsclients socat python3-xlib elfutils ibus util-linux
