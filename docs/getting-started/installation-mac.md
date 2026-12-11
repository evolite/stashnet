# Installation (Mac)

StashNet has two parts. The plugin runs inside Stash. **Immich ML** does the face and picture recognition, and on a Mac it runs in a **container**: a self-contained package that Docker starts for you.

!!! success "A GPU isn't required"
    Docker Desktop on a Mac can't give containers access to the Apple GPU or Neural Engine, so Immich ML runs on the CPU. That's fine. It's slower on the first update, and later updates only read what's new. See [Performance](../reference/performance.md). Stash doesn't need a GPU either.

This guide is for Stash installed as a normal Mac app. If Stash runs in Docker too, see [Troubleshooting](#troubleshooting).

**You'll need:** a Mac with macOS 12 or later (Apple silicon or Intel) and about 2.5 GB of free disk space. See [System requirements](requirements.md).

!!! note "New to containers?"
    - **Docker Desktop** runs containers on a Mac. Keep it running while you use StashNet.
    - **`compose.yml`** is a text file that describes a container. `docker compose up -d` starts it, and it keeps running after you close the window.

---

## 1. Install Docker Desktop

1. Download **Docker Desktop for Mac** from [docker.com](https://www.docker.com/products/docker-desktop/). Pick **Apple silicon** or **Intel chip** to match your Mac (**Apple menu → About This Mac** shows which).
2. Open the `.dmg`, drag **Docker** into **Applications**, and open it. Allow any helper-tool install macOS asks for.
3. Wait until the bottom-left corner says **Engine running**.
4. Check it works. In Terminal (Cmd+Space, type `Terminal`, Enter), run:

    ```bash
    docker run --rm hello-world
    ```

    You should see `Hello from Docker!`.

---

## 2. Make the compose file

1. Create a folder named `StashNet` in your home folder.
2. Open **TextEdit** and choose **Format → Make Plain Text** (Cmd+Shift+T) if it's rich text. Paste the file below, then save it as `compose.yml` in `~/StashNet`. Make sure the name ends in `.yml`, not `.txt`.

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

The `release` image works on both Apple silicon and Intel Macs. The port line `127.0.0.1:3003:3003` lets only this Mac reach Immich ML. Immich ML has no login, so keep it that way.

---

## 3. Start Immich ML

1. In Finder, right-click the `StashNet` folder and choose **New Terminal at Folder**. (If you don't see that, open Terminal and run `cd ~/StashNet`.)
2. Run:

    ```bash
    docker compose up -d
    ```

    The first run downloads the image, so it can take a few minutes.

3. After about a minute, `docker compose ps` should show `immich-ml` as `running (healthy)`.
4. Open <http://localhost:3003/ping> in a browser. It should show `pong`.

Immich ML runs only while Docker Desktop is running. To stop it, run `docker compose stop` in `~/StashNet`; to start it again, run `docker compose up -d`.

---

## 4. Check Python for Stash

StashNet is a Python program, and Stash runs it with `python3`. Stash doesn't include Python, so you may already have it. In Terminal, run:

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
3. Open **Settings → Plugins → StashNet** and set **Immich ML address** to `http://localhost:3003`.

The default address only works when Stash runs in Docker, so for a Mac install it must be `localhost`. numpy is installed into StashNet's folder the first time it runs, which needs internet access. See [Configuration](configuration.md) for the other settings.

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

**`http://localhost:3003/ping` doesn't load.** Run `docker compose ps` in `~/StashNet`. If `immich-ml` isn't running, run `docker compose logs immich-ml` and read the last error.

**Port 3003 is already in use.** Change the first `3003` in the `ports:` line to another number, such as `3103`. Run `docker compose up -d` again, and set **Immich ML address** to `http://localhost:3103`.

**Stash says `ml_unreachable`.** Make sure Docker Desktop is running, and check that **Immich ML address** matches the port above.

**Stash's log says `python3` isn't found.** Follow step 4, then restart Stash.

**Stash runs in Docker too?** Use `http://immich-ml:3003` as the address and put both containers on the same Docker network, as shown in [Installation (Linux)](installation-linux.md). This guide doesn't cover Podman on a Mac.
