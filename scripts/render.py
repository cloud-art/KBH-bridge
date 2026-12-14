"""Собирает конфиги всех сервисов из templates/ и переменных окружения."""
import base64
import json
import os
import re
import shutil
from pathlib import Path
from urllib.parse import quote

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PrivateKey

TEMPLATES = Path("/app/templates")
OUT = Path("/run/kbh")
IS_EU = os.environ["ROLE"] == "eu"

REQUIRED = [
    "ENTRY_DOMAIN", "ENTRY_UUID", "ENTRY_REALITY_PRIVATE_KEY", "ENTRY_SHORT_ID",
    "ENTRY_XHTTP_PATH", "ENTRY_SUB_PATH", "ENTRY_TELEGRAM_SECRET",
    "ENTRY_HTTP_PROXY_USER", "ENTRY_HTTP_PROXY_PASSWORD",
    "EXIT_DOMAIN", "EXIT_UUID", "EXIT_REALITY_PUBLIC_KEY", "EXIT_SHORT_ID", "EXIT_XHTTP_PATH",
]
if IS_EU:
    REQUIRED += [
        "EXIT_REALITY_PRIVATE_KEY", "EXIT_WS_PATH", "EXIT_GRPC_SERVICE", "EXIT_SUB_PATH",
        "EXIT_TELEGRAM_SECRET", "WARP_PRIVATE_KEY", "WARP_PUBLIC_KEY", "WARP_ADDRESS",
    ]


def public_key(private_key):
    raw = base64.urlsafe_b64decode(private_key + "=" * (-len(private_key) % 4))
    public = X25519PrivateKey.from_private_bytes(raw).public_key().public_bytes(
        serialization.Encoding.Raw, serialization.PublicFormat.Raw
    )
    return base64.urlsafe_b64encode(public).decode().rstrip("=")


def fill(template, values):
    """Подставляет ${NAME}. Переменные nginx вида $name не затрагивает."""
    return re.sub(r"\$\{([A-Z_]+)\}", lambda m: values[m.group(1)], (TEMPLATES / template).read_text())


def load(template, values):
    return json.loads(fill(template, values))


def write(path, content):
    target = OUT / path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content)


def reality(side, env, uuid, public):
    return {
        "domain": env[f"{side}_DOMAIN"], "uuid": uuid, "port": 443,
        "security": {
            "security": "reality",
            "realitySettings": {
                "show": False, "fingerprint": "firefox", "serverName": env[f"{side}_DOMAIN"],
                "password": public, "shortId": env[f"{side}_SHORT_ID"], "spiderX": "/",
            },
        },
        "query": f"&pbk={public}&sid={env[f'{side}_SHORT_ID']}",
    }


def tls(env, alpn=None):
    settings = {"serverName": env["EXIT_DOMAIN"], "fingerprint": "firefox"}
    if alpn:
        settings["alpn"] = alpn
    return {
        "domain": env["EXIT_DOMAIN"], "uuid": env["EXIT_UUID"], "port": 8443,
        "security": {"security": "tls", "tlsSettings": settings}, "query": "",
    }


def vless(title, anchor, server, transport, transport_query, flow=None):
    """Возвращает профиль подписки и ссылку для одного подключения VLESS."""
    user = {"id": server["uuid"], "encryption": "none"}
    if flow:
        user["flow"] = flow
    outbound = {
        "mux": {"concurrency": -1, "enabled": False},
        "tag": "proxy",
        "protocol": "vless",
        "settings": {"vnext": [{"address": server["domain"], "port": server["port"], "users": [user]}]},
        "streamSettings": {**transport, **server["security"]},
    }
    link = (
        f"vless://{server['uuid']}@{server['domain']}:{server['port']}"
        f"?security={server['security']['security']}&{transport_query}"
        f"&sni={server['domain']}&fp=firefox{server['query']}&spx=%2F#{quote(anchor)}"
    )
    return {"title": title, "outbound": outbound, "link": link}


