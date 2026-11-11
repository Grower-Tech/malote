FROM docker.io/library/eclipse-temurin:21-jdk
RUN apt-get update && apt-get install -y --no-install-recommends maven binutils
