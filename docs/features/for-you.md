# For You

A feed of markers, images and scene moments that look like what you like. StashGifs shows it as **✨ For you**.

**Needs:** the [content index](content-indexing.md), and scenes or images rated above 60 or with an O-count.

**Try it:** [StashNet Playground](../tools/playground.md) → **For you**. API: [`for_you`](../developers/plugin-api.md#for_you).

!!! tip "Build on it"
    StashNet doesn't do these by itself, but a plugin you write could:

    - **Suggest ratings.** Offer each unrated scene the rating of the rated scenes it looks most like ([`similar`](../developers/plugin-api.md#similar)).
    - **Smart playlists.** Saved [`search`](../developers/plugin-api.md#search) phrases such as "beach" or "red dress", next to the For you feed.

    More ideas: [Endless Possibilities](../developers/ideas.md).

## How it works

1. **A sample of your favourites:** up to 100 rated or O-counted scenes and images, picked at random each call. Higher ratings and more O's are picked more often.
2. **Every picture is ranked** by its closest favourite, so the feed mixes look-alikes of different favourites.
3. **What you know is left out:** the favourites themselves and the markers of liked scenes.

Each call gives a new mix; send a `seed` to repeat one.
