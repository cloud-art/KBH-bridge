FROM alpine:3.22 AS download
ARG VERSION=v1.1.3
ADD --checksum=sha256:e88c1d090740373fc606c1bafd81d9a5eadc642cce5667616e20e9d7a444f51c \
    https://github.com/windtf/wireproxy/releases/download/${VERSION}/wireproxy_linux_amd64.tar.gz /tmp/wireproxy.tar.gz
RUN tar -xzf /tmp/wireproxy.tar.gz -C /usr/local/bin wireproxy

FROM alpine:3.22
COPY --from=download /usr/local/bin/wireproxy /usr/local/bin/wireproxy
USER nobody
ENTRYPOINT ["wireproxy"]
