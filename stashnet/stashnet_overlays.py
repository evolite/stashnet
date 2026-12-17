"""The overlays mode: the text on screen in one video, where it is and from when to when (an on-screen ad, a
watermark, a handle), for a tool that covers it. Read fresh from the file, not from the text Read text stored:
that keeps no places, and it averages frames, which blurs text that shows only for a moment.
"""

import collections

import stashnet_core as core
import stashnet_text as text
import stashnet_frames
import stashnet_ml
import stashnet_reading
import stashnet_identify


EVERY = 1.0  # seconds between the frames read
MIN_EVERY = 0.25
MAX_FRAMES = 600  # a longer video is read further apart: ~1 s of OCR a frame
MIN_FRAMES = 20  # a short clip is read more often than every EVERY s (MIN_EVERY at most): 3 frames missed half its text
GAP = 5  # an overlay OCR misses in up to this many frames in a row is still the same one
SAME_PLACE = 0.3  # how much two boxes must overlap (intersection over union) to be the same overlay


def overlays(conn, args):
    """{item, every?} -> {problem, duration, every, frames, items: [{text, box, start, end, seen}]}."""
    item = stashnet_reading.item_arg(args, "overlays")
    if item is None:
        raise ValueError("overlays needs an item: {type: scene|image, id} or its Stash link")
    asked = float(args["every"]) if args.get("every") is not None else None
    every = EVERY if asked is None else asked
    if every < MIN_EVERY:
        raise ValueError(f"every is {MIN_EVERY} seconds or more, not {every}")
    if not core.READ_TEXT:
        return {"problem": "ocr_off", "duration": None, "every": every, "frames": 0, "items": []}
    file = stashnet_identify.item_file(core.Stash(conn), item)
    if not file.get("path"):
        raise ValueError(f"Stash has no file for {item['type']} {item['id']}")
    duration = file.get("duration")
    if not duration:  # a still image: one picture, on screen all the time
        lines = stashnet_ml.ml_text_boxes(stashnet_frames.extract_frame(file["path"], None))
        found = [{"text": line, "box": box, "start": 0, "end": 0, "seen": 1} for line, box in lines]
        return {"problem": None, "duration": None, "every": None, "frames": 1, "items": found}
    if asked is None:
        every = min(every, max(MIN_EVERY, duration / MIN_FRAMES))
    every = max(every, duration / MAX_FRAMES)
    count = max(1, int(duration / every))
    times = [round(every * (k + 0.5), 2) for k in range(count)]
    frames = stashnet_frames.extract_frames(file["path"], times, 0, duration, keyframes=duration > 120,
                                             scale=stashnet_frames.FACE_SCALE)
    readings = read_frames(frames)
    return {"problem": None, "duration": round(duration, 2), "every": round(every, 2), "frames": len(frames),
            "items": tracks(readings, every, duration)}


def read_frames(frames):
    """[(second, [(text, box)])] of [(second, jpeg)], several frames at once."""
    def read(frame):
        with stashnet_ml.ML_SEARCH_SLOTS:
            return frame[0], stashnet_ml.ml_text_boxes(frame[1])
    with core.ThreadPoolExecutor(core.WORKERS) as pool:
        return sorted(pool.map(read, frames), key=lambda r: r[0])


def overlap(a, b):
    """Intersection over union of two [x1, y1, x2, y2] boxes."""
    w = min(a[2], b[2]) - max(a[0], b[0])
    h = min(a[3], b[3]) - max(a[1], b[1])
    if w <= 0 or h <= 0:
        return 0.0
    both = w * h
    return both / ((a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - both)


def tracks(readings, every, duration):
    """The overlays in `readings`: a line read again in about the same place within GAP frames is the same overlay.
    Its box takes in every place it was read (a moving banner's whole path), its text is the reading seen most,
    and it runs from half a frame before it was first read to half a frame after the last, or to the end when the
    last frame read has it."""
    final = readings[-1][0] if readings else 0
    found = []
    for at, lines in readings:
        for line, box in lines:
            key = text.normalise(line)
            if not key:  # emoji and punctuation: OCR's guesses at a picture, not text
                continue
            near = [t for t in found if at - t["last"] <= GAP * every + 1e-6
                    and (overlap(box, t["at"]) >= SAME_PLACE or key == t["key"])]
            if near:
                t = max(near, key=lambda t, box=box: overlap(box, t["at"]))
                t["box"] = [min(t["box"][0], box[0]), min(t["box"][1], box[1]),
                            max(t["box"][2], box[2]), max(t["box"][3], box[3])]
                t["at"], t["last"], t["seen"] = box, at, t["seen"] + 1
                t["texts"][line] += 1
            else:
                found.append({"key": key, "box": list(box), "at": box, "first": at, "last": at, "seen": 1,
                              "texts": collections.Counter([line])})
    return [{"text": t["texts"].most_common(1)[0][0], "box": t["box"],
             "start": round(max(0.0, t["first"] - every / 2), 2),
             "end": round(duration if t["last"] >= final else min(duration, t["last"] + every / 2), 2),
             "seen": t["seen"]} for t in sorted(found, key=lambda t: (t["first"], t["box"][1]))]
