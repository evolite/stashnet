# Studios

Which studio made a scene or clip: the studio its watermark names, else the studio most of the scenes that look like it share. StashNet suggests; it changes nothing in Stash.

**Needs:** the [content index](content-indexing.md). With [Text on Screen](text-on-screen.md) on, watermarks too; without it, the look alone guesses.

**Try it:** [StashNet Playground](../tools/playground.md) → **Studio**. API: [`studio`](../developers/plugin-api.md#studio).

!!! tip "Build on it"
    StashNet doesn't do these by itself, but a plugin you write could:

    - **Fill in missing studios.** Apply the sure guesses of [`studio`](../developers/plugin-api.md#studio), and show the rest for a click.
    - **Group a studio's look.** Offer a studio's scenes as a smart filter, and the scenes without a studio that look like them.
    - **Check new scrapes.** When a scraper sets a studio, compare it with the one on screen.

## How it works

1. **The watermark:** with [Text on Screen](text-on-screen.md), the text read in the item is matched to every studio's name, aliases and website. A host such as OnlyFans or RedGifs never counts as a studio, and a studio named after one counts as no studio.
2. **The look:** the studios of the 25 scenes (or images) that look most alike, from the search index. Hosts don't count, and the share is of the neighbours that have a studio.
3. **The guess:** a watermark wins and is sure. Without one, the look's studio is sure when more than half the neighbours share it; below that, its share says how much to trust it.

`which: 'missing'` lists the items without a studio (or with a host as studio) that have a guess, and `which: 'differs'` the items whose watermark names another studio than the one in Stash, its parent and children aside.

## Accuracy

Measured on a real library (60 scenes with a known studio, at most 2 per studio; [issue #29](https://github.com/evolite/stashnet/issues/29)):

| From | Right | Wrong | Nothing |
|---|---|---|---|
| The middle frame | 32 | 0 | 28 |
| **Five frames averaged** | **39** | **0** | **21** |
| Five frames, one by one | 41 | 0 | 19 |

Adding the look where no watermark was read: **50 of 60 right**. The look alone was right in 30 of 60, but in 9 of 9 where over half the neighbours shared a studio, so without Text on Screen, trust only the sure guesses.

Most misses are watermarks that don't match a studio's name: words split in two, short names, a network's logo, or only an OnlyFans handle.

**Speed:** a `studio` call reads nothing; for a whole library it takes a few seconds, mostly comparing each item with its look-alikes.
