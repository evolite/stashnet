"""Search queries learned from your own tags, on top of the fixed CLIP model.

For each tag on enough indexed items, a logistic regression learns which pictures carry it, from the items' CLIP
vectors (each the average of its frames). The vectors are whitened first (a fixed transform learned from the
library, so every direction counts the same), which is what makes this work: it ranks items about
twice as well as the tag's name as text. What it learns folds back into one query vector and
a bias per tag, so a search for the tag ranks the index like any query, by its items' average vectors.

Saved in <data>/search/ by Update search index: learned.npy (a row per tag: the query vector, then the bias,
float32) and learned.json ({model, trained_at, stamp, tags: [{name, aliases, items}]} in row order), written last;
stamp says what they were learned from, so an update with nothing changed learns nothing again.
Numpy only.
"""
import hashlib
import json
import os
import random
import time

MIN_ITEMS = 30  # a tag on fewer indexed items, or on all but this many, keeps searching by its name
MAX_TRAIN = 50000  # items trained on at most, picked at random from a bigger library
WHITEN_EPS = 1e-2  # how far the smallest directions are lifted, as a share of the largest
L2 = 1e-3
EPOCHS = 30
BATCH = 256
RATE = 1e-3
CHOICE_EPS = 0.1  # WHITEN_EPS for train_choice
BALANCE = 0.3  # how much train_choice lifts a rare class: 0 as counted, 1 as if all were as common
VECTORS, META = "learned.npy", "learned.json"
PART = ".part"  # a file being written, renamed into place when done


def whiten(np, X, eps):
    """(mean, transform) under which unit vectors X spread alike in every direction, the smallest lifted by `eps` of
    the largest."""
    mu = X.mean(0)
    values, vecs = np.linalg.eigh(np.cov((X - mu).T))
    return mu, (vecs / np.sqrt(np.maximum(values, 0) + eps * values.max())).astype(np.float32)


def adam(np, params):
    """A step(gradients) that moves the arrays `params` in place (Adam)."""
    means, spreads, done = [np.zeros_like(p) for p in params], [np.zeros_like(p) for p in params], [0]

    def step(gradients):
        done[0] += 1
        t = done[0]
        for p, g, m, v in zip(params, gradients, means, spreads):
            m += 0.1 * (g - m)
            v += 0.001 * (g ** 2 - v)
            p[...] -= RATE * (m / (1 - 0.9 ** t)) / (np.sqrt(v / (1 - 0.999 ** t)) + 1e-8)
    return step


