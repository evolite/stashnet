# Releasing

1. Push your changes to the default branch.
2. Run the Release workflow: **Actions → Release → Run workflow**, and pick patch, minor or major. Or:
   `gh workflow run release.yml -R evolite/stashnet -f bump=patch`
3. It tags the next version, takes the latest list of known studios from the `studio-list` branch (`stashnet/studios.json.gz`, pushed there every week by the crawler), bumps the version in the plugin files, commits both, publishes the release and updates the plugin index. Then `git pull --ff-only`.
   A list that's missing or doesn't read leaves the one already in the repo; the release still goes out.

Never tag or bump versions by hand.
