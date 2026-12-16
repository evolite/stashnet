  // Backup: back up StashNet's data to a file, and restore one into this Stash (re-keyed to its scenes, images and
  // performers, so the updates after it read only what's new).
  const BACKUP_TASK = "Back up StashNet";
  const RESTORE_TASK = "Restore StashNet";
  const when = (seconds) => new Date(seconds * 1000).toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" });
  const KINDS = [["scene", "scenes"], ["image", "images"], ["marker", "markers"], ["performer", "performers"]];
  // "1,200 scenes · 300 images": a backup's counts, or a restore's matched of totals
  const countsText = (counts, of) => KINDS.filter(([kind]) => (of || counts)[kind])
    .map(([kind, plural]) => (of ? `${number(counts[kind])} of ${number(of[kind])} ${plural}` : `${number(counts[kind])} ${plural}`))
    .join(" · ");

  const restoreTask = (backup) =>
    gql("mutation($p: ID!, $d: String, $a: Map) { runPluginTask(plugin_id: $p, description: $d, args_map: $a) }",
      { p: PLUGIN, d: RESTORE_TASK, a: { mode: "restore", backup } }).then((data) => data.runPluginTask);

  function ConfirmRestore({ backup, onCancel, onConfirm }) {
    const title = "Restore StashNet from this backup?";
    const text = `StashNet's data on this Stash is replaced by the backup from ${when(backup.created)}, matched to this Stash's `
      + "scenes, images and performers, and its settings are restored (not the ML server or Workers). "
      + "What StashNet has now is kept beside it, in a stashnet.before-restore folder.";
    React.useEffect(() => {
      if (Modal) return;
      if (window.confirm(`${title}\n\n${text}`)) onConfirm(); else onCancel();
    }, []);
    if (!Modal) return null;
    return h(Modal, { show: true, onHide: onCancel },
      h(Modal.Header, { closeButton: true }, h(Modal.Title, null, title)),
      h(Modal.Body, null, text),
      h(Modal.Footer, null,
        h(Button, { variant: "secondary", onClick: onCancel }, "Cancel"),
        h(Button, { variant: "danger", onClick: onConfirm }, "Restore")));
  }

  // the last restore: how much of the backup this Stash has
  function restoredRow(report) {
    if (!report) return null;
    return h(Row, {
      state: report.enough ? "ok" : "warn", name: "Last restore", docs: "features/backup/#restore",
      sub: report.enough
        ? `${when(report.at)} from ${report.backup}. The next updates read only what's new.`
        : `${when(report.at)}: fewer than half of the backup's scenes and images are in this Stash. Let Scan finish, then restore again from the same backup.`,
      value: countsText(report.matched, report.totals),
    });
  }

  function BackupSection({ jobs, reload }) {
    const [found, setFound] = React.useState(null);
    const [confirming, setConfirming] = React.useState(null);
    const [restoring, setRestoring] = React.useState(null);
    const toast = useToast();
    const load = () => ask({ mode: "backups" }).then(setFound, () => setFound({ backups: [] }));
    // listed again whenever a backup ends, here or from StashNet tasks
    React.useEffect(() => { if (!jobs[BACKUP_TASK]) void load(); }, [jobs[BACKUP_TASK]]);
    const done = () => Promise.all([load(), reload()]);
    const list = found?.backups || [];
    const summary = list.length ? `Last backup ${when(list[0].created)}` : found ? "No backups yet" : "Checking…";
    return h(Section, { title: "Backup", docs: "features/backup/" },
      h(Fold, { name: "Backups", state: found?.restored && !found.restored.enough ? "warn" : "ok", busy: !found, summary },
        h(Row, {
          state: list.length ? "ok" : "info", name: "Back up", docs: "features/backup/#back-up",
          sub: `StashNet's indexes, learned performers, likes and settings in one file${found ? `, in ${found.folder}` : ""}. `
            + "It holds file paths and performer names: keep it private.",
        }, h(TaskButton, { label: "Back up", job: jobs[BACKUP_TASK], run: () => runTask(BACKUP_TASK), done })),
        list.slice(0, 5).map((backup) => h(Row, {
          key: backup.backup, state: "info", name: when(backup.created),
          sub: `StashNet ${backup.version} · ${Math.max(1, Math.round(backup.size / 1e6))} MB · ${backup.backup}`,
          value: countsText(backup.counts),
        }, restoring?.backup === backup.backup
          ? h(TaskButton, { label: "Restore", job: restoring.job, run: () => restoreTask(backup.backup), done })
          : h(Button, { size: "sm", variant: "danger", disabled: !!jobs[RESTORE_TASK] || !!restoring, onClick: () => setConfirming(backup) }, "Restore"))),
        // none to restore: the button greyed out, why beside it (a disabled button shows no tooltip)
        found && !list.length && h(Row, {
          state: "info", name: "Restore", docs: "features/backup/#restore", value: "No backups found",
          sub: `To restore a backup from another Stash, copy its file into ${found.folder}, then open this page again.`,
        }, h("span", { title: "No backups found" }, h(Button, { size: "sm", variant: "danger", disabled: true }, "Restore"))),
        restoredRow(found?.restored)),
      confirming && h(ConfirmRestore, {
        backup: confirming, onCancel: () => setConfirming(null),
        onConfirm: () => {
          const backup = confirming.backup;
          setConfirming(null);
          restoreTask(backup).then((job) => setRestoring({ backup, job }), (e) => toast.error(e.message));
        },
      }));
  }
