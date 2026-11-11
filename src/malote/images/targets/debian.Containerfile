FROM {{BASE}}
ENV DEBIAN_FRONTEND=noninteractive
RUN apt-get update && apt-get install -y --no-install-recommends \
      xvfb openbox imagemagick x11-utils dbus dbus-x11 fonts-dejavu-core \
      desktop-file-utils binutils procps libgl1-mesa-dri libegl-mesa0 libglx-mesa0 apt-file ca-certificates \
 && apt-file update
