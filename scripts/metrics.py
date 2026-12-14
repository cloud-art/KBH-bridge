"""Передаёт трафик пользователей из Xray в VictoriaMetrics."""
import json
import os
import time
import urllib.request

SOURCE = "http://xray:11111/debug/vars"
TARGET = os.environ["METRICS_URL"]
TOKEN = os.environ["METRICS_TOKEN"]
SERVER = os.environ["ROLE"]
INTERVAL = 15


def collect():
    """Накопленные байты с запуска Xray: {(имя, направление): число}."""
    with urllib.request.urlopen(SOURCE, timeout=5) as response:
        users = json.load(response)["stats"].get("user") or {}
    return {(user, direction): value for user, traffic in users.items() for direction, value in traffic.items()}


def render(current, previous):
    lines = []
    for (user, direction), value in current.items():
        series = f'xray_user_traffic_bytes_total{{server="{SERVER}",user="{user}",direction="{direction}"}}'
        if (user, direction) not in previous:
            # Счётчик появляется сразу с трафиком. Без нулевой точки хранилище не увидит его рост.
            lines.append(f"{series} 0 {int((time.time() - INTERVAL) * 1000)}")
        lines.append(f"{series} {value} {int(time.time() * 1000)}")
    return "".join(f"{line}\n" for line in lines)


def push(body):
    request = urllib.request.Request(TARGET, body.encode(), {"Authorization": f"Bearer {TOKEN}"})
    urllib.request.urlopen(request, timeout=10).close()


previous = None
failed = False
while True:
    try:
        current = collect()
        if previous is None:
            previous = current
        push(render(current, previous))
        previous = current
        if failed:
            print("передача восстановлена", flush=True)
        failed = False
    except (OSError, ValueError, KeyError) as error:
        # Счётчики накопительные: после сбоя следующая отправка передаст пропущенный трафик.
        if not failed:
            print(f"статистика не передана: {error}", flush=True)
        failed = True
    time.sleep(INTERVAL)
