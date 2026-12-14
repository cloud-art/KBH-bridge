"""Переносит ключи и сайты с серверов, настроенных autoXRAY, в state/import.

Запуск: python3 scripts/import_legacy.py root@RU root@EU
На серверах ничего не меняет.
"""
import io
import json
import os
import re
import subprocess
import sys
import tarfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
XRAY = "usr/local/etc/xray/config.json"
TELEMT = "etc/telemt/telemt.toml"
WARP = "etc/wireguard/proxy.conf"


def fetch(host, *paths):
    archive = subprocess.run(["ssh", host, "tar", "cf", "-", "-C", "/", *paths], check=True, stdout=subprocess.PIPE).stdout
    with tarfile.open(fileobj=io.BytesIO(archive)) as tar:
        return {m.name: tar.extractfile(m).read().decode() for m in tar if m.isfile()}


def inbound(config, security, network):
    return next(
        i for i in config["inbounds"]
        if i.get("streamSettings", {}).get("security") == security and i["streamSettings"]["network"] == network
    )


def by_port(config, port):
    return next(i for i in config["inbounds"] if i.get("port") == port)


def setting(text, name):
    return re.search(rf"^\s*{name}\s*=\s*(.+?)\s*$", text, re.M).group(1)


def side(prefix, files):
    """Ключи, которые есть и у входа, и у выхода."""
    config = json.loads(files[XRAY])
    main = inbound(config, "reality", "raw")
    reality = main["streamSettings"]["realitySettings"]
    domain = reality["serverNames"][0]
    site = f"var/www/{domain}/"
    subscription = next(n for n in files if n.startswith(site) and n.endswith(".json"))
    users = files[TELEMT].split("[access.users]")[1]
    return config, {
        f"{prefix}_DOMAIN": domain,
        f"{prefix}_UUID": main["settings"]["clients"][0]["id"],
        f"{prefix}_REALITY_PRIVATE_KEY": reality["privateKey"],
        f"{prefix}_SHORT_ID": reality["shortIds"][0],
        f"{prefix}_XHTTP_PATH": by_port(config, 3333)["streamSettings"]["xhttpSettings"]["path"].strip("/"),
        f"{prefix}_SUB_PATH": Path(subscription).stem,
        f"{prefix}_TELEGRAM_SECRET": re.search(r'=\s*"([0-9a-f]{32})"', users).group(1),
    }, files[site + "index.html"]


def save(path, content):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content)


def main():
    if len(sys.argv) != 3:
        raise SystemExit(__doc__)
    os.umask(0o077)
    ru, entry, entry_site = side("ENTRY", fetch(sys.argv[1], XRAY, TELEMT, "var/www"))
    eu_files = fetch(sys.argv[2], XRAY, TELEMT, WARP, "var/www")
    eu, exit_, exit_site = side("EXIT", eu_files)

    account = by_port(ru, 8118)["settings"]["accounts"][0]
    entry |= {"ENTRY_HTTP_PROXY_USER": account["user"], "ENTRY_HTTP_PROXY_PASSWORD": account["pass"]}

    bridge = ru["outbounds"][0]
    if bridge["settings"]["vnext"][0]["users"][0]["id"] != exit_["EXIT_UUID"]:
        raise SystemExit("RU-сервер подключён к другому EU-серверу: UUID не совпадают")
    public = bridge["streamSettings"]["realitySettings"]["password"]
    shared = {k: exit_[k] for k in ("EXIT_DOMAIN", "EXIT_UUID", "EXIT_SHORT_ID", "EXIT_XHTTP_PATH")}
    shared["EXIT_REALITY_PUBLIC_KEY"] = public

    ws = next(i for i in eu["inbounds"] if i.get("streamSettings", {}).get("network") == "ws")
    warp = "\n".join(line for line in eu_files[WARP].splitlines() if not line.lstrip().startswith("#"))
    exit_ |= {
        "EXIT_REALITY_PUBLIC_KEY": public,
        "EXIT_WS_PATH": ws["streamSettings"]["wsSettings"]["path"].strip("/"),
        "EXIT_GRPC_SERVICE": inbound(eu, "none", "grpc")["streamSettings"]["grpcSettings"]["serviceName"],
        "WARP_PRIVATE_KEY": setting(warp, "PrivateKey"),
        "WARP_PUBLIC_KEY": setting(warp, "PublicKey"),
        "WARP_ADDRESS": setting(warp, "Address").replace(" ", ""),
    }

    def env(compose, values):
        return "".join(f"{k}={v}\n" for k, v in {"COMPOSE_FILE": compose, **values}.items())

    target = ROOT / "state/import"
    save(target / "ru.env", env("compose.yml", entry | shared))
    save(target / "eu.env", env("compose.yml:compose.eu.yml", entry | exit_))
    save(target / "site/entry/index.html", entry_site)
    save(target / "site/exit/index.html", exit_site)
    # Сайты читает nginx, который работает не от владельца файлов.
    for path in (target / "site", *(target / "site").rglob("*")):
        path.chmod(0o755 if path.is_dir() else 0o644)
    print(f"Готово: {target}")


main()
