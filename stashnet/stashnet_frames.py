"""Frames and pictures: reading a file (also one inside a ZIP) with ffmpeg, the pictures of an item the search index
reads (sprite tiles, frames spread over a clip or marker), pictures in a form Immich ML can open, and the frames text
is read from.
"""

import contextlib
import os
import re
import shutil
import struct
import subprocess
import tempfile
import zipfile
import zlib

import stashnet_core as core


PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
ONE_FRAME = ("-frames:v", "1")
# The model sees 384 px, so frames for search are decoded with their short side at most SEARCH_SIDE (faces need
# more: FACE_SCALE). Measured on a 1080p file: ~15% less ffmpeg CPU and faster Immich ML calls than 1280 px.
SEARCH_SIDE = 448
SEARCH_SCALE = (f"scale='if(gt(iw,ih),-2,min({SEARCH_SIDE},iw))':'if(gt(iw,ih),min({SEARCH_SIDE},ih),-2)'"
                ":flags=bilinear")
FACE_SCALE = "scale='min(1280,iw)':-2"
# A clip or a short stretch of a scene is decoded by one ffmpeg run (its keyframes, keeping the ones needed): about
# 3x less CPU than a run per frame for clips, 1.5x for 20 s of a scene. Past these lengths, decoding every keyframe
# costs more than seeking to each frame: scenes are larger files (53 s of one took 2.7 s, seeking 1.0 s).
ONE_RUN_UPTO = {"clip": 120, "scene": 30}
TEXT_FRAMES = (0.03, 0.25, 0.5, 0.75, 0.97)  # where a video is read: averaged into one picture, else one by one


def zip_member(path):
    """(archive, name in it) when `path` names a file inside a ZIP the way Stash does (the archive's path, then the
    file's path in it), that is when a folder of it is a file; else None."""
    archive = path
    while os.path.dirname(archive) != archive:
        archive = os.path.dirname(archive)
        if os.path.isfile(archive):  # read as a ZIP: one that isn't (or is damaged) fails with the reason
            return archive, os.path.relpath(path, archive).replace(os.sep, "/")
    return None


def file_exists(path):
    """Whether `path` is on disk, or names a file in a ZIP that is (the ZIP isn't opened)."""
    return os.path.exists(path) or zip_member(path) is not None


# What Stash may have decoded a ZIP's file names with. Names not marked UTF-8 are bytes in some local character set
# (Shift-JIS, GBK, Big5 from Japanese and Chinese Windows); Stash guesses it from all the archive's names and names
# the files by what that gives, a wrong guess included. Python reads such a name as CP437, so its bytes are known.
ZIP_NAME_ENCODINGS = ("utf-8", "cp932", "shift_jis", "euc_jp", "iso2022_jp", "gb18030", "gbk", "big5", "cp950",
                      "big5hkscs", "euc_kr", "cp949", "cp1250", "cp1251", "cp1252", "cp1253", "cp1254", "cp1255",
                      "cp1256", "iso8859_2", "iso8859_5", "iso8859_7", "iso8859_8", "iso8859_9", "koi8_r")


def zip_entry(archive, name, path):
    """The member of `archive` that Stash calls `name`: the one with that name, else the one whose name's bytes
    decode to it in one of ZIP_NAME_ENCODINGS (as Stash's decoder does, unknown bytes as U+FFFD)."""
    try:
        return archive.getinfo(name)
    except KeyError:
        pass
    for info in archive.infolist():
        raw = info.filename.encode("utf-8" if info.flag_bits & 0x800 else "cp437")
        if any(raw.decode(encoding, errors="replace") == name for encoding in ZIP_NAME_ENCODINGS):
            return info
    raise Unreadable(f"File is missing: {path}"[:200])


