# Endless Possibilities

StashNet answers questions: who is this, what looks like this, what's in the library twice. What to do with the answers is up to the plugins built on it. Each feature page lists a few ideas under **Build on it**; here are more. None of them is built yet, and each works with today's [Plugin API](plugin-api.md); many combine a few calls ([Combining calls](plugin-api.md#combining-calls)).

## Performers

- **Find unknown scenes on StashDB.** When fingerprints find nothing, [`identify`](plugin-api.md#identify) the performers, then search StashDB for their scenes of about the same length.
- **Name the people in a gallery.** `identify` a few of its images and offer whoever is in most of them for the whole gallery.

## Look-alikes

- **Reverse image search.** Paste a screenshot or GIF from anywhere: [`similar`](plugin-api.md#similar) with `image` finds the scene and the second it's from. It works when the picture is close to a frame of something in your library.
- **Self-building collections.** Group the library by look, such as pool scenes or one studio's set, into tags or galleries that grow as new content arrives.

## Search

- **Tag new items as they arrive.** After each index update, [`search`](plugin-api.md#search) your [learned tags](../features/visual-search.md#your-tags) over the new items only and offer the tags that match.
- **Alerts for saved searches.** Tell the user when new content matches a phrase they saved, such as "red dress".
- **Safe-for-work covers.** `search` each scene for a phrase such as "people talking, clothed" and offer the best frame as its cover.

## Text on screen

- **Fix scene titles.** A title card read by [`text`](plugin-api.md#text) is often the scene's real title; offer it for scenes without one.
- **Find the original.** A website address on screen says where a clip came from; search that site's scraper for it.
- **Studio sets.** Group the clips of one studio, from [`studio`](plugin-api.md#studio)'s guesses, into a gallery or tag.

## Duplicates

- **Keep copies as versions.** Instead of deleting the copies [`duplicates`](plugin-api.md#duplicates) finds, merge them into one scene as extra files, to switch between.
- **Show what you'd free up.** Add up the size of the copies in each group, biggest first.

## For You

- **Weekly digest.** What's new since last week that looks most like your favourites, from [`for_you`](plugin-api.md#for_you).

**Built one?** Let us know, on the [StashNet thread on the Stash forum](https://discourse.stashapp.cc/t/stashnet/23089) or in a [GitHub issue](https://github.com/evolite/stashnet/issues), and it will be linked here.
