FROM golang:1.27.5-alpine@sha256:5f45016684b61f62471a0fb44e9f5db16a4583df2cd2897c8e601123415c124d AS client
WORKDIR /build
COPY mc-build/go.mod mc-build/go.sum ./
RUN GOTOOLCHAIN=local go mod download \
    && go mod verify \
    && GOTOOLCHAIN=local CGO_ENABLED=0 go build -mod=readonly -o /mc github.com/minio/mc
FROM python:3.11-slim-trixie@sha256:7032841967d07aa3353905945dc186901c89b6b319c61425f4439f677a4a8a34
RUN rm -rf /var/lib/apt/lists/* \
    && find /etc/apt -type f \( -name '*.list' -o -name '*.sources' \) -exec sed -i -e 's|http://deb.debian.org/|https://deb.debian.org/|g' -e 's|http://security.debian.org/|https://security.debian.org/|g' {} + \
    && apt-get -o APT::Update::Error-Mode=any -o Acquire::Retries=3 update \
    && apt-get upgrade -y --no-install-recommends \
    && rm -rf /var/lib/apt/lists/* \
    && pip check \
    && pip uninstall -y setuptools pip
COPY --from=client /mc /usr/local/bin/mc
COPY python/ /opt/discovery/python/
ENV PYTHONPATH=/opt/discovery/python PYTHONDONTWRITEBYTECODE=1
ENV HOME=/tmp TMPDIR=/dev/shm
ENTRYPOINT ["python", "/opt/discovery/python/minio_init.py"]
USER 65532:65532
