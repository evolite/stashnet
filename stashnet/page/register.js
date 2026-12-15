  api.register.route(PLAYGROUND, Playground);
  api.register.route(PATH, StashNetPage);

  addToolsEntries([[PATH, "StashNet"], [PLAYGROUND, "StashNet Playground"]]);
})();
