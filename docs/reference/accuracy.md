# Accuracy

What each feature gets right on a real library, and which choice to pick.

## Speed or accuracy

![Performers choices, right and wrong performer on top: indexes only 79.7% right and 15.3% wrong; one scene per performer 91.2% and 6.2% (recommended); all scenes and images 92.9% and 4.7%; all, full size 93.2% and 4.7%.](../accuracy-choices.svg)

- **One scene per performer** is the one to pick.
- **All scenes and images** is about as good, but reads more of your library.
- **Performer indexes only** when nothing is learned from your library.
- With a large performer index alongside, the choice matters less.

## Thresholds

- The default (`0.25`) finds the right performer about 9 times in 10.
- `0.35` gives fewer, surer suggestions.
- 8 frames of a clip beat the paused frame alone: 91.5% against 69.7%.

## Pictures per performer

- Accuracy levels off at about 8 pictures; StashNet keeps up to 16 at no cost.
- Pictures from your scenes beat profile pictures.

## More people, more wrong suggestions

- 1,100 → 4,600 people raised wrong suggestions from 4.8% to 8.1%.
- Add only the [indexes](../developers/index-format.md) and **Suggest genders** that fit your library.

## Visual search levels

![Visual search levels, search quality against All frames and the first update on a GPU: Quick 95% and about 9 minutes; Fewer frames 97% and about 14 minutes (recommended); All frames 100% and about 29 minutes.](../accuracy-levels.svg)

- **Fewer frames** is the one to pick: 97% of the quality in half the time.
- Fewer frames place a moment less exactly: ~30 s, ~1 min, ~4 min.

## Search by your tags

![Search for a tag, average precision, tag's name against learned: 30–59 tagged items 0.07 to 0.21; 60–119 0.06 to 0.16; 120–249 0.07 to 0.20; 250–499 0.09 to 0.31; 500–999 0.14 to 0.38; 1,000 or more 0.31 to 0.57.](../accuracy-tags.svg)

- Learned tags beat a tag's name in every size group.
- Check the results for tags with under 250 items.

## Your tag tree

- Child tags count toward their parent: body tags gained most (0.33 → 0.40).
- Putting a tag's kinds under it in Stash helps most.

## Text from previews or files

![Text reading, the studio of 60 scenes from the text read: full size 38 right, 6 wrong, 16 none named (recommended); previews 32 right, 6 wrong, 22 none named.](../accuracy-text-sources.svg)

- **Full size** names more studios; **Previews** avoids network reads on a NAS.

## The model

![Right performer on top, by model: buffalo_l 92.6%, buffalo_l with FaceNet512 and ArcFace 90.2%, FaceNet512 with ArcFace 81.4%, FaceNet512 79.7%, ArcFace 77.2%.](../accuracy-model.svg)

- `buffalo_l` beat the others; combining models made it worse.
