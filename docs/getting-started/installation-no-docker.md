# Installation without Docker (stashnet-ml)

[stashnet-ml](https://github.com/evolite/stashnet-ml) runs the same models as Immich ML and answers the same API, but straight on Windows, macOS or Linux, without Docker. StashNet can't tell the two apart: your face gallery, face databases and search index stay valid, and you can switch between them at any time. Why it exists and how closely it matches Immich ML: [stashnet-ml](../reference/stashnet-ml.md).

![StashNet's two parts: the plugin in Stash sends pictures and words to the ML server on port 3003 (Immich ML in Docker, or stashnet-ml), which runs the face and search models on a GPU or the CPU and sends numbers back](parts.svg)

Use it when:

- you run Stash as a normal app and don't want Docker;
- you have an **AMD or Intel GPU on Windows**: Immich ML in Docker can't use those, stashnet-ml can (DirectML);
- you have a **Mac with Apple silicon**: stashnet-ml uses CoreML.

| System | stashnet-ml runs on |
|---|---|
| Windows | DirectML: AMD, Intel and NVIDIA GPUs, else CPU |
| macOS | CoreML, else CPU |
| Linux | CPU; NVIDIA with `onnxruntime-gpu`. AMD GPUs on Linux: use Immich ML's ROCm image ([Installation (Linux)](installation-linux.md)) |

---

## 1. Install and start stashnet-ml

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

    To start it with the computer, see [stashnet-ml's install guide](https://github.com/evolite/stashnet-ml/blob/master/docs/install.md#start-with-the-computer) (launchd or a systemd user unit).

stashnet-ml listens only on this computer by default. If Stash runs in Docker or on another machine, start it with `--host 0.0.0.0` and use this machine's address in step 2. Like Immich ML, it has no login, so don't expose it to the internet.

Text reading (OCR) needs stashnet-ml 0.3 or later. Update it with `uv tool upgrade stashnet-ml`, or download the newest `stashnet-ml.exe` on Windows.

---

## 2. Point StashNet at it

In Stash, open **Settings → Tools → StashNet**, set **ML server address** under **General** to `http://localhost:3003`, and **Save**.

Then continue with the plugin steps of your system's guide: [Windows](installation-windows.md#4-check-python-for-stash) (from step 4) or [Mac](installation-mac.md).

---

## Troubleshooting

**Port 3003 is already in use** (for example by Immich ML): start `stashnet-ml --port 3103` and use `http://localhost:3103`.

**It runs on the CPU although there's a GPU.** The window or log says what it runs on at start (`running on ...`). On Windows, update the graphics driver. `--device gpu` makes it stop with an error instead of falling back to the CPU.

**It closes without a message on Windows** (often with an integrated GPU such as Intel UHD Graphics, while StashGifs or a search sends many requests). Update to stashnet-ml 0.3.3 or later: older versions could crash in DirectML when two models ran at once. If it still closes, start it with `--device cpu` and [open an issue](https://github.com/evolite/stashnet/issues) with your GPU and the "Application Error" entry from Windows Event Viewer.

**I already have Immich ML's models.** `stashnet-ml --models-dir <Immich ML cache folder>` uses them without downloading again.
