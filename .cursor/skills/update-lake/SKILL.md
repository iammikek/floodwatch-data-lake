---
name: update-lake
description: Update the lake API on the Raspberry Pi. Use when the user asks to copy gauge files to the Pi, restart the lake, change a lake endpoint, or rebuild the lake image.
---

# Update the lake

The checkout on the Pi is `/home/pi/sites/floodwatch-data-lake`. The container is `floodwatch-lake-api`. Compose mounts the whole checkout at `/app`. Do not start `lake-worker`. Do not give the lake a public hostname. The Pi password is not written here.

Read [docs/pi-publish.md](../../../docs/pi-publish.md) for the host. The Pi address is DHCP.

## Gauge files

Copy finished files into the checkout's `data/` directory. The running container sees them on the next read. Do not rebuild the image.

## Lake code

Restart the container so Uvicorn loads the change. Do not rebuild the image while `/app` is the whole checkout.

```bash
cd "$HOME/sites/floodwatch-data-lake"
docker compose restart lake-api
```

Wait until it is healthy, then `curl -fsS http://127.0.0.1:8000/healthz` on the Pi.

A new Python dependency is the exception: that needs `docker compose up -d --build lake-api`.

## Later mount

When compose mounts only `/app/data`, a gauge copy still needs no rebuild, and a code change does. Until that change is made, keep the restart rule above.
