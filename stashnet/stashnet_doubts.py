"""Tags that look wrong or missing: the scenes and images whose picture doesn't fit a tag they carry, or fits one of the
most used tags they don't carry (the find_doubts, doubts and answer_doubt modes). StashNet only says which; a caller
asks the user and changes Stash itself.

Each learned tag's head (learned.train) is trained on most of the items and scores the rest, five times over, so an
item is never judged by a head that learned from it. Kept in <data>/doubts/:
  doubts.json    {built_at, items, tags, rows: [[score, item, tag]], the least likely first,
                 missing: the same for tags an item lacks, the most likely first}
  answers.jsonl  one line per answer, appended: {t, item, tag, answer: yes|no|clear}; the last line for an item and
                 tag wins. An answered pair is never asked again
"""
import json
import os
import time

import learned
import search

import stashnet_core as core

FOLDER, DOUBTS, ANSWERS = "doubts", "doubts.json", "answers.jsonl"
BELOW = 0.5  # a tag less likely than not on its item is a doubt
MOST = 5000  # rows kept of each kind, the surest first
ABOVE = 0.5  # a tag an item lacks is suggested when it is more likely than not
COMMON = 50  # only the most used tags are suggested
FOLDS = 5
STEPS = 600  # training steps at least: with a small library's few, every score stays near 0.5
KINDS = ("scene", "image")  # a marker is its primary tag: there's nothing to take off it
CHOICES = ("yes", "no", "clear")
LISTS = {"wrong": "rows", "missing": "missing"}  # a doubts `kind` and where doubts.json keeps it


def folder(conn):
    path = os.path.join(core.data_dir(conn), FOLDER)
    os.makedirs(path, exist_ok=True)
    return path


def find_doubts(conn):
    """The find_doubts job: {items, tags, doubts, missing}."""
    np = core.np
    index = search.Index(np, core.data_dir(conn), core.CLIP_MODEL)
    if not len(index):
        raise RuntimeError("StashNet has indexed nothing yet: run Update search index first")
    stash = core.Stash(conn)
    core.log("p", 0.0)
    sample = tagged_sample(stash, index)
    labels = dict(sample.items)
    found, X = index.item_vectors(items=[tuple(key.split(":", 1)) for key in labels])
    keys = ["%s:%s" % f for f in found]
    names = learned.learnable([labels[k] for k in keys], counts=sample.counts, total=sample.seen)
    rows, missing = [], []
    if names:
        Y, P = out_of_fold(np, X, [labels[k] for k in keys], names)
        at_item, at_tag = np.nonzero((Y > 0) & (P < BELOW))
        rows = sorted([round(float(P[i, j]), 4), keys[i], names[j]] for i, j in zip(at_item, at_tag)
                      if keys[i].split(":")[0] in KINDS)
        rows = own_tags(stash, rows)[:MOST]
        missing = lacking(np, Y[:, :COMMON], P[:, :COMMON], keys, names)
    path = os.path.join(folder(conn), DOUBTS)
    with open(path + core.PART, "w") as f:
        json.dump({"built_at": int(time.time()), "items": len(keys), "tags": len(names), "rows": rows, "missing": missing}, f)
    os.replace(path + core.PART, path)
    core.log("i", f"tag doubts: {len(rows)} wrong and {len(missing)} missing on {len(keys)} items and {len(names)} tags")
    return {"items": len(keys), "tags": len(names), "doubts": len(rows), "missing": len(missing)}


def lacking(np, carried, likely, keys, names):
    """[[score, item, tag]] of the likely tags items don't carry, the most likely first. `names` are most used first,
    and carried and likely hold the first of them. A tag an item counts as having (through a kind of it) isn't missing."""
    at_item, at_tag = np.nonzero((carried == 0) & (likely >= ABOVE))
    order = np.argsort(-likely[at_item, at_tag], kind="stable")
    out = ([round(float(likely[i, j]), 4), keys[i], names[j]] for i, j in zip(at_item[order], at_tag[order]))
    return [row for row in out if row[1].split(":")[0] in KINDS][:MOST]


def tagged_sample(stash, index):
    """What Update search index learns tags from: a sample of the tagged items that are in the index."""
    np = core.np
    _, pages = stash.item_tag_pages()
    sample, codes = learned.Sample(), index.codes()
    for items in pages:
        keys = sorted(items)
        stored = np.isin(np.array([search.item_code(k) for k in keys], np.int64), codes)
        for key, indexed in zip(keys, stored):
            if indexed:
                sample.add(key, items[key])
    return sample


