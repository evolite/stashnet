# Installation

StashNet has two parts: an **ML server**, which runs the picture, performer and text models, and the **StashNet plugin** in Stash, which does the rest. The ML server is either **Immich ML** in a container, or **stashnet-ml**, a plain program without Docker. Both give the same results, so you can switch later. For the short version, see [Quick start](tldr.md).

![StashNet's two parts: the plugin in Stash sends pictures and words to the ML server on port 3003 (Immich ML in Docker, or stashnet-ml), which runs the performer and search models on a GPU or the CPU and sends numbers back](parts.svg)

**You'll need:** a running Stash and ~2.5 GB of free disk space (more for NVIDIA). Windows 10 (22H2) or 11, 64-bit; macOS 12 or later. See [System requirements](requirements.md).

!!! success "A GPU isn't required"
    The ML server runs on the CPU. A graphics card mostly speeds up the first update ([Performance](../reference/performance.md)).

---

## 1. Run an ML server

=== "Linux"

    Stash runs in Docker or Podman; Immich ML runs next to it, on the same network. Pick how you run containers, then your hardware:

    === "Docker Compose"

        Save as `compose.yml` and run `docker compose up -d`.

        === "CPU"

            ```yaml
            services:
              immich-ml:
                image: ghcr.io/immich-app/immich-machine-learning:release
                container_name: immich-ml
                restart: unless-stopped
                volumes:
                  - immich-ml-cache:/cache
                networks:
                  - stash
                healthcheck:
                  test: ["CMD", "python3", "-c", "import urllib.request as u; u.urlopen('http://localhost:3003/ping')"]
                  interval: 10s
                  timeout: 5s
                  retries: 3
                  start_period: 60s

            volumes:
              immich-ml-cache:

            networks:
              stash:
                external: true
                name: <stash network>
            ```

        === "NVIDIA"

            ```yaml
            services:
              immich-ml:
                image: ghcr.io/immich-app/immich-machine-learning:release-cuda
                container_name: immich-ml
                restart: unless-stopped
                volumes:
                  - immich-ml-cache:/cache
                networks:
                  - stash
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

            networks:
              stash:
                external: true
                name: <stash network>
            ```

            !!! warning
                Needs the NVIDIA driver and the [NVIDIA Container Toolkit](https://docs.nvidia.com/datacenter/cloud-native/container-toolkit/latest/install-guide.html) on the host.

        === "AMD"

            ```yaml
            services:
              immich-ml:
                image: ghcr.io/immich-app/immich-machine-learning:release-rocm
                container_name: immich-ml
                restart: unless-stopped
                volumes:
                  - immich-ml-cache:/cache
                networks:
                  - stash
                devices:
                  - /dev/kfd:/dev/kfd
                  - /dev/dri:/dev/dri
                healthcheck:
                  test: ["CMD", "python3", "-c", "import urllib.request as u; u.urlopen('http://localhost:3003/ping')"]
                  interval: 10s
                  timeout: 5s
                  retries: 3
                  start_period: 60s

            volumes:
              immich-ml-cache:

            networks:
              stash:
                external: true
                name: <stash network>
            ```

        === "Intel"

            ```yaml
            services:
              immich-ml:
                image: ghcr.io/immich-app/immich-machine-learning:release-openvino
                container_name: immich-ml
                restart: unless-stopped
                volumes:
                  - immich-ml-cache:/cache
                networks:
                  - stash
                devices:
                  - /dev/dri:/dev/dri
                healthcheck:
                  test: ["CMD", "python3", "-c", "import urllib.request as u; u.urlopen('http://localhost:3003/ping')"]
                  interval: 10s
                  timeout: 5s
                  retries: 3
                  start_period: 60s

            volumes:
              immich-ml-cache:

            networks:
              stash:
                external: true
                name: <stash network>
            ```

        ??? note "Stash isn't in Docker?"

            === "CPU"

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

                !!! warning
                    Needs the NVIDIA driver and the [NVIDIA Container Toolkit](https://docs.nvidia.com/datacenter/cloud-native/container-toolkit/latest/install-guide.html) on the host.

            === "AMD"

                ```yaml
                services:
                  immich-ml:
                    image: ghcr.io/immich-app/immich-machine-learning:release-rocm
                    container_name: immich-ml
                    restart: unless-stopped
                    volumes:
                      - immich-ml-cache:/cache
                    ports:
                      - "127.0.0.1:3003:3003"
                    devices:
                      - /dev/kfd:/dev/kfd
                      - /dev/dri:/dev/dri
                    healthcheck:
                      test: ["CMD", "python3", "-c", "import urllib.request as u; u.urlopen('http://localhost:3003/ping')"]
                      interval: 10s
                      timeout: 5s
                      retries: 3
                      start_period: 60s

                volumes:
                  immich-ml-cache:
                ```

            === "Intel"

                ```yaml
                services:
                  immich-ml:
                    image: ghcr.io/immich-app/immich-machine-learning:release-openvino
                    container_name: immich-ml
                    restart: unless-stopped
                    volumes:
                      - immich-ml-cache:/cache
                    ports:
                      - "127.0.0.1:3003:3003"
                    devices:
                      - /dev/dri:/dev/dri
                    healthcheck:
                      test: ["CMD", "python3", "-c", "import urllib.request as u; u.urlopen('http://localhost:3003/ping')"]
                      interval: 10s
                      timeout: 5s
                      retries: 3
                      start_period: 60s

                volumes:
                  immich-ml-cache:
                ```

            Then set **ML server address** in StashNet's settings to `http://localhost:3003`. If Stash runs on another machine, use `"3003:3003"` and that machine's address instead. Immich ML has no login, so keep it off the open internet.

    === "Podman Quadlet"

        Save as `~/.config/containers/systemd/immich-ml.container`, then run `systemctl --user daemon-reload && systemctl --user start immich-ml`.

        === "CPU"

            ```ini
            [Unit]
            Description=Immich machine learning for StashNet

            [Container]
            Image=ghcr.io/immich-app/immich-machine-learning:release
            ContainerName=immich-ml
            Network=<stash network>
            Volume=immich-ml-cache:/cache
            HealthCmd=python3 -c "import urllib.request as u; u.urlopen('http://localhost:3003/ping')"
            HealthInterval=10s
            HealthStartPeriod=60s

            [Service]
            Restart=on-failure

            [Install]
            WantedBy=default.target
            ```

        === "NVIDIA"

            ```ini
            [Unit]
            Description=Immich machine learning for StashNet

            [Container]
            Image=ghcr.io/immich-app/immich-machine-learning:release-cuda
            ContainerName=immich-ml
            Network=<stash network>
            Volume=immich-ml-cache:/cache
            AddDevice=nvidia.com/gpu=all
            HealthCmd=python3 -c "import urllib.request as u; u.urlopen('http://localhost:3003/ping')"
            HealthInterval=10s
            HealthStartPeriod=60s

            [Service]
            Restart=on-failure

            [Install]
            WantedBy=default.target
            ```

            !!! warning
                Needs the NVIDIA driver and the [NVIDIA Container Toolkit](https://docs.nvidia.com/datacenter/cloud-native/container-toolkit/latest/install-guide.html) on the host, then once: `sudo nvidia-ctk cdi generate --output=/etc/cdi/nvidia.yaml`.

        === "AMD"

            ```ini
            [Unit]
            Description=Immich machine learning for StashNet

            [Container]
            Image=ghcr.io/immich-app/immich-machine-learning:release-rocm
            ContainerName=immich-ml
            Network=<stash network>
            Volume=immich-ml-cache:/cache
            AddDevice=/dev/kfd
            AddDevice=/dev/dri
            GroupAdd=keep-groups
            HealthCmd=python3 -c "import urllib.request as u; u.urlopen('http://localhost:3003/ping')"
            HealthInterval=10s
            HealthStartPeriod=60s

            [Service]
            Restart=on-failure

            [Install]
            WantedBy=default.target
            ```

        === "Intel"

            ```ini
            [Unit]
            Description=Immich machine learning for StashNet

            [Container]
            Image=ghcr.io/immich-app/immich-machine-learning:release-openvino
            ContainerName=immich-ml
            Network=<stash network>
            Volume=immich-ml-cache:/cache
            AddDevice=/dev/dri
            GroupAdd=keep-groups
            HealthCmd=python3 -c "import urllib.request as u; u.urlopen('http://localhost:3003/ping')"
            HealthInterval=10s
            HealthStartPeriod=60s

            [Service]
            Restart=on-failure

            [Install]
            WantedBy=default.target
            ```

        ??? note "Stash isn't in Podman?"

            === "CPU"

                ```ini
                [Unit]
                Description=Immich machine learning for StashNet

                [Container]
                Image=ghcr.io/immich-app/immich-machine-learning:release
                ContainerName=immich-ml
                PublishPort=127.0.0.1:3003:3003
                Volume=immich-ml-cache:/cache
                HealthCmd=python3 -c "import urllib.request as u; u.urlopen('http://localhost:3003/ping')"
                HealthInterval=10s
                HealthStartPeriod=60s

                [Service]
                Restart=on-failure

                [Install]
                WantedBy=default.target
                ```

            === "NVIDIA"

                ```ini
                [Unit]
                Description=Immich machine learning for StashNet

                [Container]
                Image=ghcr.io/immich-app/immich-machine-learning:release-cuda
                ContainerName=immich-ml
                PublishPort=127.0.0.1:3003:3003
                Volume=immich-ml-cache:/cache
                AddDevice=nvidia.com/gpu=all
                HealthCmd=python3 -c "import urllib.request as u; u.urlopen('http://localhost:3003/ping')"
                HealthInterval=10s
                HealthStartPeriod=60s

                [Service]
                Restart=on-failure

                [Install]
                WantedBy=default.target
                ```

                !!! warning
                    Needs the NVIDIA driver and the [NVIDIA Container Toolkit](https://docs.nvidia.com/datacenter/cloud-native/container-toolkit/latest/install-guide.html) on the host, then once: `sudo nvidia-ctk cdi generate --output=/etc/cdi/nvidia.yaml`.

            === "AMD"

                ```ini
                [Unit]
                Description=Immich machine learning for StashNet

                [Container]
                Image=ghcr.io/immich-app/immich-machine-learning:release-rocm
                ContainerName=immich-ml
                PublishPort=127.0.0.1:3003:3003
                Volume=immich-ml-cache:/cache
                AddDevice=/dev/kfd
                AddDevice=/dev/dri
                GroupAdd=keep-groups
                HealthCmd=python3 -c "import urllib.request as u; u.urlopen('http://localhost:3003/ping')"
                HealthInterval=10s
                HealthStartPeriod=60s

                [Service]
                Restart=on-failure

                [Install]
                WantedBy=default.target
                ```

            === "Intel"

                ```ini
                [Unit]
                Description=Immich machine learning for StashNet

                [Container]
                Image=ghcr.io/immich-app/immich-machine-learning:release-openvino
                ContainerName=immich-ml
                PublishPort=127.0.0.1:3003:3003
                Volume=immich-ml-cache:/cache
                AddDevice=/dev/dri
                GroupAdd=keep-groups
                HealthCmd=python3 -c "import urllib.request as u; u.urlopen('http://localhost:3003/ping')"
                HealthInterval=10s
                HealthStartPeriod=60s

                [Service]
                Restart=on-failure

                [Install]
                WantedBy=default.target
                ```

            Then set **ML server address** in StashNet's settings to `http://localhost:3003`. If Stash runs on another machine, use `PublishPort=3003:3003` and that machine's address instead. Immich ML has no login, so keep it off the open internet.

    CPU works fine; a GPU mostly speeds up the first update ([Performance](../reference/performance.md)). For drivers and other setups, see Immich's [hardware acceleration guide](https://docs.immich.app/features/ml-hardware-acceleration/). If you already run Immich, reuse its machine-learning container.

    !!! tip
        The first request for each model downloads it into the cache volume (`buffalo_l` 0.6 GB for performers, `ViT-B-16-SigLIP-384__webli` 1.8 GB for visual search, `PP-OCRv5_mobile` about 21 MB for text reading).

=== "Windows"

    Immich ML runs in a **container** that Docker Desktop starts for you. This is for Stash installed as a normal Windows app; if Stash runs in Docker too, see [Troubleshooting](#troubleshooting).

    !!! tip "No Docker, or an AMD or Intel GPU?"
        stashnet-ml (the **Without Docker** tab) replaces Immich ML and Docker with one `.exe`, and uses AMD, Intel and NVIDIA GPUs through DirectML.

    !!! note "New to containers?"
        - **Docker Desktop** runs containers on Windows. Keep it running while you use StashNet.
        - **`compose.yml`** is a text file that describes a container. `docker compose up -d` starts it, and it keeps running after you close the window.

    **A. Install WSL 2 and Docker Desktop**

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

    **B. Make the compose file**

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

        Install the latest NVIDIA driver for Windows first.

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
            Docker Desktop on Windows passes graphics cards through to containers only for **NVIDIA**. With an AMD or Intel card, Immich ML uses the CPU and the GPU sits idle.

            Intel acceleration isn't tested here. To try it, use a copy of this file, and go back to the CPU version if anything breaks. AMD isn't supported this way on Windows.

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

    **C. Start Immich ML**

    1. In File Explorer, open `C:\StashNet`, click the address bar, type `powershell`, and press Enter.
    2. Run:

        ```powershell
        docker compose up -d
        ```

        The first run downloads the image, so it can take a few minutes.

    3. Check it's running. After ~1 minute, `docker compose ps` should show `immich-ml` as `running (healthy)`.
    4. Open <http://localhost:3003/ping> in a browser. It should show `pong`.

    Immich ML runs only while Docker Desktop is running. Docker Desktop starts at sign-in by default. To stop Immich ML, run `docker compose stop` in `C:\StashNet`. To start it again, run `docker compose up -d`.

=== "Mac"

    Immich ML runs in Docker, on the CPU (Docker can't reach the Apple GPU). It works on Apple silicon and Intel Macs. On Apple silicon, stashnet-ml (the **Without Docker** tab) needs no Docker and uses the Apple GPU and Neural Engine through CoreML; both give the same results, so you can switch later.

    This is for Stash installed as a normal Mac app; if Stash runs in Docker too, see [Troubleshooting](#troubleshooting).

    **A. Install Docker Desktop**

    1. Download **Docker Desktop for Mac** from [docker.com](https://www.docker.com/products/docker-desktop/). Pick **Apple silicon** or **Intel chip** to match your Mac (**Apple menu → About This Mac** shows which).
    2. Open the `.dmg`, drag **Docker** into **Applications**, and open it. Allow any helper-tool install macOS asks for.
    3. Wait until the bottom-left corner says **Engine running**.
    4. Check it works. Open Terminal (Cmd+Space, type `Terminal`, Enter) and run:

        ```bash
        docker run --rm hello-world
        ```

        You should see `Hello from Docker!`.

    **B. Make the compose file**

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

    The `release` image works on both Apple silicon and Intel. The port line `127.0.0.1:3003:3003` lets only this Mac reach Immich ML. Immich ML has no login, so keep it that way.

    **C. Start Immich ML**

    1. In Finder, right-click the `StashNet` folder and choose **New Terminal at Folder**. (If you don't see that, open Terminal and run `cd ~/StashNet`.)
    2. Run:

        ```bash
        docker compose up -d
        ```

        The first run downloads the image, so it can take a few minutes.

    3. After ~1 minute, `docker compose ps` should show `immich-ml` as `running (healthy)`.
    4. Open <http://localhost:3003/ping> in a browser. It should show `pong`.

    Immich ML runs only while Docker Desktop is running. To stop it, run `docker compose stop` in `~/StashNet`. To start it again, run `docker compose up -d`.

=== "Without Docker"

    [stashnet-ml](https://github.com/evolite/stashnet-ml) runs the same models as Immich ML and answers the same API, but straight on Windows, macOS or Linux, without Docker. StashNet can't tell the two apart, so your performer gallery, indexes and search index work with either. Details: [stashnet-ml docs](https://evolite.github.io/stashnet-ml/).

    Use it when:

    - you run Stash as a normal app and don't want Docker;
    - you have an **AMD or Intel GPU on Windows**: Immich ML in Docker can't use those, stashnet-ml can (DirectML);
    - you have a **Mac with Apple silicon**: stashnet-ml uses CoreML.

    Supported GPUs: [stashnet-ml docs](https://evolite.github.io/stashnet-ml/#runs-on). AMD GPUs on Linux: use Immich ML's ROCm image (the **Linux** tab).

    === "Windows"

        1. Download `stashnet-ml.exe` from the [latest release](https://github.com/evolite/stashnet-ml/releases/latest), for example into `C:\StashNet`.
        2. Double-click it. A window opens and downloads the models (about 1 GB) the first time.
        3. Open <http://localhost:3003/ping> in a browser. It should show `pong`.

        Keep the window open while you use StashNet. To start it when you sign in, put a shortcut to `stashnet-ml.exe` in `shell:startup` (Windows key + R, type `shell:startup`).

    === "macOS and Linux"

        1. Install [uv](https://docs.astral.sh/uv/getting-started/installation/).
        2. In Terminal:

            ```sh
            uv tool install git+https://github.com/evolite/stashnet-ml
            stashnet-ml
            ```

            The first start downloads the models (about 1 GB).

        3. Open <http://localhost:3003/ping>. It should show `pong`.

        To start it with the computer, see [stashnet-ml's install guide](https://evolite.github.io/stashnet-ml/install/#start-with-the-computer) (launchd or a systemd user unit).

    stashnet-ml listens only on this computer by default. If Stash runs in Docker or on another machine, start it with `--host 0.0.0.0` and use this machine's address in step 3. Like Immich ML, it has no login, so don't expose it to the internet.

    Text reading (OCR) needs stashnet-ml 0.3 or later. Update it with `uv tool upgrade stashnet-ml`, or download the newest `stashnet-ml.exe` on Windows.

---

## 2. Check Python for Stash

Only for Stash installed as a normal app on Windows or a Mac. Stash runs StashNet with the command `python3`, and doesn't include Python.

=== "Windows"

    Stash runs StashNet with the command `python3`. Stash doesn't include Python, so you may already have it. In a Command Prompt (Windows key, type `cmd`), run:

    ```bat
    python3 --version
    ```

    - If it prints `Python 3.x`, you're done.
    - If it says `not recognized`, install **Python 3** from the **Microsoft Store** (search "Python 3"), then restart Stash. The python.org installer doesn't always provide `python3`, so if that command still fails, install the Store version too.

=== "Mac"

    Stash runs StashNet with `python3`. Stash doesn't include Python, so you may already have it. In Terminal, run:

    ```bash
    python3 --version
    ```

    - If it prints `Python 3.x`, you're done.
    - If macOS asks to install **Command Line Developer Tools**, accept, wait for it to finish, then run the command again. That install provides `python3`.
    - If it still fails, install Python 3 from [python.org](https://www.python.org/downloads/macos/), then restart Stash.

---

## 3. Install the plugin

1. In Stash, open **Settings → Plugins → Available Plugins** and add the source `https://surging9143.codeberg.page/index.yml`.
2. Install **StashNet**.
3. Open **Settings → Tools → StashNet** and set **ML server address** under **General**, then **Save**:
    - `http://immich-ml:3003` (the default) when Stash and Immich ML run in containers on the same network;
    - `http://localhost:3003` when Stash runs as a normal app (Windows, Mac), or with stashnet-ml on the same computer.

numpy is installed into StashNet's folder the first time it runs, which needs internet access. Other settings: [Configuration](configuration.md).

---

## 4. Generate Stash's pictures

Run **Settings → Tasks → Generate** with **Scrubber sprites**, **Scene covers**, **Image thumbnails** and, if you use markers, **Markers** with **Marker screenshots**. Tick the same options under **Scan**. StashNet reads these instead of making its own. If Stash already has them, skip this step. See [Your Stash library](requirements.md#your-stash-library).

---

## 5. Build the performer gallery and search index

1. Run **Settings → Tasks → StashNet: Update performer gallery**. It reads every performer with a profile picture, then the scenes and images they're added to. The first run takes a while on a large library. See [Performers](../features/performers.md).
2. Run **Settings → Tasks → StashNet: Update search index** to [index your content](../features/content-indexing.md). On a CPU, the first run can take hours on a large library, so start it when you won't need the computer for a while.

Later runs only read what's new. [Auto-update](../features/performers.md#auto-update) keeps both current, or run them again after adding content.

Optional: turn on **Text reading** under **Features** on Tools → StashNet, then run **Read text** to read the text in scenes, clips and images. With stashnet-ml it needs version 0.3 or later. On an AMD GPU (ROCm) the OCR model takes about 3 GB of GPU memory while loaded, and the first use takes a few minutes to prepare. See [Text reading](../features/text-reading.md).

!!! success "Check it works"
    Open [Settings → Tools → StashNet](../features/stashnet-page.md) in Stash ([localhost:9999/plugins/stashnet](http://localhost:9999/plugins/stashnet)). It shows StashNet's health and what's left, with a button for each step. Then run each feature in the [Playground](../developers/playground.md).

---

## Troubleshooting

**`docker` isn't recognized, or not found.** Docker Desktop isn't running, or the terminal was open before you installed it. Start Docker Desktop, then open a new PowerShell or Terminal window.

**`http://localhost:3003/ping` doesn't load.** Immich ML: run `docker compose ps` in the folder with `compose.yml`. If `immich-ml` isn't running, run `docker compose logs immich-ml` and read the last error. stashnet-ml: check the window where it runs.

**Port 3003 is already in use.** Immich ML: change the first `3003` in the `ports:` line to another number, such as `3103`, then run `docker compose up -d` again. stashnet-ml: start `stashnet-ml --port 3103`. Then set **ML server address** to match.

**Stash says `ml_unreachable`.** Make sure Docker Desktop, or stashnet-ml, is still running, and that **ML server address** matches the port.

**Stash's log says `python3` isn't found.** Follow [step 2](#2-check-python-for-stash), then restart Stash.

**Stash runs in Docker too?** Immich ML: use `http://immich-ml:3003` as the address and put both containers on the same network, as in the **Linux** tab. stashnet-ml: start `stashnet-ml --host 0.0.0.0` and use `http://host.docker.internal:3003`.

**stashnet-ml runs on the CPU.** Check the `running on ...` line at start. CoreML needs Apple silicon; `stashnet-ml --device gpu` stops with an error instead of falling back to the CPU. More in [stashnet-ml's troubleshooting](https://evolite.github.io/stashnet-ml/install/#troubleshooting).
