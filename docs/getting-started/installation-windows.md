# Installation (Windows)

StashNet has two parts. The plugin runs inside Stash, which is what you already use. The other part is **Immich ML**, the program that does the face and picture recognition. On Windows, Immich ML runs in a **container**: a self-contained package that Docker starts for you, so you don't install its Python packages or models yourself.

This guide is for Stash installed as a normal Windows app. If Stash runs in Docker too, see [Stash isn't in Docker?](#troubleshooting) below.

You'll need:

- Windows 10 (version 22H2) or Windows 11, 64-bit.
- Stash on this PC, and the time to follow each step once.
- About 2.5 GB of free disk space for the CPU version, more for NVIDIA. See [System requirements](requirements.md).

!!! note "New to containers?"
    - **Docker Desktop** is the app that runs containers on Windows. Keep it running while you use StashNet.
    - A **compose file** (`compose.yml`) is a text file that describes a container. You run `docker compose up -d` in its folder to start it, and it keeps running after you close the window.

---

## 1. Install WSL 2 and Docker Desktop

Docker Desktop on Windows runs containers inside WSL 2 (Windows Subsystem for Linux), so set WSL up first.

1. Check whether WSL is installed. Open **PowerShell** (press the Windows key, type `PowerShell`, press Enter) and run:

    ```powershell
    wsl --status
    ```

    If it prints a WSL version and a default version of 2, skip to step 3. If it says WSL isn't installed or shows an error, continue.

2. Install WSL. Open PowerShell **as administrator** (right-click it and choose **Run as administrator**) and run:

    ```powershell
    wsl --install
    ```

    This installs WSL 2 and a Linux distribution. Restart the PC when it asks, then finish the Linux setup window if one opens.

3. Install Docker Desktop, either with:

    ```powershell
    winget install -e --id Docker.DockerDesktop
    ```

    or by downloading it from [docker.com](https://www.docker.com/products/docker-desktop/). Keep the default **WSL 2** option. Restart if Windows asks.

4. Start **Docker Desktop**, accept the terms, and wait until the bottom-left corner says **Engine running**.
5. Check it works. In PowerShell:

    ```powershell
    docker run --rm hello-world
    ```

    You should see `Hello from Docker!`.

!!! tip
    If Docker Desktop says virtualization is disabled, turn on **SVM** (AMD) or **Intel VT-x** in your BIOS/UEFI settings, then start Docker Desktop again.

---

## 2. Make the compose file

1. Create a folder, for example `C:\StashNet`.
2. Open **Notepad**, paste the file for your hardware below, then choose **File → Save As**.
3. Set **File name** to `compose.yml` and **Save as type** to **All files**. If you leave it as *Text Documents*, Windows saves `compose.yml.txt` and Docker won't find it.
4. Save it in `C:\StashNet`.

=== "CPU"

    Works on any PC. A GPU mostly speeds up the first update.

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

    For NVIDIA graphics cards. Install the latest NVIDIA driver for Windows first. You don't need the NVIDIA Container Toolkit on Windows; Docker Desktop uses the driver directly.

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

The port line `127.0.0.1:3003:3003` means only this PC can reach Immich ML. Immich ML has no login, so keep it that way.


---

## 3. Start Immich ML

1. In File Explorer, open `C:\StashNet`, click the address bar, type `powershell`, and press Enter. A PowerShell window opens in that folder.
2. Run:

    ```powershell
    docker compose up -d
    ```

    The first run downloads the image, so it can take a few minutes.

3. Check that it's running:

    ```powershell
    docker compose ps
    ```

    After about a minute, `immich-ml` should show `running (healthy)`.

4. Open <http://localhost:3003/ping> in a browser. It should show `pong`.

!!! note "Docker Desktop must be running"
    Immich ML runs only while Docker Desktop is running. Docker Desktop starts when you sign in by default; you can check under **Settings → General**. To stop Immich ML, run `docker compose stop` in the same folder. To start it again, run `docker compose up -d`.

---

## 4. Check Python for Stash

StashNet is a Python program, and Stash runs it with the command `python3`. Stash doesn't include Python, so you may already have it. What matters is that `python3` works. Check it in a Command Prompt (Windows key, type `cmd`):

```bat
python3 --version
```

- If it prints `Python 3.x`, you're done. Python installed from python.org can also work if this command succeeds.
- If it says `not recognized`, install **Python 3** from the **Microsoft Store** (search for "Python 3"). That install provides the `python3` command. Then restart Stash.

!!! warning
    The installer from python.org doesn't always provide `python3`. If you use it and `python3 --version` still fails, install the Microsoft Store version as well.

---

## 5. Install the plugin in Stash

1. In Stash, open **Settings → Plugins → Available Plugins** and add the source `https://surging9143.codeberg.page/index.yml`.
2. Install **StashNet**.
3. Open **Settings → Plugins → StashNet** and set **Immich ML address** to:

    ```
    http://localhost:3003
    ```

    The default address only works when Stash runs in Docker. For a Windows install, it must be `localhost`.

numpy is installed into StashNet's folder the first time it runs, which needs internet access. See [Configuration](configuration.md) for the other settings.

---

## 6. Generate Stash's pictures

Run **Settings → Tasks → Generate** with **Scrubber sprites**, **Scene covers**, **Image thumbnails** and, if you use markers, **Markers** with **Marker screenshots**. Tick the same options under **Scan**. StashNet reads these instead of decoding video. See [Your Stash library](stash-library.md).

---

## 7. Build the face gallery and search index

1. Run **Settings → Tasks → StashNet: Update face gallery**. The first run takes a while on a large library. See [Face Learning](../features/face-learning.md).
2. Run **Settings → Tasks → StashNet: Update search index** for [visual search](../features/visual-search.md) and [duplicate clips](../features/duplicate-clips.md). The first run can take hours on a large library, so start it when you won't need the PC for a while.

!!! success "Check it works"
    Other plugins call `health`, which returns `problem: null` when everything is ready. See [Troubleshooting](../reference/troubleshooting.md) if it reports a problem.

---

## Troubleshooting

**`docker` isn't recognized.** Docker Desktop isn't running, or PowerShell was open before you installed it. Start Docker Desktop, then open a new PowerShell window.

**`http://localhost:3003/ping` doesn't load.** Run `docker compose ps` in `C:\StashNet`. If `immich-ml` isn't running, run `docker compose logs immich-ml` and look for the last error.

**Port 3003 is already in use.** Change the first `3003` in the `ports:` line to another number, such as `3103`. Then run `docker compose up -d` again and set **Immich ML address** to `http://localhost:3103`.

**Stash says `ml_unreachable`.** Make sure Docker Desktop is running, then check the address in **Immich ML address** is `http://localhost:3003` (or your changed port). See [Troubleshooting](../reference/troubleshooting.md).

**`python3` isn't recognized in Stash's log.** Install Python from the Microsoft Store, as in step 4, then restart Stash.

**Stash runs in Docker too?** Use `http://immich-ml:3003` as the address and put both containers on the same Docker network, as shown in [Installation (Linux)](installation-linux.md). This guide doesn't cover Podman on Windows, and Podman Quadlet files only work on Linux.
