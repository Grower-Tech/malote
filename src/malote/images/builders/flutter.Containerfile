FROM ghcr.io/cirruslabs/flutter:stable
USER root
RUN apt-get update && apt-get install -y --no-install-recommends clang cmake ninja-build pkg-config libgtk-3-dev \
 && flutter config --enable-linux-desktop
