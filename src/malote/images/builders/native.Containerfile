FROM docker.io/library/debian:12
RUN apt-get update && apt-get install -y --no-install-recommends build-essential pkg-config cmake ninja-build meson \
      qt6-base-dev \
      libgtk-3-dev libgtk-4-dev libx11-dev libxcursor-dev libxrandr-dev libxi-dev libxinerama-dev libxxf86vm-dev \
      libxkbcommon-dev libxkbcommon-x11-dev libgl1-mesa-dev libegl1-mesa-dev libwayland-dev
