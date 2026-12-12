# Why use an AI app

StashNet already sees what's in your library and matches it. An AI app adds the steps and the judgment around that: it turns one request into several calls, checks the doubtful results, and explains what it did. With Stash's API key as well, it can make the changes for you.

For a single quick search, the [Playground](playground.md) or [StashGifs](https://github.com/evolite/stashgifs) is still faster: you see pictures at once.

## What it adds

**Requests that combine things.** "Like the scene I watched last night, with Ann, under 20 minutes, not tagged outdoors." That's StashNet's **find_similar** plus Stash's own filters on performers, length, tags and play history. Neither StashNet nor Stash's filters do all of that in one go.

**Checking the doubtful results.** Visual search scores how much a picture looks like your words, and the edges are fuzzy: glasses and sunglasses, "wearing glasses" and "glasses on a table". It also handles "no glasses", counting, and actions that happen over time badly. An AI app that can see pictures can look at the results near the cut-off and decide.

**Decisions, with reasons.** "Which of these duplicates should I keep?" means weighing resolution, length, ratings, tags and markers, then saying why.

**Going through many items.** "Who's in the scenes that have no performers yet?" asks **who_is_this** for each one and lists the likely names. "What does For You keep suggesting, and why?"

## Two ways to set it up

| | Reads | Changes the library | Needs |
|---|---|---|---|
| **StashNet only** | StashNet's answers, with titles, performers and tags | No | [AI apps (MCP)](mcp.md) turned on |
| **StashNet and Stash's API** | Everything in Stash | Yes: tags, performers, markers, ratings, anything Stash's API can do | An AI app that can call web APIs, and Stash's API key |

**StashNet only** is the safe default: the app can look, never touch. It's enough for questions, searches and advice.

**With Stash's API key**, an AI app that can run commands or call web APIs (such as Claude Code) uses StashNet to find things and Stash's API to change them. Find the key in **Settings → Security → API Key**.

!!! danger "The API key can do anything you can"
    Stash's API key isn't limited to tagging. With it, an AI app can also change settings, run tasks, and delete scenes **and their files from disk**. Before you hand it over:

    - **Back up** first: **Settings → Tasks → Backup**.
    - **Say what it may do**: "Only add tags. Don't delete or remove anything."
    - **Ask for the plan first**: what it will change, how many items, and a few examples, before it changes anything.
    - **Try a few items** before the whole library.
    - Prefer an app that asks before each command.

## Example: tag every scene with glasses

You ask: *"Tag every scene where someone wears glasses with Glasses. Show me the plan first."*

What a careful AI app does:

1. **Find:** StashNet's [`search`](../developers/plugin-api.md#search) for "wearing glasses", scenes only, with a high `limit` (say 2000), so it gets everything with a score, not just the best 20.
2. **Pick the cut-off:** look at the results around where the scores drop, with pictures, and choose the score below which they stop being right.
3. **Check:** look at the doubtful ones near the cut-off and drop sunglasses and glasses that nobody is wearing.
4. **Show the plan:** "212 scenes. Here are 10 of them, and 5 I left out. OK?"
5. **Change:** after your yes, one call to Stash's API adds the tag and leaves every other tag as it is:

    ```graphql
    mutation {
      bulkSceneUpdate(input: {ids: ["12", "34"], tag_ids: {ids: ["7"], mode: ADD}}) { id }
    }
    ```

Visual search finds a scene by its best-matching moment, so a scene where glasses appear for a few seconds counts too. Say so if you only want scenes where they're worn throughout.

## What leaves your computer

With a cloud model (Claude, ChatGPT), whatever the app looks at is sent to that model: titles, performers, tags, and pictures when it checks results. With a local model, everything stays on your computer. See [AI apps (MCP)](mcp.md).
