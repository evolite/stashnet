# face-crawler

Side project for [StashGifs](https://github.com/evolite/stashgifs)' AI performer suggestions: it slowly learns the
faces of every **female performer on StashDB and FansDB**, so StashGifs can suggest performers you don't have yet.

For each performer, most popular first, it learns:
- **her profile photo**;
- **up to 2 scene covers**, kept only when the cover face matches her profile face better than every other face on that cover. Male co-stars are never learned.

The faces go into the StashGifs face database under `stashgifs-faces/external/<site>/`. StashGifs reads them directly. Performers you already have in Stash are linked through `links.json`, refreshed hourly, so their faces improve your own performers instead of showing up twice.

## Requirements
- An Immich machine-learning container reachable from this machine (default `http://127.0.0.1:3003`).
- Stash's `config.yml` with API keys for the sites under *Stash-box endpoints*. Stash's own `api_key` is used to read your performers' links.
- Python 3.12+.

## Run
```sh
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
.venv/bin/python crawler.py run      # runs until stopped; resumes where it left off
.venv/bin/python crawler.py status   # progress per site
```

| Env | Default | |
|---|---|---|
| `STASH_CONFIG` | `~/Services/containers/data/stash/config.yml` | stash-box endpoints, keys, Stash API key |
| `STASH_URL` | `http://localhost:9999` | for linking to your performers |
| `FACE_ML_URL` | `http://127.0.0.1:3003` | Immich ML |
| `FACE_DB` | `~/Services/containers/data/stash/stashgifs-faces` | StashGifs face database |
| `SITES` | `stashdb.org,fansdb.cc` | hosts to crawl (others in config.yml are ignored) |
| `RPS` | `1` | requests per second per site (API calls and images together) |
| `COVERS` | `2` | scene covers per performer |
| `GENDER` | `FEMALE` | stash-box gender filter |
| `FACE_MODEL` | `buffalo_l` | must match StashGifs |

## Being polite
- Each site gets at most `RPS` requests per second, counting API calls and image downloads together. The crawler also stays under Stash's `maxrequestsperminute` for that site if it's set.
- It honours 429 and `Retry-After`, and backs off on errors.
- Images are fetched at a reduced size where the site supports it (`?size=`).
- The API key is only sent to the site's GraphQL endpoint.

At 1 request/s, StashDB (about 71k performers) takes roughly 3 days and FansDB (about 13k) about half a day. The most popular performers are done in the first hours. After a full pass, it checks once a day for new performers.

## Test
```sh
.venv/bin/python tests/test_crawler.py
```
