# Accuracy

What each feature gets right on a real library, and which choice to pick.

## Speed or accuracy

![Performers choices, right and wrong performer on top: indexes only 79.7% right and 15.3% wrong; one scene per performer 91.2% and 6.2% (recommended); all scenes and images 92.9% and 4.7%; all, full size 93.2% and 4.7%.](../accuracy-choices.svg)

**One scene per performer** is the one to pick: 91.2% right and 6.2% wrong, reading Stash's previews. **All scenes and images** is about as good (92.9% right) but needs more of your library. **All, full size** is slightly better again (93.2%) but reads your files over the network on a NAS. **Performer indexes only** gets 79.7% right and 15.3% wrong: use it when no performers are learned from your library.

- **Previews or files:** reading Stash's previews costs about 2 points with **One scene per performer**, and almost nothing with **All scenes and images**. On a NAS, choose one of those two.
- **With a large performer index alongside,** every choice scores between 91.5% and 92.9%, so the choice matters less.
- **Performer indexes only** depends on how many performers in your library are linked to an index. The fewer that are, the less it gets right.

## Thresholds

With the default **Match threshold** (0.25), the right performer is found about 9 times in 10. Raise it to 0.35 for fewer, surer suggestions: fewer wrong performers on top, but fewer right ones too.

- A performer who isn't in your library still gets a suggestion about a third of the time at the default. Raising the threshold cuts that.
- Reading 8 frames of a clip beats reading only the paused frame (91.5% against 69.7%), since the paused frame often shows no one clearly.

## Pictures per performer

Accuracy rises as examples are added, then levels off at about 8. StashNet keeps up to 16, because matching uses each performer's average, so extra examples cost nothing at match time.

Examples from your scenes match the frames you ask about better than a profile picture does. Posed photos added nothing in testing, so a performer who only appears in your scenes still gets suggestions.

## More people, more wrong suggestions

Each extra performer is another chance of a wrong suggestion: about 1,100 to 4,600 people raised wrong suggestions from 4.8% to 8.1%. Add only people who could be in your library:

- Add only the [indexes](../developers/index-format.md) that fit what you collect.
- Set **Suggest genders** to the genders you want suggested.
- Your own performers, learned from your scenes, are worth more than many performers with one profile picture each.

## Visual search levels

![Visual search levels, search quality against All frames and the first update on a GPU: Quick 95% and about 9 minutes; Fewer frames 97% and about 14 minutes (recommended); All frames 100% and about 29 minutes.](../accuracy-levels.svg)

**Fewer frames** keeps 97% of the search quality of **All frames**, and its first update on a GPU takes about 14 minutes instead of 29. **Quick** keeps 95% in about 9 minutes.

What's lost is mostly where in a scene a moment is: found to within about 30 s with **All frames**, about 1 min with **Fewer frames**, and about 4 min with **Quick**. Markers are read in full at every level.

## Search by your tags

![Search for a tag, average precision, tag's name against learned: 30–59 tagged items 0.07 to 0.21; 60–119 0.06 to 0.16; 120–249 0.07 to 0.20; 250–499 0.09 to 0.31; 500–999 0.14 to 0.38; 1,000 or more 0.31 to 0.57.](../accuracy-tags.svg)

Learned tags beat searching a tag's name as words in every size group, and the gain grows with the number of tagged items: from 0.31 to 0.57 for tags with 1,000 or more items. Learned search was worse for 8 of 135 tags, all with under 250 tagged items. For a small tag, check the results before relying on them.

## Your tag tree

Learning a tag can count its child tags in Stash as the tag, when the parent is itself a tag in use. Body tags gained the most (from 0.33 to 0.40 average precision), act tags a little, and the other tags didn't change.

Putting a tag's kinds under the tag they belong to is the change most likely to help.

## Text from previews or files

![Text reading, the studio of 60 scenes from the text read: full size 38 right, 6 wrong, 16 none named (recommended); previews 32 right, 6 wrong, 22 none named.](../accuracy-text-sources.svg)

**Full size** names the right studio in more scenes than **Previews** (38 of 60 against 32), with 6 wrong either way. Previews are smaller, so small watermarks go unread. On a NAS, **Previews** avoids reading files over the network, at the cost of a few studios.

## The model

![Right performer on top, by model: buffalo_l 92.6%, buffalo_l with FaceNet512 and ArcFace 90.2%, FaceNet512 with ArcFace 81.4%, FaceNet512 79.7%, ArcFace 77.2%.](../accuracy-model.svg)

`buffalo_l` beat the other models tested, and combining it with them made it worse. Immich ML and stashnet-ml run it out of the box.
