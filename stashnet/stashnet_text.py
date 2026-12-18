"""Text burned into frames, matched to studios and performers (the `studio` mode, issue #29).

The task "Read text" reads the text of each scene and clip once (OCR, from one picture averaged over five
frames) and of each still image, and stores it raw in <data>/search/text.json. Matching happens when `studio` is
called, so a renamed studio or a new alias needs no new read.

The same matching finds performers: their name, aliases, or the last part of a link (an account handle). A
watermark is a studio's name, alias or website (its domain's first label, from a URL at a domain's root only: a page
under a network's site names the network) found in the text, lowercased with everything but a-z0-9 removed; keys
under MIN_KEY characters count for nothing. When none is found as written, a key of FUZZY_KEY or more characters also
counts one OCR error away (a letter wrong, missing or extra). Hosts (Instagram, Reddit...) put
other people's work online: their name is never a watermark, a studio that is one is marked as a host, and the word
after one is read as an account handle. "The look" is the studio most common among an item's nearest neighbours in
the search index. Measured on a real library (#29): a watermark was right 39 times in 60 scenes and never wrong;
the look alone 30/60, but 9/9 when over half the neighbours agree.
Pure functions, Python's standard library only, so other projects can use them too: pip install
"stashnet-lib @ git+https://github.com/evolite/stashnet.git", then import stashnet_text.
"""
import collections
import re
import urllib.parse

RULES = 1  # raised when what's read changes (frames, model, options): everything is read again
MIN_KEY = 5
FUZZY_KEY = 8  # a studio key this long counts one edit away when nothing matches as written
LISTED_NAME = 8  # a listed studio's name counts from this many characters, its website from MIN_KEY
SURE_SHARE = 0.5  # the look is sure when more than this share of the neighbours share a studio
NEIGHBOURS = 25
DEFAULT_HOSTS = ("onlyfans", "fansly", "redgifs", "pornhub", "manyvids", "reddit", "xvideos", "instagram",
                 "twitter", "tiktok", "patreon", "fanvue", "vk",
                 "pornfans", "xxxtik", "fanfapper", "ourlivechat")  # the last four repost clips
# Cam sites: studios in their own right, but the word after their site is the performer's handle
# ('chaturbate.com/ann'), read as after a host's (handle_hosts). Never hosts.
PLATFORMS = ("chaturbate", "stripchat", "camsoda", "myfreecams", "bongacams")
# The Lovense overlay of cam streams (its toy, tip menu and queue): an item showing one is a cam recording (is_cam).
CAM_OVERLAY = ("lovense", "livecontrol", "respondingto", "tipmenu")
# Overlay and ad words that recur on many items without naming anyone: never in unmatched().
NOT_NAMES = CAM_OVERLAY + ("level", "queue", "promocode", "subscribe", "follow", "custompattern")

_NOT_KEY = re.compile(r"[^a-z0-9]")
_DOMAIN = re.compile(r"^(?:[a-z][a-z0-9+.-]*://)?(?:www\.)?([^/.:?#]+)\.", re.I)
_HANDLE = r"([A-Za-z0-9_][A-Za-z0-9_.-]{1,40}[A-Za-z0-9_])"

# How account handles are written, for handles(). Add a line here to read a new form.
# Words between a host's site and the handle, skipped: reddit.com/user/ann, pornhub.com/model/ann.
HANDLE_PATHS = ("u", "user", "users", "model", "models", "pornstar", "pornstars", "channel", "channels", "profile",
                "profiles", "creator", "creators")
# (host, prefix regex): a short form that names its host, read only while that host is in the hosts. Matched
# case-insensitively, after no letter, digit, '_' or '.', and followed by an optional space or '@' and the handle.
HANDLE_PREFIXES = (
    ("reddit", r"/?u\s?/"),             # u/ann, /u/ann
    ("instagram", r"(?:ig|insta)\s?:"),  # IG: ann, insta:ann
    ("onlyfans", r"(?-i:OF)\s?:"),       # OF: ann; capitals only, so 'Best of: Mary' gives none
    ("twitter", r"x\.com\s?/"),          # x.com/ann
    ("fansly", r"fans\.ly\s?/"),         # fans.ly/ann, Fansly's short links
)


def normalise(text):
    return _NOT_KEY.sub("", str(text or "").lower())


def root_label(url):
    """domain_label() of a URL at its domain's root, '' for a page below it (teamskeet.com/series/x names TeamSkeet,
    not the studio that links it)."""
    url = str(url or "").strip()
    rest = re.sub(r"^[a-z][a-z0-9+.-]*://", "", url, flags=re.I)
    return domain_label(url) if not re.sub(r"^[^/?#]*", "", rest).strip("/") else ""


TWO_PART = {"co", "com", "net", "org", "ac", "gov"}  # second-level labels of country domains: example.co.uk


def home_site(url):
    """'studio.com' from 'https://www.studio.com/', None for a page below a domain's root or a subdomain's."""
    parts = urllib.parse.urlparse(url if "://" in url else f"https://{url}")
    host = (parts.hostname or "").lower().removeprefix("www.")
    labels = host.split(".")
    if parts.path.strip("/") or parts.query or len(labels) < 2:
        return None
    size = 3 if len(labels) >= 3 and labels[-2] in TWO_PART and len(labels[-1]) == 2 else 2
    return host if len(labels) == size else None


