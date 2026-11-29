#!/usr/bin/env bash
#
# Reproducible build driver for the IDA 9.5 image (linux/amd64 or linux/arm64).
#
# It stages exactly the files the Dockerfile needs (installer, generated
# license, patch script, check script) into a temporary build context, then
# builds and smoke-tests the image.  The staged context uses hardlinks when
# possible, so the 700 MB installer is not copied.
#
set -euo pipefail

project_dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
media_dir=${IDA95_DIR:-"$project_dir/ida95"}
platform=${PLATFORM:-linux/amd64}
image=${IMAGE:-}
verify=1
no_cache=0
auto_download=1
if [[ ${NO_DOWNLOAD:-0} == 1 ]]; then
    auto_download=0
fi
progress=${PROGRESS:-auto}

usage() {
    cat <<'EOF'
Usage: ./build.sh [options]

Builds the IDA Pro 9.5 image for linux/amd64 or linux/arm64 and verifies it.

Options:
  --platform <platform>  Target platform: linux/amd64 (default) or linux/arm64.
  --image, -t <tag>      Image tag (default: ida-pro:9.5 for amd64,
                         ida-pro:9.5-arm64 for arm64, or $IMAGE).
  --media-dir <dir>      Directory containing the IDA 9.5 media
                         (default: ./ida95, created by download.py, or $IDA95_DIR).
  --no-download          Do not auto-download missing media with aria2c.
  --no-cache             Pass --no-cache to the build.
  --no-verify            Skip the post-build ida-check smoke test.
  --progress <mode>      Build progress mode: auto, plain or tty.
  -h, --help             Show this help.

Environment:
  IDA95_DIR              Same as --media-dir.
  IMAGE                  Same as --image.
  PLATFORM               Same as --platform.
  NO_DOWNLOAD=1          Same as --no-download.
  IDA_INSTALLER          Installer filename inside the media directory.
                         Overriding it also requires IDA_INSTALLER_SHA256.
  IDA_INSTALLER_SHA256   SHA-256 of the installer.
  BUILDX_CONFIG          Buildx state directory (default: ./.buildx).

Media is downloaded from the repository's ida95.torrent by download.py.
  ./download.py --arch amd64    # amd64 installer + license
  ./download.py --arch arm64    # arm64 installer + license
  ./download.py --arch all      # both installers + license

Cross-building ARM64 on an amd64 host needs QEMU binfmt, for example:
  docker run --privileged --rm tonistiigi/binfmt --install arm64

Examples:
  ./build.sh
  ./build.sh --platform linux/arm64
  IMAGE=ida-pro:9.5-test ./build.sh --progress plain
  IDA95_DIR=/data/ida95 ./build.sh
EOF
}

while (($#)); do
    case "$1" in
        --platform)
            platform=${2:?--platform requires a value}
            shift 2
            ;;
        --platform=*)
            platform=${1#*=}
            shift
            ;;
        --image|-t)
            image=${2:?--image requires a value}
            shift 2
            ;;
        --image=*)
            image=${1#*=}
            shift
            ;;
        --media-dir)
            media_dir=${2:?--media-dir requires a value}
            shift 2
            ;;
        --media-dir=*)
            media_dir=${1#*=}
            shift
            ;;
        --no-cache)
            no_cache=1
            shift
            ;;
        --no-download)
            auto_download=0
            shift
            ;;
        --no-verify)
            verify=0
            shift
            ;;
        --progress)
            progress=${2:?--progress requires a value}
            shift 2
            ;;
        --progress=*)
            progress=${1#*=}
            shift
            ;;
        -h|--help)
            usage
            exit 0
            ;;
        linux/amd64|linux/arm64)
            # Backwards-compatible positional platform.
            platform=$1
            shift
            ;;
        *)
            echo "build.sh: unknown argument: $1" >&2
            usage >&2
            exit 2
            ;;
    esac
done

case "$platform" in
    linux/amd64)
        default_installer=ida-pro_95_x64linux.run
        default_installer_sha256=f8bbc7904ab7ab1b864bbaa698374396d52afacd3c39403db6dff2d0cf355075
        default_image=ida-pro:9.5
        ;;
    linux/arm64)
        default_installer=ida-pro_95_armlinux.run
        default_installer_sha256=50d73d89faf0509313e823c9385ba8ded5639b8dcc8e2071357ce873e6000709
        default_image=ida-pro:9.5-arm64
        ;;
    *)
        echo "build.sh: only linux/amd64 and linux/arm64 are supported (got $platform)." >&2
        echo "build.sh: the bundled patches cover the x64 and ARM64 Linux libida.so/libida32.so." >&2
        exit 2
        ;;
