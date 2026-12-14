"""Выпускает и продлевает сертификаты, когда домен указывает на этот сервер."""
import os
import secrets
import subprocess
import time
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

from cryptography import x509

CERTS = Path("/certs")
WEBROOT = Path("/var/www/acme")
CHALLENGES = WEBROOT / ".well-known/acme-challenge"
CHECK_INTERVAL = 600
RETRY_AFTER_FAILURE = 3600

domains = {"entry": os.environ["ENTRY_DOMAIN"]}
if os.environ["ROLE"] == "eu":
    domains["exit"] = os.environ["EXIT_DOMAIN"]
retry_at = {}


def live(domain):
    return Path("/etc/letsencrypt/live") / domain


def needs_renewal(domain):
    chain = live(domain) / "fullchain.pem"
    if not chain.exists():
        return True
    cert = x509.load_pem_x509_certificate(chain.read_bytes())
    lifetime = cert.not_valid_after_utc - cert.not_valid_before_utc
    return cert.not_valid_after_utc - datetime.now(timezone.utc) < lifetime / 3


def points_here(domain):
    """Проверяет DNS заранее, чтобы не тратить лимит неудачных попыток Let's Encrypt."""
    token = secrets.token_hex(16)
    probe = CHALLENGES / token
    probe.write_text(token)
    try:
        url = f"http://{domain}/.well-known/acme-challenge/{token}"
        with urllib.request.urlopen(url, timeout=10) as response:
            return response.read().decode() == token
    except (OSError, ValueError):
        return False
    finally:
        probe.unlink()


def issue(domain):
    return subprocess.run([
        "certbot", "certonly", "--webroot", "--webroot-path", str(WEBROOT),
        "--domain", domain, "--cert-name", domain, "--force-renewal",
        "--non-interactive", "--agree-tos", "--register-unsafely-without-email",
    ]).returncode == 0


def replace(target, content, mode):
    if target.exists() and target.read_bytes() == content:
        return
    temporary = target.with_suffix(target.suffix + ".tmp")
    temporary.touch(mode=mode)
    temporary.write_bytes(content)
    temporary.replace(target)


def publish(name, domain):
    """Ключ записывается первым: nginx следит за изменением файла .crt."""
    if (live(domain) / "fullchain.pem").exists():
        replace(CERTS / f"{name}.key", (live(domain) / "privkey.pem").read_bytes(), 0o600)
        replace(CERTS / f"{name}.crt", (live(domain) / "fullchain.pem").read_bytes(), 0o644)
    elif not (CERTS / f"{name}.crt").exists():
        # Временный сертификат нужен, чтобы nginx и Xray запустились до первого выпуска.
        subprocess.run([
            "openssl", "req", "-x509", "-newkey", "ec", "-pkeyopt", "ec_paramgen_curve:prime256v1",
            "-nodes", "-days", "30", "-subj", f"/CN={domain}", "-addext", f"subjectAltName=DNS:{domain}",
            "-keyout", str(CERTS / f"{name}.key"), "-out", str(CERTS / f"{name}.crt"),
        ], check=True, stderr=subprocess.DEVNULL)


CHALLENGES.mkdir(parents=True, exist_ok=True)
for item in domains.items():
    publish(*item)
Path("/tmp/ready").touch()

time.sleep(15)
while True:
    for name, domain in domains.items():
        if time.time() < retry_at.get(domain, 0) or not needs_renewal(domain):
            continue
        if not points_here(domain):
            print(f"{domain}: домен указывает на другой сервер, выпуск отложен", flush=True)
        elif issue(domain):
            publish(name, domain)
            print(f"{domain}: сертификат обновлён", flush=True)
        else:
            retry_at[domain] = time.time() + RETRY_AFTER_FAILURE
    time.sleep(CHECK_INTERVAL)
