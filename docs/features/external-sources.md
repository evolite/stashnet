# External Sources

External sources let StashNet suggest StashDB and FansDB performers you don't have in your Stash yet. They're ready-made face databases, updated weekly.

Each site has three databases, which you turn on separately:

- **Female:** female performers.
- **Male:** male performers.
- **Other:** trans, non-binary and intersex performers, and performers without a gender on the site.

!!! note "Male and other are new"
    The male and other databases need StashNet 0.12.0 or later. They're still being built, so they grow every week until complete.

## Prerequisites

- StashNet 0.8.0 or later.
- The site connected in Stash: **Settings → Metadata Providers**, with your StashDB or FansDB API key. StashNet only fetches a site's database while Stash can sign in to that site. It asks Stash to check the connection, so your key stays in Stash.

---

## Turning them on

1. Open **Settings → Plugins → StashNet**.
2. Turn on the databases you want, for example **Fetch external sources: StashDB (female)** and **StashDB (male)**.
3. Run **Tasks → StashNet: Update face gallery**.

The update downloads the databases of the sites Stash is connected to. If a site isn't connected, the log says so and StashNet keeps any copy it already has. Later updates check whether a new version is out and download it only then, so each database is fetched at most once a week. Turning a source off removes it.

| Source | Size when complete | Performers |
|---|---|---|
| StashDB (female) | about 110 MB (50 MB now) | about 71,000, most popular first |
| StashDB (male) | about 60 MB | about 42,000 |
| StashDB (other) | about 10 MB | about 6,000 |
| FansDB (female) | about 11 MB | about 13,000 |
| FansDB (male) | about 4 MB | about 4,000 |
| FansDB (other) | about 1 MB | about 1,100 |

---

## What's in them

For each performer, 1 to 3 faces: the profile picture, plus up to 2 scene covers where the face clearly matches that picture. Co-stars on covers are never learned.

Each database holds:

- **Face vectors:** numbers that describe a face, made with `buffalo_l`. No images.
- **Performer details:** stash-box ID, name, disambiguation, aliases and the profile picture link, so a suggestion can show a picture and a plugin can create the performer.

When one of your performers is linked to the same StashDB or FansDB entry, or has the same name or alias and a matching face, StashNet treats them as one person and suggests your performer. A Stash ID link works whichever of the site's databases holds the entry.

---

## How updates work

The databases are rebuilt and published every week. Each update of your face gallery:

1. Reads the list of databases and their checksums.
2. Downloads a database only when its checksum differs from the version you have.
3. Checks the download against the checksum before using it.

If the download service can't be reached, StashNet keeps using the version it has.

---

## Use and removal

!!! info "Personal, non-commercial use"
    The databases are for personal, non-commercial use. The `buffalo_l` face model is licensed for non-commercial use only.

To have a performer removed, [open an issue](https://github.com/evolite/stashnet/issues) with their StashDB or FansDB ID. Removed performers are left out of every later version and never crawled again.
