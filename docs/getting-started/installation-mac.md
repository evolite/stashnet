# Installation (Mac)

StashNet has two parts. The plugin runs inside Stash, which is what you already use. The other part is **Immich ML**, the program that does the face and picture recognition. On a Mac, Immich ML runs in a **container**: a self-contained package that Docker starts for you, so you don't install its Python packages or models yourself.

This guide is for Stash installed as a normal Mac app. If Stash runs in Docker too, see [Stash runs in Docker too?](#troubleshooting) below.

You'll need:

- A Mac with macOS 12 or later, Apple Silicon or Intel.
- Stash on this Mac, and the time to follow each step once.
- About 2.5 GB of free disk space. See [System requirements](requirements.md).

!!! note "New to containers?"
    - **Docker Desktop** is the app that runs containers on a Mac. Keep it running while you use StashNet.
    - A **compose file** (`compose.yml`) is a text file that describes a container. You run `docker compose up -d` in its folder to start it, and it keeps running after you close the window.

!!! warning "No GPU in the container"
    Docker Desktop on a Mac can't give containers access to the Apple GPU or Neural Engine, so Immich ML runs on the CPU. That's fine: it's slower on the first update, but later updates only read what's new. See [Performance](../reference/performance.md).

---

## 1. Install Docker Desktop

1. Download **Docker Desktop for Mac** from [docker.com](https://www.docker.com/products/docker-desktop/). Pick **Apple silicon** or **Intel chip** to match your Mac (**Apple menu → About This Mac** shows which).
2. Open the `.dmg`, drag **Docker** into **Applications**, and open it from there.
3. Accept the terms and wait until the bottom-left corner says **Engine running**. macOS may ask for permission to install helper tools; allow it.
4. Check it works. Open **Terminal** (Cmd+Space, type `Terminal`, press Enter) and run:

    ```bash
    docker run --rm hello-world
    ```

    You should see `Hello from Docker!`.

!!! tip
    Docker Desktop starts when you log in by default. You can check under **Settings → General** in Docker Desktop.

---

## 2. Make the compose file

1. Create a folder, for example `~/StashNet` (your home folder, then a new folder named `StashNet`).
2. Open **TextEdit**, choose **Format → Make Plain Text** (Cmd+Shift+T) if it's rich text, paste the file below, then save it as `compose.yml` in `~/StashNet`. TextEdit may offer `.txt`; make sure the name ends in `.yml`.

```yaml
services:
  immich-ml:
    image: ghcr.io/immich-app/immich-machine-learning:release
    container_name: immich-ml
    restart: unless-stopped
    volumes:
      - immich-ml-cache:/cache
    ports:
      - "127.0.0.1:3003:3003"
    healthcheck:
      test: ["CMD", "python3", "-c", "import urllib.request as u; u.urlopen('http://localhost:3003/ping')"]
      interval: 10s
      timeout: 5s
      retries: 3
      start_period: 60s

volumes:
  immich-ml-cache:
```

The `release` image works on both Apple silicon and Intel Macs.

The port line `127.0.0.1:3003:3003` means only this Mac can reach Immich ML. Immich ML has no login, so keep it that way.

---

## 3. Start Immich ML

1. In Finder, right-click the `StashNet` folder and choose **New Terminal at Folder**. (If you don't see it, open Terminal and type `cd ~/StashNet` then Enter.)
2. Run:

    ```bash
    docker compose up -d
    ```

    The first run downloads the image, so it can take a few minutes.

3. Check that it's running:

    ```bash
    docker compose ps
    ```

    After about a minute, `immich-ml` should show `running (healthy)`.

4. Open <http://localhost:3003/ping> in a browser. It should show `pong`.

!!! note "Docker Desktop must be running"
    Immich ML runs only while Docker Desktop is running. To stop it, run `docker compose stop` in the same folder. To start it again, run `docker compose up -d`.

---

## 4. Check Python for Stash

StashNet is a Python program, and Stash runs it with `python3`. Check it in Terminal:

```bash
python3 --version
```

- If it prints `Python 3.x`, you're done.
- If macOS asks to install **Command Line Developer Tools**, accept, wait for it to finish, then run the command again. That install provides `python3`.
- If it still fails, install Python 3 from [python.org](https://www.python.org/downloads/macos/), then restart Stash.

---

## 5. Install the plugin in Stash

1. In Stash, open **Settings → Plugins → Available Plugins** and add the source `https://surging9143.codeberg.page/index.yml`.
2. Install **StashNet**.
3. Open **Settings → Plugins → StashNet** and set **Immich ML address** to:

    ```
    http://localhost:3003
    ```

    The default address only works when Stash runs in Docker. For a Mac install, it must be `localhost`.

numpy is installed into StashNet's folder the first time it runs, which needs internet access. See [Configuration](configuration.md) for the other settings.

---

## 6. Generate Stash's pictures

Run **Settings → Tasks → Generate** with **Scrubber sprites**, **Scene covers**, **Image thumbnails** and, if you use markers, **Markers** with **Marker screenshots**. Tick the same options under **Scan**. StashNet reads these instead of decoding video. See [Your Stash library](stash-library.md).

---

## 7. Build the face gallery and search index

1. Run **Settings → Tasks → StashNet: Update face gallery**. The first run takes a while on a large library. See [Face Learning](../features/face-learning.md).
2. Run **Settings → Tasks → StashNet: Update search index** for [visual search](../features/visual-search.md) and [duplicate clips](../features/duplicate-clips.md). On a CPU, the first run can take hours on a large library, so start it when you won't need the Mac for a while.

!!! success "Check it works"
    Other plugins call `health`, which returns `problem: null` when everything is ready. See [Troubleshooting](../reference/troubleshooting.md) if it reports a problem.

---

## Troubleshooting

**`docker` command not found.** Docker Desktop isn't running, or Terminal was open before you installed it. Start Docker Desktop, then open a new Terminal window.

**`http://localhost:3003/ping` doesn't load.** Run `docker compose ps` in `~/StashNet`. If `immich-ml` isn't running, run `docker compose logs immich-ml` and look for the last error.

**Port 3003 is already in use.** Change the first `3003` in the `ports:` line to another number, such as `3103`. Then run `docker compose up -d` again and set **Immich ML address** to `http://localhost:3103`.

**Stash says `ml_unreachable`.** Make sure Docker Desktop is running, then check the address in **Immich ML address** is `http://localhost:3003` (or your changed port). See [Troubleshooting](../reference/troubleshooting.md).

**Stash's log says `python3` isn't found.** Install the Command Line Developer Tools or Python 3 from python.org, as in step 4, then restart Stash.

**Stash runs in Docker too?** Use `http://immich-ml:3003` as the address and put both containers on the same Docker network, as shown in [Installation (Linux)](installation-linux.md). This guide doesn't cover Podman on a Mac.
