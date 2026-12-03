FROM {{BASE}}
RUN apk add --no-cache xvfb openbox imagemagick xdpyinfo xdotool dbus dbus-x11 font-dejavu \
      fontconfig desktop-file-utils binutils procps mesa-dri-gallium
