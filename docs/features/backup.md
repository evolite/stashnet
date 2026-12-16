# Moving to a new Stash

A big library holds a lot of StashNet's work: the search index, text read from your scenes and images, the performers it learned and what For you knows you like. **Backup** takes all of it to another Stash, so you don't start again.

A new Stash gives your files new ids, even when they are the same files. Restoring matches each of StashNet's items to the new Stash's by its files, so the first updates after it read only what's new.

## Back up

On **Tools → StashNet**, click **Back up**, under **StashNet tasks** with the updates. It's also under **Settings → Tasks → Plugin Tasks → Back up StashNet**. Back up while your old Stash still runs and has your library: the backup reads each item's files from it.

The backup is one zip file in Stash's backup folder (**Settings → System → Backup directory**), or in `stashnet-backups` next to Stash's config when none is set. It holds:

- the search index and the text read,
- the performer gallery, faces you added from a folder included,
- your likes for For you,
- StashNet's settings,
- which performer indexes you added (not the indexes themselves: they download again).

Work StashNet does again by itself isn't in it: look-alike lists, duplicate groups and caches.

### Before you back up

- **Where the file goes.** The page shows the folder as Stash sees it. When Stash runs in Docker or Podman, that is a path inside the container, such as `/root/.stash/stashnet-backups`: find the folder it's mapped to on the host, as that's where you'll pick the file up. A backup folder set in Stash that isn't mapped to a volume keeps the backup inside the container, and it's lost when the container is made again.
- **No download button.** The backup is written on the machine Stash runs on, not the one your browser is on. To move it, you need to reach that folder: a network share, SSH, or the folder on the host.
- **Free space.** A backup is about as big as StashNet's data folder (`stashnet` next to Stash's config), as the search index barely compresses. Restoring needs about twice that on the new machine: the restored data, and what StashNet had before, kept beside it.
- **Let updates finish.** A backup isn't made while Update performer gallery, Update search index or Read text runs. Let Scan finish too, so everything in your library is in it.
- **Not needed:** the ML server, and your media drives. Each file's fingerprint comes from Stash's database.

!!! warning "Keep it private"
    A backup holds your file paths, performer names and the faces StashNet learned. Treat it like your Stash database.

## Restore

1. Set up the new Stash with your library and let **Scan** finish. Importing your old Stash's metadata first (Settings → Tasks → Import) also brings back performers and markers, so their faces and markers match too.
2. Install StashNet and copy the backup into the new Stash's backup folder (on the host, the folder mapped to it), or `stashnet-backups` next to its config.
3. On **Tools → StashNet**, under **Backup**, click **Restore** next to the backup.

Restoring replaces StashNet's data on this Stash. What StashNet had before is kept beside it, in a `stashnet.before-restore` folder, until you delete it. Your settings come back too, except the ML server address and Workers, which belong to this machine.

When it's done, **Last restore** shows how much of the backup this Stash has, such as "1,200 of 1,250 scenes". Then run the updates as usual: they read only what's new.

### What comes back

| | When the new Stash has it | When it doesn't |
|---|---|---|
| Scenes, images, markers in the search index and text | kept | left out |
| A performer's faces | kept, even from scenes that are gone | kept aside, and back when that performer is added |
| Likes for For you | kept | kept, as for items you deleted |

Scenes and images are matched by their files' fingerprints, so a library on another drive or folder still matches. Both Stashes need the same fingerprints for videos: oshash, which Stash makes by default, or MD5 when you turned it on (**Settings → System → Calculate MD5 checksums**). Markers match by their scene, start, end and tag. Performers match by their StashDB (or other stash-box) id, else by a name only one performer has. A performer whose picture changed is read again.

If fewer than half of the backup's scenes and images are in this Stash, the page says so: let Scan finish, then restore again from the same backup.

Once the new Stash works, delete the `stashnet.before-restore` folder next to Stash's config to free its space.
