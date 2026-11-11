from __future__ import annotations

from ..manifest import Manifest
from .base import Adapter, launcher


class Rust(Adapter):
    name = "rust"
    builder = "rust"
    markers = {"Cargo.toml": 10}
    caches = {"malote-cache-cargo": "/usr/local/cargo/registry"}

    def build_script(self, m: Manifest) -> str:
        exe = m.app.exe
        return (
            f"cargo build --release --bin {exe}\n"
            f'install -Dm755 target/release/{exe} "$DESTDIR/usr/bin/{exe}"\n'
        )


class Go(Adapter):
    name = "go"
    builder = "go"
    markers = {"go.mod": 10}
    caches = {"malote-cache-go": "/go/pkg/mod"}

    def build_script(self, m: Manifest) -> str:
        return (
            "[ -f go.sum ] || go mod tidy\n"
            f'mkdir -p "$DESTDIR/usr/bin"\n'
            f'CGO_ENABLED=1 go build -trimpath -ldflags="-s -w" -o "$DESTDIR/usr/bin/{m.app.exe}" .\n'
        )


class CMake(Adapter):
    name = "cmake"
    builder = "native"
    markers = {"CMakeLists.txt": 8}

    def build_script(self, m: Manifest) -> str:
        return (
            "cmake -S . -B _build -G Ninja -DCMAKE_BUILD_TYPE=Release -DCMAKE_INSTALL_PREFIX=/usr\n"
            "cmake --build _build\n"
            'DESTDIR="$DESTDIR" cmake --install _build\n'
        )


class Meson(Adapter):
    name = "meson"
    builder = "native"
    markers = {"meson.build": 9}

    def build_script(self, m: Manifest) -> str:
        return (
            "meson setup _build --prefix=/usr --buildtype=release\n"
            "meson compile -C _build\n"
            'DESTDIR="$DESTDIR" meson install -C _build\n'
        )


class Python(Adapter):
    name = "python"
    builder = "python"
    markers = {"pyproject.toml": 5, "setup.py": 5, "requirements.txt": 3}
    caches = {"malote-cache-pip": "/root/.cache/pip"}

    def build_script(self, m: Manifest) -> str:
        entry = m.build.entry or "main.py"
        exe, name = m.app.exe, m.app.name
        return (
            "if [ -f requirements.txt ]; then pip install -r requirements.txt; fi\n"
            "if [ -f pyproject.toml ] || [ -f setup.py ]; then pip install .; fi\n"
            f"pyinstaller --noconfirm --onedir --name {exe} {entry}\n"
            f'mkdir -p "$DESTDIR/usr/lib/{name}"\n'
            f'cp -a dist/{exe}/. "$DESTDIR/usr/lib/{name}/"\n'
            + launcher(m, exe)
        )


class Flutter(Adapter):
    name = "flutter"
    builder = "flutter"
    markers = {"pubspec.yaml": 10}
    caches = {"malote-cache-pub": "/root/.pub-cache"}

    def build_script(self, m: Manifest) -> str:
        name = m.app.name
        project = m.app.name.replace("-", "_")
        return (
            f"[ -d linux ] || flutter create --platforms=linux --project-name {project} .\n"
            "flutter pub get\n"
            "flutter build linux --release\n"
            f'mkdir -p "$DESTDIR/usr/lib/{name}"\n'
            f'cp -a build/linux/x64/release/bundle/. "$DESTDIR/usr/lib/{name}/"\n'
            + launcher(m, m.app.exe)
        )


class DotNet(Adapter):
    name = "dotnet"
    builder = "dotnet"
    markers = {"*.csproj": 10, "*.fsproj": 10, "*.sln": 6}
    caches = {"malote-cache-nuget": "/root/.nuget/packages"}

    def build_script(self, m: Manifest) -> str:
        name = m.app.name
        return (
            f'dotnet publish -c Release -r linux-x64 --self-contained -o "$DESTDIR/usr/lib/{name}"\n'
            + launcher(m, m.app.exe)
        )


class Java(Adapter):
    name = "java"
    builder = "java"
    markers = {"pom.xml": 10, "build.gradle": 10, "build.gradle.kts": 10}
    caches = {"malote-cache-m2": "/root/.m2", "malote-cache-gradle": "/root/.gradle"}

    def build_script(self, m: Manifest) -> str:
        exe, name = m.app.exe, m.app.name
        return (
            "mkdir -p /tmp/jin\n"
            "if [ -f pom.xml ]; then\n"
            "  mvn -B -q package -DskipTests\n"
            "  mvn -B -q dependency:copy-dependencies -DincludeScope=runtime -DoutputDirectory=/tmp/jin\n"
            "  JARS=target\n"
            "else\n"
            "  chmod +x gradlew && ./gradlew --no-daemon -q build -x test\n"
            "  JARS=build/libs\n"
            "fi\n"
            'MAIN=$(ls "$JARS"/*.jar | grep -v -e sources -e javadoc -e plain | head -n1)\n'
            'cp "$MAIN" /tmp/jin/\n'
            f'jpackage --type app-image --name {exe} --input /tmp/jin --main-jar "$(basename "$MAIN")" --dest /tmp/jout\n'
            f'mkdir -p "$DESTDIR/usr/lib/{name}"\n'
            f'cp -a /tmp/jout/{exe}/. "$DESTDIR/usr/lib/{name}/"\n'
            + launcher(m, f"bin/{exe}")
        )


ALL: list[Adapter] = [Rust(), Go(), CMake(), Meson(), Python(), Flutter(), DotNet(), Java()]
