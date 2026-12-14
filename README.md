# KBH-bridge

VLESS-мост RU → EU в Docker. RU и EU можно менять, не меняя конфиг пользователей.

```
ENTRY_DOMAIN → RU-сервер → EXIT_DOMAIN → EU-сервер → интернет
ENTRY_DOMAIN → EU-сервер → интернет          (прямой режим)
```

Вход с одними и теми же ключами запущен на обоих серверах. Куда попадёт пользователь, решает A-запись `ENTRY_DOMAIN`.

| Домен | Порт | Протоколы |
|---|---|---|
| `ENTRY_DOMAIN` | 443 | VLESS Reality (XHTTP, RAW Vision), Telegram-прокси |
| `EXIT_DOMAIN` | 443 | VLESS Reality (XHTTP, RAW Vision), Telegram-прокси |
| `EXIT_DOMAIN` | 8443 | VLESS TLS (RAW Vision, XHTTP, gRPC, WS) |
| `EXIT_DOMAIN` | 8080/udp | Hysteria2 |

## Запуск

Нужны Docker с Compose и свободные порты из таблицы, а также 80 для сертификатов.

```bash
git clone https://github.com/cloud-art/KBH-bridge.git && cd KBH-bridge
cp .env.example .env && chmod 600 .env   # заполнить
mkdir -p state/site/entry state/site/exit   # index.html сайтов-маскировок
docker compose up -d --build
docker compose ps
```

После изменения `.env` или шаблонов: `docker compose up -d --build --force-recreate`.

Docker отслеживает каждое соединение. На серверах с малым объёмом памяти увеличьте лимит:

```bash
echo nf_conntrack > /etc/modules-load.d/conntrack.conf
echo net.netfilter.nf_conntrack_max=65536 > /etc/sysctl.d/90-conntrack.conf
modprobe nf_conntrack && sysctl --system
```

## Переключения

| Задача | Действия |
|---|---|
| Сменить RU | Запустить новый сервер с RU-`.env` и `state/`, направить на него `ENTRY_DOMAIN` |
| Сменить EU | Запустить новый сервер с EU-`.env` и `state/`, направить на него `EXIT_DOMAIN` |
| Пустить напрямую в EU | Направить `ENTRY_DOMAIN` на EU |
| Вернуть мост | Направить `ENTRY_DOMAIN` на RU |

Пошаговая инструкция: [замена сервера](docs/replace-server.md).

- Старый сервер выключайте не раньше, чем истечёт TTL записи.
- Сертификат выпускается в течение 10 минут после того, как домен укажет на сервер. До этого действует сертификат из `state/letsencrypt`.
- В прямом режиме российские сайты, которые клиент не пустил мимо VPN, открываются с адреса EU.
- `state/` и `.env` содержат секреты: не публикуйте их и храните резервную копию.

## Пользователи и трафик

Чтобы видеть трафик по людям, выдайте каждому личный UUID. Получить его можно командой `uuidgen`:

```
USERS=ivan:UUID,maria:UUID
```

Добавьте строку в `.env` на всех серверах и пересоздайте контейнеры. Текущие подключения при этом оборвутся.

```bash
python3 scripts/users.py --links   # ссылки на личные подписки
python3 scripts/users.py           # скорость и трафик по именам
python3 scripts/users.py --watch   # то же, с обновлением
```

- `shared` - пользователи с общим UUID, их конфиг продолжает работать. `exit` - подключения к `EXIT_DOMAIN`, в том числе весь мост.
- Чтобы закрыть доступ, удалите человека из `USERS` на всех серверах. Общий UUID и Telegram-прокси это не затрагивает.
- Счётчики обнуляются при перезапуске Xray.

### Графики в Grafana

RU передаёт статистику на EU через порт 8443. Данные хранятся год.

1. Добавьте в `.env` на обоих серверах одинаковый `METRICS_TOKEN`, а на EU ещё и `GRAFANA_PASSWORD`.
2. Дополните `COMPOSE_FILE`:
   - RU: `compose.yml:compose.metrics.yml`
   - EU: `compose.yml:compose.eu.yml:compose.metrics.yml:compose.grafana.yml`
3. Выполните `docker compose up -d --build --force-recreate`, сначала на EU.

Grafana доступна только с самого EU-сервера. Откройте туннель и зайдите на http://localhost:3000 с логином `admin`:

```bash
ssh -L 3000:127.0.0.1:3000 root@EU_IP
```

История хранится в Docker-томе `kbh-bridge_victoria` и при замене EU не переносится, если не скопировать его отдельно.

## Перенос с autoXRAY

```bash
python3 scripts/import_legacy.py root@RU root@EU
```

Скрипт читает текущие ключи и создаёт в `state/import` файлы `ru.env`, `eu.env` и `site/`. На серверах он ничего не меняет.
Каталог `/etc/letsencrypt` со старого сервера скопируйте в `state/letsencrypt`.
