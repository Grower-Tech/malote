FROM docker.io/library/rust:1-bookworm
RUN apt-get update && apt-get install -y --no-install-recommends pkg-config cmake \
      libgtk-3-dev libgtk-4-dev libx11-dev libxcursor-dev libxrandr-dev libxi-dev libxinerama-dev libxxf86vm-dev \
      libxkbcommon-dev libxkbcommon-x11-dev libgl1-mesa-dev libegl1-mesa-dev libwayland-dev
