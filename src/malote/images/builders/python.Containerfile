FROM docker.io/library/python:3.12-bookworm
RUN apt-get update && apt-get install -y --no-install-recommends binutils \
      libgl1 libegl1 libxkbcommon0 libxkbcommon-x11-0 libfontconfig1 libdbus-1-3 \
 && pip install --no-cache-dir pyinstaller
