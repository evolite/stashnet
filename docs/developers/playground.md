# StashNet Playground

The playground runs every StashNet feature on your own library and shows the answer as pictures, JSON and code for your own plugin. Open it from **Settings → Tools → StashNet Playground**. The version next to the title is the one that runs.

![The Playground: health at the top, the tests, the input with a Run button, and the answer as pictures with their scores](playground.svg)

## Use it

1. Check the box at the top. It says **No issues**, or lists what's wrong with a button to [the StashNet page](../features/stashnet-page.md).
2. Choose a test: **Identify**, **Lookalikes**, **Facts**, **Search**, **Similar**, **Duplicates**, **For you**, **For you, reversed**, **Studio**, **Text** or **Unmatched**.
3. Keep the ready-made input, or choose your own.
4. Press **Run**.

## Tests

| Test | Ready-made input | Your own input |
|---|---|---|
| **Identify** | Your newest scene, image or performer | A scene, image or performer. For a performer, their profile picture is sent. A handle read on screen shows next to the performer it names. |
| **Lookalikes** | Your newest performer | A performer, scene or image: who looks most like them, in your library and in your performer indexes. |
| **Facts** | Your newest performer | A performer: what is known of them, with their breast size guessed where Stash has no measurements. |
| **Search** | `outdoors` | Your own words. Untick **Scenes**, **Images** or **Markers** to leave them out. |
| **Similar** | Your newest scene, image or marker | A scene, image or marker. |
| **Duplicates** | Your newest scene or clip | A scene or image: its copies and cuts among clips, scenes and markers. Choose **all clips** to compare every clip. |
| **For you** | Your ratings, O-counts and StashGifs hearts | |
| **For you, reversed** | The same: what you'd miss least, to review for deletion | |
| **Studio** | Your newest scene | A scene or image: the studio its watermark or its look suggests, how sure, the handles and links read, and the text read ([Studios](../features/text-reading.md#studios)). |
| **Text** | Your newest scene | A scene or image: the text read in it, the studios and performers it names, its handles and links (profiles, subreddits, studio sites), and whether it's a cam recording. Needs **Text reading**. |
| **Unmatched** | The text read in your library: text in many items that names no studio, performer or site, most items first, with examples. Needs **Text reading**. | |

To choose an input, pick a type and type a few words to search your library, or paste a Stash link. A scene link with `?t=` (seconds) tests that moment.

## The answer

| Tab | Shows |
|---|---|
| **Preview** | The results as pictures, linked to the items in Stash, with their scores. |
| **JSON** | The answer exactly as StashNet returns it. |
| **Code** | The call that made it, ready to copy into your plugin. |

Next to the tabs is how long the call took. When there is no answer, the preview names the [`problem`](plugin-api-troubleshooting.md) and what to do about it.

Each test is one mode of the [Plugin API](plugin-api.md). The **?** next to **Input** opens the test's feature page; the one next to the tabs opens its mode in the Plugin API. **← StashNet** goes back to [the StashNet page](../features/stashnet-page.md).
