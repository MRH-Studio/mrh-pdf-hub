# syntax=docker/dockerfile:1.10
FROM ubuntu:24.04 AS python-runtime
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 PIP_NO_CACHE_DIR=1 PATH="/opt/venv/bin:${PATH}"
RUN apt-get update && apt-get upgrade -y && apt-get install -y --no-install-recommends python3 ca-certificates && rm -rf /var/lib/apt/lists/*
WORKDIR /srv/mrh
FROM python-runtime AS python-builder
RUN apt-get update && apt-get install -y --no-install-recommends python3-venv && python3 -m venv /opt/venv
COPY requirements.txt .
FROM python-builder AS app-deps
RUN pip install -r requirements.txt
FROM python-runtime AS base
ENV DATA_ROOT=/data/mrh
COPY --from=app-deps /opt/venv /opt/venv
RUN groupadd -g 10001 mrh && useradd -u 10001 -g mrh -m mrh
COPY app app
COPY web web
USER 10001:10001
FROM base AS engine
USER root
ADD --checksum=sha256:04415ef3f149526a3048b9889723e81320ddf013bd891bcc7f0f297f3eadcc23 https://software.verapdf.org/releases/1.30/verapdf-greenfield-1.30.4-installer.zip /tmp/validator.zip
COPY deploy/validator-install.xml /tmp/validator-install.xml
RUN apt-get update && apt-get install -y --no-install-recommends libreoffice-writer libreoffice-calc libreoffice-impress fonts-liberation fonts-noto-core tesseract-ocr tesseract-ocr-eng tesseract-ocr-hin default-jre-headless icc-profiles-free && rm -rf /var/lib/apt/lists/*
ENV PATH="/opt/verapdf:${PATH}"
ENV VERAPDF_CLI=/opt/verapdf/bin/cli-1.30.4.jar
RUN python -m zipfile -e /tmp/validator.zip /tmp/validator-installer && java -Djava.awt.headless=true -jar /tmp/validator-installer/*/*.jar /tmp/validator-install.xml && test -x /opt/verapdf/verapdf && rm -rf /tmp/validator-installer /tmp/validator.zip /tmp/validator-install.xml
USER 10001:10001
CMD ["python","-m","app.engine_server"]
# Upstream 100.20.1 with the security update for the embedded x/net module.
FROM golang:1.27-bookworm AS database-tools
ADD https://github.com/mongodb/mongo-tools.git#99fd6bc7140e31e0287a9b4ef7e03194d834c7f0 /src
WORKDIR /src
RUN apt-get update && apt-get install -y --no-install-recommends libkrb5-dev && rm -rf /var/lib/apt/lists/*
ENV GOFLAGS=-mod=mod
RUN go get golang.org/x/net@v0.64.0 && go mod verify && mkdir -p /tools/licenses && \
    for tool in mongodump mongorestore; do \
        go build -trimpath -tags gssapi,failpoints -ldflags="-s -w -X main.VersionStr=100.20.1+mrh.2 -X main.GitCommit=99fd6bc7140e31e0287a9b4ef7e03194d834c7f0" -o "/tools/$tool" "./$tool/main" || exit 1; \
    done && find . -maxdepth 1 -type f \( -iname 'license*' -o -iname '*notice*' \) -exec cp {} /tools/licenses/ \;
# Keep Redis 7.4 compatible with the existing append-only store.
FROM redis:7.4-bookworm AS redis-binaries
FROM engine AS runtime
USER root
RUN apt-get update && apt-get install -y --no-install-recommends libgssapi-krb5-2 nginx-light wget && rm -rf /var/lib/apt/lists/* \
    && ln -sf /dev/stderr /var/log/nginx/error.log
COPY --from=redis-binaries /usr/local/bin/redis-server /usr/local/bin/redis-cli /usr/local/bin/
COPY --from=database-tools /tools/mongodump /tools/mongorestore /usr/local/bin/
COPY --from=database-tools /tools/licenses /usr/local/share/doc/mongodb-database-tools
COPY deploy/nginx-runtime.conf /etc/nginx/nginx.conf
COPY deploy/nginx.conf /etc/nginx/conf.d/default.conf
RUN chmod 644 /etc/nginx/nginx.conf /etc/nginx/conf.d/default.conf && redis-server --version && redis-cli --version && mongodump --version && mongorestore --version
USER 10001:10001
CMD ["uvicorn","app.main:app","--host","0.0.0.0","--port","8000","--no-access-log","--no-proxy-headers"]
FROM runtime AS engine-test
USER root
COPY requirements-dev.txt .
RUN pip install "$(grep '^pytest==' requirements-dev.txt)"
COPY tests tests
USER 10001:10001
# Default local build is the same runtime as the release.
FROM runtime AS server
