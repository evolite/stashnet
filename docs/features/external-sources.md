# External Sources

External sources let StashNet suggest StashDB and FansDB performers you don't have in your Stash yet. They're ready-made face databases, updated weekly.

!!! note "Female performers only"
    Both databases contain female performers only. Male and other performers aren't suggested from them; your own performers of any gender still are.

## Prerequisites

- StashNet 0.8.0 or later.
- The site connected in Stash: **Settings → Metadata Providers**, with your StashDB or FansDB API key. StashNet only fetches a site's database while Stash can sign in to that site. It asks Stash to check the connection, so your key stays in Stash.

---

## Turning them on

1. Open **Settings → Plugins → StashNet**.
2. Turn on **Fetch external sources: StashDB (female)**, **FansDB (female)**, or both.
3. Run **Tasks → StashNet: Rebuild face gallery**.

The rebuild downloads the databases of the sites Stash is connected to. If a site isn't connected, the log says so and StashNet keeps any copy it already has. Later rebuilds check whether a new version is out and download it only then, so each database is fetched at most once a week. Turning a source off removes it.

| Source | Size | Performers |
|---|---|---|
| StashDB | about 25 MB, growing to about 110 MB | female performers, most popular first |
| FansDB | about 11 MB | female performers |

---

## What's in them

For each performer, 1 to 3 faces: the profile picture, plus up to 2 scene covers where the face clearly matches that picture. Male co-stars on covers are never learned.

Each database holds:

- **Face vectors:** numbers that describe a face, made with `buffalo_l`. No images.
- **Performer details:** stash-box ID, name, disambiguation, aliases and the profile picture link, so a suggestion can show a picture and a plugin can create the performer.

When one of your performers is linked to the same StashDB or FansDB entry, or has the same name or alias and a matching face, StashNet treats them as one person and suggests your performer.

---

## How updates work

The databases are rebuilt and published every week. Each rebuild of your face gallery:

1. Reads the list of databases and their checksums.
2. Downloads a database only when its checksum differs from the version you have.
3. Checks the download against the checksum before using it.

If the download service can't be reached, StashNet keeps using the version it has.

---

## Use and removal

!!! info "Personal, non-commercial use"
    The databases are for personal, non-commercial use. The `buffalo_l` face model is licensed for non-commercial use only.

To have a performer removed, [open an issue](https://github.com/evolite/stashnet/issues) with their StashDB or FansDB ID. Removed performers are left out of every later version and never crawled again.
