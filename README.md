<p align="center"><img src="docs/screenshots/hero.jpg" alt="Rack Live" width="100%"></p>

<h1 align="center">Rack Live</h1>
<p align="center"><b>Серверный шкаф и карта домашней сети с живыми данными.</b><br>
Los puertos, VLAN, PoE, tráfico, cámaras, discos, UPS y problemas están en un solo lugar, en su ordenador y teléfono.</p>

<p align="center">
<img alt="Docker" src="https://img.shields.io/badge/Docker-ready-2496ED?logo=docker&logoColor=white">
<img alt="PWA" src="https://img.shields.io/badge/PWA-iOS%20%7C%20Android-5A0FC8">
<img alt="License" src="https://img.shields.io/badge/license-MIT-green">
</p>

<table>
<tr>
<td width="50%"><img src="docs/screenshots/home.jpg" alt="Главная из виджетов"></td>
<td width="50%"><img src="docs/screenshots/map.jpg" alt="Карта сети"></td>
</tr>
<tr>
<td width="50%"><img src="docs/screenshots/plan.jpg" alt="План дома"></td>
<td width="50%"><img src="docs/screenshots/scheme.jpg" alt="Схема на чертеже"></td>
</tr>
</table>
<p align="center"><img src="docs/screenshots/mobile.jpg" alt="На телефоне" width="100%"></P>

## Lo que él puede hacer

- **Rabinete y plano**: estante, escudo o habitación con un resumen en vivo en cada dispositivo; plano de la casa; diagrama de dibujo con dispositivos reales y sus estados.

- **Mapa de red**: enrutadores, conmutadores, puntos, clientes, VPN; Velocidad y tipo de cada conexión.

- **Cámaras**: búsqueda de red, marco directamente en la tarjeta, contraseñas por lista.

- **Diagnóstico**: errores de puerto, comprobación de cable, discos (S.M.A.R.T.), Docker, UPS, Internet.

- **Control y notificaciones**: PoE, puertos, reinicio; Telegram, correo, ntfy.

- **Asistente Frank** (IA), temas de diseño, expansión comunitaria.

Funciona con Keenetic, OpenWrt, TP-Link JetStream, Synology, Proxmox, Home Assistant, cualquier dispositivo SNMP, Linux y Windows a través de SSH. No es necesario - el controlador es un archivo en `rackd/drivers/`.

## Inicio rápido

Necesitas un ordenador encendido constantemente con **Docker** (NAS, mini-PC, Raspberry Pi, servidor).

```bash
git clone https://github.com/mikolord/racklive.git
cd racklive
docker compose up -d --build
```

Откройте `http://<адрес-сервера>:8080` и задайте пароль администратора.

<details>
<summary>Synology, Windows / macOS, роутер, без Docker</summary>

- **Synology**: Container Manager → Проект → Создать, путь к папке с `docker-compose.yml`.
- **Windows / macOS**: Docker Desktop, затем та же команда. Если не работает `network_mode: host`, уберите строку и раскомментируйте `ports`.
- **Роутер** Keenetic (Entware) или OpenWrt: [install/README.md](install/README.md).
- **Без Docker**: `python3 -m rackd` (Python 3.9+; `RL_PORT`, `RL_DATA` — переменные окружения).
</details>

**Обновление:** `git pull && docker compose up -d --build` — настройки в `data/` не трогаются.

**Демо без оборудования:** `docker run --rm -p 8080:8080 -e RL_DEMO=1 $(docker build -q .)` — выдуманный офис, ничего реального не затрагивается.

## Подробнее

[Темы](docs/THEMES.md) · [Контейнерные приложения](docs/CONTAINER_APPS.md) · [Локальные плагины](docs/LOCAL_PLUGINS.md) · остальное — в самой программе (Настройки).

## Разработка

Сервер `rackd/` — Python, только стандартная библиотека. Интерфейс — React 18, исходники `web/src/*.jsx`, сборка `python build.py`. Проверка перед выкладкой: `python tools/smoke.py`.

## Лицензия

[MIT](LICENSE)
