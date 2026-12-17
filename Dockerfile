FROM python:3.14-alpine

ARG VERSION
RUN test -n "$VERSION" || (echo "ERROR: VERSION build arg is required" >&2 && exit 1)

RUN pip install --no-cache-dir stellar-account-prometheus-exporter==${VERSION} \
    && ln -s /usr/local/bin/stellar-account-prometheus-exporter /usr/bin/stellar-account-prometheus-exporter

EXPOSE 9618
ENTRYPOINT ["/usr/local/bin/stellar-account-prometheus-exporter"]
