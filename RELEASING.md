# Releasing

1. Push your changes to the default branch.
Before you run it, add the new version's section to `RELEASE_NOTES.md` (see the top of that file) and push.

2. Run the Release workflow: **Actions → Release → Run workflow**, and pick patch, minor or major. Or:
   `gh workflow run release.yml -R evolite/stashnet -f bump=patch`
3. It tags the next version, updates the list of known studios (`stashnet/studios.json.gz`, only what changed since the list in the repo, seconds when nothing did), bumps the version in the plugin files, commits both, publishes the release and updates the plugin index. Then `git pull --ff-only`.
   The update needs the secrets `CRAWLER_DEPLOY_KEY` and `STUDIO_SOURCES`; when it fails, the release still goes out with the list already in the repo.

Never tag or bump versions by hand.