def raw(title, anchor, server):
    flow = "xtls-rprx-vision"
    return vless(title, anchor, server, {"network": "raw"}, f"type=tcp&headerType=&path=&host=&flow={flow}", flow)


def xhttp(title, anchor, server, path, mode, extra):
    packed = quote(json.dumps(extra, separators=(",", ":")), safe="")
    return vless(
        title, anchor, server,
        {"network": "xhttp", "xhttpSettings": {"mode": mode, "path": f"/{path}", "extra": extra}},
        f"type=xhttp&headerType=&path=%2F{path}&host=&mode={mode}&extra={packed}",
    )


def hysteria(env):
    domain, auth = env["EXIT_DOMAIN"], env["EXIT_SHORT_ID"]
    return {
        "title": "🇪🇺 HYSTERIA2",
        "outbound": {
            "tag": "proxy",
            "protocol": "hysteria",
            "settings": {"address": domain, "port": 8080, "version": 2},
            "streamSettings": {
                "network": "hysteria",
                "security": "tls",
                "tlsSettings": {"serverName": domain, "alpn": ["h3"]},
                "fingerprint": "firefox",
                "hysteriaSettings": {"version": 2, "auth": auth},
                "finalmask": {
                    "quicParams": {"congestion": "brutal", "brutalUp": "100 mbps", "brutalDown": "100 mbps"}
                },
            },
        },
        "link": f"hy2://{auth}@{domain}:8080/?sni={domain}&alpn=h3",
    }


def subscription(name, domain, sub_path, telegram_secret, configs):
    profile = load("client/profile.json", {})
    tail = [{"tag": "direct", "protocol": "freedom"}, {"tag": "block", "protocol": "blackhole"}]
    profiles = [{**profile, "outbounds": [c["outbound"], *tail], "remarks": c["title"]} for c in configs]
    write(f"www/{name}/{sub_path}.json", json.dumps(profiles, ensure_ascii=False, indent=2))

    telegram = f"tg://proxy?server={domain}&port=443&secret=ee{telegram_secret}{domain.encode().hex()}"
    rows = [(c["title"], c["link"]) for c in configs] + [("MTProtoFakeTLS (TG)", telegram)]
    html = "\n".join(
        f'<div class="config-row">\n'
        f'    <div class="config-label">{title}</div>\n'
        f'    <div class="config-code" id="c{i}">{link}</div>\n'
        f'    <button class="btn-action copy-btn" onclick="copyText(\'c{i}\', this)">Copy</button>\n'
        f'    <button class="btn-action qr-btn" onclick="showQR(\'c{i}\')">QR</button>\n'
        f"</div>"
        for i, (title, link) in enumerate(rows, 1)
    )
    write(f"www/{name}/{sub_path}.html", fill("client/page.html", {
        "DOMAIN": domain, "SUB_PATH": sub_path, "ROWS": html,
        "ALL_LINKS": "<br>".join(c["link"] for c in configs),
    }))


