FROM ubuntu:24.04

ARG VERSION
RUN test -n "$VERSION" || (echo "ERROR: VERSION build arg is required" >&2 && exit 1)

RUN apt-get update && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
    python3 python3-pip ca-certificates \
    && rm -rf /var/lib/apt/lists/*

RUN pip install --no-cache-dir --break-system-packages stellar-account-prometheus-exporter==${VERSION} \
    && ln -s /usr/local/bin/stellar-account-prometheus-exporter /usr/bin/stellar-account-prometheus-exporter

EXPOSE 9618
ENTRYPOINT ["/usr/local/bin/stellar-account-prometheus-exporter"]
