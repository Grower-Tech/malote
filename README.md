# malote

Compila um app a partir do código-fonte, gera pacotes .deb, .rpm e Arch, e testa cada pacote num contêiner [podman](https://podman.io) da distro alvo: instalação, dependências, execução, captura da tela e remoção. As telas são comparadas entre distros para achar diferenças visuais.

## Requisitos

- Python 3.11+
- podman (rootless funciona)

```sh
python3 -m venv .venv && .venv/bin/pip install -e .
```

## Uso

```sh
cd meu-app
malote init                   # cria malote.toml
malote run                    # build + package + test
malote run -t debian-12,arch  # só alguns alvos
```

Outros comandos: `build`, `package`, `test`, `detect`, `targets`, `clean`, `report merge`.

Saída:

- `dist/`: pacotes
- `report/index.html`: resultados por alvo, telas, diffs e logs
- `report/results.json`: o mesmo em JSON

O código de saída é diferente de zero se algum teste falhar ou alguma tela divergir.

## Linguagens

| adapter | detecta | build |
|---|---|---|
| rust | `Cargo.toml` | `cargo build --release` |
| go | `go.mod` | `go build` |
| cmake | `CMakeLists.txt` | `cmake --install` com `DESTDIR` |
| meson | `meson.build` | `meson install` com `DESTDIR` |
| python | `pyproject.toml`, `requirements.txt` | PyInstaller |
| flutter | `pubspec.yaml` | `flutter build linux` |
| dotnet | `*.csproj` | `dotnet publish --self-contained` |
| java | `pom.xml`, `build.gradle` | maven/gradle + `jpackage` |

Exemplos em `examples/`.

### Build pronto

Para empacotar um build feito fora do malote:

```toml
[linux]
input = "prebuilt"
prebuilt = "build/release"
```

`prebuilt` pode ser:

- um executável: vai para `/usr/bin`;
- uma pasta com `usr/`: copiada como raiz do sistema;
- qualquer outra pasta: vai para `/usr/lib/<app>`, com um launcher em `/usr/bin`. Os `*.desktop` da raiz dela vão para `/usr/share/applications`, com `Exec`, `TryExec`, `Icon` e `Path` apontando para o lugar instalado.

Arquivos que não devem entrar no pacote:

```toml
[linux]
exclude = ["instalar.sh", "*.pdb"]
```

## Alvos

`debian-12`, `debian-13`, `ubuntu-24.04`, `ubuntu-26.04`, `fedora-44`, `opensuse-tw`, `arch`. Rode `malote targets` para ver a lista.

```toml
[targets]
linux = ["debian-12", "fedora-44", "arch"]
reference = "debian-12"
```

## Vários jobs

`malote report merge` junta os `results.json` de execuções separadas (por exemplo, jobs de CI diferentes) num único relatório:

```sh
malote report merge linux/results.json outro/results.json -o report
```

## Dependências

O malote lê o `DT_NEEDED` dos binários e ignora as bibliotecas que o app já inclui.

- rpm: declara o soname (`libgtk-3.so.0()(64bit)`), e o gerenciador de pacotes resolve.
- deb: consulta o `apt-file` em cada alvo. Se o nome do pacote muda entre distros, vira alternativa (`libgtk-3-0 | libgtk-3-0t64`).
- arch: consulta o `pacman -F`.

Bibliotecas carregadas com `dlopen` não aparecem no ELF. As de runtimes conhecidos são detectadas:

- .NET: ICU (exceto com `InvariantGlobalization` ou ICU embutido no app) e OpenSSL. O soname do ICU muda a cada versão, então o pacote é buscado por padrão (`libicuuc.so.*`) em cada alvo; no rpm, nomes diferentes entre Fedora e openSUSE viram dependência rica, `(libicu or libicu77)`.

- Avalonia (`Avalonia.X11.dll`): libX11, libICE, libSM e fontconfig.

Para desligar uma delas, `ignore = ["icu"]` (ou `"openssl"`, `"x11"`, `"ice"`, `"sm"`, `"fontconfig"`) em `[deps.overrides.<formato>]`.

Bibliotecas opcionais em qualquer formato (não viram dependência e não reprovam o `ldd`), por soname ou pelo nome acima:

```toml
[deps]
optional = ["liblttng-ust.so.0"]  # tracing do .NET, pedido por libcoreclrtraceptprovider.so
```

As demais precisam ser declaradas:

```toml
[deps.overrides.deb]
extra = ["libx11-6", "libgl1"]

[deps.overrides.rpm]
extra = ["libX11.so.6()(64bit)"]
```

`ignore` também vale para o teste `ldd`: uma biblioteca ignorada que aparece como "not found" não reprova o alvo.

## Comparação de telas

O app roda em Xvfb com openbox, com fonte, tema e renderização por software fixos. A captura de cada alvo é comparada por SSIM com a do alvo de referência (`targets.reference`). Regiões dinâmicas podem ser ignoradas com `[[test.mask]]`.

O idioma é o único parâmetro que varia: o app é aberto uma vez por locale de `test.locales` (padrão `["C.UTF-8"]`), e o locale é gerado no contêiner se a distro não o tiver. Cada locale é comparado com o mesmo locale do alvo de referência.

Além da tela inicial, outras telas podem ser capturadas na mesma execução, com ações em sequência:

```toml
[test]
locales = ["C.UTF-8", "pt_BR.UTF-8"]

[[test.screens]]
name = "preferencias"
actions = ["key ctrl+comma", "wait 1"]

[[test.screens]]
name = "salvar"
actions = ["click 120 40", "type relatório.txt", "key Return", "wait 0.5"]
```

Ações: `click X Y`, `dclick X Y`, `rclick X Y`, `key <teclas>`, `type <texto>`, `wait <segundos>`. A janela fica em (0,0), sem decoração nem borda, então as coordenadas são as mesmas em todos os alvos.

Uma tela com `args` é capturada numa execução própria do app, com esses argumentos a mais:

```toml
[[test.screens]]
name = "demo"
args = "--demo"
```

Para cada alvo o relatório mostra qual fonte o `fc-match` escolhe para sans-serif, serif e monospace (e as famílias de `test.fonts`). Quando uma tela diverge da referência e as fontes são diferentes, a diferença aparece junto do SSIM.

### Rede

Se a imagem do alvo ou a instalação do pacote falha por erro de rede (DNS, espelho fora do ar), o malote tenta de novo até 3 vezes. Se continuar falhando, o alvo aparece como `infra` no relatório, separado das falhas do app. O código de saída continua diferente de zero, porque o alvo ficou sem teste.

## Limitações

- Só x86_64 com glibc (Alpine é pulado).
- O build é feito uma vez, em Debian 12 na maioria dos adapters, então exige glibc 2.36 ou mais nova no alvo.
- Ainda não gera AppImage nem Flatpak.
- Ainda não suporta Windows nem macOS.

## Licença

Apache-2.0
