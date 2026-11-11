FROM {{BASE}}
RUN apk add --no-cache xvfb openbox imagemagick xdpyinfo dbus dbus-x11 font-dejavu \
      desktop-file-utils binutils procps mesa-dri-gallium
