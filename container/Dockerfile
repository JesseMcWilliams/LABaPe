# LABaPe: one image with the web app, the job worker and the whole
# toolchain (Claude_Docs/Planning_Web-Interface-Design.md §14).
#
#   docker build -f container/Dockerfile -t labape:local .     (from the repo root)
#
# Toolchain versions are pinned here and in the matching ARGs; bump them
# together with the CLI host's versions (README "Requirements").

# --- web UI --------------------------------------------------------------
FROM node:22-bookworm-slim AS web
WORKDIR /web
COPY web/package.json web/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY web/ ./
RUN npm run build

# --- runtime -------------------------------------------------------------
FROM debian:trixie-slim

ARG TOFU_VERSION=1.12.14
ARG PACKER_VERSION=1.16.1

ENV DEBIAN_FRONTEND=noninteractive \
    PATH=/opt/labape/venv/bin:$PATH \
    TF_CLI_CONFIG_FILE=/opt/labape/tofurc \
    ANSIBLE_COLLECTIONS_PATH=/usr/share/ansible/collections \
    PACKER_PLUGIN_PATH=/opt/labape/packer-plugins \
    PYTHONUNBUFFERED=1

# libvirt-clients/virtinst/qemu-utils/xorriso: the VM module's scripts.
# qemu-system-x86 + ovmf: Packer runs the template build VM inside the
# worker (on /dev/kvm), for the web UI's Build template jobs.
# perl: create-from-template.sh. iputils-ping: check-network.sh (arping
# is left out on purpose: inside a container network it can't see the
# LAN, so it would report every address free). postgresql-client: pg_dump
# for backups from the Settings page (trixie ships 17, matching the server).
RUN apt-get update \
 && apt-get install -y --no-install-recommends \
      bash ca-certificates curl unzip git openssh-client perl iputils-ping libcap2-bin \
      python3 python3-venv \
      libvirt-clients virtinst qemu-utils xorriso qemu-system-x86 ovmf postgresql-client \
 && rm -rf /var/lib/apt/lists/*

# The step CLI: the API has the platform CA sign VMs' CSRs (design §22.5).
# Built for amd64 and arm64 (a web stack on a Raspberry Pi, design §29.6): the downloads
# follow the build machine's architecture, each checksum pinned.
ARG STEP_VERSION=0.30.2
ARG STEP_SHA256_AMD64=abf5ffe9a39c01c7b4e777d50a96f30f33f5bd8eeafa2dfeef22b8a4abeee14a
ARG STEP_SHA256_ARM64=7d66fa62949d64142b053db1c86ee29037088919cd329ac7966b15b09e914230
RUN set -eux; cd /tmp; arch="$(dpkg --print-architecture)"; \
    case "$arch" in amd64) sum="$STEP_SHA256_AMD64";; arm64) sum="$STEP_SHA256_ARM64";; \
      *) echo "unsupported architecture $arch" >&2; exit 1;; esac; \
    curl -fsSLO "https://github.com/smallstep/cli/releases/download/v${STEP_VERSION}/step_linux_${STEP_VERSION}_${arch}.tar.gz"; \
    echo "${sum}  step_linux_${STEP_VERSION}_${arch}.tar.gz" | sha256sum -c -; \
    tar -xzf "step_linux_${STEP_VERSION}_${arch}.tar.gz"; \
    install -m 0755 "step_${STEP_VERSION}/bin/step" /usr/local/bin/step; \
    rm -rf /tmp/step_*; step version

# OpenTofu and Packer, checksum-verified, for this machine's architecture.
RUN set -eux; cd /tmp; arch="$(dpkg --print-architecture)"; \
    curl -fsSLO "https://github.com/opentofu/opentofu/releases/download/v${TOFU_VERSION}/tofu_${TOFU_VERSION}_linux_${arch}.zip"; \
    curl -fsSLO "https://github.com/opentofu/opentofu/releases/download/v${TOFU_VERSION}/tofu_${TOFU_VERSION}_SHA256SUMS"; \
    grep " tofu_${TOFU_VERSION}_linux_${arch}.zip\$" "tofu_${TOFU_VERSION}_SHA256SUMS" | sha256sum -c -; \
    unzip -o "tofu_${TOFU_VERSION}_linux_${arch}.zip" tofu -d /usr/local/bin; \
    curl -fsSLO "https://releases.hashicorp.com/packer/${PACKER_VERSION}/packer_${PACKER_VERSION}_linux_${arch}.zip"; \
    curl -fsSLO "https://releases.hashicorp.com/packer/${PACKER_VERSION}/packer_${PACKER_VERSION}_SHA256SUMS"; \
    grep " packer_${PACKER_VERSION}_linux_${arch}.zip\$" "packer_${PACKER_VERSION}_SHA256SUMS" | sha256sum -c -; \
    unzip -o "packer_${PACKER_VERSION}_linux_${arch}.zip" packer -d /usr/local/bin; \
    rm -f /tmp/*.zip /tmp/*SHA256SUMS; \
    tofu version; packer version

# Python: Ansible (+ pywinrm for Windows hosts) and the app in one venv
# that the scripts' `python3` resolves to (PATH above). It sees the system
# packages because virt-install (`#!/usr/bin/env python3`) needs Debian's
# python3-gi and python3-libvirt. Ansible and the collections come first,
# in their own layer, so an app change doesn't re-download them.
# Galaxy is flaky: one build hit a corrupted response cache ("Missing
# expected 'results'"), another a download timeout. So: no cache, a
# longer timeout, and three attempts.
# Every Python package is pinned with hashes in container/requirements.txt (tools/helpers/lock-python.sh):
# ansible-core and pywinrm for the engine, and LABaPe's own dependencies. LABaPe itself then goes in
# without resolving anything.
COPY container/requirements.txt /opt/labape/requirements.txt
RUN python3 -m venv --system-site-packages /opt/labape/venv \
 && pip install --no-cache-dir --require-hashes -r /opt/labape/requirements.txt \
 && for attempt in 1 2 3; do \
      ansible-galaxy collection install --no-cache --timeout 120 -p /usr/share/ansible/collections \
        ansible.windows:==3.8.0 microsoft.ad:==1.12.1 community.general:==13.4.0 chocolatey.chocolatey:==1.6.0 \
      && break; \
      [ "$attempt" -eq 3 ] && exit 1; sleep $((attempt * 15)); \
    done
COPY app/pyproject.toml /opt/labape/src/app/pyproject.toml
COPY app/labape /opt/labape/src/app/labape
RUN pip install --no-cache-dir --no-deps /opt/labape/src/app

# The engine: the same scripts the CLI runs, copied as a snapshot.
COPY scripts /opt/labape/engine/scripts
COPY tofu /opt/labape/engine/tofu
COPY ansible /opt/labape/engine/ansible
COPY packer /opt/labape/engine/packer
COPY iso /opt/labape/engine/iso
# The installer, for preparing a new KVM host from the web interface (design §28.4).
COPY deploy /opt/labape/engine/deploy
COPY secrets.vault.example.yml /opt/labape/engine/secrets.vault.example.yml

# OpenTofu providers and Packer plugins baked in, so jobs don't depend on
# the public registries being reachable (decision: central repository
# configuration, design §16, later points these at a local mirror).
RUN set -eux; \
    cd /opt/labape/engine/tofu/backends/libvirt; \
    TF_CLI_CONFIG_FILE= tofu init -backend=false -input=false >/dev/null; \
    TF_CLI_CONFIG_FILE= tofu providers mirror /opt/labape/tofu-mirror; \
    rm -rf .terraform .terraform.lock.hcl ../../modules/*/*/.terraform; cd /; \
    printf '%s\n' \
      'provider_installation {' \
      '  filesystem_mirror {' \
      '    path    = "/opt/labape/tofu-mirror"' \
      '    include = ["registry.opentofu.org/*/*"]' \
      '  }' \
      '  direct {' \
      '    exclude = ["registry.opentofu.org/*/*"]' \
      '  }' \
      '}' > /opt/labape/tofurc; \
    for p in qemu ansible; do \
      for attempt in 1 2 3; do \
        packer plugins install "github.com/hashicorp/$p" && break; \
        [ "$attempt" -eq 3 ] && exit 1; sleep $((attempt * 15)); \
      done; \
    done; \
    chmod -R a+rX /opt/labape

