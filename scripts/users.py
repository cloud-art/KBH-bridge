"""Показывает ссылки на личные подписки и трафик пользователей.

python3 scripts/users.py            трафик за последние 5 секунд и всего
python3 scripts/users.py --watch    то же, с обновлением
python3 scripts/users.py --links    ссылки на подписки
"""
import json
import re
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
INTERVAL = 5


def compose(*args):
    result = subprocess.run(["docker", "compose", *args], cwd=ROOT, capture_output=True, text=True)
    if result.returncode:
        raise SystemExit(result.stderr.strip() or result.stdout.strip())
    return result.stdout


def xray_api(command, *args):
    return json.loads(compose("exec", "-T", "xray", "/usr/local/bin/xray", "api", command, "--server=127.0.0.1:10085", *args) or "{}")


def counters():
    """Байты с запуска Xray: {имя: {"downlink": n, "uplink": n}}."""
    users = {}
    for stat in xray_api("statsquery", "-pattern", "user>>>").get("stat", []):
        match = re.fullmatch(r"user>>>(.+)>>>traffic>>>(downlink|uplink)", stat["name"])
        if match:
            users.setdefault(match[1], {"downlink": 0, "uplink": 0})[match[2]] = int(stat.get("value", 0))
    return users


def online(name):
    """Число IP, с которых пользователь подключён сейчас."""
    try:
        return len(xray_api("statsonlineiplist", "-email", name).get("ips", {}))
    except SystemExit:  # Xray отвечает ошибкой, если пользователь ещё не подключался
        return 0


def show(before, after, seconds):
    print(f"{'Пользователь':<20}{'IP':>4}{'↓ Мбит/с':>11}{'↑ Мбит/с':>11}{'↓ всего, ГБ':>14}{'↑ всего, ГБ':>14}")
    rows = []
    for name, now in after.items():
        old = before.get(name, now)
        speed = [max(0, now[k] - old[k]) * 8 / seconds / 1e6 for k in ("downlink", "uplink")]
        rows.append((speed, name, now))
    for speed, name, now in sorted(rows, key=lambda row: (-sum(row[0]), row[1])):
        print(f"{name:<20}{online(name):>4}{speed[0]:>11.2f}{speed[1]:>11.2f}"
              f"{now['downlink'] / 1e9:>14.2f}{now['uplink'] / 1e9:>14.2f}")


def links():
    for name, link in json.loads(compose("exec", "-T", "nginx", "cat", "/run/kbh/links.json")).items():
        print(f"{name}: {link}")


def main():
    if "--links" in sys.argv:
        return links()
    previous, started = counters(), time.monotonic()
    while True:
        time.sleep(INTERVAL)
        current, now = counters(), time.monotonic()
        if "--watch" in sys.argv:
            print("\033[2J\033[H", end="")
        show(previous, current, now - started)
        if "--watch" not in sys.argv:
            return
        previous, started = current, now


try:
    main()
except KeyboardInterrupt:
    pass
