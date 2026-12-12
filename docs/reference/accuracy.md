# Accuracy

These are measurements on a real library, used to choose StashNet's model and defaults.

![What was measured: buffalo_l 92.6% right against 77–81% for FaceNet512 and ArcFace; accuracy rises from 81% with 1 face per performer to 89% with 8, then flat; no gain from mirroring, the best single face, posed photos or crawled StashDB pictures, and more people raised wrong guesses; for search, a tag's average picture, text mixed into a tag classifier, a neural net and nearest neighbours gave no gain](../experiments.svg)

## Findings

- **Model:** `buffalo_l` was right 92.6% of the time, against 77–81% for FaceNet512 and ArcFace. Immich runs it out of the box.
- **Faces per performer:** accuracy rises from 81% with 1 face to 89% with 8, then stays flat. StashNet learns from the scenes your performers are in, up to 16 faces each.
- **No gain:** mirrored faces, matching against a performer's best single face instead of their average face, extra posed photos, and faces learned from crawled StashDB pictures.
- **More people:** a bigger database raises the chance of a wrong guess: from 4.8% to 8.1% going from 1,100 to 4,600 people.
- **Search queries learned from your tags** (average precision on held-out tagged items, 20 most used tags): a classifier per tag scores 0.43 against 0.26 for the tag's name as text. A tag's average picture (0.24), text mixed into the classifier (0.41), a neural net (+0.01–0.02) and nearest neighbours (worse on markers) gave no gain over it. Search uses the text today.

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