def domain_label(url):
    """'brazzers' from 'https://www.brazzers.com/...'; '' when the URL has no domain with a dot."""
    m = _DOMAIN.match(str(url or "").strip())
    return m.group(1).lower() if m else ""


def host_set(hosts=None):
    return {normalise(h) for h in (DEFAULT_HOSTS if hosts is None else hosts) if normalise(h)}


def handle_hosts(hosts):
    """The names a handle follows: the hosts' (not studio ids) and the cam sites'."""
    return {h for h in hosts if not str(h).isdigit()} | set(PLATFORMS)


def is_cam(texts):
    """Whether `texts` show a cam stream's overlay (CAM_OVERLAY): a cam recording."""
    joined = normalise(" ".join(texts or []))
    return any(word in joined for word in CAM_OVERLAY)


def longest_first(texts):
    """`texts` to show: most letters first, then longest, so a watermark or handle comes before an overlay's
    numbers ('99', '1000~2221'). Only for answers: matching keeps OCR's order, which joins a host's site to the
    next text (handles)."""
    return sorted(texts or [], key=lambda t: (-sum(c.isalpha() for c in t), -len(t)))


def platform_ids(studios):
    """Ids of the studios that are cam sites (PLATFORMS) and of their child studios."""
    ids = {str(s["id"]) for s in studios if any(n in PLATFORMS or n.startswith(PLATFORMS) for n in studio_names(s))}
    return ids | {str(s["id"]) for s in studios if str((s.get("parent_studio") or {}).get("id")) in ids}


def studio_names(studio):
    """Every name a studio goes by in text: its name, aliases and website labels, normalised."""
    names = [studio.get("name"), *(studio.get("aliases") or [])]
    names += [root_label(u) for u in [studio.get("url"), *(studio.get("urls") or [])] if u]
    return [n for n in (normalise(n) for n in names) if n]


def listed_names(studio):
    """The names a studio from the studio list (studios.json.gz) counts by in text. Thousands of studios the user never
    chose would otherwise find common words and misread ones, so only from LISTED_NAME characters: its name, aliases
    and websites; a shorter website only written out with its domain ('studio.com', not 'studio'). Its `reads`, how
    its watermark was seen read (studio_reads.json), count whatever their length."""
    names = [n for n in map(normalise, [studio.get("name"), *(studio.get("aliases") or [])]) if len(n) >= LISTED_NAME]
    names += [normalise(_SITE_TAIL.sub("", r)) for r in studio.get("reads") or []]  # how it was seen read: any length
    sites = [(normalise(domain_label(s)), normalise(s)) for s in studio.get("sites") or []]
    return names + [label if len(label) >= LISTED_NAME else whole for label, whole in sites if label]


def performer_names(performer):
    """Every name a performer goes by in text: name, aliases, how their handle reads (`reads`, handle_reads.json)
    and the last part of each link, normalised."""
    names = [performer.get("name"), *(performer.get("alias_list") or []), *(performer.get("reads") or [])]
    names += [str(u).rstrip("/").rsplit("/", 1)[-1] for u in performer.get("urls") or [] if "/" in str(u).rstrip("/")]
    return [n for n in (normalise(n) for n in names) if n]


class Keys(dict):
    """{key: [ids]}, the names to look for in text, with an index by their first MIN_KEY characters: finding them
    reads each text once instead of trying every key on it (thousands of studios times a whole library)."""

    def __init__(self, *args):
        super().__init__(*args)
        self.by_start, self._halves = {}, None
        for key, ids in self.items():
            self.by_start.setdefault(key[:MIN_KEY], []).append((key, ids))

    def halves(self):
        """({first HALF characters: keys}, {last HALF characters: keys}) of the keys of FUZZY_KEY or more: one edit
        leaves one end of such a key as it is, so near_keys() only checks the keys an end points to."""
        if self._halves is None:
            heads, tails = {}, {}
            for key in self:
                if len(key) >= FUZZY_KEY:
                    heads.setdefault(key[:HALF], []).append(key)
                    tails.setdefault(key[-HALF:], []).append(key)
            self._halves = heads, tails
        return self._halves


def name_keys(rows, names_of, hosts):
    """Keys for `rows` (studios or performers, each with an id): every name names_of(row) gives of MIN_KEY or more
    characters, but never a host's name."""
    keys = {}
    for row in rows:
        for key in set(names_of(row)):
            if len(key) >= MIN_KEY and key not in hosts:
                keys.setdefault(key, []).append(str(row["id"]))
    return Keys(keys)


def studio_keys(studios, hosts):
    """(Keys, {ids of studios that are hosts}) for `studios` [{id, name, aliases, url?, urls}]. `hosts` is a set of
    normalised host names, or of studio ids to treat as hosts."""
    host_ids = {str(s["id"]) for s in studios if str(s["id"]) in hosts or any(n in hosts for n in studio_names(s))
                or normalise(_SITE_TAIL.sub("", s.get("name") or "")) in hosts}  # 'pornfans.net' is PornFans
    return name_keys([s for s in studios if str(s["id"]) not in host_ids], studio_names, hosts), host_ids


