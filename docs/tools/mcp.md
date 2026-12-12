# AI apps (MCP)

AI apps such as Claude Desktop, Claude Code, or a local model's app can use StashNet through [MCP](https://modelcontextprotocol.io): ask in your own words, and the model searches your library, finds similar items and duplicates, and says who's on screen. It only reads; it never changes your library.

What that's good for, and how to let an AI app make changes too: [Why use an AI app](ai-apps-why.md).

The server is `mcp.py` in StashNet's plugin folder. Your AI app starts it, on the Python Stash already uses. There's nothing else to install.

!!! warning "What leaves your computer"
    With a cloud model (Claude, ChatGPT), the titles, dates, studios, performers, tags and links that StashNet finds are sent to that model. With a local model (for example through Ollama), everything stays on your computer.

## Set it up

Open **Settings → Tools → StashNet** and scroll to **AI apps**.

1. Press **Turn on** next to **Allow AI apps (MCP)**. It's the same as the setting in **Settings → Plugins → StashNet**. Until it's on, an AI app only sees **status**, which says how to turn it on.
2. Choose your app (**Claude Desktop**, **Claude Code**, **Other apps** or **From another computer**) and press **Copy**. The command already has the right folder and Python for your Stash.
3. Paste it into your AI app as the row says, and restart the app.
4. Reload the page: **Connected** names the app and when it last connected.

Turning it off works at once: every call checks it.

## The command by hand

The AI apps row writes these for you.

**Stash in Docker** (container named `stash`; use yours):

```sh
docker exec -i stash python3 /root/.stash/plugins/stashnet/mcp.py
```

If the plugin is elsewhere, this finds it: `docker exec stash find / -name mcp.py -path "*stashnet*" 2>/dev/null`.

**Stash installed directly**: `python3` (on Windows, `python`) followed by the path to `mcp.py` in Stash's `plugins/stashnet` folder.

`mcp.py` finds Stash's address and API key in Stash's `config.yml` by itself. If it can't, set them:

| Option | Environment variable | Default |
|---|---|---|
| `--url` | `STASH_URL` | `host` and `port` from `config.yml`, else `http://localhost:9999` |
| `--api-key` | `STASH_API_KEY` | `api_key` from `config.yml`. Only needed when Stash has a login. |
| `--config` | `STASH_CONFIG` | `config.yml` above the plugin folder, else `~/.stash/config.yml` |

### Claude Desktop

**Settings → Developer → Edit Config** opens `claude_desktop_config.json`. Add:

```json
{
  "mcpServers": {
    "stashnet": {
      "command": "docker",
      "args": ["exec", "-i", "stash", "python3", "/root/.stash/plugins/stashnet/mcp.py"]
    }
  }
}
```

### Claude Code

```sh
claude mcp add stashnet -- docker exec -i stash python3 /root/.stash/plugins/stashnet/mcp.py
```

### Other apps

Any app that runs MCP servers over stdio: give it the command above.

### Stash on another computer

When Stash runs on a server (a VPS, a NAS), the AI app's computer runs the same command over SSH. Your SSH login is the only access needed; no port is opened:

```sh
ssh you@your-server docker exec -i stash python3 /root/.stash/plugins/stashnet/mcp.py
```

Use an SSH key, so the AI app isn't asked for a password.

## Tools

| Tool | Plugin API | Ask for example |
|---|---|---|
| **search_library** | [`search`](../developers/plugin-api.md#search) | "Find scenes on a beach at sunset." |
| **find_similar** | [`similar`](../developers/plugin-api.md#similar) | "More like scene 123 at 5:12." |
| **who_is_this** | [`identify`](../developers/plugin-api.md#identify) | "Who's in this scene?" with a Stash link |
| **recommend** | [`for_you`](../developers/plugin-api.md#for_you) | "What should I watch next?" |
| **find_duplicates** | [`duplicates`](../developers/plugin-api.md#duplicates) | "Do I have a longer version of image 45?" |
| **status** | [`health`](../developers/plugin-api.md#health) | "Is StashNet working?" |

Items can be given as a Stash link (`http://localhost:9999/scenes/123?t=312`) or as `scene:123@312`, `image:45` or `marker:7`. Answers name items the same way, each with its title, date, studio, performers, tags and a link to the right second, so the model can pass them on to the next tool.

Each tool returns 20 results unless the AI app asks for more; there's no upper limit, so it can go through the whole library when a task needs it. Each result is a line the model has to read, so very large answers cost time and, with a cloud model, money.

The tools appear only when this StashNet has the mode behind them. Problems come back as a sentence the model can tell you, the same ones as in [Problems and errors](../developers/plugin-api-troubleshooting.md).

## Phone and web apps

Phone and web apps run on their maker's servers and can't start `mcp.py` on your computer: they need an address on the internet to connect to. That isn't supported yet. Use a desktop app, with SSH if Stash runs on a server.
