# Moving to a new Stash

StashNet's search index, read text, learned performers and what For you has learned you like can take days to build on a big library. A backup takes them to another Stash, so you don't build them again.

**In short:**

1. **[Back up](#back-up)** on your old Stash.
2. **Copy the file** into the new Stash's backup folder.
3. **[Restore](#restore)** on the new Stash.

The first updates after that read only what the old Stash didn't have.

!!! note "Your media isn't copied"
    A backup holds only StashNet's own data about your library, not your videos, images or Stash's database. The new Stash needs your media and its own scan; to move Stash itself, use Stash's own backup and export.

!!! note "Your media isn't copied"
    A backup holds only StashNet's own data about your library, not your videos, images or Stash's database. The new Stash needs your media and its own scan; to move Stash itself, use Stash's own backup and export.

## Back up

On your **old** Stash, while it still runs with your library:

1. Let **Scan** and any StashNet update finish. A backup doesn't start while an update runs.
2. On **Settings → Tools → StashNet**, click **Back up**. It's in the **StashNet tasks** row at the top, and in the **Backup** section. You can also run it from **Settings → Tasks → Plugin Tasks → Back up StashNet**.

The backup is one zip file, `stashnet-backup-<version>-<date>.zip`, in Stash's backup folder. That's the folder set in **Settings → System → Backup directory path**; without one, it's `stashnet-backups` next to Stash's config. The **Backup** section shows the path.

!!! warning "Keep it private"
    A backup holds your file paths, performer names and the faces StashNet learned. Treat it like your Stash database.

### What's in it

| In the backup | Not in it (StashNet makes or downloads it again) |
|---|---|
| Search index and read text | Performer indexes you added: only the list, they download again |
| Performer gallery, faces from your folder included | Look-alikes, duplicate groups, caches |
| What For you has learned you like | |
| StashNet's settings | |

Neither your media nor the ML server is needed: each file's fingerprint comes from Stash's database.

## Move the file

The backup is written on the machine Stash runs on, not the one your browser is on, and there's no download button. Copy it to the new Stash's backup folder with whatever reaches both: a network share, SSH, or the folder itself.

- **Docker or Podman:** the path the page shows is inside the container (such as `/root/.stash/stashnet-backups`). Use the host folder it's mapped to. A backup folder that isn't on a mapped volume is lost when the container is recreated.
- **Size:** about as big as StashNet's data folder (`stashnet` next to Stash's config). Restoring needs about twice that free: the restored data, and what StashNet had before.

## Restore

On your **new** Stash:

1. Add your library and let **Scan** finish. To bring performers and markers across too, import your old Stash's metadata first (**Settings → Tasks → Export** on the old one, **Import** on the new one).
2. Install StashNet.
3. Copy the backup into the backup folder (see [Move the file](#move-the-file)).
4. On **Settings → Tools → StashNet**, open **Backups** and click **Restore** next to the backup, then confirm. Without a backup in the folder, Restore is greyed out.
5. When it's done, run the updates, or let Auto-update do it. They read only what's new.

**Last restore** then shows how much of the backup this Stash has, such as "1,200 of 1,250 scenes". If fewer than half of the scenes and images matched, let Scan finish and restore again from the same backup.

Restoring replaces StashNet's data on this Stash. What it had before is kept in a `stashnet.before-restore-<date>` folder next to Stash's config; delete it once everything works. Your settings come back too, except the ML server address and Workers, which stay as this machine has them.

### What comes back

| | The new Stash has it | The new Stash doesn't |
|---|---|---|
| A scene, image or marker in search and text | kept | left out |
| A performer's faces | kept, even from scenes that are gone | kept aside, back once that performer is added |
| What For you has learned you like | kept | kept |

### How items are matched

- **Scenes and images:** by their files' fingerprints, so a library in another folder or on another drive still matches. Both Stashes must use the same fingerprint for videos: oshash (Stash's default), or MD5 if you turned on **Settings → System → Calculate MD5 checksums**.
- **Markers:** by their scene, start, end and tag.
- **Performers:** by their StashDB (or other stash-box) ID, else by a name only one performer has. A performer whose picture changed is read again.
