FROM {{BASE}}
RUN dnf install -y xorg-x11-server-Xvfb openbox ImageMagick xdpyinfo dbus-daemon dbus-x11 \
      dejavu-sans-fonts desktop-file-utils binutils procps-ng findutils mesa-dri-drivers mesa-libEGL mesa-libGL \
 && dnf makecache