def performer_keys(performers, hosts):
    return name_keys(performers, performer_names, hosts)


# A label and a count ('SWALLOWED: 72', 'Level: 14'): an on-screen counter, never a watermark.
_COUNTER = re.compile(r"^\s*[A-Za-z][A-Za-z ]{1,24}\s*[:=]\s*\d[\d,.]*\s*$")
# A name written as a site: 'PREMIUMBUKKAKE.COM', 'www.brazzers.com', 'Vixen . com'.
_SITE = re.compile(r"([a-z0-9][a-z0-9 \-]*?)\s?[.,]\s?(?:com|net|tv|org|xxx|co|vip|app|me)\b", re.I)


def named_lines(texts):
    """`texts` without counters (_COUNTER): the lines a name can be read in."""
    return [t for t in texts or [] if not _COUNTER.match(t)]


def stacked(texts):
    """Two neighbouring lines read the other way round, as one word ('LUSH', 'DEEP' -> 'deeplush'): OCR doesn't keep a
    stacked logo's order. Only a key that is exactly such a pair counts (names_in), never a piece of one, which would
    read ads and words that happen to meet ('PROMOCODE', '1WINPORN')."""
    lines = [normalise(t) for t in named_lines(texts)]
    return {b + a for a, b in zip(lines, lines[1:]) if a and b}


def sites_in(texts):
    """{normalised name} of everything written as a site in `texts` ('premiumbukkake' from 'PREMIUMBUKKAKE.COM')."""
    return {normalise(m.group(1)) for t in named_lines(texts) for m in _SITE.finditer(t)} - {""}


def _as_site(key, sites):
    return any(key in site for site in sites)


def names_in(texts, keys, sizes=None):
    """[(id, key)] of everything whose key is in `texts`, the likeliest first: the longest key, then the one with
    most items (`sizes`: {id: count}), then the lowest id. A key inside a longer one counts too (Brazzers in
    Brazzers Exxtra). Counters (_COUNTER) are left out."""
    joined = normalise(" ".join(named_lines(texts)))
    if len(joined) < MIN_KEY:
        return []
    keys = keys if isinstance(keys, Keys) else Keys(keys)
    best = longest_keys(joined, keys)
    for key in stacked(texts):
        for sid in keys.get(key, ()):
            if len(key) > len(best.get(sid, "")):
                best[sid] = key
    sizes = sizes or {}
    return sorted(best.items(), key=lambda pair: (-len(pair[1]), -sizes.get(pair[0], 0), _id_order(pair[0])))


def longest_keys(joined, keys):
    """{id: the longest of its keys found in `joined`}."""
    best = {}
    for start in range(len(joined) - MIN_KEY + 1):
        for key, ids in keys.by_start.get(joined[start:start + MIN_KEY], ()):
            if not joined.startswith(key, start):
                continue
            for sid in ids:
                if len(key) > len(best.get(sid, "")):
                    best[sid] = key
    return best


HALF = FUZZY_KEY // 2


def one_edit(a, b):
    """Whether a and b differ by at most one letter changed, added or left out."""
    if a == b:
        return True
    if abs(len(a) - len(b)) > 1:
        return False
    if len(a) == len(b):
        return sum(x != y for x, y in zip(a, b)) == 1
    short, long_ = (a, b) if len(a) < len(b) else (b, a)
    i = next((n for n, (x, y) in enumerate(zip(short, long_)) if x != y), len(short))
    return short[i:] == long_[i + 1:]


def near_keys(joined, keys):
    """{id: the longest of its keys of FUZZY_KEY or more found one edit away in `joined`}."""
    heads, tails = keys.halves()
    best = {}
    for start in range(len(joined) - HALF + 1):
        for key, a, b in _key_spans(joined[start:start + HALF], start, heads, tails):
            if a >= 0 and b <= len(joined) and one_edit(joined[a:b], key):
                best.update((sid, key) for sid in keys[key] if len(key) > len(best.get(sid, "")))
    return best


def _key_spans(piece, start, heads, tails):
    """[(key, start, end)] of where the keys whose first or last HALF letters are `piece` (at `start`) would be, one
    letter shorter, as long or one longer."""
    spans = [(key, start, start + size) for key in heads.get(piece, ()) for size in (len(key) - 1, len(key), len(key) + 1)]
    spans += [(key, start + HALF - size, start + HALF) for key in tails.get(piece, ())
              for size in (len(key) - 1, len(key), len(key) + 1)]
    return spans


def near_stacked(texts, keys):
    """{id: the longest of its keys of FUZZY_KEY or more one edit away from a stacked() pair}: a stacked logo with a
    letter misread ('BROS', 'BANC' -> 'bancbros' for bangbros)."""
    heads, tails = keys.halves()
    best = {}
    for pair in stacked(texts):
        for key in sorted(set(heads.get(pair[:HALF], ())) | set(tails.get(pair[-HALF:], ()))):
            if one_edit(pair, key):
                for sid in keys[key]:
                    if len(key) > len(best.get(sid, "")):
                        best[sid] = key
    return best


