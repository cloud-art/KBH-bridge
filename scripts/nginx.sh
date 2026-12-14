#!/bin/sh
# Запускает nginx и перечитывает конфигурацию после смены сертификатов.
set -eu

rm -f /run/sockets/*.sock

fingerprint() { cat /certs/*.crt | sha256sum; }

(
    current=$(fingerprint)
    while sleep 60; do
        updated=$(fingerprint)
        if [ "$updated" != "$current" ]; then
            nginx -c /run/kbh/nginx/nginx.conf -s reload && current=$updated
        fi
    done
) &

exec nginx -c /run/kbh/nginx/nginx.conf -g 'daemon off;'
