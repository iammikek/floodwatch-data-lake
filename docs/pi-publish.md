# Publish the API on the Raspberry Pi

**Plan opened:** 2 December 2026. **Brought up:** 3 December 2026.

The host record for this Pi, including the disk, the sites directory, Cloudflare, and the Stage container, is in the Stage repo at `docs/pi.md`. This file keeps the lake steps.

The machine is a Raspberry Pi 5 with 4 GB of RAM, the official active cooler, and the official 27 W UK supply. The M.2 SSD connects through a Freenove M.2 NVMe adapter on the Pi 5 PCIe port. The SSD holds `/`. The microSD only holds `/boot/firmware`. Gauge files go on the NVMe when they exist. The 4 GB board serves the API container and the Stage web container. It does not run LiDAR volume or a GDAL build without swap on the NVMe.

`/healthz` stays open. Every `/v1` route checks `LAKE_API_TOKEN` when that variable is set. Hello world is `/healthz`. A real reading is a `/v1` call with the bearer token.

The password is the one set when the card was imaged. It is not written in this file.

## 1. Find the Pi

From the Mac, on the house LAN (`192.168.0.0/24` on 3 December, Mac at `192.168.0.169`):

```bash
ping -c 1 raspberrypi.local
for i in $(seq 1 254); do ping -c 1 -W 200 192.168.0.$i >/dev/null 2>&1 & done
wait
arp -a | awk '/192\.168\.0\./ && $4 != "(incomplete)"'
```

The Pi answers at `192.168.0.97`. Its Ethernet address starts `88:a2:9e`, and the router names it `auto-pi`. The address comes from DHCP, so repeat the sweep if ping fails. Confirm it is up:

```bash
ping -c 3 192.168.0.97
```

## 2. Sign in

SSH is enabled on the image. The user is `pi`.

```bash
ssh pi@192.168.0.97
```

A first look on 3 December: Debian 13 (trixie), arm64, hostname `auto-pi`. Docker was not installed.

## 3. Install Docker

On the Pi, as `pi`. `sudo` is already granted to that user.

```bash
sudo apt-get update
sudo apt-get install -y ca-certificates curl
sudo install -m 0755 -d /etc/apt/keyrings
sudo curl -fsSL https://download.docker.com/linux/debian/gpg -o /etc/apt/keyrings/docker.asc
sudo chmod a+r /etc/apt/keyrings/docker.asc
echo "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.asc] https://download.docker.com/linux/debian $(. /etc/os-release && echo "$VERSION_CODENAME") stable" | sudo tee /etc/apt/sources.list.d/docker.list
sudo apt-get update
sudo apt-get install -y docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin
sudo usermod -aG docker pi
```

Sign in again so the `docker` group applies, then:

```bash
docker version
docker compose version
```

Installed on 3 December: Docker Engine 29.10.1, Compose 5.8.1, both arm64. `pi` is in the `docker` group.

## 4. Clone the lake

Stage’s remote is `git@github.com:iammikek/stage.git`. The Pi copy is not a clone of it. The API image is this repository.

Apps on the Pi live under `$HOME/sites`, one directory per app. Stage will be `$HOME/sites/stage`. The lake is `$HOME/sites/floodwatch-data-lake`.

```bash
mkdir -p "$HOME/sites"
cd "$HOME/sites"
git clone --depth 1 https://github.com/iammikek/floodwatch-data-lake.git
```

The checkout was first placed in `$HOME` on 3 December, then moved to `/home/pi/sites/floodwatch-data-lake`. It is `main` at `633d2c0`, with `Dockerfile` and `compose.yaml` present. Notes that exist only on the Mac, including this file if it has not been pushed, are not in that clone. The image does not need them. `data/` is gitignored, so the clone has no gauge files.

## 5. Hello on the Pi

Done when `GET http://127.0.0.1:8000/healthz` on the Pi returns `status: ok`.

Run on 3 December 2026. The image built, the container came up healthy, and `/healthz` returned `{"status":"ok","version":"0.1.0"}`. A curl in the same command as `up` can fail with connection reset while Uvicorn is still starting. Wait until the container is healthy, then curl.

From the clone:

```bash
cd "$HOME/sites/floodwatch-data-lake"
docker compose up -d --build lake-api
curl -fsS http://127.0.0.1:8000/healthz
```

The first build is the slow one: the Dockerfile installs GDAL. Later grabs do not rebuild. An empty data directory is still a pass. The worker service stays off. This compose file bind-mounts the whole checkout at `/app`. A new file there is visible without a rebuild. A code change needs the container restarted, because Uvicorn does not reload. The mount should later be only the data path at `/app/data`, so a code change becomes a rebuild and a gauge copy does not. Stage’s `docs/deploy.md` records that rule.

## 6. Cloudflare in front of Stage

The API is not published. It is reachable only from the Stage container, on the Docker network, at `http://lake-api:8000`. The browser never calls it. `LAKE_API_TOKEN` stays on the Stage server. Do not add a public hostname, a router port, or a tunnel route for port 8000.

The public site is the Stage web container. `cloudflared` on the Pi opens an outbound tunnel. The router gains no inbound rule. A hostname on a zone already on Cloudflare points at Stage’s port (8090 in the Stage compose file).

`cloudflared` 2026.12.0 was installed on the Pi on 3 December from `https://pkg.cloudflare.com/cloudflared`. The Pi is logged in. Tunnel `stage` (`b9d46dcc-cf9b-4470-bcf7-80bfbd544e33`) is a systemd service. Its only public hostname is `stage.automica.io`, and that ingress goes to `http://127.0.0.1:8090`. The certificate and tunnel credential stay on the Pi, under `~/.cloudflared` and `/etc/cloudflared`. Do not copy them into git.

Stage is on the Pi at `/home/pi/sites/stage`. The `stage-web` image was built there on 3 December and the container listens on `127.0.0.1:8090`. `GET https://stage.automica.io/` returns the hello page.

Done when `GET https://stage.automica.io/` returns the Stage page from outside the house, and the lake port is not on the tunnel.

## 7. Files from the Mac

Done when a finished grab is on the M.2 and one authenticated read succeeds for each of these:

- `GET /v1/warnings?region=BRI`
- `GET /v1/warnings?region=SOM`
- `GET /v1/measurements?measure_id=52230-level-stage-i-15_min-m` (Langport Great Bow)
- `GET /v1/predictions?corridor=a361-muchelney`

Grab on the Mac with the existing worker. Copy `data/raw` and `data/curated` with `rsync` only after the grab has finished. A half-written month stays on the Mac. Do not rebuild the image for a copy.

Bristol level stations are not named in the API yet. Warnings for `BRI` are the Bristol proof in this step. A Bristol gauge series is a later grab, once a home gauge is chosen.

## 8. After the API answers

The new Laravel app is the next project. It is a separate private repo at `git@github.com:iammikek/stage.git`. It calls this hostname. Registration sits on that app. This plan ends when step 7’s four reads return from the Pi.