def watermarks(texts, keys, sizes=None):
    """Studios named in text, as names_in(); when none is written exactly, those one OCR error away
    (EVILANVGEL, TEACHERFUOTEENS, or a stacked logo: near_stacked()), keys of FUZZY_KEY or more only. Measured on 911
    items with a studio: 35 more right, none more wrong. One written as a site ('studio.com') comes before those written
    as a word."""
    found = names_in(texts, keys, sizes)
    if not found:
        joined = normalise(" ".join(named_lines(texts)))
        keys = keys if isinstance(keys, Keys) else Keys(keys)
        sizes = sizes or {}
        near = near_keys(joined, keys)
        for sid, key in near_stacked(texts, keys).items():
            if len(key) > len(near.get(sid, "")):
                near[sid] = key
        found = sorted(near.items(),
                       key=lambda pair: (-len(pair[1]), -sizes.get(pair[0], 0), _id_order(pair[0])))
    sites = sites_in(texts)
    return sorted(found, key=lambda pair: not _as_site(pair[1], sites))


def listed_watermark(texts, keys, found, hosts):
    """(the studio-list studio named in `texts` as (id, key), or None; `found` without the studios inside its name)
    from `keys` of the studios not in Stash and `found`, the user's studios found there (watermarks()). With one of the
    user's found, a listed one counts only when its name holds it: 'STUDIOXRAW' is the listed Studio X Raw, not the user's
    Studio X, but the user's Studio Y stays beside a listed studio named in other words. A listed studio written as a
    site wins over the user's named only as a word ('PREMIUMBUKKAKE.COM' over 'SWALLOWED'), which leaves `found` with
    the user's written as sites only. An account handle after a host ('onlyfans.com/ann') names a person, not a studio."""
    listed = names_in(texts, keys)
    if listed:
        held = [h for h in (normalise(h["handle"]) for h in handles(texts, hosts)) if len(h) >= MIN_KEY]
        listed = [(i, k) for i, k in listed if not any(k in h or h in k for h in held)]
    sites = sites_in(texts) if listed and found else set()
    listed.sort(key=lambda pair: not _as_site(pair[1], sites))
    if listed and found and _as_site(listed[0][1], sites) and not _as_site(found[0][1], sites):
        return listed[0], [f for f in found if _as_site(f[1], sites)]
    if not listed or (found and (found[0][1] not in listed[0][1] or found[0][1] == listed[0][1])):
        return None, found
    return listed[0], [f for f in found if f[1] not in listed[0][1]]


def _id_order(sid):
    return (0, int(sid), "") if str(sid).isdigit() else (1, 0, str(sid))


_ONE_WORD = re.compile(r"[/:@]?\s?@?" + _HANDLE + r"[.]?")


def _split_handles(texts, hosts_re, paths_re):
    """`texts`, with each one that ends in a host's site and separator followed by it joined with the next text when
    that's one word naming no host ('Onlyfans.com/' + 'lizzaritoxx'); both stay as they were too."""
    ends = re.compile(r"(%s)(?:\s*\.\s*[a-z]{2,4})?\s*[/:@|]\s*(?:(?:%s)\s*/\s*)?@?\s*$" % (hosts_re, paths_re), re.I)
    names = re.compile(hosts_re, re.I)
    out = []
    for i, text in enumerate(texts):
        after = texts[i + 1].strip() if i + 1 < len(texts) else ""
        if ends.search(text) and _ONE_WORD.fullmatch(after) and not names.search(after):
            out.append(text.rstrip() + after.lstrip("/:"))
        out.append(text)
    return out


# A domain ending as OCR reads it: '.com', ',com', ' com', '.c0m', '.co.uk'.
_SITE_END = r"(?:\s?[.,]\s?|\s)[a-z0-9]{2,4}(?:\.[a-z]{2})?"
_DIGIT_LETTERS = str.maketrans("0135", "oles")


def _host_of(word, hosts):
    """The host `word` names as OCR read it: written exactly, with digits for look-alike letters ('OnlyFan5'), or
    one letter off a host of FUZZY_KEY or more letters ('OniyFans', 'Onlyrans': 'twister' isn't twitter), or the end of
    one cut off at the left, 5 letters or more ('yFans', 'lyFans' for OnlyFans); None for none or more than one."""
    word = word.lower()
    if word in hosts:
        return word
    word = word.translate(_DIGIT_LETTERS)
    if word in hosts:
        return word
    near = [h for h in hosts if len(h) >= FUZZY_KEY and one_edit(word, h)]
    if not near and len(word) >= 5:
        near = [h for h in hosts if len(h) >= FUZZY_KEY and h.endswith(word)]
    return near[0] if len(near) == 1 else None


