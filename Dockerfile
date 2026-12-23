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
FROM engine AS runtime
USER root
ENV MRH_WORKER_SLOTS=1 MALLOC_ARENA_MAX=2 OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1
USER 10001:10001
CMD ["python","-m","app.runtime"]
FROM runtime AS engine-test
USER root
COPY requirements-dev.txt .
RUN pip install "$(grep '^pytest==' requirements-dev.txt)"
COPY tests tests
USER 10001:10001
# Default local build is the same runtime as the release.
