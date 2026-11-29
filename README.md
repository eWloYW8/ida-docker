# IDA Pro 9.5 Docker（Debian 13 trixie，amd64/arm64）

基于官方 IDA 9.5 Linux 安装器。镜像包含 IDA 9.5.261026（已打补丁）、许可证与
已接受的 EULA、Python 3.13 + `idapro`（idalib），以及 `ida-check` 自检工具。
默认用户 `ida`（UID/GID 1000），工作目录 `/work`。

以下命令在仓库根目录（`ida-docker/`）下执行。

## 快速开始

需要 Docker 23+（BuildKit）；首次下载介质还需要 `python3` 和 `aria2c`
（`apt-get install aria2`）。

```sh
./download.py                     # 下载当前架构介质到 ./ida95
./build.sh                        # amd64 -> ida-pro:9.5
./build.sh --platform linux/arm64 # arm64 -> ida-pro:9.5-arm64

docker run --rm ida-pro:9.5 ida-check --analyze --decompile
```

`ida-check` 检查 IDA 版本、EULA、idalib 初始化与 Hex-Rays 反编译。

`build.sh` 默认使用 `./ida95/`；缺文件时自动调用 `download.py`。
使用外部介质：`IDA95_DIR=../ida95 ./build.sh`；禁止自动下载：`--no-download`。

在 amd64 上交叉构建 arm64 需要 binfmt；原生 arm64 主机不需要：

```sh
docker run --privileged --rm tonistiigi/binfmt --install arm64
```

常用选项：

```sh
./build.sh --help
IMAGE=ida-pro:9.5-local ./build.sh
./build.sh --no-cache --progress plain
./build.sh --no-verify
```

## 下载介质

`download.py` 从仓库内 `ida95.torrent` 只下载所需文件，使用
`aria2c -x 16 -s 16 -k 1M`，输出到 `./ida95/` 并校验 SHA-256。

```sh
./download.py                 # 当前架构
./download.py --arch amd64
./download.py --arch arm64
./download.py --arch all      # 两个安装器 + 许可证
```

`--dry-run` 查看命令，`--verify-only` 校验已有文件，`--force` 强制重下。

## 使用

```sh
# shell
docker run --rm -it -v "$PWD:/work" ida-pro:9.5

# idat（生成 .i64）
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

arm64 镜像把 tag 换成 `ida-pro:9.5-arm64`；跨架构运行加
`--platform linux/arm64`。容器 UID 为 1000，宿主机 UID 不同时用
`--user 1000:1000`，否则 `/work` 可能不可写。


## GitHub Actions / GHCR

推送 tag 时 [build-image.yml](.github/workflows/build-image.yml) 在
`ubuntu-latest`（amd64）和 `ubuntu-24.04-arm`（arm64）上分别下载介质、构建、
自检并推送：

```text
ghcr.io/<owner>/<repo>:<tag>-amd64
ghcr.io/<owner>/<repo>:<tag>-arm64
ghcr.io/<owner>/<repo>:<tag>        # multi-arch
```

使用 `GITHUB_TOKEN`（`packages: write`）。arm64 runner 需要
`ubuntu-24.04-arm`；GitHub-hosted runner 需要允许 BitTorrent，否则首次
`download.py` 会失败。`workflow_dispatch` 可手动运行，使用分支名作为 tag。
