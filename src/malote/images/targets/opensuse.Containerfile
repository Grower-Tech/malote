FROM {{BASE}}
RUN zypper --non-interactive refresh && zypper --non-interactive install --no-recommends \
      xorg-x11-server-Xvfb openbox ImageMagick xdpyinfo xdotool dbus-1 dbus-1-daemon \
      glibc-i18ndata dejavu-fonts fontconfig desktop-file-utils binutils procps findutils Mesa-dri Mesa-libEGL1 Mesa-libGL1
