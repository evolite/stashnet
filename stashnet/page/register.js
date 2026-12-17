  api.register.route(PLAYGROUND, Playground);
  api.register.route(REVIEW, ReviewPage);
  api.register.route(PATH, StashNetPage);

  addToolsEntries([[PATH, "StashNet"], [PLAYGROUND, "StashNet Playground"], [REVIEW, "StashNet Tag review"]]);
})();