@contextlib.contextmanager
def on_disk(path):
    """`path` as a file ffmpeg can open: itself, or a file inside a ZIP copied out to a temporary file."""
    member = None if os.path.exists(path) else zip_member(path)
    if member is None:
        yield path
        return
    # closed before ffmpeg opens it: Windows doesn't let another program open a temporary file that is still open
    f = tempfile.NamedTemporaryFile(suffix=os.path.splitext(path)[1], delete=False)
    try:
        with f:
            try:
                with zipfile.ZipFile(member[0]) as archive, archive.open(zip_entry(archive, member[1], path)) as src:
                    shutil.copyfileobj(src, f)
            except Unreadable:
                raise
            except (zipfile.BadZipFile, RuntimeError, OSError, EOFError, zlib.error) as e:  # NotImplementedError is a RuntimeError
                # a damaged archive, a compression method or encryption Python can't read: reported, not retried
                raise Unreadable(f"Can't read it from its ZIP ({e}): {path}"[:200]) from None
        yield f.name
    finally:
        os.unlink(f.name)


def video_length(path):
    with on_disk(path) as local:
        out = core.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", local],
                             capture_output=True, text=True, timeout=60)
    try:
        return float(out.stdout.strip())
    except ValueError:
        raise Unreadable(out.stderr.strip()[:200] or "not a video") from None


def vtt_cues(text):
    """Cues of Stash's scrubber .vtt: [(start s, end s, x, y, w, h)], each the place of a tile in the sprite."""
    def seconds(stamp):
        parts = [float(p) for p in stamp.strip().replace(",", ".").split(":")]
        return sum(p * 60 ** i for i, p in enumerate(reversed(parts)))
    cues = []
    for m in re.finditer(r"([\d:.,]+)\s*-->\s*([\d:.,]+)\s*\n[^\n#]*#xywh=(\d+),(\d+),(\d+),(\d+)", text):
        cues.append((seconds(m.group(1)), seconds(m.group(2)), *map(int, m.groups()[2:])))
    return cues


