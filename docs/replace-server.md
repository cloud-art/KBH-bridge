# Замена сервера

Конфиг пользователей не меняется: новый сервер получает те же ключи, а домен направляется на новый IP.

| Что меняем | Файл с ключами | Домен | Порты |
|---|---|---|---|
| RU | `ru.env` | `ENTRY_DOMAIN` | 80, 443 |
| EU | `eu.env` | `EXIT_DOMAIN` | 80, 443, 8443, 8080/udp |

Файлы `ru.env`, `eu.env` и папку `site` создаёт `scripts/import_legacy.py` в `state/import`. Если сервер уже работает на этом проекте, возьмите с него `.env` и `state/site`.

В командах замените `OLD_IP` и `NEW_IP` на адреса старого и нового серверов.

## 1. Подготовить новый сервер

Установите Docker с Compose и освободите порты из таблицы. Затем выполните на сервере:

```bash
git clone https://github.com/cloud-art/KBH-bridge.git /root/kbh-bridge
mkdir -p /root/kbh-bridge/state
```

Увеличьте лимит соединений, как описано в [README](../README.md#запуск).

## 2. Скопировать ключи и сайт-маскировку

На своём компьютере, в папке проекта. Для EU вместо `ru.env` укажите `eu.env`:

```bash
scp state/import/ru.env root@NEW_IP:/root/kbh-bridge/.env
scp -r state/import/site root@NEW_IP:/root/kbh-bridge/state/
```

## 3. Скопировать сертификат

Для EU этот шаг обязателен: без сертификата TLS-профили и Hysteria2 не работают, пока не выпустится новый. Для RU - желателен.

Если старый сервер настроен autoXRAY:

```bash
ssh root@OLD_IP tar czf - -C /etc letsencrypt | ssh root@NEW_IP tar xzf - -C /root/kbh-bridge/state
```

Если старый сервер работает на этом проекте:

```bash
ssh root@OLD_IP tar czf - -C /root/kbh-bridge/state letsencrypt | ssh root@NEW_IP tar xzf - -C /root/kbh-bridge/state
```

## 4. Запустить и проверить

На новом сервере:

```bash
cd /root/kbh-bridge
chmod 600 .env
docker compose up -d --build
docker compose ps -a
```

Сервис `render` должен завершиться с кодом 0, остальные - работать.

До смены DNS проверьте сайт-маскировку со своего компьютера. `DOMAIN` - домен из таблицы:

```bash
curl -I --resolve DOMAIN:443:NEW_IP https://DOMAIN/
```

Ожидается ответ `200`. Ошибка сертификата означает, что он не скопирован на шаге 3.

## 5. Переключить домен

Направьте A-запись домена из таблицы на `NEW_IP`. Если при замене EU включён прямой режим, поменяйте и `ENTRY_DOMAIN`.

После замены EU, когда истечёт TTL записи, перезапустите Xray на RU, чтобы он подключился к новому адресу:

```bash
docker compose restart xray   # для autoXRAY: systemctl restart xray
```

Старый сервер выключайте после того, как истечёт TTL и на нём не останется подключений:

```bash
ss -Htn state established '( sport = :443 )' | wc -l
```

## Откат

Верните A-запись на `OLD_IP`. Поэтому не удаляйте старый сервер, пока не убедитесь, что новый работает.