# A host's or cam site's profile page for a handle. A host without one (ManyVids, XVideos, the reposting sites) or
# one of your own gives no link.
PROFILE_URLS = {"onlyfans": "https://onlyfans.com/{}", "fansly": "https://fansly.com/{}",
                "reddit": "https://www.reddit.com/user/{}", "instagram": "https://www.instagram.com/{}",
                "twitter": "https://x.com/{}", "tiktok": "https://www.tiktok.com/@{}",
                "redgifs": "https://www.redgifs.com/users/{}", "pornhub": "https://www.pornhub.com/model/{}",
                "patreon": "https://www.patreon.com/{}", "fanvue": "https://www.fanvue.com/{}",
                "vk": "https://vk.com/{}", "chaturbate": "https://chaturbate.com/{}", "stripchat": "https://stripchat.com/{}",
                "camsoda": "https://www.camsoda.com/{}", "bongacams": "https://bongacams.com/{}"}
_URL_HANDLE = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.\-]*")
# A subreddit: 'r/CamDolls', '/r/CamDolls' (3 to 21 letters, digits or underscores), not inside a word or a path.
_SUBREDDIT = re.compile(r"(?<![A-Za-z0-9/])/?r/([A-Za-z0-9]\w{2,20})(?!\w)", re.ASCII)


def profile_url(host, handle):
    """The profile page of `handle` on `host` (PROFILE_URLS), or None: no host ('@ann'), a host without profile pages,
    or a handle with characters a profile address can't have."""
    template = PROFILE_URLS.get(host or "")
    handle = (handle or "").strip().lstrip("@").rstrip(".-")
    return template.format(handle) if template and _URL_HANDLE.fullmatch(handle) else None


def subreddits(texts):
    """The subreddits written in `texts` ('CamDolls' from 'r/CamDolls'), each once (case ignored), as first written."""
    out = {}
    for t in texts or []:
        for m in _SUBREDDIT.finditer(t):
            out.setdefault(m.group(1).lower(), m.group(1))
    return list(out.values())


_WRITTEN_SITE = re.compile(r"(?<![A-Za-z0-9-])((?:www\.)?[A-Za-z0-9][A-Za-z0-9-]*\.(?:com|net|tv|xxx|vip|app|co|me|org|io"
                           r"|club|porn|sex)(?:\.[a-z]{2})?)(?![A-Za-z0-9])", re.I)


def studio_site(urls, key, texts=()):
    """'https://<site>' of the one of a studio's `urls` whose site holds the matched `key` ('evilangel' or
    'evilangelcom' gives https://evilangel.com, not a page about it on a database or social site). Else a site
    written in `texts` that is the key exactly ('TEAMSKEET.COM'), never a misread one; None when neither is."""
    for url in urls or []:
        site = home_site(url)
        if site and key and key in normalise(site):
            return f"https://{site}"
    for t in texts or []:
        for m in _WRITTEN_SITE.finditer(t):
            site = m.group(1).lower().removeprefix("www.")
            if key and key in (normalise(site), normalise(site.split(".", 1)[0])):
                return f"https://{site}"
    return None


def _edits(a, b, most):
    """The edits (letters added, dropped or changed) from `a` to `b`, counted up to `most` + 1."""
    if abs(len(a) - len(b)) > most:
        return most + 1
    row = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        prev, row[0] = row[0], i
        for j, cb in enumerate(b, 1):
            prev, row[j] = row[j], min(row[j] + 1, row[j - 1] + 1, prev + (ca != cb))
        if min(row) > most:
            return most + 1
    return row[-1]


def _one_spelling(handles, texts):
    """`handles` with one spelling of each handle per host: OCR reads one handle several ways across frames
    ('bunni.emmie', 'bunni.emmi', 'bumni.emmie', 'bunni.en'). Spellings one edit apart (two from 10 letters:
    'Mathenha-Kitten'), or one cut off from another (all but its last letter start it, at most 3 letters longer; or 3
    or more letters shorter with the same first 4: 'Mathena'), are one handle, also through another ('bumni.emmie' and 'bunni.emmi' through 'bunni.emmie'). Of
    those the one a performer has wins, then the one read most often in `texts` as a whole handle, then the longest."""
    roots = _spelling_groups(handles)
    best = {}
    for i, h in enumerate(handles):
        if roots[i] not in best or _spelling_score(h, texts) > _spelling_score(handles[best[roots[i]]], texts):
            best[roots[i]] = i
    return [h for i, h in enumerate(handles) if best[roots[i]] == i]


def _spelling_score(h, texts):
    written = re.compile(r"(?<![a-z0-9])%s(?![a-z0-9])" % re.escape(h["handle"].lower()))
    return (bool(h.get("performer") or h.get("new_performer")),
            sum(bool(written.search(t.lower())) for t in texts or []), len(normalise(h["handle"])))


def _same_spelling(a, b):
    a, b = sorted((normalise(a["handle"]), normalise(b["handle"])), key=len)
    return (one_edit(a, b) or (len(a) >= 5 and len(b) - len(a) <= 3 and b.startswith(a[:-1]))
            or (len(a) >= 10 and _edits(a, b, 2) <= 2)
            or (len(b) - len(a) >= 3 and len(a) >= 4 and a[:4] == b[:4]))


