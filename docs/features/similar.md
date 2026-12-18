# Similar and For You

Two ways to browse by look, from the [content index](content-indexing.md): what looks like one item, and what looks like the items you like.

## Similar

Finds markers, images and scene moments that look like the one you're watching: the same pose, angle or setting, without words.

**Needs:** the [content index](content-indexing.md). The ML server only for the frame on screen.

**Try it:** [Playground](../developers/playground.md) → **Similar**. API: [`similar`](../developers/plugin-api.md#similar).

!!! tip "Build on it"
    StashNet doesn't do these itself. A plugin could:

    - **Fill in missing tags.** For each untagged image, offer the tags its closest look-alikes share ([`similar`](../developers/plugin-api.md#similar)).
    - **Group loose images into sets.** Images that look alike, such as one photoshoot, become a gallery.
    - **Suggest tags for the frame on screen** from the tags of the items that look most like it. StashGifs does this.

### How it works

1. **The starting picture** is the item's saved pictures: a marker, image or clip as a whole, a scene at its current moment. Or send the frame on screen.
2. **Every picture in the index is compared** with it.
3. **The closest come first,** leaving out the item and the rest of its scene.

![Every still in the library is a dot, and alike pictures land close together, such as beach, pool or kitchen shots. The words "red dress on a beach" land as a dot among the beach stills, and the 5 nearest stills are the answer](../search-map.svg)

## For You

A feed of markers, images and scene moments that look like what you like. StashGifs shows it as **✨ For you**.

**Needs:** the [content index](content-indexing.md), and scenes or images you rated, or with an O-count, or anything hearted in StashGifs.

**Try it:** [Playground](../developers/playground.md) → **Similar** → **For you**. API: [`for_you`](../developers/plugin-api.md#for_you).

!!! tip "Build on it"
    StashNet doesn't do these itself. A plugin you write could:

    - **Suggest ratings.** Offer each unrated scene the rating of the rated scenes it looks most like ([`similar`](../developers/plugin-api.md#similar)).
    - **Smart playlists.** Saved [`search`](../developers/plugin-api.md#search) phrases such as "beach" or "red dress", next to the For you feed.

### How it works

1. **A sample of your favourites:** up to 100 scenes, images and markers in your top quarter of ratings, O-counted or hearted (StashGifs' heart), picked at random each call, and what you watched to the end in StashGifs, in any feed. Higher ratings, more O's and a heart are picked more often; something watched months ago counts for less.
2. **Every picture is ranked** by its closest favourite, so the feed mixes look-alikes of different favourites.
3. **Less of what you dislike:** a scene or image in your bottom tenth of ratings is a dislike. Pictures that look a lot like it come later; in your bottom twentieth, ones that look almost the same are left out. A low rating wins over the item's O's.
4. **What you know is left out:** the favourites themselves, the markers of liked scenes and hearted markers.

StashNet keeps the look of each favourite and dislike, so it still counts after you delete the item. While the item is in Stash, its rating now is what counts.

**Ratings are judged against how you rate**, not on fixed numbers, so it works for harsh and generous raters and for any rating system. With fewer than 30 ratings, 4 stars (8.0) and up is a favourite and 1 star (2.0) and down a dislike. A rating in between counts for nothing. **Forget my taste** on Tools → StashNet forgets the kept looks; ratings, O's and hearts in Stash count again from the next call.

Each call gives a new mix; send a `seed` to repeat one.

### Reversed

For you the other way round: the images and scenes you'd miss least, to review when you want to free up space. StashNet only suggests and never deletes anything.

It needs the same as For you, and gets better with a few dozen low ratings.

**Try it:** [Playground](../developers/playground.md) → **Similar** → **Reversed**. API: [`for_you` with `reverse`](../developers/plugin-api.md#in-reverse).

1. **What you rated low comes first:** your bottom tenth of ratings, the lowest twentieth before the rest.
2. **Then what looks least like anything you like,** and more like what you dislike. All your favourites are compared, not a sample, and a scene counts by the moment that looks most like one of them, so one good moment keeps it down the list.
3. **What you like is never in it:** favourites, the scenes and markers they belong to, and what you watched to the end in StashGifs. Anything you rated in between is left out too, so rating an item is how you keep it.

It's a guess from how things look. Something unusual in your library can show up only because nothing you rated looks like it, so look before you delete.
