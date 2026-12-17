"""Active learning for one tag, on the frame vectors of the search index: what to ask you about, and a head learned
from your answers. Numpy only (no Stash, no ML server), so it can be tested alone.

A head is a query vector and a bias, like learned.py's: sigmoid(frame @ q + b) is how likely the frame shows the
tag. It is trained on frames whose labels are trusted to different degrees (STRENGTH): your answers most, then a
marker of the tag, then a frame of a scene that carries the tag (the tag is somewhere in the scene, not
necessarily in this frame) or of one that doesn't (maybe only because nobody tagged it).

What to ask (QUEUES): the frames the head is least sure about (they teach it most), frames that look like the tag on
items that don't have it (missing tags), or frames of items that have it but don't look like it (wrong tags). One
frame per item and no two that look alike, so a batch isn't twenty copies of one thing.
"""

import learned

STRENGTH = {"answer": 3.0, "marker": 1.0, "tagged": 0.25, "untagged": 0.25}  # how far each kind of label is trusted
KINDS = ("marker", "tagged", "untagged")  # the kinds of weak label, besides an answer
QUEUES = ("uncertain", "missing", "wrong")
ALIKE = 0.92  # two frames of a batch looking this alike (cosine) are one frame too many
MARKER_ENOUGH = 20  # with this many marker frames, those of tagged scenes are left out: most of a scene doesn't show its tags
MIN_ANSWERS = 6  # a head with fewer answers than this (of either kind) is still the weakly-supervised one
MIN_STEPS = 2500  # a small set of frames is gone through until the head has had this many steps
AGREE_WINDOW = 50  # how many of the last answers the precision is counted over
UNSURE = 1.386  # a frame whose score is this near 0 (a probability of 0.2 to 0.8) is one the head is unsure about


def fit(np, X, y, strength, seed=0):
    """(query vector [dim], bias) of one tag from unit vectors X [n, dim], 0/1 labels y [n] and how far each is
    trusted (`strength` [n]); None when y has only one kind of label."""
    y = np.asarray(y, np.float32)
    if not (0 < y.sum() < len(y)):
        return None
    epochs = max(learned.EPOCHS, -(-MIN_STEPS // max(1, len(y) // learned.BATCH)))
    Q, b = learned.train(np, np.asarray(X, np.float32), y[:, None], seed, np.asarray(strength, np.float32)[:, None], epochs)
    return Q[0], float(b[0])


def logits(np, X, head):
    """The head's score of each vector of X, before the sigmoid."""
    return np.asarray(X, np.float32) @ np.asarray(head[0], np.float32) + head[1]


def probability(np, logit):
    return 1 / (1 + np.exp(-np.clip(logit, -30, 30)))


def priority(np, logit, has, queue):
    """How much each frame is worth asking about in `queue`, larger first; -inf for a frame the queue never asks.
    `has`: whether the frame's item carries the tag."""
    logit, has = np.asarray(logit, np.float32), np.asarray(has, bool)
    if queue == "uncertain":
        return -np.abs(logit)
    if queue == "missing":
        return np.where(has, -np.inf, logit)
    if queue == "wrong":
        return np.where(has, -logit, -np.inf)
    raise ValueError(f"queue takes {', '.join(QUEUES)}, not {queue!r}")


def best(np, prio, count):
    """The indexes of the `count` highest of prio (those that are not -inf), highest first."""
    prio = np.asarray(prio)
    ok = np.flatnonzero(np.isfinite(prio))
    if len(ok) > count:
        ok = ok[np.argpartition(-prio[ok], count - 1)[:count]]
    return ok[np.argsort(-prio[ok])]


def diverse(np, vectors, groups, order, count, alike=ALIKE):
    """Positions in `order` (most wanted first) kept so that no two share a group (an item) or look `alike`
    or more (cosine of unit vectors), at most `count`."""
    chosen, used = [], set()
    for i in order:
        if groups[i] in used:
            continue
        if chosen and float((vectors[chosen] @ vectors[i]).max()) >= alike:
            continue
        chosen.append(i)
        used.add(groups[i])
        if len(chosen) == count:
            break
    return chosen


def precision(answers):
    """The share of the frames the head thought showed the tag (probability 0.5 or more when they were shown) that
    you said do, over the last AGREE_WINDOW answers; None with fewer than 3 such answers. answers is [(score, yes)],
    oldest first. It is what the Missing list's answers say about the head; the Unsure list shows frames it is 50/50
    about on purpose, so they say nothing about how well it does."""
    last = [(s, yes) for s, yes in answers if s is not None][-AGREE_WINDOW:]
    said = [yes for s, yes in last if s >= 0.5]
    return round(sum(bool(y) for y in said) / len(said), 3) if len(said) >= 3 else None


def training(np, rows):
    """(X, y, strength) from rows [(vector, label 0/1, kind in STRENGTH)], leaving out frames that are not trusted
    at all; empty arrays when there are none. With MARKER_ENOUGH marker frames, tagged scenes' frames aren't trusted."""
    trust = dict(STRENGTH)
    if sum(r[2] == "marker" for r in rows) >= MARKER_ENOUGH:
        trust["tagged"] = 0.0
    rows = [r for r in rows if trust[r[2]] > 0]
    if not rows:
        return np.zeros((0, 0), np.float32), np.zeros(0, np.float32), np.zeros(0, np.float32)
    return (np.stack([r[0] for r in rows]).astype(np.float32), np.array([r[1] for r in rows], np.float32),
            np.array([trust[r[2]] for r in rows], np.float32))


def r_precision(np, score, y):
    """Of the R highest scores, where R is how many y are 1, the share that are 1: 0.4 means that of the 100
    items it ranks first for a tag, 40 really have it. None when y is all 0 or all 1."""
    y = np.asarray(y, bool)
    r = int(y.sum())
    if r == 0 or r == len(y):
        return None
    top = np.argpartition(-np.asarray(score), r - 1)[:r]
    return float(y[top].mean())
