# Installation (Linux)

StashNet has two parts: the Immich machine-learning container, which runs the models (finds faces, and turns faces, pictures and words into numbers), and the plugin in Stash, which does the rest: learns your performers, keeps the search index, matches, ranks, finds duplicates and answers other plugins. For the short version, see [Quick start](tldr.md).

![StashNet's two parts: the plugin in Stash sends pictures and words to the ML server on port 3003 (Immich ML in Docker, or stashnet-ml), which runs the face and search models on a GPU or the CPU and sends numbers back](parts.svg)

## Prerequisites

- A running Stash.
- Docker or Podman on the same network as Stash.

See [System requirements](requirements.md) for CPU, GPU, memory and disk.

---

## 1. Run Immich ML

Pick how you run containers, then your hardware:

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

CPU only works fine; a GPU mostly speeds up the first update. See [Performance](../reference/performance.md). For drivers and other setups, see Immich's [hardware acceleration guide](https://docs.immich.app/features/ml-hardware-acceleration/). If you already run Immich, you can reuse its machine-learning container.

!!! tip
    The first request for each model downloads it into the cache volume (`buffalo_l` 0.6 GB for faces, `ViT-B-16-SigLIP-384__webli` 1.8 GB for visual search, `PP-OCRv5_mobile` about 21 MB for text reading), so it takes a little longer.

---

## 2. Install the plugin

1. In Stash, open **Settings → Plugins → Available Plugins** and add the source `https://surging9143.codeberg.page/index.yml`.
2. Install **StashNet**.
3. If Immich ML isn't reachable at `http://immich-ml:3003`, set **ML server address** in the plugin's settings. See [Configuration](configuration.md).

numpy is installed into StashNet's folder the first time it runs, which needs internet access.

---

## 3. Generate Stash's pictures

Run **Settings → Tasks → Generate** with **Scrubber sprites**, **Scene covers**, **Image thumbnails** and, if you use markers, **Markers** with **Marker screenshots**. Tick the same options under **Scan**. StashNet reads these instead of decoding video and doesn't make its own; if Stash has made them already, skip this step. See [Your Stash library](stash-library.md).

---

## 4. Build the face gallery

Run **Settings → Tasks → StashNet: Update face gallery**. It learns every performer with a profile picture, then the scenes and images they're added to. See [Face Learning](../features/face-learning.md).

The first run takes a while on a large library. Later runs only read what's new, so rerun it after adding performers or adding them to scenes, or turn on **Auto-update**.

---

## 5. Build the search index

To [index your content](../features/content-indexing.md), run **Settings → Tasks → StashNet: Update search index**. The first run can take hours on a large library; later runs only read what's new or changed. After that, [Auto-update](../features/face-learning.md#auto-update) keeps it current, or run it again after adding content.

Optional: turn on **Text reading** under **Features** on Tools → StashNet, and the search index update also reads the text in scenes, clips and images. On an AMD GPU (ROCm) the OCR model takes about 3 GB of GPU memory while loaded, and the first use takes a few minutes to prepare. See [Text reading](../features/text-reading.md).

!!! success "Check it works"
    Open [Settings → Tools → StashNet](../tools/stashnet.md) in Stash ([localhost:9999/plugins/stashnet](http://localhost:9999/plugins/stashnet)). It shows StashNet's health and what's left, with a button for each step. Then run each feature in the [Playground](../tools/playground.md).
