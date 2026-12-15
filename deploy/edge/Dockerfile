FROM golang:1.27.4-bookworm@sha256:ce59b41415e2524ae99926fe1f37ce48ba8c194dcbd2a56a65436cdcefa2bd34 AS firewall-builder
WORKDIR /src
COPY firewall/go.mod firewall/main.go firewall/main_test.go ./
RUN go test ./... && CGO_ENABLED=0 GOOS=linux go build -trimpath -ldflags='-s -w -buildid=' -o /out/project-firewall .

FROM alpine:3.23@sha256:469c9ea410b9215eaee7976ba6c0639039b444be8e5d638f7abbada189971eb2
RUN apk add --no-cache nginx iptables && apk upgrade --no-cache
RUN mkdir -p /run/nginx /var/cache/nginx /var/lib/nginx \
    && chown -R nginx:nginx /run/nginx /var/cache/nginx /var/lib/nginx
COPY --from=firewall-builder /out/project-firewall /usr/local/bin/project-firewall
COPY nginx.conf /etc/nginx/nginx.conf
COPY upstreams.conf /etc/nginx/upstreams.conf
COPY errors/ /usr/share/nginx/errors/
COPY denylist.geo /etc/nginx/denylist.geo
USER 100:101
CMD ["nginx", "-g", "daemon off;"]
