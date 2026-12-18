FROM golang:1.27.5-alpine@sha256:5f45016684b61f62471a0fb44e9f5db16a4583df2cd2897c8e601123415c124d AS gosu
RUN go mod download github.com/tianon/gosu@v0.0.0-20261025094355-29b939aa5bd4 \
    && cp -R /go/pkg/mod/github.com/tianon/gosu@v0.0.0-20261025094355-29b939aa5bd4 /src \
    && chmod -R u+w /src \
    && cd /src \
    && go get golang.org/x/sys@v0.44.0 \
    && CGO_ENABLED=0 go build -trimpath -o /out/gosu .

FROM postgis/postgis@sha256:91098df530c92202d69193ded45dd47e6d0b6a3117a6398b0abe2be365f23550 AS runtime
RUN apt-get update \
    && apt-get upgrade -y --no-install-recommends \
    && apt-get install -y --no-install-recommends postgresql-15-pgrouting \
    && apt-get clean \
    && rm -rf /var/lib/apt/lists/* /var/cache/apt/archives/*
RUN apt-get update \
    && apt-get install -y --no-install-recommends --only-upgrade login.defs passwd \
    && rm -rf /var/lib/apt/lists/* /var/cache/apt/archives/*
COPY --from=gosu /out/gosu /usr/local/bin/gosu

# Copy the merged runtime filesystem into a clean final stage. This removes
# the replaced upstream gosu binary from lower image layers, where Scout would
# otherwise continue to report its bundled Go 1.18 standard library.
FROM scratch AS final
COPY --from=runtime / /

ENV PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin:/usr/lib/postgresql/15/bin \
    GOSU_VERSION=1.20 \
    LANG=en_US.utf8 \
    PG_MAJOR=15 \
    PG_VERSION=15.20-1.pgdg13+1 \
    PGDATA=/var/lib/postgresql/data \
    POSTGIS_MAJOR=3 \
    POSTGIS_VERSION=3.7.0+dfsg-3.pgdg13+1 \
    PGROUTING_VERSION=4.0.3

VOLUME /var/lib/postgresql/data
STOPSIGNAL SIGINT
ENTRYPOINT ["docker-entrypoint.sh"]
CMD ["postgres"]

LABEL maintainer="pgRouting Project - https://pgrouting.org" \
      org.opencontainers.image.description="PostGIS and pgRouting with PostgreSQL 15" \
      org.opencontainers.image.source="https://github.com/postgis/docker-postgis" \
      org.opencontainers.image.base.digest="sha256:91098df530c92202d69193ded45dd47e6d0b6a3117a6398b0abe2be365f23550" \
      org.opencontainers.image.gosu.source="github.com/tianon/gosu@v0.0.0-20261025094355-29b939aa5bd4"

USER postgres