def _spelling_groups(handles):
    """Each handle's group: the lowest index of the handles of its host it's joined to (_same_spelling)."""
    group = list(range(len(handles)))

    def root(i):
        while group[i] != i:
            i = group[i]
        return i

    for i, a in enumerate(handles):
        for j in (j for j in range(i) if a["host"] == handles[j]["host"] and _same_spelling(a, handles[j])):
            group[max(root(i), root(j))] = min(root(i), root(j))
    return [root(i) for i in range(len(handles))]


def links(handles, texts, studios=()):
    """[{kind, url, name}] of the places an item's text points at, each once: 'profile' for each handle with a profile
    page (its `url`, from profile_url; one spelling of each, _one_spelling), 'community' for each subreddit and 'studio' for each (name, url) of `studios`
    with a url."""
    out, seen = [], set()

    def add(kind, url, name):
        if url and url.lower() not in seen:
            seen.add(url.lower())
            out.append({"kind": kind, "url": url, "name": name})

    for h in _one_spelling(handles, texts):
        add("profile", h.get("url"), h["handle"])
    for sub in subreddits(texts):
        add("community", f"https://www.reddit.com/r/{sub}", f"r/{sub}")
    for name, url in studios:
        add("studio", url, name)
    return out


def handles(texts, hosts):
    """[{host, handle}] read in `texts`, each handle once, as written. A handle follows:
    - a host's site or name and a separator ('instagram.com/ann', 'instagram/ann'), skipping one HANDLE_PATHS word
      ('pornhub.com/model/ann', 'reddit.com/user/ann');
    - a host's name and only a space ('OnlyFans Mary_VX'): a word that ends its line or looks like a handle
      (_handle_like), so 'OnlyFans exclusive content' gives none;
    - a HANDLE_PREFIXES prefix whose host is in `hosts` ('u/ann' is reddit, 'IG: ann' instagram);
    - a site one OCR error from a host's (_host_of), with the domain ending OCR made of it, and '/' ('OniyFans.com/ann',
      'OnlyFans,c0m/ann', 'fansly.co.uk/ann');
    - '@' (host None).
    The first form that reads a stretch of text takes it, and a handle that starts another 3 or more letters
    longer is left out. A text that ends in a host's site and separator
    ('Onlyfans.com/') is also read together with the next, when that's one word naming no host: OCR often reads a
    watermark's handle as a text of its own."""
    out, seen = [], {}
    names = sorted(hosts, key=len, reverse=True)
    hosts_re = "|".join(map(re.escape, names))
    paths_re = "|".join(map(re.escape, HANDLE_PATHS))
    forms = _handle_forms(hosts, names, hosts_re, paths_re)
    for text in _split_handles(texts or [], hosts_re, paths_re) if names else texts or []:
        for host, handle in _text_handles(text, forms, hosts):
            _add_handle(out, seen, host, handle.rstrip(".-"), hosts)
    # a fragment beside the whole ('u/soika here' and 'u/soika_here') goes; one a letter or two shorter stays, as
    # OCR also adds letters ('mathemakitteny')
    keys = [normalise(h["handle"]) for h in out]
    return [h for h, key in zip(out, keys) if not any(len(o) >= len(key) + 3 and o.startswith(key) for o in keys)]


def _handle_forms(hosts, names, hosts_re, paths_re):
    """handles' forms: [(regex with groups host and handle (host None: given), fixed host, keep(match, text))]."""
    forms = []
    if names:
        forms.extend([
            (re.compile(r"(%s)(?:\s*\.\s*[a-z]{2,4})?\s*[/:@|]\s*(?:(?:%s)\s*/\s*)?@?%s"
                        % (hosts_re, paths_re, _HANDLE), re.I), None, None),
            (re.compile(r"(?<![A-Za-z0-9])([A-Za-z0-9]{5,10})%s\s?/\s?(?:(?:%s)\s?/\s?)?@?%s"
                        % (_SITE_END, paths_re, _HANDLE), re.I), "misread", None),
            (re.compile(r"\b(%s)\s+@?%s(?=[^A-Za-z0-9_.-]|$)" % (hosts_re, _HANDLE), re.I), None,
             lambda m, text: _handle_like(m.group(2)) or not text[m.end():].split("\n", 1)[0].strip()),
        ])
    for host, prefix in HANDLE_PREFIXES:
        if host in hosts:
            forms.append((re.compile(r"(?<![A-Za-z0-9_.])()(?:%s)\s?@?%s" % (prefix, _HANDLE), re.I), host, None))
    forms.append((re.compile(r"()@\s?%s" % _HANDLE), None, None))
    return forms


def _text_handles(text, forms, hosts):
    """[(host, handle)] read in one text: the first form that reads a stretch of it takes it."""
    found, spans = [], []
    for regex, fixed, keep in forms:
        hits = [m for m in regex.finditer(text) if not any(a <= m.start() < b for a, b in spans)
                and (keep is None or keep(m, text))
                and (fixed != "misread" or _host_of(m.group(1), hosts))]
        found += [(_host_of(m.group(1), hosts) if fixed == "misread" else fixed or (m.group(1).lower() or None),
                   m.group(2)) for m in hits]
        spans += [m.span() for m in hits]
    return found


