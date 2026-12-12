# Accuracy

These are measurements on a real library, used to choose StashNet's model and defaults.

[![What was measured: buffalo_l puts the right performer on top 92.6% of the time against 77–81% for FaceNet512 and ArcFace; accuracy rises from 81% with 1 face per performer to 89% with 8, then flat](../experiments.svg)](../experiments.svg){ target="_blank" title="Open full size" }

[![What didn't help: mirrored faces, the best single face, posed photos and StashDB faces as a guide gave no gain, and more people raised wrong guesses from 4.8 to 8.1%; for search, a tag's average picture, text mixed into a tag classifier, a neural net and nearest neighbours gave no gain over a classifier per tag](../no-gain.svg)](../no-gain.svg){ target="_blank" title="Open full size" }

## Findings

- **Model:** `buffalo_l` was right 92.6% of the time, against 77–81% for FaceNet512 and ArcFace. Immich runs it out of the box.
- **Faces per performer:** with faces from your scenes, accuracy rises from 81% with 1 face to 89% with 8, then barely moves (89.3% with 16). StashNet keeps up to 16 anyway: matching uses each performer's average face, so more faces cost nothing at match time, and the extra ones cover more angles and looks than this test measures.
- **No gain:** mirrored faces, matching against a performer's best single face instead of their average face, extra posed photos, and using a performer's StashDB faces as a guide when picking their faces from your scenes. (StashDB faces still name performers who aren't in your Stash: [external sources](../features/performer-identification.md#external-sources).)
- **More people:** every extra person is another possible look-alike. Going from 1,100 to 4,600 people raised wrong guesses from 4.8% to 8.1%. So add the people who could actually be in your library, not everyone there is:
    - Add only the [external sources](../features/performer-identification.md#external-sources) and [databases](../developers/database-format.md) that fit what you collect.
    - Set **Suggest genders** to the genders you want suggested.
    - Your own performers, learned from your scenes, are worth more than many strangers with one profile picture each.
- **Search queries learned from your tags** (average precision on held-out tagged items, 20 most used tags): a classifier per tag scores 0.43 against 0.26 for the tag's name as text. A tag's average picture (0.24), text mixed into the classifier (0.41), a neural net (+0.01–0.02) and nearest neighbours (worse on markers) gave no gain over it. Search uses the classifier, with the CLIP vectors whitened first: [Search by your tags](#search-by-your-tags).

## Why faces from scenes

A profile picture is one posed, well-lit, front-on shot. The frames you ask about are not: other angles, lighting, make-up, hair, and video quality. Faces learned from your scenes look like those frames, so matching gets easier:

- **Faces from scenes help, posed ones don't.** Going from 1 to 8 faces from your scenes raised accuracy from 81% to 89%. Adding ~16 posed profile shots per performer on top gave nothing (89.4% → 89.1%), see the charts above. What counts is faces as they look in your videos.
- **Scenes with several performers count too.** Most scenes have more than one person, so StashNet learns from those as well: each face goes to the performer on the scene it clearly looks most like.
- **No profile picture needed.** A performer who's only ever in your scenes still gets faces.
- **Varied, not repeated.** Near-copies of a face it already has are skipped, so a performer's faces come from different scenes and angles. Once a performer has their faces, they're kept: later scenes don't replace them.

---

## Search by your tags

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

Whitening the CLIP vectors before learning (so every direction counts the same) made the most difference: 0.43 → 0.50 on the 20 most used tags. The scores are low partly because many items show a tag without carrying it, and those count as wrong. Measure your own library with `tests/tag_eval.py`.

---

## Thresholds

Measured on 395 held-out scenes and images with their performers added:

| Threshold | Right performer found | Wrong performer on top | Suggestion for someone not in Stash |
|---|---|---|---|
| `0.25`, 8 frames | 83% | 8% | 34% |
| `0.25`, 1 frame | 79% | 14% | 71% |
| `0.35`, 8 frames | 73% | 3.5% | 5% |
| `0.40`, 1 frame | 67% | 5% | |

Reading several frames of a clip is better than one frame at every threshold. Different people score 0.25 or more against each other in under 0.1% of pairs.
