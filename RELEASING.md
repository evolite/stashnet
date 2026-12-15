# Releasing

1. Push your changes to the default branch.
2. Run the Release workflow: **Actions → Release → Run workflow**, and pick patch, minor or major. Or:
   `gh workflow run release.yml -R evolite/stashnet -f bump=patch`
3. It tags the next version, crawls the list of known studios again (`stashnet/studios.json.gz`), bumps the version in the plugin files, commits both, publishes the release and updates the plugin index. Then `git pull --ff-only`.
   When the crawl fails (secrets `CRAWLER_DEPLOY_KEY` and `STUDIO_SOURCES`), the release still goes out with the list already in the repo.

Never tag or bump versions by hand.
