"""The ML server (Immich ML, or stashnet-ml): faces, search vectors and text read from a picture, and whether it
answers.
"""

import json
import struct
import threading
import urllib.request
import uuid
import zlib

import stashnet_core as core
import stashnet_frames


# The search index build decodes on the CPU and embeds on Immich ML's GPU; with 3 workers both sat half idle, so
# it reads WORKERS items at once. Immich ML takes one picture per request, and 4 at once already reach its
# throughput, so more are held back (leaving room for identify and search calls during a build).
ML_SEARCH_SLOTS = threading.Semaphore(core.env("SEARCH_ML_REQUESTS", "4", int))
MIN_FACE_SCORE = core.env("FACE_MIN_SCORE", "0.7")
# Text in frames (the studio mode, stashnet_text.py): PaddleOCR's PP-OCRv5 mobile, which Immich ML downloads by default and
# stashnet-ml serves too, with the options measured in #29
OCR_MODEL = "PP-OCRv5_mobile"
OCR_ENTRIES = {"ocr": {"detection": {"modelName": OCR_MODEL, "options": {"maxResolution": 736, "minScore": 0.5}},
                       "recognition": {"modelName": OCR_MODEL, "options": {"minScore": 0.8}}}}


def ml_predict(entries, image_bytes=None, text=None):
    """One Immich ML /predict call, with an image or a text; returns its JSON."""
    if image_bytes is not None:
        image_bytes = stashnet_frames.as_picture(image_bytes)
    boundary = uuid.uuid4().hex
    part = f'--{boundary}\r\nContent-Disposition: form-data; name='
    body = f'{part}"entries"\r\n\r\n{json.dumps(entries)}\r\n'.encode()
    if image_bytes is not None:
        body += (f'{part}"image"; filename="frame.jpg"\r\nContent-Type: application/octet-stream\r\n\r\n'.encode()
                 + image_bytes + b"\r\n")
    if text is not None:
        body += f'{part}"text"\r\n\r\n'.encode() + text.encode() + b"\r\n"
    body += f"--{boundary}--\r\n".encode()
    req = urllib.request.Request(
        f"{core.ML_URL}/predict", data=body, headers={"Content-Type": f"multipart/form-data; boundary={boundary}"}
    )
    with core.urlopen(req, timeout=120) as resp:
        return json.load(resp)


def as_vector(value):
    """Immich ML sends embeddings as a JSON string of floats (or a list); returns a unit numpy vector."""
    return core.unit(core.np.asarray(json.loads(value) if isinstance(value, str) else value, core.np.float32))


def ml_image_vector(image_bytes):
    return as_vector(ml_predict({"clip": {"visual": {"modelName": core.CLIP_MODEL}}}, image_bytes=image_bytes)["clip"])


def ml_text(image_bytes):
    """The text OCR reads in a picture, in reading order: [str]."""
    found = ml_predict(OCR_ENTRIES, image_bytes=image_bytes).get("ocr") or {}
    return [t for t in found.get("text") or [] if str(t).strip()]


def ml_text_boxes(image_bytes):
    """The text OCR reads in a picture with where it is: [(text, [x1, y1, x2, y2] as shares of the width and
    height)], in reading order. Immich ML gives each line's four corners, x and y, one line after another."""
    found = ml_predict(OCR_ENTRIES, image_bytes=image_bytes).get("ocr") or {}
    corners = found.get("box") or []
    out = []
    for k, line in enumerate(found.get("text") or []):
        quad = corners[8 * k:8 * k + 8]
        if str(line).strip() and len(quad) == 8:
            xs, ys = quad[0::2], quad[1::2]
            out.append((str(line), [round(min(xs), 4), round(min(ys), 4), round(max(xs), 4), round(max(ys), 4)]))
    return out


def ml_faces(image_bytes, min_score=MIN_FACE_SCORE):
    """Returns [(box, unit embedding)] from Immich ML, highest-confidence face first."""
    entries = {
        "facial-recognition": {
            "detection": {"modelName": core.MODEL, "options": {"minScore": min_score}},
            "recognition": {"modelName": core.MODEL},
        }
    }
    faces = ml_predict(entries, image_bytes=image_bytes).get("facial-recognition") or []
    out = []
    for face in sorted(faces, key=lambda f: f.get("score", 0), reverse=True):
        emb = as_vector(face["embedding"])
        b = face["boundingBox"]
        area = (b["x2"] - b["x1"]) * (b["y2"] - b["y1"])
        box = [round(b["x1"]), round(b["y1"]), round(b["x2"]), round(b["y2"]), area, face.get("score", 0)]
        out.append((box, emb))
    return out


def ml_reachable(url=None):
    try:
        with core.urlopen(f"{(url or core.ML_URL).rstrip('/')}/ping", timeout=5) as resp:
            return resp.status == 200
    except Exception:
        return False


def blank_picture(side=64):
    """A grey PNG, to ask Immich ML for an answer."""
    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))

    rows = (b"\x00" + b"\x80" * side) * side
    return (stashnet_frames.PNG_SIGNATURE + chunk(b"IHDR", struct.pack(">IIBBBBB", side, side, 8, 0, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(rows)) + chunk(b"IEND", b""))
