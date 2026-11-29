# syntax=docker/dockerfile:1.12
#
# IDA Professional 9.5 on Debian 13 (trixie), headless/idalib ready.
#
# The build context is prepared by build.sh: it contains the official Linux
# installer, the license file from ida95/kg_patch, patch_ida.py and check.py.
# Nothing else is downloaded except the pinned base image, the pinned Debian
# snapshot used for APT, and the Dockerfile frontend image.

ARG DEBIAN_IMAGE=debian:trixie-20261123-slim@sha256:8aa5a7bf5a1955bddbe7d74fcdd0b91ab30e74362a8b73af672b0481b35b44a0
ARG DEBIAN_SNAPSHOT=20261123T000000Z

# Verified against ida95/ (see README, Reproducibility).  build.sh selects the
# matching installer and SHA-256 for linux/amd64 or linux/arm64.
ARG IDA_INSTALLER=ida-pro_95_x64linux.run
ARG IDA_INSTALLER_SHA256=f8bbc7904ab7ab1b864bbaa698374396d52afacd3c39403db6dff2d0cf355075
ARG IDA_LICENSE_SHA256=aec1cdf51d9aed668517760c8f2bf01bfb5582baec198a43dd56c500026ef9dd
ARG IDA_WHEEL=idapro-0.0.11-py3-none-any.whl
ARG IDA_WHEEL_SHA256=fa54439b49d6b27432b8cf1d5740e9d2b1363fda95589f710bb1ea4699eafbd1

# ---------------------------------------------------------------------------
# Run the vendor installer in a throw-away stage.  Only /opt/ida is copied
# into the final image, so the 700 MB installer never ends up in the image.
# ---------------------------------------------------------------------------
FROM ${DEBIAN_IMAGE} AS installer
ARG TARGETARCH
ARG IDA_INSTALLER
ARG IDA_INSTALLER_SHA256
ARG IDA_WHEEL

# The supported installers are the x64 and ARM64 Linux ones.  build.sh picks
# the matching installer/SHA-256; refuse anything else.
RUN case "$TARGETARCH" in \
        amd64|arm64) ;; \
        *) echo "only linux/amd64 and linux/arm64 are supported (got TARGETARCH=$TARGETARCH)" >&2; \
           exit 1 ;; \
    esac

COPY ${IDA_INSTALLER} /tmp/ida.run
RUN set -eux; \
    echo "${IDA_INSTALLER_SHA256}  /tmp/ida.run" | sha256sum -c -; \
    chmod 0555 /tmp/ida.run; \
    /tmp/ida.run \
        --mode unattended \
        --unattendedmodeui none \
        --prefix /opt/ida \
        --activate_idalib 0; \
    test -x /opt/ida/ida; \
    test -f /opt/ida/libida.so; \
    test -f /opt/ida/libida32.so; \
    test -f "/opt/ida/idalib/python/${IDA_WHEEL}"

# ---------------------------------------------------------------------------
# Final runtime image.
# ---------------------------------------------------------------------------
FROM ${DEBIAN_IMAGE} AS runtime
ARG TARGETARCH
ARG DEBIAN_SNAPSHOT
ARG IDA_LICENSE_SHA256
ARG IDA_WHEEL
ARG IDA_WHEEL_SHA256

LABEL org.opencontainers.image.title="IDA Professional 9.5" \
      org.opencontainers.image.description="IDA Pro 9.5 with patched idalib on Debian 13 (trixie), amd64/arm64" \
      org.opencontainers.image.version="9.5.261026" \
      org.opencontainers.image.base.name="debian:trixie-20261123-slim"

