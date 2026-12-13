# Accuracy

How often StashNet gets it right on a real library, for each feature and choice. At the end: how its model and defaults were chosen.

## Speed or accuracy

What each **Faces** choice ([Speed or accuracy](../features/face-learning.md#speed-or-accuracy)) gets right. 340 held-out scenes with a face, read as identify reads them: a moment counting double and 7 frames from the 12 s around it. Faces learned from these scenes were left out of every choice.

![Faces choices, right and wrong performer on top, 340 held-out scenes: face databases only 79.7% right and 15.3% wrong; one scene per performer 91.2% and 6.2% (recommended); all scenes and images 92.9% and 4.7%; all, full size 93.2% and 4.7%.](../accuracy-choices.svg)

| Faces | Reads | Faces from your library | Right | Wrong | No suggestion |
|---|---|---|---|---|---|
| Face databases only | nothing | 0 | 79.7% | 15.3% | 5.0% |
| One scene per performer | Stash's previews | 479 | 91.2% | 6.2% | 2.6% |
| All scenes and images | Stash's previews | 1,331 | 92.9% | 4.7% | 2.4% |
| All, full size | your files | 2,467 | 93.2% | 4.7% | 2.1% |

- **The learned choices were measured without face databases,** so the numbers are what faces from your library are worth: with StashDB's faces next to them, every choice scored 91.5% to 92.9% and hid the differences. Face databases only can't be measured without them: it was run against 59,000 people (this library's 1,277 performers, female StashDB and FansDB).
- **One scene per performer gets most of the way,** with a fifth of the faces; it's wrong about 1 time in 16, against 1 in 21 with all scenes.
- **All scenes and images from previews is about as good as full size,** with half the faces: many scenes make up for small ones.
- **With face databases only, a wrong performer on top is far more likely.** StashDB's 1 to 3 posed faces per performer look less like your frames than faces from your own scenes do, and look-alikes among 59,000 people win more often. Raise the **Match threshold** for fewer, surer suggestions.
- **Every scene here has a performer linked to StashDB or FansDB** (1,050 of 1,277 performers are linked or have a unique name there). A library with fewer links gets less from face databases only.

The script is `tests/eval_sources.py` (face databases only: `tests/eval_clip.py`).

### Previews or files

![Faces learned from Stash's previews or from the files, with no face databases, right and wrong performer on top: one scene per performer from previews 91.2% right and 6.2% wrong, from files 93.2% and 3.5%; all scenes and images from previews 92.9% and 4.7%, from files 93.2% and 4.7%.](../accuracy-sources.svg)

Faces learned again from each source with the same code, then the same 340 held-out scenes identified, read from their files. **Previews** is what Stash generated: covers, marker screenshots, scene preview videos (640×360, 12 short parts across the scene), clip previews and image thumbnails. **Files** is the video and image files. No face databases: with StashDB's faces next to them, they hide what faces from your library are worth (the same runs with them gave 91.5% to 92.9% right whatever was read).

| Faces | Learned from | Faces from your library | Performers with one | Right | Wrong |
|---|---|---|---|---|---|
| One scene per performer | previews | 479 | 297 of 660 | 91.2% | 6.2% |
| One scene per performer | files | 794 | 436 of 878 | 93.2% | 3.5% |
| All scenes and images | previews | 1,331 | 402 of 660 | 92.9% | 4.7% |
| All scenes and images | files | 2,467 | 585 of 878 | 93.2% | 4.7% |

- **From previews, one scene each costs 2 points and nearly doubles the wrong suggestions** (3.5% to 6.2%): a 640×360 frame has smaller faces, so fewer pass the size and sharpness a learned face needs, and a performer left with only their profile picture loses more often to a look-alike.
- **All scenes and images from previews is about as good as from the files,** with half the faces: many scenes make up for small faces.
- **Performers with one** counts performers in a scene or image that got at least one face from your library. Fewer are counted from previews, as clips without a preview were left out of that run.
- **So One scene per performer and All scenes and images read previews,** to keep a NAS from reading its files; **All, full size** reads the files.

The script is `tests/eval_sources.py`.

## Thresholds

![Match threshold and frames read, right performer found against wrong performer on top: 0.25 with 8 frames (default) 83% and 8%; 0.25 with 1 frame 79% and 14%; 0.35 with 8 frames 73% and 3.5%; 0.40 with 1 frame 67% and 5%.](../accuracy-thresholds.svg)

Measured on 340 held-out scenes with a face, read as identify reads them, with the default **Faces** choice (one scene per performer, from Stash's previews) and StashDB and FansDB next to it: 59,472 people. The same scenes as [Speed or accuracy](#speed-or-accuracy), but with the face databases, as most libraries run it: so the default scores 91.5% here and 91.2% in that table. Up and to the left is better.

Not in the chart: how often a performer who isn't in Stash still gets a suggestion. An earlier test (December 12, before the **Faces** choices) found 34% at the default, 71% with 1 frame, and 5% at `0.35` with 8 frames.

At the default threshold, reading 8 frames of a clip beats reading only the paused one: 91.5% against 69.7%, as the paused frame often has no face to read. The default favours finding the performer, since you pick from the list; raise **Match threshold** for fewer, surer suggestions. Different people score 0.25 or more against each other in under 0.1% of pairs.

## More people, more look-alikes

Every extra person in the database is another possible look-alike. Going from 1,100 to 4,600 people raised wrong guesses from 4.8% to 8.1%. So add the people who could actually be in your library:

- Add only the [external sources](../features/performer-identification.md#external-sources) and [databases](../developers/database-format.md) that fit what you collect.
- Set **Suggest genders** to the genders you want suggested.
- Your own performers, learned from your scenes, are worth more than many strangers with one profile picture each.

## Visual search levels

What each **Visual search** choice ([Speed or quality](../features/content-indexing.md#speed-or-quality)) keeps: the index of this library thinned to each level, against All frames.

![Visual search levels, search quality against All frames and the first update on a GPU: Quick 95% and about 9 minutes; Fewer frames 97% and about 14 minutes (recommended); All frames 100% and about 29 minutes.](../accuracy-levels.svg)

| Level | Pictures | Tag search (average precision) | Search quality | Known duplicate clip pairs found |
|---|---|---|---|---|
| Quick | 51,000 | 0.248 | 95% | 30 of 31 |
| Fewer frames | 77,000 | 0.254 | 97% | 31 of 31 |
| All frames | 158,000 | 0.262 | 100% | 31 of 31 |

- **Tag search** is average precision on 2,731 held-out items; **search quality** is that against All frames.
- **What's lost is mostly where in a scene a moment is:** to within ~30 s with All frames, ~1 min with Fewer frames, ~4 min with Quick.
- **Markers are read in full** at every level: thinning them cost the most quality, and they're 11% of the pictures.

## Search by your tags

![Search for a tag, average precision on held-out items, tag's name against learned: 30–59 tagged items 0.07 to 0.21; 60–119 0.06 to 0.16; 120–249 0.07 to 0.20; 250–499 0.09 to 0.31; 500–999 0.14 to 0.38; 1,000 or more 0.31 to 0.57.](../accuracy-tags.svg)

What searching for a tag finds when StashNet has learned it ([Your tags](../features/visual-search.md#your-tags)), against searching its name as words. 16,272 tagged items, a quarter held out by scene and gallery, held-out near-copies of training items left out; 135 tags with 5+ held-out items.

The learned search did worse than the tag's name for 8 of the 135 tags, all with under 250 tagged items.

On the 20 most used tags, a classifier per tag scored 0.43 against 0.26 for the tag's name, and whitening the CLIP vectors first (so every direction counts the same) took it to 0.50. That's what search uses. The scores are low partly because many items show a tag without carrying it, and those count as wrong. Measure your own library with `tests/tag_eval.py`.

## Your tag tree

![Search for a tag, average precision on held-out items, as tagged against counting a tag's kinds (its children in Stash) as the tag: a body tag 0.33 to 0.40; an act tag 0.77 to 0.78; a position tag 0.46 to 0.46; Tattoos 0.42 to 0.42; all 135 tags 0.26 to 0.26.](../accuracy-tag-tree.svg)

Learning a tag counts its children in Stash as the tag, where the parent is a tag in use itself ([Your tag tree](../features/visual-search.md#your-tag-tree)): a body tag's kinds count as that tag, and an act's variants as the act. This library uses [StashDB's tag tree](https://stashdb.org/tags), which sorts tags into categories (Acts, Hair Color, …) and puts only a few under the tag they're a kind of: about 30 parents are tags in use, and 1,372 items gained a tag. A body tag gained the most (0.33 → 0.40 over 3 splits), an act tag a little (0.77 → 0.78), and the other tags didn't change, as no other tag's children are used on items.

StashDB's tree puts several kinds of an act next to it under Acts, not under it; their items rank high when searching the act but count as wrong. Putting such tags under the tag they're a kind of is the change most likely to help.

## Text in frames

Reading the text in frames, on 60 scenes with a known studio (at most 2 per studio). The studio results are in [Text reading](../features/text-reading.md#studios).

![Text in frames, share of items where the text named it: a studio named, right (five frames averaged) 39 of 60 scenes (65%); a performer named (mostly fan-site handles) 7 of 60 scenes (12%); a tag named 2 of 60 scenes (3%); a clip site stored as studio, but a real studio's watermark on screen 42 of 300 clips (14%).](../text-names-found.svg)

- **Studio from the text:** five frames averaged name the right studio in 39 of 60, wrong in 0. Adding the look where no watermark was read gives 50 of 60 right.
- **Performer names** are read in 7 of 60 scenes, mostly fan-site handles. **Tag names** in 2 of 60.
- **A clip site as studio:** of 300 clips stored with a clip-hosting site as studio, 42 (14%) showed a real studio's watermark.

The full write-up is in [Text Reading (OCR)](../features/text-reading.md).

### Text from previews or files

![Text reading, the studio of 60 scenes from the text read: full size 38 right, 6 wrong, 16 none named (recommended); previews 32 right, 6 wrong, 22 none named.](../accuracy-text-sources.svg)

Another 60 scenes (46 studios), read both ways for [Previews or files](../features/text-reading.md#previews-or-files). 30 are right both ways, 8 only from the files, 2 only from the previews. Wrong is any studio but the scene's or its parent. The script is `tests/eval_text_sources.py`.

## Face model

![Right performer on top, by face model: buffalo_l 92.6%, buffalo_l with FaceNet512 and ArcFace 90.2%, FaceNet512 with ArcFace 81.4%, FaceNet512 79.7%, ArcFace 77.2%.](../accuracy-model.svg)

Measured on December 9 on 2,413 solo pictures of 119 performers, each matched against the other performers: with so few to choose from, every model scores high, so compare the models with each other, not with the tests above.

`buffalo_l` was clearly ahead of FaceNet512 and ArcFace, and combining it with them made it worse. Immich ML and stashnet-ml run it out of the box.

## Faces per performer

![Right performer on top, by faces learned per performer: 81% with 1, 86% with 2, 88% with 4, 89% with 8, 89% with 12, 89.3% with 16. Flat after 8; StashNet keeps up to 16.](../accuracy-faces.svg)

Measured on December 9, one picture at a time against the library's ~1,100 performers: more people to confuse a face with than in the model test, so the numbers are lower. What counts is the shape.

With faces from your scenes, accuracy rises as faces are added, then barely moves after about 8. StashNet keeps up to 16 anyway: matching uses each performer's average face, so more faces cost nothing at match time, and the extra ones cover angles and looks this test doesn't measure.

**Why faces from scenes.** A profile picture is one posed, well-lit, front-on shot. The frames you ask about are different: other angles, lighting, make-up, hair, and video quality. Faces learned from your scenes look like those frames:

- **Posed photos don't help.** Adding ~16 posed profile shots per performer on top gave nothing (89.4% → 89.1%).
- **Scenes with several performers count too.** Each face goes to the performer on the scene it clearly looks most like.
- **No profile picture needed.** A performer who's only ever in your scenes still gets faces.
- **Varied, not repeated.** Near-copies of a face it already has are skipped. Once a performer has their faces, they're kept: later scenes don't replace them.

## What didn't help

Tried, measured and left out.

![Faces tried and left out, right performer on top, tried against what StashNet does: mirrored faces averaged with the flipped face 91.1% against 91.1%; each performer's best single face 90.1–91.1% against 91.1%; ~16 posed profile shots per performer 89.1% against 89.4%; combining buffalo_l with FaceNet512 and ArcFace 90.2% against 92.6%.](../accuracy-tried-faces.svg)

![Search for a tag, average precision on the 20 most used tags, what StashNet does against what was tried: the tag's average picture, instead of its name as words: 0.256 against 0.244; text mixed into the classifier, instead of the classifier alone: 0.425 against 0.413; nearest neighbours, on markers, instead of the classifier: 0.392 against 0.263; rejected suggestions as extra negatives, simulated, up to 17,300: 0.288 against 0.286.](../accuracy-tried-tags.svg)

| Tried | Instead of | Result |
|---|---|---|
| **Faces** · right performer on top | | |
| StashDB faces as a guide when picking faces from your scenes | your scenes alone | no measurable gain |
| **Search for a tag** · average precision, 20 most used tags | | |
| A small neural net | the classifier | +0.01–0.02, but runs on every frame of every search |
| Guiding a tag with a part it needs (an act with the body part it involves, as words or a tag) | the classifier alone | that tag 0.756 → 0.59–0.65; same for 4 other act and position tags |
| Each tag learned only on the kinds it's used on (one tag on images and markers, another on scenes) | learned on every item | its own kinds 0.261–0.283 → 0.258–0.281; all items 0.25–0.28 → 0.17–0.22 |
| **Suggest tags for the frame on screen** · average precision of the tags offered, held-out items | | |
| Learned tags (corrected for how common each tag is) | the tags of the 25 most alike items, as [StashGifs](https://github.com/evolite/stashgifs) does | 0.54–0.57 → 0.52–0.54 |
| Those 25 items' tags mixed with learned tags, 0.3 learned | their tags alone | 0.54–0.57 → 0.57–0.59; top tag right 61–66% → 64–69%; not worth a new mode |

StashDB faces still name performers who aren't in your Stash, and are enough on their own when no faces are learned from your library: [external sources](../features/performer-identification.md#external-sources), [Speed or accuracy](#speed-or-accuracy).