def _add_handle(out, seen, host, handle, hosts):
    """Adds a handle to handles' `out` once; with its host when one place has it ('@ann' and 'onlyfans.com/ann')."""
    key = normalise(handle)
    if key in hosts or key in HANDLE_PATHS or len(key) < 3:  # 'pornhub.com/model': no one
        return
    if key not in seen:
        seen[key] = len(out)
        out.append({"host": host, "handle": handle})
    elif host and not out[seen[key]]["host"]:
        out[seen[key]] = {"host": host, "handle": handle}


def find_handle(key, table):
    """table[key], else the one key of `table` one OCR error from it ('lilahiovesyou' for 'lilahlovesyou'), for keys
    of FUZZY_KEY or more letters; None when none or more than one is. `table` is a dict, a HandleTable or anything
    with `in`, [] and near() as it has (people.NameLookup)."""
    if key in table:
        return table[key]
    if len(key) < FUZZY_KEY:
        return None
    table = table if hasattr(table, "near") else HandleTable(table)
    near = {k for k in table.near(key) if one_edit(key, k)}
    return table[near.pop()] if len(near) == 1 else None


class HandleTable(dict):
    """A dict of handle keys that finds the keys one edit from a key quickly: one edit leaves either the first or the
    last HALF letters as they were."""

    def __init__(self, *args):
        super().__init__(*args)
        self.heads, self.tails = {}, {}
        for k in self:
            if len(k) >= FUZZY_KEY - 1:
                self.heads.setdefault(k[:HALF], []).append(k)
                self.tails.setdefault(k[-HALF:], []).append(k)

    def near(self, key):
        return [k for k in self.heads.get(key[:HALF], []) + self.tails.get(key[-HALF:], [])
                if abs(len(k) - len(key)) <= 1]


_SITE_TAIL = re.compile(r"\s?[.,]\s?(?:com|net|tv|org|co|xxx|app|vip|me)\b.*$", re.I)


def short_lines(texts):
    """{key: as written} of the short lines in `texts` (one or two words, a site's ending dropped: 'ZFilmz',
    'kuray.com'), as a watermark reads, leaving out links ('/'), lines that read as a handle and keys under MIN_KEY
    or with under 4 letters."""
    out = {}
    for line in texts or []:
        line = line.strip().lstrip("©@ ").strip()
        if (not line or "/" in line or len(line.split()) > 2 or _COUNTER.match(line)
                or handles([line], set(DEFAULT_HOSTS) | set(PLATFORMS))):
            continue
        key = normalise(_SITE_TAIL.sub("", line))
        if len(key) >= MIN_KEY and sum(c.isalpha() for c in key) >= 4:
            out.setdefault(key, line)
    return out


SPELLING_ITEMS = 2  # a spelling of text in fewer items isn't grouped: one-off misreads are many
CUT_SHARE = 0.4  # a performer's handle cut off keeps this much of it at least
SPELLING_KEY = 5  # forms of a key shorter than this group nothing: 'kitten' and 'kitty' would meet at 'kitt'


def unmatched(items, studios, performers, hosts, min_items=5):
    """[(key, as first written, [codes], [other spellings])] of the short lines (short_lines) in `min_items` or more of `items`
    ({code: texts}) that name nothing as StashNet matches: no studio watermark of `studios` (a Keys, one edit away
    included), not a performer's handle or name of `performers` (a HandleTable, find_handle), no host or cam site
    (misread or cut short too: _host_of, 'OnlyFa'), no overlay word (NOT_NAMES, one letter off too), and not
    a performer's handle cut off at either end ('mhardco' of 'rmhardco'). Most items first: text a studio
    or alias added to Stash would name in all of them. Text read a little differently in places is one entry
    (spellings): its most common spelling, the others as written, and the items of all of them."""
    seen, written = collections.defaultdict(list), {}
    for code, texts in items.items():
        for key, line in short_lines(texts).items():
            seen[key].append(code)
            written.setdefault(key, line)
    names = set(hosts) | set(PLATFORMS)
    keys = [key for key, codes in seen.items() if len(codes) >= SPELLING_ITEMS
            and not _overlay(key) and not any(n in key or n.startswith(key) or n.endswith(key) for n in names)
            and not _host_of(key, names)
            and not watermarks([written[key]], studios) and find_handle(key, performers) is None]
    out = []
    for group in spellings(keys):
        if any(_misread_host(k, names) for k in group):
            continue
        group.sort(key=lambda k: (-len(seen[k]), k))
        codes = sorted(set().union(*(seen[k] for k in group)), key=_code_order)
        if len(codes) >= min_items and not any(_cut_handle(k, performers) for k in group):
            out.append((group[0], written[group[0]], codes, [written[k] for k in group[1:]]))
    return sorted(out, key=lambda e: (-len(e[2]), e[0]))


def _cut_handle(key, performers):
    """Whether `key` is the start or the end of a performer's handle or name (of `performers`), as a watermark cut
    off reads: 'mhardco' of 'rmhardco', 'kuray' of 'katekuray', 'kitten' and 'mathema' of 'mathemakitten'. A piece
    under CUT_SHARE of the handle isn't: 'network' of 'bellanoir2026nvgnetwork' is a word of its own."""
    return len(key) >= MIN_KEY and any(h != key and len(key) >= CUT_SHARE * len(h) and (h.startswith(key) or h.endswith(key))
                                       for h in performers)


