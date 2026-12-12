# External Sources

Suggests StashDB and FansDB performers who aren't in your Stash yet, from face databases updated weekly.

**Needs:** the site under **Settings → Metadata Providers**, with your API key.

**Try it:** [Playground](../using/playground.md) → **Identify**: people from external sources show without a link to Stash.

## Turn them on

1. **Settings → Plugins → StashNet:** turn on **Fetch external sources: StashDB (female)**, **FansDB (female)**, or both.
2. Run **Update faces**.

| Source | Size |
|---|---|
| StashDB (female) | about 25 MB, growing to about 110 MB |
| FansDB (female) | about 11 MB |

Each update downloads a database only when it has changed. **Auto-update every N hours** keeps them current.

## What's in them

1 to 3 face vectors per performer (no images), with their stash-box ID, name, aliases and picture link. When one of your performers is the same person, StashNet suggests yours.

!!! info "Personal, non-commercial use"
    The databases and the `buffalo_l` face model are for personal, non-commercial use.

To have a performer removed, [open an issue](https://github.com/evolite/stashnet/issues) with their StashDB or FansDB ID.
