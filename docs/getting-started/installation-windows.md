# Installation (Windows)

StashNet has two parts. The plugin runs inside Stash. **Immich ML** does the face and picture recognition, and on Windows it runs in a **container**: a self-contained package that Docker starts for you.

![StashNet's two parts: the plugin in Stash sends pictures and words to the ML server on port 3003 (Immich ML in Docker, or stashnet-ml), which runs the face and search models on a GPU or the CPU and sends numbers back](parts.svg)

!!! success "A GPU isn't required"
    Immich ML runs fine on the CPU. A graphics card only speeds up the first update. Stash doesn't need a GPU either. See [Performance](../reference/performance.md).

!!! tip "No Docker, or an AMD or Intel GPU?"
    [stashnet-ml](installation-no-docker.md) replaces Immich ML and Docker with one `.exe`, and uses AMD, Intel and NVIDIA GPUs through DirectML.

This guide is for Stash installed as a normal Windows app. If Stash runs in Docker too, see [Troubleshooting](#troubleshooting).

**You'll need:** Windows 10 (version 22H2) or Windows 11, 64-bit, and ~2.5 GB of free disk space (more for NVIDIA). See [System requirements](requirements.md).

!!! note "New to containers?"
    - **Docker Desktop** runs containers on Windows. Keep it running while you use StashNet.
    - **`compose.yml`** is a text file that describes a container. `docker compose up -d` starts it, and it keeps running after you close the window.

---

## 1. Install WSL 2 and Docker Desktop

Docker Desktop runs containers inside WSL 2 (Windows Subsystem for Linux).

1. Check whether WSL is installed. In PowerShell (Windows key, type `PowerShell`, Enter), run:

    ```powershell
    wsl --status
    ```

    If it shows a default version of 2, skip to step 3.

2. If WSL isn't installed, open PowerShell **as administrator** (right-click, **Run as administrator**) and run:

    ```powershell
    wsl --install
    ```

    Restart the PC when it asks, then finish the Linux setup window if one opens.

3. Install Docker Desktop, either with `winget install -e --id Docker.DockerDesktop` or from [docker.com](https://www.docker.com/products/docker-desktop/). Keep the default **WSL 2** option.
4. Start Docker Desktop, accept the terms, and wait until the bottom-left corner says **Engine running**.
5. Check it works. In PowerShell:

    ```powershell
    docker run --rm hello-world
    ```

    You should see `Hello from Docker!`.

!!! tip
    If Docker Desktop says virtualization is disabled, turn on **SVM** (AMD) or **Intel VT-x** in the BIOS/UEFI settings, then start Docker Desktop again.

---

## 2. Make the compose file

1. Create a folder, for example `C:\StashNet`.
2. Open **Notepad**, paste the file for your graphics card (tabs below), and choose **File → Save As**.
3. Set **File name** to `compose.yml` and **Save as type** to **All files**. With *Text Documents*, Windows saves `compose.yml.txt` and Docker won't find it.
4. Save it in `C:\StashNet`.

=== "CPU"

    Works on any PC.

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

=== "NVIDIA"

    Install the latest NVIDIA driver for Windows first. Docker Desktop uses that driver directly.

    ```yaml
    services:
      immich-ml:
        image: ghcr.io/immich-app/immich-machine-learning:release-cuda
        container_name: immich-ml
        restart: unless-stopped
        volumes:
          - immich-ml-cache:/cache
        ports:
          - "127.0.0.1:3003:3003"
        deploy:
          resources:
            reservations:
              devices:
                - driver: nvidia
                  count: all
                  capabilities: [gpu]
        healthcheck:
          test: ["CMD", "python3", "-c", "import urllib.request as u; u.urlopen('http://localhost:3003/ping')"]
          interval: 10s
          timeout: 5s
          retries: 3
          start_period: 60s

    volumes:
      immich-ml-cache:
    ```

    The NVIDIA image is several GB. If `docker compose up` reports a GPU error, use the CPU file instead.

=== "AMD or Intel"

    !!! warning "Immich ML runs on the CPU with this setup"
        Docker Desktop on Windows passes graphics cards through to containers only for **NVIDIA**. With an AMD or Intel card, Immich ML uses the CPU, and the GPU sits idle.

        Intel graphics sometimes work through WSL. That isn't tested here, so this file uses the CPU image. If you want to try Intel acceleration, do it on a copy of the file and keep the CPU version if anything breaks. AMD isn't supported this way on Windows.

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

The port line `127.0.0.1:3003:3003` lets only this PC reach Immich ML. Immich ML has no login, so keep it that way.

---

## 3. Start Immich ML

1. In File Explorer, open `C:\StashNet`, click the address bar, type `powershell`, and press Enter.
2. Run:

    ```powershell
    docker compose up -d
    ```

    The first run downloads the image, so it can take a few minutes.

3. Check it's running. After ~1 minute, `docker compose ps` should show `immich-ml` as `running (healthy)`.
4. Open <http://localhost:3003/ping> in a browser. It should show `pong`.

Immich ML runs only while Docker Desktop is running. Docker Desktop starts when you sign in by default. To stop Immich ML, run `docker compose stop` in `C:\StashNet`; to start it again, run `docker compose up -d`.

---

## 4. Check Python for Stash

StashNet is a Python program, and Stash runs it with the command `python3`. Stash doesn't include Python, so you may already have it. What matters is that `python3` works. In a Command Prompt (Windows key, type `cmd`), run:

```bat
python3 --version
```

- If it prints `Python 3.x`, you're done.
- If it says `not recognized`, install **Python 3** from the **Microsoft Store** (search "Python 3"), which provides the `python3` command, then restart Stash. The python.org installer doesn't always provide `python3`, so if that command still fails after using it, install the Store version too.

---

## 5. Install the plugin in Stash

1. In Stash, open **Settings → Plugins → Available Plugins** and add the source `https://surging9143.codeberg.page/index.yml`.
2. Install **StashNet**.
3. Open **Settings → Tools → StashNet**, set **ML server address** under **General** to `http://localhost:3003`, and **Save**.

The default address only works when Stash runs in Docker, so for a Windows install it must be `localhost`. numpy is installed into StashNet's folder the first time it runs, which needs internet access. See [Configuration](configuration.md) for the other settings.

---

## 6. Generate Stash's pictures

Run **Settings → Tasks → Generate** with **Scrubber sprites**, **Scene covers**, **Image thumbnails** and, if you use markers, **Markers** with **Marker screenshots**. Tick the same options under **Scan**. StashNet reads these instead of decoding video and doesn't make its own; if Stash has made them already, skip this step. See [Your Stash library](stash-library.md).

---

## 7. Build the face gallery and search index

1. Run **Settings → Tasks → StashNet: Update face gallery**. The first run takes a while on a large library. See [Face Learning](../features/face-learning.md).
2. Run **Settings → Tasks → StashNet: Update search index** to [index your content](../features/content-indexing.md). The first run can take hours on a large library, so start it when you won't need the PC for a while. After that, [Auto-update](../features/face-learning.md#auto-update) keeps it current.

Optional: turn on **Text reading** under **Features** on Tools → StashNet, and the search index update also reads the text in scenes, clips and images. See [Text reading](../features/text-reading.md).

!!! success "Check it works"
    Open [Settings → Tools → StashNet](../tools/stashnet.md) in Stash ([localhost:9999/plugins/stashnet](http://localhost:9999/plugins/stashnet)). It shows StashNet's health and what's left, with a button for each step. Then run each feature in the [Playground](../tools/playground.md).

---

## Troubleshooting

**`docker` isn't recognized.** Docker Desktop isn't running, or PowerShell was open before you installed it. Start Docker Desktop, then open a new PowerShell window.

**`http://localhost:3003/ping` doesn't load.** Run `docker compose ps` in `C:\StashNet`. If `immich-ml` isn't running, run `docker compose logs immich-ml` and read the last error.

**Port 3003 is already in use.** Change the first `3003` in the `ports:` line to another number, such as `3103`. Run `docker compose up -d` again, and set **ML server address** to `http://localhost:3103`.

**Stash says `ml_unreachable`.** Make sure Docker Desktop is running, and check that **ML server address** matches the port above.

**Stash's log says `python3` isn't found.** Follow step 4, then restart Stash.

**Stash runs in Docker too?** Use `http://immich-ml:3003` as the address and put both containers on the same Docker network, as shown in [Installation (Linux)](installation-linux.md).