COPY --from=web /web/dist /opt/labape/web

# The user guides the Help page serves (backlog row 24); a checkout reads User_Docs/ itself.
COPY User_Docs/Web-Interface-Guide.md User_Docs/Web-Interface-Admin.md User_Docs/Command-Line.md CHANGELOG.md /opt/labape/help/
RUN chmod -R a+rX /opt/labape/help

# The release this image was built from (`git describe --tags`), shown on
# the admin dashboard and compared with the latest GitHub release. Last, so
# a new version doesn't invalidate the cached layers above.
ARG LABAPE_VERSION=dev
ENV LABAPE_VERSION=${LABAPE_VERSION}

# Not root (plan: Planning_Root-Image.md): the entrypoint starts as root only to give the service user
# (LABAPE_UID/LABAPE_GID from container/.env) a passwd entry and its folders, then drops to it. ping keeps its
# raw-socket file capability so check-network.sh works for that user (the worker's cap_add keeps NET_RAW in the set).
COPY container/entrypoint.sh /opt/labape/entrypoint.sh
RUN chmod 0755 /opt/labape/entrypoint.sh && setcap cap_net_raw+ep "$(command -v ping)"

VOLUME ["/var/lib/labape"]
EXPOSE 8000
ENTRYPOINT ["/opt/labape/entrypoint.sh"]
CMD ["labape", "serve"]