def main():
    env = dict(os.environ)
    missing = [name for name in REQUIRED if not env.get(name)]
    if missing:
        raise SystemExit("Не заданы переменные: " + ", ".join(missing))
    if IS_EU and public_key(env["EXIT_REALITY_PRIVATE_KEY"]) != env["EXIT_REALITY_PUBLIC_KEY"]:
        raise SystemExit("EXIT_REALITY_PUBLIC_KEY не соответствует EXIT_REALITY_PRIVATE_KEY")

    for child in OUT.iterdir():
        shutil.rmtree(child) if child.is_dir() else child.unlink()

    extra = load("xray/xhttp-extra.json", env)

    # Xray
    config = load("xray/eu.json" if IS_EU else "xray/ru.json", env)
    config["inbounds"] = load("xray/common-inbounds.json", env) + load("xray/entry-inbounds.json", env)
    if IS_EU:
        config["inbounds"] += load("xray/exit-inbounds.json", env)
    else:
        config["outbounds"][0]["streamSettings"]["xhttpSettings"]["extra"] = extra
    write("xray.json", json.dumps(config, indent=2))

    # nginx
    sni_map = "default xray:4431;"
    if IS_EU:
        sni_map = f"{env['ENTRY_DOMAIN']} xray:4431;\n        default xray:4432;"
    write("nginx/nginx.conf", fill("nginx/nginx.conf", {"SNI_MAP": sni_map}))
    sides = ["entry", "exit"] if IS_EU else ["entry"]
    for name in sides:
        side = name.upper()
        is_exit = name == "exit"
        write(f"nginx/sites/{name}.conf", fill("nginx/site.conf", {
            "NAME": name, "DOMAIN": env[f"{side}_DOMAIN"], "SUB_PATH": env[f"{side}_SUB_PATH"],
            "EXTRA_LISTEN": "listen 8082 proxy_protocol;" if is_exit else "",
            "EXTRA_LOCATIONS": fill("nginx/exit-locations.conf", env) if is_exit else "",
        }))
        write(f"telemt-{name}.toml", fill("telemt.toml", {
            "DOMAIN": env[f"{side}_DOMAIN"], "TELEGRAM_SECRET": env[f"{side}_TELEGRAM_SECRET"],
        }))
    if IS_EU:
        write("wireproxy.conf", fill("wireproxy.conf", env))

    # Подписки. Третья группа UUID клиента - номер маршрута vlessRoute, для моста это 0001.
    groups = env["ENTRY_UUID"].split("-")
    entry = reality("ENTRY", env, "-".join([*groups[:2], "0001", *groups[3:]]), public_key(env["ENTRY_REALITY_PRIVATE_KEY"]))
    exit_ = reality("EXIT", env, env["EXIT_UUID"], env["EXIT_REALITY_PUBLIC_KEY"])
    subscription("entry", env["ENTRY_DOMAIN"], env["ENTRY_SUB_PATH"], env["ENTRY_TELEGRAM_SECRET"], [
        xhttp("🇷🇺 RU>EU xhttp", "RU>EU_xhttp", entry, env["ENTRY_XHTTP_PATH"], "stream-one", extra),
        raw("🇷🇺 RU>EU raw", "RU>EU_raw", entry),
        xhttp("🇪🇺 EU dir", "EU_xhttp", exit_, env["EXIT_XHTTP_PATH"], "stream-one", extra),
    ])
    if IS_EU:
        ws, grpc = env["EXIT_WS_PATH"], env["EXIT_GRPC_SERVICE"]
        subscription("exit", env["EXIT_DOMAIN"], env["EXIT_SUB_PATH"], env["EXIT_TELEGRAM_SECRET"], [
            xhttp("🇪🇺 VLESS XHTTP REALITY EXTRA", "vlessXHTTPrealityEXTRA", exit_, env["EXIT_XHTTP_PATH"], "stream-one", extra),
            raw("🇪🇺 VLESS RAW REALITY VISION", "vlessRAWrealityVISION", exit_),
            hysteria(env),
            raw("🇪🇺 VLESS RAW TLS VISION", "vlessRAWtlsVision", tls(env)),
            xhttp("🇪🇺 VLESS XHTTP TLS EXTRA", "vlessXHTTPtls", tls(env), env["EXIT_XHTTP_PATH"], "auto", extra),
            vless("🇪🇺 VLESS gRPC TLS", "vlessGRPCtls", tls(env, ["h2"]),
                  {"network": "grpc", "grpcSettings": {"serviceName": grpc, "multiMode": False}},
                  f"type=grpc&headerType=&serviceName={grpc}&host="),
            vless("🇪🇺 VLESS WS TLS", "vlessWStls", tls(env),
                  {"network": "ws", "wsSettings": {"path": f"/{ws}"}},
                  f"type=ws&headerType=&path=%2F{ws}&host="),
        ])


main()
