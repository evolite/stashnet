# Installation (Mac)

StashNet has two parts. The plugin runs inside Stash. **Immich ML** does the face and picture recognition. On a Mac you can run it in Docker, or natively on the Mac itself.

![StashNet's two parts: the plugin in Stash sends pictures and words to the ML server on port 3003 (Immich ML in Docker, or stashnet-ml), which runs the face and search models on a GPU or the CPU and sends numbers back](parts.svg)

!!! success "A GPU isn't required"
    Docker can't give containers access to the Apple GPU or Neural Engine, so Immich ML in Docker runs on the CPU. That's fine. It's slower on the first update, and later updates only read what's new. See [Performance](../reference/performance.md). Stash doesn't need a GPU either.

This guide is for Stash installed as a normal Mac app. If Stash runs in Docker too, see [Troubleshooting](#troubleshooting).

**You'll need:** a Mac with macOS 12 or later (Apple silicon or Intel) and ~2.5 GB of free disk space. See [System requirements](requirements.md).

## Choose a path

| | Path A: Docker | Path B: native |
|---|---|---|
| **Works on** | Apple silicon and Intel | Apple silicon only |
| **Setup** | Docker Desktop and one compose file | Terminal commands, and a `uv` tool that installs Python |
| **Acceleration** | CPU only | CPU, and CoreML is available to ONNX Runtime |
| **Status** | Official Immich image | Unofficial: Immich's own code, run outside Docker |

!!! tip "Simpler than Path B"
    [stashnet-ml](installation-no-docker.md) runs natively with CoreML too, with one `uv tool install` and no Immich code to maintain.

Most people should use **Path A**. Choose **Path B** if you're comfortable in Terminal and want Immich ML to use CoreML, which makes Apple's GPU and Neural Engine available to it. Path B is untested with StashNet, and you maintain it yourself, including updates.

---

## Path A: Immich ML in Docker

### A1. Install Docker Desktop

1. Download **Docker Desktop for Mac** from [docker.com](https://www.docker.com/products/docker-desktop/). Pick **Apple silicon** or **Intel chip** to match your Mac (**Apple menu → About This Mac** shows which).
2. Open the `.dmg`, drag **Docker** into **Applications**, and open it. Allow any helper-tool install macOS asks for.
3. Wait until the bottom-left corner says **Engine running**.
4. Check it works. In Terminal (Cmd+Space, type `Terminal`, Enter), run:

    ```bash
    docker run --rm hello-world
    ```

    You should see `Hello from Docker!`.

### A2. Make the compose file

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

### A3. Start Immich ML

1. In Finder, right-click the `StashNet` folder and choose **New Terminal at Folder**. (If you don't see that, open Terminal and run `cd ~/StashNet`.)
2. Run:

    ```bash
    docker compose up -d
    ```

    The first run downloads the image, so it can take a few minutes.

3. After ~1 minute, `docker compose ps` should show `immich-ml` as `running (healthy)`.
4. Open <http://localhost:3003/ping> in a browser. It should show `pong`.

Immich ML runs only while Docker Desktop is running. To stop it, run `docker compose stop` in `~/StashNet`; to start it again, run `docker compose up -d`.

---

## Path B: Immich ML native (Apple silicon)

This runs Immich's machine-learning code directly on macOS, so ONNX Runtime can use CoreML. It's unofficial: Immich doesn't document this install. The steps follow [Baral Labs' post on running Immich on Apple silicon](https://baral-labs.com/blog/immich-on-apple-silicon/), which runs it the same way. Keep it on your internal disk, not an external drive.

### B1. Install uv and get Immich's ML code

`uv` installs Python 3.12 for this program, so you don't need to install Python yourself.

1. Install `uv`. In Terminal, run:

    ```bash
    brew install uv
    ```

    If you don't have Homebrew, install `uv` from [docs.astral.sh/uv](https://docs.astral.sh/uv/getting-started/installation/) instead.

2. Pick an Immich release tag from [github.com/immich-app/immich/releases](https://github.com/immich-app/immich/releases) and use it in place of `<tag>` below. Then download only the machine-learning folder:

    ```bash
    git clone --depth 1 --branch <tag> --filter=blob:none --sparse https://github.com/immich-app/immich ~/StashNet-ML/immich
    git -C ~/StashNet-ML/immich sparse-checkout set machine-learning
    cd ~/StashNet-ML/immich/machine-learning
    UV_PYTHON=3.12 uv sync --frozen --extra cpu --no-dev --no-install-project
    ```

3. Check that CoreML is available:

    ```bash
    .venv/bin/python -c 'import onnxruntime as o; print(o.get_available_providers())'
    ```

    The output should include `CoreMLExecutionProvider`. If it doesn't, don't continue with this path; use Path A.

### B2. Start Immich ML

Run this in Terminal, from the `machine-learning` folder:

```bash
IMMICH_HOST=127.0.0.1 IMMICH_PORT=3003 MACHINE_LEARNING_CACHE_FOLDER=$HOME/StashNet-ML/cache .venv/bin/python -m immich_ml
```

It keeps running until you press Ctrl+C. Then open <http://localhost:3003/ping> in a browser. It should show `pong`.

To start it at login, run it from a LaunchAgent. The Baral Labs post shows one, but its author hit startup problems, so test the command above first.

---

## Both paths

### Check Python for Stash

StashNet is a Python program, and Stash runs it with `python3`. Stash doesn't include Python, so you may already have it. In Terminal, run:

```bash
python3 --version
```

- If it prints `Python 3.x`, you're done.
- If macOS asks to install **Command Line Developer Tools**, accept, wait for it to finish, then run the command again. That install provides `python3`.
- If it still fails, install Python 3 from [python.org](https://www.python.org/downloads/macos/), then restart Stash.

### Install the plugin in Stash

1. In Stash, open **Settings → Plugins → Available Plugins** and add the source `https://surging9143.codeberg.page/index.yml`.
2. Install **StashNet**.
3. Open **Settings → Plugins → StashNet** and set **Immich ML address** to `http://localhost:3003`.

Both paths use the same address. The default only works when Stash runs in Docker, so for a Mac install it must be `localhost`. numpy is installed into StashNet's folder the first time it runs, which needs internet access. See [Configuration](configuration.md) for the other settings.

### Generate Stash's pictures

Run **Settings → Tasks → Generate** with **Scrubber sprites**, **Scene covers**, **Image thumbnails** and, if you use markers, **Markers** with **Marker screenshots**. Tick the same options under **Scan**. StashNet reads these instead of decoding video. See [Your Stash library](stash-library.md).

### Build the face gallery and search index

1. Run **Settings → Tasks → StashNet: Update face gallery**. The first run takes a while on a large library. See [Face Learning](../features/face-learning.md).
2. Run **Settings → Tasks → StashNet: Update search index** to [index your content](../features/content-indexing.md). On a CPU, the first run can take hours on a large library, so start it when you won't need the Mac for a while. After that, [Auto-update every N hours](../features/face-learning.md#auto-update) keeps it current.

!!! success "Check it works"
    Open [Settings → Tools → StashNet](../tools/stashnet.md) in Stash ([localhost:9999/plugins/stashnet](http://localhost:9999/plugins/stashnet)). It shows StashNet's health and what's left, with a button for each step. Then run each feature in the [Playground](../tools/playground.md).

---

## Troubleshooting

**`docker` command not found** (Path A). Docker Desktop isn't running, or Terminal was open before you installed it. Start Docker Desktop, then open a new Terminal window.

**`http://localhost:3003/ping` doesn't load.** For Path A, run `docker compose ps` in `~/StashNet`, and if `immich-ml` isn't running, run `docker compose logs immich-ml` and read the last error. For Path B, check the Terminal window where Immich ML is running for errors.

**Port 3003 is already in use.** Path A: change the first `3003` in the `ports:` line to another number, such as `3103`, then run `docker compose up -d` again. Path B: change `IMMICH_PORT` to another number. In both cases, set **Immich ML address** to match.

**Stash says `ml_unreachable`.** Path A: make sure Docker Desktop is running. Path B: make sure the Immich ML command is still running. In both cases, check that **Immich ML address** matches the port.

**Stash's log says `python3` isn't found.** Follow the Python step above, then restart Stash.

**Stash runs in Docker too?** Use `http://immich-ml:3003` as the address and put both containers on the same Docker network, as shown in [Installation (Linux)](installation-linux.md).