def _misread_host(key, names):
    """Whether `key` reads as a host or cam site of FUZZY_KEY letters or more misread worse than _host_of allows:
    two letters off ('cliaturbate', 'chatabate'), or its start one letter off ('onlyfar')."""
    return any(len(n) >= FUZZY_KEY and (_two_edits(key, n) or len(key) >= 6 and one_edit(key, n[:len(key)]))
               for n in names)


def _two_edits(a, b):
    """Whether a and b differ by at most two letters changed, added or left out."""
    if abs(len(a) - len(b)) > 2:
        return False
    row = list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        prev, row[0] = row[0], i
        for j, y in enumerate(b, 1):
            prev, row[j] = row[j], min(row[j] + 1, row[j - 1] + 1, prev + (x != y))
        if min(row) > 2:
            return False
    return row[-1] <= 2


def _code_order(code):
    kind, _, item = code.partition(":")
    return kind, int(item) if item.isdigit() else 0, item


def spellings(keys):
    """`keys` in groups of the same text read a little differently: one letter changed, added or left out ('mhardco',
    'ahardco', 'hardco'), or another key with two more letters at its ends, as a cut-off read ('mhard' of 'mhardco'),
    and so on along the chain
    ('qmhard'). Found by the forms with a letter left out that keys share, not by comparing every pair; no form under
    SPELLING_KEY letters counts, so short words don't meet."""
    parent = {k: k for k in keys}

    def root(k):
        while parent[k] != k:
            parent[k] = parent[parent[k]]
            k = parent[k]
        return k

    def join(a, b):
        parent[root(a)] = root(b)
    by_form = {}
    for key in keys:
        for form in _left_out(key) | {key}:
            join(key, by_form.setdefault(form, key))
    for key in keys:
        for form in (key[2:], key[1:-1], key[:-2]) if len(key) >= SPELLING_KEY + 2 else ():
            if form in parent:
                join(key, form)
    groups = collections.defaultdict(list)
    for key in keys:
        groups[root(key)].append(key)
    return list(groups.values())


def _left_out(key):
    """`key` with one letter left out, each way, of SPELLING_KEY letters or more."""
    return {key[:i] + key[i + 1:] for i in range(len(key))} if len(key) > SPELLING_KEY else set()


def _overlay(key):
    """Whether `key` starts with an overlay word of NOT_NAMES, or is one with a letter misread ('lovensg', 'ovense')."""
    return key.startswith(NOT_NAMES) or any(len(w) >= 6 and one_edit(key[:len(w)], w) or one_edit(key, w)
                                             for w in NOT_NAMES if len(w) >= 6)


def index_key(handle):
    """The key a handle is looked up by among the performer indexes' names and aliases, which hold far more people
    than a Stash library: only a handle that looks like one (_handle_like) or has FUZZY_KEY or more letters, so
    'brenda' names nobody there and 'soika_here' does. None for others."""
    key = normalise(handle)
    return key if len(key) >= FUZZY_KEY or (len(key) >= MIN_KEY and _handle_like(handle)) else None


def _handle_like(word):
    """A word that reads as a handle rather than an ordinary word: it has a digit, an underscore, or a capital
    letter after its first letter (Mary_VX, ann22, SweetAnn)."""
    word = word.rstrip(".-")
    return any(c.isdigit() or c == "_" for c in word) or any(c.isupper() for c in word[1:])


def performer_handles(performers):
    """{normalised handle or name: performer id}: names, aliases, and the last path part of each URL."""
    out = {}
    for p in performers:
        for key in performer_names(p):
            if len(key) >= 3:
                out.setdefault(key, str(p["id"]))
    return out


def look(neighbour_studios, host_ids=(), prefer=()):
    """(studio id, share) of the studio most common among the neighbours (their studio ids, None for none). A host
    is never the answer but still counts in the share, which is of the neighbours with any studio: one studio among
    24 RedGifs neighbours isn't a sure look. With `prefer` (the cam sites, for a cam recording), only those vote when
    any neighbour has one. None when no neighbour has a studio that isn't a host."""
    with_studio = [s for s in neighbour_studios if s is not None]
    votes = collections.Counter(s for s in with_studio if s not in host_ids)
    preferred = collections.Counter({s: n for s, n in votes.items() if s in prefer})
    votes = preferred or votes
    if not votes:
        return None
    top = min(votes.items(), key=lambda kv: (-kv[1], _id_order(kv[0])))
    return top[0], round(top[1] / len(with_studio), 2)


def combine(watermark, seen):
    """The guess from a watermark (a studio id or None) and the look ((id, share) or None), as measured in #29: a
    watermark wins and is sure; else the look, sure when over half the neighbours share it."""
    share = seen[1] if seen else None
    if watermark is not None:
        return {"id": watermark, "how": "watermark", "sure": True, "share": share}
    if seen is not None:
        return {"id": seen[0], "how": "look", "sure": seen[1] > SURE_SHARE, "share": share}
    return None
