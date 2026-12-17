"""Lookalikes: the performers whose faces look most like one of yours (the lookalikes mode). Everyone is compared by
their average face in the people index, so it reads no picture and asks no ML server.
"""

import stashnet_core as core
import stashnet_gallery
import stashnet_identify

OTHERS = 24  # people outside your library answered by default


def lookalikes(conn, args):
    """{item: {type: performer, id}, limit?} -> {problem, faces, performers: [{id, score}], others: [a match as
    identify's, with faces and gender]}: every performer of yours with a face known, and the `limit` most alike people
    of your performer indexes who aren't in your Stash, both most alike first. One call is enough to show, filter and
    sort a whole page. faces counts the pictures the performer is known by. Problems: gallery_empty, not_learned."""
    item = args.get("item")
    item = item if isinstance(item, dict) else {}
    performer, limit = str(item.get("id") or ""), int(args.get("limit") or OTHERS)
    if item.get("type") != "performer" or not performer:
        raise ValueError("lookalikes needs an item: {type: performer, id}")
    if limit < 1:
        raise ValueError("limit is at least 1")

    def answer(problem, faces=0, performers=(), others=()):
        return {"problem": problem, "faces": faces, "performers": list(performers), "others": list(others)}

    stash = core.Stash(conn)
    index = stashnet_gallery.load_index(stash, stashnet_gallery.Gallery(conn))
    if index is None:
        return answer("gallery_empty")
    row = next((row for row, local_id in index.local.items() if str(local_id) == performer), None)
    if row is None:
        return answer("not_learned")
    scores = index.centroids @ core.np.asarray(index.centroids[row], core.np.float32)
    yours = [{"id": str(local_id), "score": round(float(scores[r]), 3)}
             for r, local_id in index.local.items() if r != row]
    outside = scores.copy()
    outside[list(index.local)] = -2.0  # below any likeness: yours are answered on their own
    found = [{**stashnet_identify.match_entry(score, person), "faces": person["faces"], "gender": person.get("gender")}
             for score, person in index.top(outside, (), -1.0, limit)]
    others = []
    for match in stashnet_identify.relink(stash, found):  # someone added to Stash since the index was built is yours
        if not match["local"]:
            others.append(match)
        elif match["id"] != performer:
            yours.append({"id": match["id"], "score": match["score"]})
    yours.sort(key=lambda p: -p["score"])
    return answer(None, index.person(row)["faces"], yours, others)