def train(np, X, Y, seed=0, strength=None, epochs=EPOCHS):
    """(query vectors [tags, dim], biases [tags]) from unit vectors X [items, dim] and 0/1 labels Y [items, tags]:
    sigmoid(x @ q + b) is how likely item x carries the tag, positives and negatives weighted alike. `strength`
    ([items, tags], default all 1) says how far each label is trusted: a row's weight is multiplied by it.
    `epochs` is how many times every item is gone through (a small set needs more than a library's tens of thousands)."""
    X = np.asarray(X, np.float32)
    Y = np.asarray(Y, np.float32)
    mu, P = whiten(np, X, WHITEN_EPS)
    Z = (X - mu) @ P
    rng = np.random.default_rng(seed)
    W = np.zeros((Z.shape[1], Y.shape[1]), np.float32)
    b = np.zeros(Y.shape[1], np.float32)
    share = Y.mean(0) if strength is None else (Y * strength).sum(0) / np.asarray(strength, np.float32).sum(0)
    weight = np.where(Y > 0, 0.5 / share, 0.5 / (1 - share)).astype(np.float32)
    if strength is not None:
        weight = weight * np.asarray(strength, np.float32)  # the classes are balanced as weighted, not as counted
    step = adam(np, (W, b))
    for _ in range(epochs):
        for idx in np.array_split(rng.permutation(len(Z)), max(1, len(Z) // BATCH)):
            grad = (1 / (1 + np.exp(-(Z[idx] @ W + b))) - Y[idx]) * weight[idx] / len(idx)
            step((Z[idx].T @ grad + L2 * W, grad.sum(0)))
    Q = P @ W  # (x - mu) P W + b = x Q + (b - mu Q)
    return Q.T.copy(), (b - mu @ Q).astype(np.float32)


def softmax(np, scores):
    """Each row of `scores` as probabilities that add up to 1."""
    out = np.exp(scores - scores.max(1, keepdims=True))
    return out / out.sum(1, keepdims=True)


def train_choice(np, X, y, count, seed=0, epochs=EPOCHS):
    """(query vectors [count, dim], biases [count]) from unit vectors X [items, dim] and each item's class y (0 to
    count - 1): softmax(x @ Q.T + b) is how likely x is of each class, one of them."""
    X = np.asarray(X, np.float32)
    mu, P = whiten(np, X, CHOICE_EPS)
    Z = (X - mu) @ P
    rng = np.random.default_rng(seed)
    W = np.zeros((Z.shape[1], count), np.float32)
    b = np.zeros(count, np.float32)
    seen = np.maximum(np.bincount(y, minlength=count), 1).astype(np.float32)
    weight = (seen.max() / seen)[y] ** BALANCE
    weight /= weight.mean()
    step = adam(np, (W, b))
    for _ in range(epochs):
        for idx in np.array_split(rng.permutation(len(Z)), max(1, len(Z) // BATCH)):
            grad = softmax(np, Z[idx] @ W + b)
            grad[np.arange(len(idx)), y[idx]] -= 1
            grad *= weight[idx, None] / len(idx)
            step((Z[idx].T @ grad + L2 * W, grad.sum(0)))
    Q = P @ W
    return Q.T.copy(), (b - mu @ Q).astype(np.float32)


class Sample:
    """At most `size` (item, labels) of a stream, picked uniformly at random (reservoir sampling), and how many
    items of the whole stream carry each label: what learning needs of a library too big to hold."""

    def __init__(self, size=MAX_TRAIN, seed=0):
        self.size, self.rng, self.items, self.seen, self.counts = size, random.Random(seed), [], 0, {}

    def add(self, item, labels):
        self.seen += 1
        for name in labels:
            self.counts[name] = self.counts.get(name, 0) + 1
        if len(self.items) < self.size:
            self.items.append((item, labels))
            return
        at = self.rng.randrange(self.seen)
        if at < self.size:
            self.items[at] = (item, labels)


def with_parents(items, parents, used=None):
    """items ({item: {tag names}}) with each tag's parents added, up the tree, where the parent is on an item
    itself: a kind of a tag counts as the tag (Sloppy Blowjob as Blowjob), while a category only used to sort
    tags (Acts) isn't added. Offline this raised the tags it changed (Ass 0.29-0.35 to 0.36-0.44 average
    precision) and left the rest as they were. `used`: the tags in use, when `items` is part of the library."""
    if used is None:
        used = set().union(*items.values()) if items else set()
    lineage = {}

    def up(name):
        if name not in lineage:
            lineage[name] = ancestors(name, parents, used)
        return lineage[name]

    return {item: names.union(*(up(n) for n in names)) for item, names in items.items()}


def ancestors(name, parents, used):
    """The parents of tag `name`, up the tree, that are in `used`; a parent not in `used` ends that branch."""
    found, todo = set(), [name]
    while todo:
        for parent in parents.get(todo.pop(), []):
            if parent in used and parent not in found:
                found.add(parent)
                todo.append(parent)
    return found


def learnable(labels, least=MIN_ITEMS, counts=None, total=None):
    """Tag names in `labels` (a set of names per item) on at least `least` items and missing from as many, most
    used first. With `counts` ({name: items}) and `total` (items), those of a whole library `labels` is a sample of."""
    if counts is None:
        counts, total = {}, len(labels)
        for names in labels:
            for name in names:
                counts[name] = counts.get(name, 0) + 1
    return sorted((n for n, c in counts.items() if least <= c <= total - least), key=lambda n: -counts[n])


def fit(np, X, labels, seed=0, counts=None, total=None):
    """(names, query vectors, biases, items per tag) for every learnable tag of items X with `labels`. With
    `counts` and `total` (learnable()), X and `labels` are a sample of a bigger library, which says what is learnable
    and how many items each tag is on."""
    names = learnable(labels, counts=counts, total=total)
    if not names:
        return [], np.zeros((0, X.shape[1]), np.float32), np.zeros(0, np.float32), []
    column = {n: j for j, n in enumerate(names)}
    Y = np.zeros((len(labels), len(names)), np.float32)
    for i, item_names in enumerate(labels):
        for name in item_names:
            if name in column:
                Y[i, column[name]] = 1
    counts = [int(c) for c in Y.sum(0)] if counts is None else [counts[n] for n in names]
    if len(X) > MAX_TRAIN:
        pick = np.random.default_rng(seed).choice(len(X), MAX_TRAIN, replace=False)
        X, Y = X[pick], Y[pick]
    keep = (Y.sum(0) > 0) & (Y.sum(0) < len(Y))  # a tag the (sampled) items all have, or none, teaches nothing
    names, Y, counts = [n for n, k in zip(names, keep) if k], Y[:, keep], [c for c, k in zip(counts, keep) if k]
    if not names:
        return [], np.zeros((0, X.shape[1]), np.float32), np.zeros(0, np.float32), []
    Q, bias = train(np, X, Y, seed)
    return names, Q, bias, counts


def stamp(tags, aliases, sources):
    """A digest of what the queries are learned from: the items' tags, the tags' aliases, and what the index read
    of each item (its src), so an update that changed none of them learns nothing again."""
    data = json.dumps([sorted((k, sorted(v)) for k, v in tags.items()), sorted((k, sorted(v)) for k, v in aliases.items()),
                       sorted(sources.items())], separators=(",", ":"))
    return hashlib.sha256(data.encode()).hexdigest()


def save(np, search_dir, model, names, weights, bias, counts, aliases=None, stamp=None, files=(VECTORS, META)):
    aliases, (vectors, metadata) = aliases or {}, files
    os.makedirs(search_dir, exist_ok=True)
    rows = np.concatenate([np.asarray(weights, np.float32), np.asarray(bias, np.float32)[:, None]], axis=1)
    with open(os.path.join(search_dir, vectors + PART), "wb") as f:
        np.save(f, rows)
    os.replace(os.path.join(search_dir, vectors + PART), os.path.join(search_dir, vectors))
    meta = {"model": model, "trained_at": int(time.time()), "stamp": stamp,
            "tags": [{"name": n, "aliases": list(aliases.get(n, [])), "items": c} for n, c in zip(names, counts)]}
    with open(os.path.join(search_dir, metadata + PART), "w") as f:
        json.dump(meta, f)
    os.replace(os.path.join(search_dir, metadata + PART), os.path.join(search_dir, metadata))


def key(text):
    return " ".join(str(text).lower().split())


class Learned:
    """The saved tag queries; find(text) -> (tag name, query vector, bias) when the text names a learned tag (its
    name or an alias, any case), else None."""

    def __init__(self, np, search_dir, model, files=(VECTORS, META)):
        self.by_text, self.tags, self.stamp = {}, [], None
        try:
            with open(os.path.join(search_dir, files[1])) as f:
                meta = json.load(f)
            rows = np.load(os.path.join(search_dir, files[0]))
        except (OSError, ValueError):
            return
        if meta.get("model") != model or len(rows) != len(meta.get("tags") or []):
            return
        self.tags, self.stamp = meta["tags"], meta.get("stamp")
        found = [(tag["name"], row[:-1], float(row[-1])) for row, tag in zip(rows, self.tags)]
        for entry, tag in zip(found, self.tags):
            self.by_text.update({key(a): entry for a in tag.get("aliases", [])})
        self.by_text.update({key(entry[0]): entry for entry in found})  # a name wins over another tag's alias

    def __len__(self):
        return len(self.tags)

    def find(self, text):
        return self.by_text.get(key(text))
