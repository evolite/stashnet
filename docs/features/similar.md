# Similar

Finds markers, images and scene moments that look like the one you're watching: the same pose, angle or setting, without words.

**Needs:** the [content index](content-indexing.md). Immich ML only for the frame on screen.

**Try it:** [StashNet Playground](../tools/playground.md) → **Similar**. API: [`similar`](../developers/plugin-api.md#similar).

!!! tip "Build on it"
    StashNet doesn't do these by itself, but a plugin you write could:

    - Fill in tags library-wide: give untagged images the tags of their closest look-alikes.
    - Group loose images into sets, such as one photoshoot, by how alike they look.
    - Suggest tags for the frame on screen: those of the items that look most like it. StashGifs does this.

## How it works

1. **The starting picture** is the item's saved pictures: a marker, image or clip as a whole, a scene at its current moment. Or send the frame on screen.
2. **Every picture in the index is compared** with it.
3. **The closest come first,** leaving out the item and the rest of its scene.
