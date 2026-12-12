# Accuracy

Measurements on a real library, used to choose StashNet's model and defaults.

## Face model

![Right performer on top, by face model: buffalo_l 92.6%, buffalo_l with FaceNet512 and ArcFace 90.2%, FaceNet512 with ArcFace 81.4%, FaceNet512 79.7%, ArcFace 77.2%.](../accuracy-model.svg)

`buffalo_l` was clearly ahead of FaceNet512 and ArcFace, and combining it with them made it worse. Immich ML and stashnet-ml run it out of the box.

## Faces per performer

![Right performer on top, by faces learned per performer: 81% with 1, 86% with 2, 88% with 4, 89% with 8, 89% with 12, 89.3% with 16. Flat after 8; StashNet keeps up to 16.](../accuracy-faces.svg)

With faces from your scenes, accuracy rises as faces are added, then barely moves after about 8. StashNet keeps up to 16 anyway: matching uses each performer's average face, so more faces cost nothing at match time, and the extra ones cover angles and looks this test doesn't measure.

**Why faces from scenes.** A profile picture is one posed, well-lit, front-on shot. The frames you ask about are different: other angles, lighting, make-up, hair, and video quality. Faces learned from your scenes look like those frames:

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

![Match threshold and frames read, right performer found against wrong performer on top: 0.25 with 8 frames (default) 83% and 8%; 0.25 with 1 frame 79% and 14%; 0.35 with 8 frames 73% and 3.5%; 0.40 with 1 frame 67% and 5%.](../accuracy-thresholds.svg)

Measured on 395 held-out scenes and images with their performers added. Up and to the left is better.

Not in the chart: how often a performer who isn't in Stash still gets a suggestion. That's 34% at the default, 71% with 1 frame, and 5% at `0.35` with 8 frames.

At the default threshold, reading 8 frames of a clip beats reading 1. The default favours finding the performer, since you pick from the list; raise **Match threshold** for fewer, surer suggestions. Different people score 0.25 or more against each other in under 0.1% of pairs.

## Search by your tags

![Search for a tag, average precision on held-out items, tag's name against learned: 30–59 tagged items 0.07 to 0.21; 60–119 0.06 to 0.16; 120–249 0.07 to 0.20; 250–499 0.09 to 0.31; 500–999 0.14 to 0.38; 1,000 or more 0.31 to 0.57.](../accuracy-tags.svg)

What searching for a tag finds when StashNet has learned it ([Your tags](../features/visual-search.md#your-tags)), against searching its name as words. 16,272 tagged items, a quarter held out by scene and gallery, held-out near-copies of training items left out; 135 tags with 5+ held-out items.

The learned search did worse than the tag's name for 8 of the 135 tags, all with under 250 tagged items.

On the 20 most used tags, a classifier per tag scored 0.43 against 0.26 for the tag's name, and whitening the CLIP vectors first (so every direction counts the same) took it to 0.50. That's what search uses. The scores are low partly because many items show a tag without carrying it, and those count as wrong. Measure your own library with `tests/tag_eval.py`.

## Your tag tree

![Search for a tag, average precision on held-out items, as tagged against counting a tag's kinds (its children in Stash) as the tag: Ass 0.33 to 0.40; Blowjob 0.77 to 0.78; Doggy Style 0.46 to 0.46; Tattoos 0.42 to 0.42; all 135 tags 0.26 to 0.26.](../accuracy-tag-tree.svg)

Learning a tag counts its children in Stash as the tag, where the parent is a tag in use itself ([Your tag tree](../features/visual-search.md#your-tag-tree)): Big Ass and PAWG count as Ass, Sloppy and Double Blowjob as Blowjob. This library uses [StashDB's tag tree](https://stashdb.org/tags), which sorts tags into categories (Acts, Finishers, Hair Color, …) and puts only a few under the tag they're a kind of: about 30 parents are tags in use, and 1,372 items gained a tag. Ass gained the most (0.33 → 0.40 over 3 splits), Blowjob a little (0.77 → 0.78), and the other tags didn't change, as no other tag's children are used on items.

StashDB's tree has Deepthroat, Face Fuck and Gagging next to Blowjob under Acts, not under it, and Cum in Mouth, Facial and Cum on Tits next to Cumshot under Finishers; their items rank high when searching Blowjob or Cumshot but count as wrong. Putting such tags under the tag they're a kind of is the change most likely to help.

## Text in frames

Reading the text in frames, on 60 scenes with a known studio (at most 2 per studio). The studio results are in [Text reading](../features/text-reading.md#studios).

- **Studio from the text:** five frames averaged name the right studio in 39 of 60, wrong in 0. Adding the look where no watermark was read gives 50 of 60 right.
- **Performer names** are read in 7 of 60 scenes, mostly OnlyFans handles. **Tag names** in 2 of 60.
- **RedGifs as studio:** of 300 clips stored with RedGifs as studio, 42 (14%) showed a real studio's watermark.

The full write-up is in [Text Reading (OCR)](../features/text-reading.md).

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
| Guiding a tag with a part it needs (Blowjob needs "penis", as words or your Big Dick tag) | the classifier alone | Blowjob 0.756 → 0.59–0.65; same for Deepthroat, Cumshot, Doggy Style and Handjob |
| Each tag learned only on the kinds it's used on (Blowjob on images and markers, Hairless Pussy on scenes) | learned on every item | its own kinds 0.261–0.283 → 0.258–0.281; all items 0.25–0.28 → 0.17–0.22 |
| Rejected suggestions as extra negatives (simulated, up to 17,300) | no feedback | 0.288 → 0.286, 0.262 weighted 10× |
| **Suggest tags for the frame on screen** · average precision of the tags offered, held-out items | | |
| Learned tags (corrected for how common each tag is) | the tags of the 25 most alike items, as [StashGifs](https://github.com/evolite/stashgifs) does | 0.54–0.57 → 0.52–0.54 |
| Those 25 items' tags mixed with learned tags, 0.3 learned | their tags alone | 0.54–0.57 → 0.57–0.59; top tag right 61–66% → 64–69%; not worth a new mode |

StashDB faces still name performers who aren't in your Stash: [external sources](../features/performer-identification.md#external-sources).
