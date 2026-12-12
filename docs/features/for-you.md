# For You

A feed of markers, images and scene moments that look like what you like. StashGifs shows it as **✨ For you**.

**Needs:** the [content index](content-indexing.md), and scenes or images rated above 60 or with an O-count.

**Try it:** [StashNet Playground](../tools/playground.md) → **For you**. API: [`for_you`](../developers/plugin-api.md#for_you).

## How it works

1. **A sample of your favourites:** up to 100 rated or O-counted scenes and images, picked at random each call. Higher ratings and more O's are picked more often.
2. **Every picture is ranked** by its closest favourite, so the feed mixes look-alikes of different favourites.
3. **What you know is left out:** the favourites themselves and the markers of liked scenes.

Each call gives a new mix; send a `seed` to repeat one.

!!! tip "Build on it"
    StashNet only gives the answers. To use them like this, build it into your own plugin:

    - A "For you" row on Stash's home page.
    - A daily mix: the same `seed` all day, a new one tomorrow.
