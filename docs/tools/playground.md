# StashNet Playground

The playground runs every StashNet feature on your own library and shows the answer as pictures, as JSON and as code for your own plugin. Open it from **Settings → Tools → StashNet Playground**. The version next to the title is the one that runs.

![The Playground: health at the top, the tests, the input with a Run button, and the answer as pictures with their scores](playground.svg)

## Use it

1. Check the box at the top. It says **No issues**, or lists what's wrong with a button to [Tools → StashNet](stashnet.md).
2. Choose a test: **Identify**, **Search**, **Similar**, **Duplicates**, **For you**, **Studio** or **Text**.
3. Keep the ready-made input, or choose your own.
4. Press **Run**.

## Tests

| Test | Ready-made input | Your own input |
|---|---|---|
| **Identify** | Your newest scene, image or performer | A scene, image or performer. For a performer, their profile picture is sent. |
| **Search** | `outdoors` | Your own words. Untick **Scenes**, **Images** or **Markers** to leave them out. |
| **Similar** | Your newest scene, image or marker | A scene, image or marker. |
| **Duplicates** | Your newest scene or clip | A scene or image: its copies and cuts among clips, scenes and markers. Choose **all clips** to compare every clip. |
| **For you** | Your ratings and O-counts | |
| **Studio** | Your newest scene | A scene or image: the studio its watermark or its look suggests, how sure, and the text read ([Studios](../features/text-reading.md#studios)). |
| **Text** | Your newest scene | A scene or image: the text read in it, and the studios and performers it names. Needs **Read text in frames**. |

Duplicates can take a while, especially the first time.

To choose an input, pick a type and type a few words to search your library, or paste a Stash link. A scene link with `?t=` (seconds) tests that moment.

## The answer

| Tab | Shows |
|---|---|
| **Preview** | The results as pictures, linked to the items in Stash, with their scores. |
| **JSON** | The answer exactly as StashNet returns it. |
| **Code** | The call that made it, ready to copy into your plugin. |

Next to the tabs is how long the call took. When there is no answer, the preview names the [`problem`](../developers/plugin-api-troubleshooting.md) and what to do about it.

Each test is one mode of the [Plugin API](../developers/plugin-api.md). The **?** next to **Input** opens the test's feature page, and the one next to the tabs its mode in the Plugin API. **← StashNet** at the top goes back to [Tools → StashNet](stashnet.md).
