# Tag review

StashNet asks you about frames of one tag, and learns what you mean by it from your yes and no. Each answer makes the next frames better, and the tag's head can then find the frames you haven't looked at.

**Needs:** the [content index](content-indexing.md), with the tag on some of your scenes or markers.

**Try it:** Settings → Tools → **StashNet Tag review**. API: [`review_next`](../developers/plugin-api.md#review_next).

## Using it

1. Pick a tag from the list (the ones with the most content come first) and press **Review**. Only tags with at least 10 scenes, markers and images in the search index are offered: with less there is nothing to learn from.
2. A frame shows. Press **Y** if the tag is in it, **N** if not, **S** to skip a frame you can't judge (it won't come back), **Z** to take the last answer back.
3. StashNet learns from your answers a few at a time and asks for more frames when the ones it has run low. Leave whenever you like: answers are kept.

**Which tag?** The card at the top lists the tags StashNet is least sure of, worst first: of the items it ranks first for a tag, how many really have it. A low number means the tag is a good one to train, either because StashNet doesn't recognise it well or because many items that show it were never tagged. It only measures tags StashNet has learned (30 or more items), on a sample of your library.

The three lists choose which frames come:

| List | What it shows | Use it to |
|---|---|---|
| **Unsure** | Frames StashNet can't decide about. | Teach it fastest. |
| **Missing** | Frames that look like the tag, on items that don't have it. | Find tags you forgot. |
| **Wrong** | Items that have the tag but don't look like it. | Find tags that were put on by mistake. |

One frame comes per scene, and no two that look alike. The page shows two numbers. **Frames StashNet is unsure about** is the share of your library it can't decide on for this tag; it tends to fall as you answer, but never to 0, since some frames are hard to call. **Frames it picked that you said show the tag** is how often a frame it thought showed the tag really did (best seen on the Missing list); it tends to rise. The Unsure list asks about frames StashNet is 50/50 on, so how often it is right there says nothing about how well it does.

## How it works

Every indexed frame has a vector from the search model. For a tag, StashNet learns a *head*: a score from 0 to 1 of how much a frame looks like the tag. It learns from labels it trusts to different degrees:

1. **Your answers** count the most.
2. **Markers** with the tag count next. With 20 or more marker frames, frames of tagged scenes are left out, since most of a scene doesn't show its tags.
3. **Frames of scenes** with the tag, or without it, count a little: the tag may be somewhere else in the scene, or nobody tagged it yet.

Answers are kept in StashNet's data folder, apart from Stash and the search index, so they stay when an item is deleted or the index is built again.

## What it doesn't do (yet)

It only asks and learns; it doesn't change your tags or markers.
