# Accuracy

Measurements on a real library, used to choose StashNet's model and defaults. Each chart has its numbers in the text or table under it.

## Face model

![Right performer on top, by face model: buffalo_l 92.6%, buffalo_l with FaceNet512 and ArcFace 90.2%, FaceNet512 with ArcFace 81.4%, FaceNet512 79.7%, ArcFace 77.2%](../accuracy-model.svg)

`buffalo_l` put the right performer on top 92.6% of the time, against 77–81% for FaceNet512 and ArcFace. Combining it with them made it worse (90.2%). Immich ML and stashnet-ml run it out of the box.

## Faces per performer

![Right performer on top, by faces learned per performer: 81% with 1, 86% with 2, 88% with 4, 89% with 8, 89% with 12, 89.3% with 16](../accuracy-faces.svg)

With faces from your scenes, accuracy rises from 81% with 1 face to 89% with 8, then barely moves. StashNet keeps up to 16 anyway: matching uses each performer's average face, so more faces cost nothing at match time, and the extra ones cover angles and looks this test doesn't measure.

**Why faces from scenes.** A profile picture is one posed, well-lit, front-on shot. The frames you ask about are not: other angles, lighting, make-up, hair, and video quality. Faces learned from your scenes look like those frames:

- **Posed photos don't help.** Adding ~16 posed profile shots per performer on top gave nothing (89.4% → 89.1%).
- **Scenes with several performers count too.** Each face goes to the performer on the scene it clearly looks most like.
- **No profile picture needed.** A performer who's only ever in your scenes still gets faces.
- **Varied, not repeated.** Near-copies of a face it already has are skipped. Once a performer has their faces, they're kept: later scenes don't replace them.

## More people, more look-alikes

Every extra person in the database is another possible look-alike. Going from 1,100 to 4,600 people raised wrong guesses from 4.8% to 8.1%. So add the people who could actually be in your library:

- Add only the [external sources](../features/performer-identification.md#external-sources) and [databases](../developers/database-format.md) that fit what you collect.
- Set **Suggest genders** to the genders you want suggested.
- Your own performers, learned from your scenes, are worth more than many strangers with one profile picture each.

## Thresholds

![Right performer found against wrong performer on top: 0.25 with 8 frames (default) 83% and 8%; 0.25 with 1 frame 79% and 14%; 0.35 with 8 frames 73% and 3.5%; 0.40 with 1 frame 67% and 5%](../accuracy-thresholds.svg)

Measured on 395 held-out scenes and images with their performers added. Up and to the left is better.

| Threshold | Right performer found | Wrong performer on top | Suggestion for someone not in Stash |
|---|---|---|---|
| `0.25`, 8 frames (default) | 83% | 8% | 34% |
| `0.25`, 1 frame | 79% | 14% | 71% |
| `0.35`, 8 frames | 73% | 3.5% | 5% |
| `0.40`, 1 frame | 67% | 5% | |

Reading several frames of a clip beats one frame at every threshold. The default favours finding the performer, since you pick from the list; raise **Match threshold** for fewer, surer suggestions. Different people score 0.25 or more against each other in under 0.1% of pairs.

## Search by your tags

![Search for a tag, average precision on held-out items, tag's name against learned: 30–59 tagged items 0.07 to 0.21; 60–119 0.06 to 0.16; 120–249 0.07 to 0.20; 250–499 0.09 to 0.31; 500–999 0.14 to 0.38; 1,000 or more 0.31 to 0.57](../accuracy-tags.svg)

What searching for a tag finds when StashNet has learned it ([Your tags](../features/visual-search.md#your-tags)), against searching its name as words. 16,272 tagged items, a quarter held out by scene and gallery, held-out near-copies of training items left out; 135 tags with 5+ held-out items. Average precision: 1.0 is every tagged item first.

| Tagged items in training | Tags | Tag's name | Learned | Learned worse |
|---|---|---|---|---|
| 30–59 | 26 | 0.07 | 0.21 | 3 |
| 60–119 | 34 | 0.06 | 0.16 | 4 |
| 120–249 | 23 | 0.07 | 0.20 | 1 |
| 250–499 | 31 | 0.09 | 0.31 | 0 |
| 500–999 | 8 | 0.14 | 0.38 | 0 |
| 1,000+ | 13 | 0.31 | 0.57 | 0 |
| **All** | **135** | **0.10** | **0.26** | **8** |

On the 20 most used tags, a classifier per tag scored 0.43 against 0.26 for the tag's name, and whitening the CLIP vectors first (so every direction counts the same) took it to 0.50. That's what search uses. The scores are low partly because many items show a tag without carrying it, and those count as wrong. Measure your own library with `tests/tag_eval.py`.

## What didn't help

Tried, measured and left out.

| Tried | Instead of | Result |
|---|---|---|
| **Faces** · right performer on top | | |
| Mirrored faces, averaged with the flipped face | the face as it is | 91.1% → 91.1% |
| Each performer's best single face | their average face | 91.1% → 90.1–91.1% |
| ~16 posed profile shots per performer | faces from scenes only | 89.4% → 89.1% |
| StashDB faces as a guide when picking faces from your scenes | your scenes alone | no measurable gain |
| Combining buffalo_l with FaceNet512 and ArcFace | buffalo_l alone | 92.6% → 90.2% |
| **Search for a tag** · average precision, 20 most used tags | | |
| The tag's average picture | its name as words | 0.256 → 0.244 |
| Text mixed into the tag's classifier | the classifier alone | 0.425 → 0.413 |
| A small neural net | the classifier | +0.01–0.02, but runs on every frame of every search |
| Nearest neighbours, on markers | the classifier | 0.392 → 0.263 |
| **Suggest tags for the frame on screen** · average precision of the tags offered, held-out items | | |
| Learned tags (corrected for how common each tag is) | the tags of the 25 look-alikes, as StashGifs does | 0.54–0.57 → 0.52–0.54 |
| Look-alikes mixed with learned tags, 0.3 learned | the look-alikes alone | 0.54–0.57 → 0.57–0.59; top tag right 61–66% → 64–69%; not worth a new mode |

StashDB faces still name performers who aren't in your Stash: [external sources](../features/performer-identification.md#external-sources).
