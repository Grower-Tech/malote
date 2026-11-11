FROM {{BASE}}
RUN pacman -Syu --noconfirm xorg-server-xvfb openbox imagemagick xorg-xdpyinfo dbus \
      ttf-dejavu desktop-file-utils binutils procps-ng mesa \
 && pacman -Fy --noconfirm