def sprite_tiles(sprite, cues):
    """The sprite cut into its tiles: [(seconds in the middle of the tile's cue, jpeg)], in time order. One ffmpeg
    run (untile) for all of them; tiles without a cue (the empty end of the grid) are skipped."""
    w, h = cues[0][4], cues[0][5]
    cols, rows = max(c[2] for c in cues) // w + 1, max(c[3] for c in cues) // h + 1
    at = {(c[2], c[3]): round((c[0] + c[1]) / 2, 1) for c in cues}
    with tempfile.TemporaryDirectory() as tmp:
        # 4:4:4 first: untile can't cut 4:2:0 into tiles of an odd height (Stash's 1440x810 sprite of 9x6 tiles)
        out = core.run(["ffmpeg", "-v", "error", "-i", "-", "-vf", f"format=yuvj444p,untile={cols}x{rows}",
                        *MJPEG, "-q:v", "2", os.path.join(tmp, "%03d.jpg")], input=sprite, capture_output=True, timeout=60)
        if out.returncode != 0:
            raise RuntimeError(out.stderr.decode(errors="replace").strip()[:200] or "ffmpeg couldn't cut the sprite")
        tiles = []
        for k in range(cols * rows):
            place = ((k % cols) * w, (k // cols) * h)
            path = os.path.join(tmp, f"{k + 1:03d}.jpg")
            if place in at and os.path.exists(path):
                with open(path, "rb") as f:
                    tiles.append((at[place], f.read()))
    return sorted(tiles)


def search_pictures(stash, item, how, reuse=()):
    """The pictures of one item to index: [(key, picture, image bytes)]. A scene's, marker's or clip's keys carry
    the second of each frame. picture names what was read, when it can be told before reading: then a picture in
    `reuse` (an index's pictures()) isn't read again and its bytes are None. Otherwise picture is None."""
    kind = how[0]
    if kind == "url":
        return [(item, how[1], None if how[1] in reuse else stash.get(how[1]))]
    if kind == "frame":
        return [(item, None, extract_frame(how[1], how[2], SEARCH_SCALE))]
    if kind == "clip":
        return clip_pictures(stash, item, how, reuse)
    _, sprite, vtt, path, duration, *size = how
    step = core.SEARCH_LEVELS[core.SEARCH_LEVEL][0]
    # a moment of a scene is named by its file and second: what an index from before names it by (Index.pictures)
    name = f"{path}#{size[0] if size else None}#{core.SCENE_RULES}@"
    pictures = sprite_pictures(stash, item, sprite, vtt, name, step, reuse) if sprite and vtt else None
    if pictures:
        return pictures
    times = scene_search_times(duration)
    times = core.spread(times, -(-len(times) // step))
    return [(f"{item}@{at}", name + str(at), None if name + str(at) in reuse else extract_frame(path, at, SEARCH_SCALE))
            for at in times]


def sprite_pictures(stash, item, sprite, vtt, name, step, reuse):
    """A scene's pictures cut from its sprite (every `step`th tile), None when the sprite can't be used."""
    try:
        cues = vtt_cues(stash.get(vtt).decode(errors="replace"))
        if not cues:
            return None
        tiles = sprite_tiles(stash.get(sprite), cues)[step // 2::step]
        return [(f"{item}@{at}", name + str(at), None if name + str(at) in reuse else tile) for at, tile in tiles]
    except Exception as e:
        core.log("d", f"search index: {item}: no usable sprite ({e}), decoding frames instead")
        return None


def clip_pictures(stash, item, how, reuse=()):
    """A marker's or clip's pictures: its screenshot (no decoding) and frames spread from `start` to `end`, the
    first MARKER_LENGTH seconds of a marker from its preview (small, so cheap to decode) when Stash made one. Two
    times that land on the same frame give one picture."""
    _, shot, preview, path, size, start, end = how
    pictures = []
    if shot:
        pictures.append((f"{item}@{round(start, 1)}", shot, None if shot in reuse else stash.get(shot)))
    frames = clip_frames_over(stash, item, preview, path, start, end)
    keys, seen = {k for k, _, _ in pictures}, set()
    for at, jpeg in frames:
        key, picture = f"{item}@{at}", f"{path}#{size}@{at}"
        if key not in keys and jpeg not in seen:
            keys.add(key)
            seen.add(jpeg)
            pictures.append((key, picture, None if picture in reuse else jpeg))
    return pictures


def clip_frames_over(stash, item, preview, path, start, end):
    """[(second, jpeg)] spread from `start` to `end`: the first MARKER_LENGTH seconds from the marker's preview when
    there is a usable one, the rest from the video."""
    times = search_times(start, end, core.CLIP_FRAME_EVERY, core.CLIP_SEARCH_FRAMES)
    if not item.startswith("marker:"):  # picked from the full schedule: a change of level keeps what it still reads
        times = core.spread(times, core.SEARCH_LEVELS[core.SEARCH_LEVEL][1])
    frames, rest = [], start
    if preview:
        try:
            frames = preview_frames(stash, preview, [t for t in times if t < start + core.MARKER_LENGTH], start)
            rest = start + core.MARKER_LENGTH
        except Exception as e:
            core.log("d", f"search index: {item}: no usable marker preview ({e}), decoding the scene instead")
    later = [t for t in times if t >= rest]
    if later:
        kind = "scene" if item.startswith("marker:") else "clip"
        frames += video_frames(path, later, rest, end, ONE_RUN_UPTO[kind])
    return frames


def preview_frames(stash, url, times, start):
    """[(second, jpeg)] at `times` from a marker's preview mp4 (MARKER_LENGTH seconds from `start`): exact frames,
    one ffmpeg run."""
    if not times:
        return []
    with tempfile.NamedTemporaryFile(suffix=".mp4") as f:
        f.write(stash.get(url))
        f.flush()
        frames = extract_frames(f.name, [t - start for t in times], 0, core.MARKER_LENGTH, keyframes=False)
    if not frames:
        raise RuntimeError("no frames in the preview")
    return [(round(start + at, 1), jpeg) for at, jpeg in frames]


def video_frames(path, times, start, end, one_run_upto):
    """[(second, jpeg)] of the keyframes at or after each of `times`, within `start` to `end`. Every frame is
    decoded when that finds none (a short clip often has a single keyframe, at 0: ffmpeg then fails, as its JPEG
    encoder never gets a frame); a range longer than `one_run_upto` seconds seeks per frame."""
    if end - start > one_run_upto:
        return [(at, extract_frame(path, at, SEARCH_SCALE)) for at in times]
    try:
        frames = extract_frames(path, times, start, end)
    except Unreadable:
        frames = []
    return frames or extract_frames(path, times, start, end, keyframes=False)


def extract_frames(path, times, start, end, keyframes=True, scale=SEARCH_SCALE):
    """[(second, jpeg)]: one ffmpeg run over `start` to `end` keeping the first frame (keyframe when `keyframes`)
    at or after each of `times`, with the second it is at, scaled by `scale`; a frame two times land on comes once."""
    rel = [round(t - start, 3) for t in sorted(times)]
    pick = "+".join(f"gte(t,{r})*lt(if(isnan(prev_selected_t),-1,prev_selected_t),{r})" for r in rel)
    with on_disk(path) as local:  # frames come down a pipe, not into files: ffmpeg stops when StashNet is killed
        cmd = ["ffmpeg", "-hide_banner", "-nostats", "-v", "info", "-threads", "1",
               *(["-skip_frame", "nokey"] if keyframes else []), "-ss", str(start), "-to", str(end), "-i", local,
               "-vf", f"select='{pick}',showinfo,{scale}", "-fps_mode", "passthrough", "-f", "image2pipe",
               *JPEG, "-"]
        out = core.run(cmd, capture_output=True, timeout=120)
    log_text = out.stderr.decode(errors="replace")
    if out.returncode != 0:
        raise Unreadable(log_text.strip().splitlines()[-1][:200] if log_text.strip() else "ffmpeg failed")
    ats = [float(a) for a in re.findall(r"Parsed_showinfo.*?pts_time:\s*(-?[\d.]+)", log_text)]
    jpegs = split_jpegs(out.stdout)
    if len(ats) != len(jpegs):
        raise RuntimeError(f"ffmpeg wrote {len(jpegs)} frames for {len(ats)} times")
    return [(round(start + at, 1), jpeg) for at, jpeg in zip(ats, jpegs)]


def split_jpegs(data):
    """The JPEGs in ffmpeg's image2pipe output, one after another. A JPEG's own data never holds its end marker
    followed by a start marker (0xFF is stuffed in it), so that pair is where one ends and the next begins."""
    if not data:
        return []
    parts = data.split(b"\xff\xd9\xff\xd8")
    return [(b"\xff\xd8" if k else b"") + part + (b"\xff\xd9" if k < len(parts) - 1 else b"")
            for k, part in enumerate(parts)]


def search_times(start, end, every, counts):
    """Seconds of indexed frames from `start` to `end`: one per `every` seconds, within (fewest, most) `counts`,
    centred in equal parts (so never a scene's black first frame)."""
    count = min(max(round((end - start) / every), counts[0]), counts[1])
    return [round(start + (end - start) * (k + 0.5) / count, 1) for k in range(count)]


def scene_search_times(duration):
    return search_times(0, duration, core.SCENE_FRAME_EVERY, core.SCENE_FRAMES)


PIL_SIGNATURES = (b"\xff\xd8\xff", PNG_SIGNATURE, b"GIF87a", b"GIF89a", b"BM")


class Unreadable(RuntimeError):
    """A file or picture that can't be read as it is: reading it again won't help until it changes."""


def as_picture(data):
    """Bytes Immich ML can open: JPEG, PNG, GIF, WebP and BMP as they are; anything else ffmpeg can read (AVIF,
    HEIC, a video clip's first frame, ...) as a JPEG. Raises with the reason otherwise, so Immich ML never gets
    bytes it can't open (it answers those with a stack trace in its log)."""
    if not data:
        raise Unreadable("empty picture")
    if data.startswith(PIL_SIGNATURES) or (data[:4] == b"RIFF" and data[8:12] == b"WEBP"):
        return data
    try:
        with tempfile.NamedTemporaryFile() as f:  # a file, not stdin: ffmpeg can't probe some formats from a pipe
            f.write(data)
            f.flush()
            out = core.run(["ffmpeg", "-v", "error", "-i", f.name, *ONE_FRAME, "-f", "image2pipe",
                                  *MJPEG, "-q:v", "2", "-"], capture_output=True, timeout=60)
        if out.returncode == 0 and out.stdout:
            return out.stdout
    except (OSError, subprocess.TimeoutExpired):
        pass
    head = data[:256].lstrip().lower()
    if head.startswith((b"<!doctype html", b"<html")):
        raise RuntimeError("got a web page instead of a picture (does Stash want a login? check the API key)")
    if head.startswith((b"<svg", b"<?xml")):
        raise Unreadable("SVG pictures can't be read")
    raise Unreadable(f"not a picture ffmpeg can read (starts with {data[:12]!r})")


# older ffmpeg (Stash's own, 6.x/7.x) refuses a JPEG of a limited-range 4:2:2 or 10-bit video without -strict
MJPEG = ("-c:v", "mjpeg", "-strict", "unofficial")
JPEG = (*MJPEG, "-q:v", "3")
PPM = ("-c:v", "ppm", "-pix_fmt", "rgb24")  # raw RGB with a short header, to average frames (text_frames)


def extract_frame(path, seconds, scale=FACE_SCALE, encode=JPEG):
    """JPEG of one frame (or a still image, also one inside a ZIP), scaled by `scale` (by default 1280 px wide at
    most). Videos give the
    keyframe nearest to `seconds` (no decoding forward from it, ~5x less CPU than an exact seek), on one
    thread. `encode=PPM` gives raw RGB instead."""
    def grab(local, seek):
        cmd = ["ffmpeg", "-v", "error", "-threads", "1", *seek, "-i", local, *ONE_FRAME,
               "-vf", scale, "-f", "image2pipe", *encode, "-"]
        return core.run(cmd, capture_output=True, timeout=60)
    with on_disk(path) as local:
        if seconds is None:
            out = grab(local, [])
        else:
            out = grab(local, ["-ss", str(seconds), "-skip_frame", "nokey"])
            if out.returncode != 0 or not out.stdout:
                # no keyframe after `seconds` (short clips often have one, at 0): ffmpeg gets no frame and the JPEG
                # encoder fails with a misleading "Non full-range YUV" error. Decode up to the exact time instead.
                out = grab(local, ["-ss", str(seconds)])
    if out.returncode != 0 or not out.stdout:
        if not file_exists(path):  # Stash still lists a file that was moved or deleted: a Scan or Clean fixes it
            raise Unreadable(f"File is missing: {path}"[:200])
        raise Unreadable(out.stderr.decode(errors="replace").strip()[:200] or "ffmpeg produced no frame")
    return out.stdout


def text_frames(path, duration, times=TEXT_FRAMES):
    """The keyframes at `times` (shares of `duration`) as RGB arrays [height, width, 3], scaled as extract_frame does;
    a frame of another size than the first (a file that changes resolution) is left out. Five single extractions
    take ~0.6 s where ffmpeg's mix filter over five inputs took ~1.5 s. A time that gives no frame is left out too, so a truncated file (a broken download) is read from
    the part that decodes; only a file with no readable frame at all fails."""
    frames, error = [], None
    for share in times:
        try:
            frames.append(ppm_array(extract_frame(path, round(duration * share, 1), encode=PPM)))
        except Unreadable as e:
            error = error or e
    if not frames:
        raise error
    return [f for f in frames if f.shape == frames[0].shape]


def ppm_array(data):
    """An RGB array from a binary PPM (P6, 8 bits) as ffmpeg writes it."""
    m = re.match(rb"P6\s+(\d+)\s+(\d+)\s+255\s", data)
    if not m:
        raise Unreadable("ffmpeg gave no picture")
    width, height = int(m.group(1)), int(m.group(2))
    return core.np.frombuffer(data, core.np.uint8, width * height * 3, m.end()).reshape(height, width, 3)


def mean_png(frames):
    """PNG of the average of `frames`: a watermark stays sharp while the picture blurs, so one OCR call reads it
    (#29: right in 39 of 60 scenes, vs 32 from the middle frame alone)."""
    total = core.np.zeros(frames[0].shape, core.np.uint16)  # integer sums: ~5x faster than a float mean
    for frame in frames:
        total += frame
    return png(((total + len(frames) // 2) // len(frames)).astype(core.np.uint8))


def png(frame):
    """PNG of an RGB array, lightly compressed: it goes to the ML server and no further."""
    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))

    height, width = frame.shape[:2]
    rows = core.np.concatenate([core.np.zeros((height, 1), core.np.uint8), frame.reshape(height, width * 3)], axis=1)
    return (PNG_SIGNATURE + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(rows.tobytes(), 1)) + chunk(b"IEND", b""))