def out_of_fold(np, X, labels, names, seed=0):
    """(Y, P), both [items, tags]: whether each item carries each of `names`, and how likely a head that didn't learn
    from the item finds it. Where no fold could learn the tag it is NaN, so it is neither doubted nor suggested."""
    column = {n: j for j, n in enumerate(names)}
    Y = np.zeros((len(labels), len(names)), np.float32)
    for i, item_names in enumerate(labels):
        for name in item_names:
            if name in column:
                Y[i, column[name]] = 1
    P = np.full_like(Y, np.nan)
    fold = np.random.default_rng(seed).integers(0, FOLDS, len(X))
    for f in range(FOLDS):
        rest, mine = fold != f, fold == f
        seen = Y[rest].sum(0)
        keep = np.flatnonzero((seen > 0) & (seen < rest.sum()))
        if len(keep) and mine.any():
            epochs = max(learned.EPOCHS, STEPS // max(1, int(rest.sum()) // learned.BATCH))
            Q, bias = learned.train(np, X[rest], Y[rest][:, keep], seed, epochs)
            P[np.ix_(mine, keep)] = 1 / (1 + np.exp(-(X[mine] @ Q.T + bias)))
        core.log("p", (f + 1) / FOLDS)
    return Y, P


def own_tags(stash, rows):
    """`rows` without the tags an item only counts as having through one of their kinds: only a tag that is on the
    item itself can be taken off it."""
    own = {}
    for kind in KINDS:
        ids = sorted({key.split(":")[1] for _, key, _ in rows if key.startswith(kind + ":")})
        if ids:
            for page in stash.by_ids(kind, "tags { name }", ids):
                own.update({f"{kind}:{row['id']}": {t["name"] for t in row["tags"]} for row in page})
    return [row for row in rows if row[2] in own.get(row[1], ())]


def read_answers(root):
    """{(item, tag): yes|no}, the answers still standing."""
    out = {}
    try:
        with open(os.path.join(root, ANSWERS)) as f:
            for line in f:
                try:
                    entry = json.loads(line)
                    key, answer = (entry["item"], entry["tag"]), entry["answer"]
                except (ValueError, KeyError, TypeError):
                    continue
                if answer == "clear":
                    out.pop(key, None)
                else:
                    out[key] = answer
    except OSError:
        pass
    return out


def doubts(conn, args):
    """{kind?: wrong|missing, types?, limit?, offset?} -> {problem, kind, built_at, total, answered, items: [{type, id,
    tag, score}]}: the tags that look wrong (the least likely first) or missing (the most likely first) and haven't
    been answered."""
    kind = args.get("kind") or "wrong"
    if kind not in LISTS:
        raise ValueError("doubts takes kind wrong or missing")
    types = args.get("types") or KINDS
    types = [types] if isinstance(types, str) else types
    limit, offset = max(1, int(args.get("limit") or 50)), max(0, int(args.get("offset") or 0))
    root = folder(conn)
    try:
        with open(os.path.join(root, DOUBTS)) as f:
            kept = json.load(f)
        rows = kept[LISTS[kind]]  # a check from before missing tags has none
    except (OSError, ValueError, KeyError):
        return {"problem": "not_checked", "kind": kind, "built_at": None, "total": 0, "answered": 0, "items": []}
    answers = read_answers(root)
    open_rows = [(score, key, tag) for score, key, tag in rows
                 if (key, tag) not in answers and key.split(":")[0] in types]
    items = [{"type": key.split(":")[0], "id": key.split(":")[1], "tag": tag, "score": score}
             for score, key, tag in open_rows[offset:offset + limit]]
    return {"problem": None, "kind": kind, "built_at": kept["built_at"], "total": len(open_rows), "answered": len(answers),
            "items": items}


def answer_doubt(conn, args):
    """{item: {type, id}, tag, answer: yes|no|clear} -> {noted}: the tag is right (yes), wrong (no), or ask again."""
    item, tag, answer = args.get("item") or {}, str(args.get("tag") or ""), args.get("answer")
    if item.get("type") not in KINDS or not item.get("id") or not tag or answer not in CHOICES:
        raise ValueError("answer_doubt needs item {type: scene|image, id}, tag, and answer yes, no or clear")
    line = {"t": int(time.time()), "item": f"{item['type']}:{item['id']}", "tag": tag, "answer": answer}
    with open(os.path.join(folder(conn), ANSWERS), "a") as f:
        f.write(json.dumps(line, separators=(",", ":")) + "\n")
    return {"noted": True}
