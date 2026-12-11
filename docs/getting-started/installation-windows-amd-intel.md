# Installation (Windows, AMD or Intel graphics)

!!! warning "Immich ML runs on the CPU with this setup"
    Docker Desktop on Windows passes graphics cards through to containers only for **NVIDIA**. With an AMD or Intel graphics card, Immich ML uses the CPU, and the GPU sits idle.

    Intel graphics sometimes work through WSL. We haven't tested that, so this page uses the CPU file. If you want to try Intel acceleration, do it on a copy of the file and keep the CPU version if anything breaks. AMD isn't supported this way on Windows.

Everything except the compose file is the same as [Installation (Windows)](installation-windows.md). Follow that guide's steps 1 and 3 to 7, and use the compose file below in step 2 instead of its NVIDIA file.

## The compose file

Save this as `compose.yml` in `C:\StashNet`, as step 2 of the Windows guide describes:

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

Then, in Stash, set **Immich ML address** to `http://localhost:3003`, as step 5 of the Windows guide describes.
