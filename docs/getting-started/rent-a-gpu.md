# Rent a GPU for the first update

No graphics card and a big library? Rent a GPU for the first update only, then go back to an ML server at home. The first update reads everything; later ones read only what's new, which a CPU handles fine.

**Worth it when** the first update would take your CPU a day or more: [how long it takes](../reference/performance.md#first-updates). For a smaller library, leave the CPU running overnight instead.

- **Your index stays at home.** The rented server turns pictures into numbers; StashNet keeps those in its own folder.
- **Nothing is read again when you switch back.** Both servers run the same models, so their results mix.
- **You pay by the hour**, also while the server does nothing. Remove it when you're done.

!!! warning "Pictures from your library go to a rented computer"
    StashNet sends it frames, covers and thumbnails of your scenes, images and markers, not your video files. Check that the provider's rules allow your content, and pick its own data centers over other people's computers if it offers both.

## Before you start

1. **Set up StashNet with an ML server at home first** ([Installation](installation.md)). You need it afterwards, for searches and new items.
2. **Generate what's missing in Stash** (sprites, covers, previews and thumbnails): the StashNet page lists it. Your own computer does this, so do it before you pay for a GPU.
3. **Have an SSH key.** In a terminal (PowerShell on Windows), `ssh-keygen -t ed25519` makes one. The public key is in `.ssh/id_ed25519.pub` in your user folder.

## 1. Start the server

These steps use [Runpod](https://www.runpod.io) as the example. Any provider works that runs a container on an NVIDIA GPU and lets you reach it with SSH.

1. Add your **public key** to your Runpod account ([how](https://docs.runpod.io/get-started/credentials#ssh-public-keys)), before you start the server.
2. Deploy a pod with one GPU. The cheapest NVIDIA card with 16 GB of memory or more is plenty; if it's sold out, take the next one.
3. Set it up with:

    | Setting | Value |
    |---|---|
    | Container image | `ghcr.io/immich-app/immich-machine-learning:release-cuda` |
    | Container disk | 30 GB |
    | Volume | None |
    | TCP ports | `22` |
    | HTTP ports | None |
    | Environment variable | `IMMICH_HOST` = `127.0.0.1` |
    | SSH access | On |

4. As its start command:

    ```sh
    bash -c 'apt-get update; DEBIAN_FRONTEND=noninteractive apt-get install -y openssh-server; mkdir -p ~/.ssh; echo "$PUBLIC_KEY" >> ~/.ssh/authorized_keys; chmod 700 ~/.ssh; chmod 600 ~/.ssh/authorized_keys; service ssh start; exec python -m immich_ml'
    ```

!!! danger "Don't open port 3003"
    Immich ML has no login. With `IMMICH_HOST` set as above it answers only inside the rented server, and you reach it through SSH, which needs your key.

## 2. Connect to it

Copy the address and port from the pod's **Connect** tab, under **SSH over exposed TCP**. Then, on the computer Stash runs on:

=== "Stash without Docker"

    ```sh
    ssh -N -o ServerAliveInterval=30 -L 3013:127.0.0.1:3003 root@<address> -p <port>
    ```

    The ML server address is `http://localhost:3013`.

=== "Stash in Docker"

    ```sh
    ssh -N -o ServerAliveInterval=30 -L 0.0.0.0:3013:127.0.0.1:3003 root@<address> -p <port>
    ```

    The ML server address is `http://<this computer's address>:3013`, such as `http://192.168.1.20:3013`. Your home network can reach it too while the command runs.

The command prints nothing and keeps running: leave it open. <http://localhost:3013/ping> shows `pong` when it works.

## 3. Run the updates

1. On the StashNet page, under **General**, note your current **ML server address**. Set the new one, press **Test**, then **Save**. The first answer takes longer, as the server downloads the models.
2. Run **Update performer gallery**, **Update search index** and **Read text**, for the features you use.
3. Look at the progress after a few minutes. If it's hardly faster than your CPU, remove the server and stop paying: your upload speed, or your own computer preparing the pictures, is the limit.

If the connection drops, run the `ssh` command again and start the update again: it carries on where it stopped.

### Send more pictures at once

This makes the biggest difference: over the internet each picture takes longer to arrive, and the GPU waits for it. Measured on an RTX PRO 4000 over a home connection, with the pictures ready to send:

| Pictures at once | Search index | Faces | Text |
|---|---|---|---|
| 4 | 28/s | 16/s | 16/s |
| 16 | 122/s | 73/s | 55/s |

By default StashNet sends 4 at once for the search index and text, and as many as **Workers** for faces (half your CPU cores). For the rented server only, raise both:

1. Set the [environment variable](configuration.md) `SEARCH_ML_REQUESTS` to `16` for Stash, and restart it.
2. On the StashNet page, under **General**, raise **Workers** to 16, or as far as it goes: it stops at your number of CPU cores, and no more pictures than that are sent at once.

Your computer also prepares the pictures, so updates run slower than the table. Put both settings back afterwards: this many workers can take every core from Stash.

## 4. Switch back

1. Set **ML server address** back to your own server, press **Test**, then **Save**. Put back **Workers** and `SEARCH_ML_REQUESTS` too, if you changed them.
2. **Terminate** the pod at your provider, and check that it's gone from the list. A pod that's only stopped can still cost money.
3. Close the `ssh` command.

From now on, updates read only what's new on your own server. Changing a feature's level can read the whole library again, so choose your levels before you rent.
