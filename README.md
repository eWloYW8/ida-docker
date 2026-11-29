# IDA Pro 9.5 Docker

IDA 9.5 Docker 镜像。

## 快速开始

需要 Docker 23+；下载介质需要 `python3`、`aria2c`。

```sh
./download.py                     # 当前架构 -> ./ida95
./build.sh                        # amd64 -> ida-pro:9.5
./build.sh --platform linux/arm64 # arm64 -> ida-pro:9.5-arm64
docker run --rm ida-pro:9.5 ida-check --analyze --decompile
```

交叉构建 arm64 需要 binfmt：

```sh
docker run --privileged --rm tonistiigi/binfmt --install arm64
```

## 下载

```sh
./download.py                 # 当前架构
./download.py --arch amd64
./download.py --arch arm64
./download.py --arch all
```

从 `ida95.torrent` 下载到 `./ida95/`。

## 使用

```sh
# shell
docker run --rm -it -v "$PWD:/work" ida-pro:9.5

# idat
docker run --rm -v "$PWD:/work" ida-pro:9.5 idat -A /work/target

# idalib；idapro 必须是第一个 import
docker run --rm -v "$PWD:/work" ida-pro:9.5 python - <<'PY'
import idapro, ida_funcs
idapro.enable_console_messages(False)
assert idapro.open_database("/work/target", True) == 0
print("functions:", ida_funcs.get_func_qty())
idapro.close_database(False)
PY

# GUI（X11）
xhost +local:docker
docker run --rm -it --network host -e DISPLAY \
  -v /tmp/.X11-unix:/tmp/.X11-unix -v "$PWD:/work" ida-pro:9.5 ida
xhost -local:docker
```

arm64 镜像使用 `ida-pro:9.5-arm64`；跨架构运行加 `--platform linux/arm64`。
容器 UID 为 1000，宿主机 UID 不同时用 `--user 1000:1000`。

## GitHub Actions / GHCR

推送 tag 时 [build-image.yml](.github/workflows/build-image.yml) 在
`ubuntu-latest`（amd64）和 `ubuntu-24.04-arm`（arm64）上构建并推送：

```text
ghcr.io/<owner>/<repo>:<tag>-amd64
ghcr.io/<owner>/<repo>:<tag>-arm64
ghcr.io/<owner>/<repo>:<tag>        # multi-arch
```