# Use the immutable Debian snapshot that the pinned base image was built from.
RUN set -eux; \
    sed -i \
        -e "s|^URIs: http://deb.debian.org/debian$|URIs: http://snapshot.debian.org/archive/debian/${DEBIAN_SNAPSHOT}|" \
        -e "s|^URIs: http://deb.debian.org/debian-security$|URIs: http://snapshot.debian.org/archive/debian-security/${DEBIAN_SNAPSHOT}|" \
        -e '/^Types: deb$/a Check-Valid-Until: no' \
        /etc/apt/sources.list.d/debian.sources; \
    ! grep -q 'deb.debian.org' /etc/apt/sources.list.d/debian.sources; \
    grep -q "snapshot.debian.org/archive/debian/${DEBIAN_SNAPSHOT}" /etc/apt/sources.list.d/debian.sources; \
    grep -q "snapshot.debian.org/archive/debian-security/${DEBIAN_SNAPSHOT}" /etc/apt/sources.list.d/debian.sources; \
    apt-get -o Acquire::Retries=3 update; \
    DEBIAN_FRONTEND=noninteractive apt-get -o Acquire::Retries=3 install -y --no-install-recommends \
        ca-certificates \
        fonts-dejavu-core \
        libdbus-1-3 \
        libegl1 \
        libfontconfig1 \
        libglib2.0-0t64 \
        libglx0 \
        libgl1 \
        libgssapi-krb5-2 \
        libice6 \
        libopengl0 \
        libpcre2-16-0 \
        libpython3.13 \
        libsm6 \
        libx11-6 \
        libx11-xcb1 \
        libxcb1 \
        libxcb-cursor0 \
        libxcb-icccm4 \
        libxcb-image0 \
        libxcb-keysyms1 \
        libxcb-randr0 \
        libxcb-render0 \
        libxcb-render-util0 \
        libxcb-shape0 \
        libxcb-shm0 \
        libxcb-sync1 \
        libxcb-util1 \
        libxcb-xfixes0 \
        libxcb-xinerama0 \
        libxcb-xkb1 \
        libxext6 \
        libxfixes3 \
        libxi6 \
        libxkbcommon0 \
        libxkbcommon-x11-0 \
        libxrender1 \
        libxtst6 \
        python3-venv; \
    apt-get clean; \
    rm -rf /var/lib/apt/lists/* /var/cache/apt/archives/*.deb; \
    groupadd --gid 1000 ida; \
    useradd --uid 1000 --gid ida --create-home --shell /bin/bash ida; \
    install -d -m 0755 -o ida -g ida /home/ida/.idapro /work

COPY --from=installer /opt/ida /opt/ida

# Replace the stock license-check blobs with the patched ones.  The script
# verifies the target architecture and the pre/post SHA-256 against the pinned
# installer build, and refuses to touch an unexpected revision.
COPY --chmod=0555 patch_ida.py /usr/local/lib/ida-docker/patch_ida.py
RUN --network=none /usr/bin/python3 /usr/local/lib/ida-docker/patch_ida.py \
        --arch "$TARGETARCH" /opt/ida

# Generated license from ida95/kg_patch; read-only for the ida user.
COPY idapro.hexlic /tmp/idapro.hexlic
RUN --network=none set -eux; \
    echo "${IDA_LICENSE_SHA256}  /tmp/idapro.hexlic" | sha256sum -c -; \
    install -o ida -g ida -m 0400 /tmp/idapro.hexlic /home/ida/.idapro/idapro.hexlic; \
    rm -f /tmp/idapro.hexlic

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONNOUSERSITE=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

# The idapro package is shipped inside the installer; no network is needed.
RUN --network=none set -eux; \
    echo "${IDA_WHEEL_SHA256}  /opt/ida/idalib/python/${IDA_WHEEL}" | sha256sum -c -; \
    python3 -m venv /opt/venv; \
    /opt/venv/bin/python -m pip install --no-cache-dir --no-index \
        "/opt/ida/idalib/python/${IDA_WHEEL}"; \
    /opt/venv/bin/python -m pip check

ENV HOME=/home/ida \
    IDAUSR=/home/ida/.idapro \
    IDADIR=/opt/ida \
    IDAPYTHON_VENV_EXECUTABLE=/opt/venv/bin/python \
    LANG=C.UTF-8 \
    LC_ALL=C.UTF-8 \
    PATH=/opt/venv/bin:/opt/ida:/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin

COPY --chmod=0555 check.py /usr/local/bin/ida-check

USER ida
WORKDIR /work

# Bake the idalib registration, the idapyswitch choice and the EULA ack into
# the ida user's registry.  ida-check then proves that the patched libraries,
# the license and the decompiler all work before the image is exported.
RUN set -eux; \
    python /opt/ida/idalib/python/py-activate-idalib.py -d /opt/ida; \
    idapyswitch --force-path \
        "$(python -c 'import sysconfig; print(sysconfig.get_config_var("LIBDIR") + "/" + sysconfig.get_config_var("INSTSONAME"))')"; \
    python -c 'import idapro, ida_registry; ida_registry.reg_write_int("EULA 95", 1)'; \
    ida-check --analyze --decompile; \
    rm -rf /tmp/* /tmp/.[!.]* 2>/dev/null || true

CMD ["/bin/bash"]