esac

image=${image:-$default_image}

command -v docker >/dev/null 2>&1 || {
    echo "build.sh: docker is not installed" >&2
    exit 1
}

if [[ -n ${IDA_INSTALLER:-} ]]; then
    if [[ -z ${IDA_INSTALLER_SHA256:-} ]]; then
        echo "build.sh: set IDA_INSTALLER_SHA256 when overriding IDA_INSTALLER" >&2
        exit 2
    fi
    installer=$IDA_INSTALLER
    installer_sha256=$IDA_INSTALLER_SHA256
else
    installer=$default_installer
    installer_sha256=${IDA_INSTALLER_SHA256:-$default_installer_sha256}
fi

installer_path=$media_dir/$installer
license_path=$media_dir/kg_patch/idapro.hexlic
media_dir_abs=$(realpath -m -- "$media_dir")
default_media_abs=$(realpath -m -- "$project_dir/ida95")

if [[ ! -f $installer_path || ! -f $license_path ]] \
    && ((auto_download)) \
    && [[ $media_dir_abs == "$default_media_abs" ]]; then
    echo "==> IDA media missing under $media_dir; downloading selected files with aria2c" >&2
    command -v python3 >/dev/null 2>&1 || {
        echo "build.sh: python3 is required for download.py" >&2
        exit 1
    }
    case "$platform" in
        linux/amd64) download_arch=amd64 ;;
        linux/arm64) download_arch=arm64 ;;
    esac
    python3 "$project_dir/download.py" --arch "$download_arch" --dest "$project_dir"
fi

for file in "$installer_path" "$license_path"; do
    if [[ ! -f $file ]]; then
        echo "build.sh: missing required file: $file" >&2
        echo "build.sh: run ./download.py --arch <amd64|arm64|all>, or set IDA95_DIR;" >&2
        echo "build.sh: use --no-download / NO_DOWNLOAD=1 to disable auto-download." >&2
        exit 1
    fi
done

# BuildKit is required for RUN --mount/--network and COPY --chmod.
export DOCKER_BUILDKIT=1

# buildx writes an activity file into its config directory.  On CI systems and
# sandboxes where $HOME is read-only this fails, so use a project-local state
# directory by default.  Set BUILDX_CONFIG explicitly to use a custom builder.
if [[ -z ${BUILDX_CONFIG:-} ]]; then
    export BUILDX_CONFIG="$project_dir/.buildx"
fi
mkdir -p "$BUILDX_CONFIG"

staging=$(mktemp -d "$project_dir/.build-context.XXXXXX")
cleanup() {
    rm -rf -- "$staging"
}
trap cleanup EXIT INT TERM HUP

link_or_copy() {
    local src=$1
    local dst=$2
    if ln "$src" "$dst" 2>/dev/null; then
        return 0
    fi
    echo "build.sh: hardlink failed for $src; copying instead" >&2
    cp -f "$src" "$dst"
}

for file in Dockerfile patch_ida.py check.py; do
    link_or_copy "$project_dir/$file" "$staging/$file"
done
link_or_copy "$installer_path" "$staging/$installer"
link_or_copy "$license_path" "$staging/idapro.hexlic"

build_args=(
    build
    --tag "$image"
    --platform "$platform"
    --progress "$progress"
    --build-arg "IDA_INSTALLER=$installer"
    --build-arg "IDA_INSTALLER_SHA256=$installer_sha256"
)
if ((no_cache)); then
    build_args+=(--no-cache)
fi
build_args+=("$staging")

printf '+ docker' >&2
printf ' %q' "${build_args[@]}" >&2
printf '\n' >&2
docker "${build_args[@]}"

if ((verify)); then
    printf '\n==> smoke test: %s (%s)\n' "$image" "$platform" >&2
    docker run --rm --platform "$platform" "$image" ida-check --analyze --decompile
fi

printf '\nBuilt %s (%s)\n' "$image" "$platform"
printf 'Try: docker run --rm -it -v "$PWD:/work" %s\n' "$image"
