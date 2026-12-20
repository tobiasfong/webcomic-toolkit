# webcomic-toolkit — working rules

This is the canonical rules file for every agent harness (Codex, Cursor,
Gemini, Kimi, Antigravity and the rest read `AGENTS.md`); Claude Code reads it
through a one-line import in `CLAUDE.md`. Edit this file, never that one.
Each server carries its own short `AGENTS.md` pointing at its manual.

Read this before generating or editing any character art. These rules exist
because each one was broken in practice and cost real time.

## FLUX 3 Klein — the rendering model since 2026-10-17

Adopted after a side-by-side against FLUX.1 on the cases FLUX.1 had failed.
The author's verdict: "better in all aspects". Character art is being
regenerated on it from scratch. **Both image servers are Klein only**: the
character server since its v2.0.0 (`servers/character-panel-mcp/klein_workflow.py`)
and the background server since its v3.0.0 (`servers/webcomic-background-mcp/klein.py`).
Their CHANGELOGs record what replaced each FLUX.1 part. The anime-production
server's `edit_frame` moved too, in its v2.0.0. **FLUX.1 is uninstalled**
(2026-10-17): its last user, a camera-angle script (Kontext plus a camera
LoRA) in the game's own tools, could no longer run once the servers dropped
FLUX.1, and was deleted with the other scripts in the same state. Its model
files — both Q6_K GGUFs, the ControlNet, T5 and CLIP-L, the LoRAs and the VAE,
32.4 GB — are gone. Nothing in this repo loads them.

### Setup

- **A separate ComfyUI**, v0.41, at `C:/AI/ComfyUI_flux3`, port **8189**,
  started on first use by `klein_workflow.ensure_running()`. The main ComfyUI
  (v0.25.1, port 8188) is deliberately NOT upgraded: it runs the music model
  and the matting model through add-ons never tested on v0.41, and upgrading it
  would risk both to gain nothing Klein needs. Matting still runs there, so
  both are up during character work. LTX-2.5 runs on THIS one (8189), next to
  Klein; see the video chapter.
- **Files**, from BFL's own `flux-3-image-klein-comfy` repo:
  `flux3_image_klein_sd_int8_convrot` (the `_sd_` files are the step-distilled
  model), `qwen3vl_4b_int8_convrot`, `flux2-vae`. **INT8, not FP8**: an Ampere
  card has INT8 tensor cores and no native FP8; NVFP4 needs Blackwell. The repo
  is gated, and **each BFL repo needs its own license click** — accepting the
  main Klein repo does not cover the ComfyUI one.
- **The 9B prompt upsampler in that repo is left OFF on purpose.** It rewrites
  the prompt before generation, and every prompting rule in this file assumes
  the prompt the model sees is the one that was written.
- **Speed**, measured on the 6 GB card: 18 s text-to-image, 38–78 s with
  references, 86 s for a 2560x1024 four-view sheet. FLUX.1 took ~225 s to
  generate and ~8 min for a Kontext edit.
- **License**: FLUX Kommunity License v1.0 — commercial OUTPUT generation for a
  user under US$5M gross annualized revenue, outputs not owned by the licensor.
  Staying qualified needs content filtering OR human review of outputs (the
  author reviews every render) and AI disclosure where the law requires it.
  Outputs must not be used to train models for commercial use, so a style LoRA
  would train on approved art, never on Klein renders.

### What it changes, measured

| | FLUX.1 | Klein |
|---|---|---|
| two characters in one render | attribute bleed; solo renders plus a hand composite | **held on 3 of 3 seeds**, both re-posed, no bleed |
| placing an effect | not steerable — a seal landed to one side twice | **98%** of the effect's glow inside its layout box |
| turnaround sheet | profiles collapse toward front; strangers appear | four true views in one render, each in its own box, **0.0%** of figure pixels outside the boxes |
| overhead floor | a hard-edged spotlight pool (center/edge 2.31, 1.64) | **1.06**, with no fix applied |
| a hand resting on a cheek | 0 of 8 renders | worked, **1 of 1** — one sample, not yet a rate |
| a full CG | figure, matte, plate and composite by hand | **one render**, room and light included |

That last row changes the workflow more than any other: the solo-figure,
matte, plate and composite procedure below is now the EXCEPTION, for scenes
where something genuinely cannot be generated together.

### What it does not fix, and the traps it adds

1. **FLUX.1 LoRAs cannot load.** 0 of the manhwa LoRA's 494 layers exist in
   Klein — same brand, different internal design (28 single blocks to FLUX.1's
   38, fused attention). Its native style was accepted instead.
2. **When the asked-for pose matches the reference's pose, Klein COPIES the
   reference** — flaws included: a figure's bad hands came straight through
   from her reference. Identity survives a pose change; it is a same-pose
   request that turns into a copy.
   **It copies the reference's CROP too.** Measured 2026-10-17 on a whole
   cast: front-facing sprites from tight sheet crops came back cut off at
   the head or feet 17 times in 40, and new seeds did not help (7 of 8 cut
   again). Padding the reference to ~18% more height, on its own backdrop
   color, fixed all 9 retried (0 cut); padded references for a second set
   were cut 2 in 54, and text-only renders 0 in 54. Pad every reference
   before a same-pose request.
3. **A layout box sets SIZE as well as place.** A hand asked to fill a 220x166
   box came back 220x166 and swollen. Size boxes to the thing.
4. **A box does not decide which side of a hand the thumb grows on.** Handedness
   is still not steerable, same as FLUX.1.
5. **Even a boxed edit redraws the whole frame** — 18.5 of mean change outside
   the box. `edit_region()` makes it local by pasting back only the region:
   **0.000** outside. Feather the paste onto the version being edited, never
   onto an original that still holds the old content, or the old fingertips
   show through the new ones as ghosts.
5a. **⚠ `edit_region()` does not use the box edit the way BFL built it**
   (found 2026-11-26 by reading BFL's own template,
   `image_flux3_klein_distilled_image_edit.json` in the v0.41 template package,
   and the `Flux3LayoutPrompt` node in `comfy_extras/nodes_flux.py`, after a
   night of box edits that copied the old hand back or drew blobs). Three
   differences:
   1. **The prompt.** The template's note: "write a full caption of the
      result, with the edit folded in." `edit_region()` sends an INSTRUCTION
      ("Redraw only the hand ... Keep everything else exactly as it is").
   2. **The box.** A layout box is an OBJECT with its own description, cited in
      the prompt as `<obj_1>`, `<obj_2>`. `edit_region()` labels its box "the
      region to redraw" and never cites it, which tells Klein to place an
      object called "the region to redraw". The box should carry the
      description of the new thing ("her slender right hand hanging relaxed
      below her sleeve cuff, back of the hand outward, thumb in front, four
      fingers together") and the caption should name it as `<obj_1>`.
   3. **The reference's name.** The template cites references as
      `<ref_image_0>`, `<ref_image_1>`, in order; this stack says "image 1".
      "Image 1" has held identity in hundreds of renders, so this one may not
      matter; it is listed because it differs from the template.

   What does NOT change: the edit is not masked. Klein regenerates the whole
   frame with the source as a reference, so the paste-back in rule 5 stays.

   **Tested 2026-11-26: the template's way alone did NOT fix a hand — 0 of 3.**
   `box_edit_bfl.py` (in a scene's output folder) did all three the template's
   way on one rejected hanging hand: a full caption, the box described and cited
   as `<obj_1>`, the source as `<ref_image_0>`. All three seeds returned the
   OLD hand, near pixel for pixel. That is trap 2 again: the box asked for a
   hand in the pose the reference already shows, so Klein copied it. The
   old-method tries on the same hand failed the same way (copies) or, blanked
   first, drew blobs and flat patches. So the box edit is not "unused right" so
   much as bound by the same-pose copy rule.
   Then a box asking for a DIFFERENT pose (the same hand turned palm-out) and
   one naming "a clearly visible thumb" first: **0 of 6, every one the old hand
   again** (mean change inside the box 8.9 to 11.6 of 255).
   ⚠ **Those nine tests are NOT a verdict on the method: their box was only
   38 px wide**, under the ~40 px floor below which Klein box edits are already
   known to fail (an orange blob, a gray patch, ghosts; the fix that worked was
   boxing the WHOLE hand at ~90 px). Box edits of hands at 60-90 px did change
   the hand the same night (six different sword hands, one of them shipped).
   Re-test the template's way with a properly sized box before drawing any
   conclusion.

   **⭐ The real cause (found later the same night, from BFL's bounding-box
   docs, docs.bfl.ml/flux_3/flux3_image_bounding_boxes): our ROW FORMAT.**
   `layout()` writes `{id, desc, bbox}`: the GENERATION layout row. An EDIT row
   is `{"id", "from", "src_bbox", "tgt_bbox", "desc"}`, and its type comes
   from the fields:
   - Keep: `from: "ref_image_0"`, `src == tgt`.
   - Move: `from: "ref_image_0"`, `src != tgt`.
   - Remove: `from: "ref_image_0"`, `tgt_bbox: null`.
   - New: `from: null`, `src_bbox: null`, `tgt_bbox` set. This is the only
     row that asks for FRESH content.
   Coordinates are `[top, left, bottom, right]`, 0-1000. The prompt is a short
   INSTRUCTION followed by a space and the JSON rows: "In `<ref_image_0>`,
   remove ... `<old_1>` and draw ... `<new_1>` in its place. Keep the rest of
   the image completely unchanged." State the change in both the instruction
   and the rows.
   Nothing we sent ever said `from: null`, so Klein carried the reference's
   content over: that is why every box edit "copied" the old hand.
   **Measured on the same hand, 3 seeds (`box_edit_rows.py`): a Remove row for
   the old hand + a New row in the same box changed it by a mean of 30.8,
   10.1 and 36.9 of 255, against ~6-12 for every earlier format.** Two of
   three drew a genuinely new hand. Their quality still needs work (stiff,
   long fingers), but the edit now edits. `edit_region()` must be rewritten
   to this format.
   A masked partial redraw (VAE-encoded frame, `SetLatentNoiseMask`, denoise
   0.3-0.5, `harmonize.py`) changed a pasted hand by only ~6 of 255 at every
   level: no use for blending on this model.
6. **Erasing to a flat color before redrawing cuts both ways.** On a pale floor
   it produced a clean new hand. On a dark textured floor the flat patch was
   read as the new hand's SILHOUETTE and filled as a paper cutout.
7. **Hands are still the weak point. PREVENT them in the prompt; repairing one
   in place does not work.** Measured 2026-11-12 on a fixed set of twelve hard
   poses (sword grip, salute, crossed arms, wave, point, hands at the sides),
   one seed each, every hand graded by the author as ship-or-not:

   | how the figure was made | hands he would ship |
   |---|---|
   | usual short prompt, 832x1216 | 4 of 21 |
   | same prompt and seed, 1248x1824 | 9 of 21 |
   | **each hand spelled out** (see below), 832x1216, text-only | **8 of 12** (short prompt: 2 of 11) |
   | each hand spelled out, 1248x1824 | 6 of 11 text-only, 3 of 12 from a reference |
   | a hand drawn as the WHOLE picture, 1024x1024 | 10 of 12 |
   | `fix_hands` (4x redraw) on rejected hands, 3 seeds each | 1 of 12 |
   | three other in-place repairs (donor hand + blend; inpaint hand; inpaint sleeve + hand) | 1 of 36 |
   | finishing a missing thumb on an otherwise good hand (redraw or inpaint of the thumb area) | 0 of 7 |

   - **Spell out each hand.** BFL's own prompt-upsampler instruction (in the
     v0.41 template) shows the caption Klein was trained on: medium and style
     FIRST, then scene and light, then the subject, 100-350 words, with frame
     positions and relations stated. Ours were ~50 words, style last, hands
     never described. A hand sentence looks like: "Her right arm, at
     frame-left, is raised with the open palm facing the viewer, four fingers
     together pointing up and the thumb held out to the side." Add a sentence
     that the whole figure is in frame down to the shoes, or the long caption
     pulls the camera in and crops the legs.
   - **A bigger render adds nothing once the hands are spelled out**, at 2.5x
     the time. It helped only the short prompt.
   - **Figures re-posed from a reference stay near one hand in three** under
     every setting tried. That is the open problem.
   - **Klein copies its reference's hands, good or bad**: six of six copies of
     a good-handed sprite passed; none of six from a sprite with a six-fingered
     hand did. Check a reference's hands before building on it.
   - **`fix_hands` rebuilds the hand it is shown**, defects included: its
     record is 1 of 12 here and 2 of 40 on a two-figure CG. The earlier note
     that it "got usable hands in one or two sheets" was one sprite, not a
     rate. `touch_up` on one small defect is a different, smaller job.
   - Never patch hand pixels in code -- every such patch made a new defect.
   - One seed per pose: differences of two or three hands are within luck.
     The large gaps are the findings.
8. **Color words are taken literally.** "Cheeks flushed deep red with fever"
   came back looking like heavy makeup. The author's own sentence — "sick with
   a fever, sleeping, perspiring and breathing heavily" — gave a believable
   fever. Describe the state, not the paint.
9. **The learned matte leaves a pale fringe** — opaque slivers of backdrop
   between hair strands and along the outline. Un-premultiplying against the
   backdrop made it WORSE (it trusts the matte's alpha, and the alpha is what
   is wrong). `klein_workflow.clean_matte()` flood-fills the backdrop from the
   frame edge, which stops dead at Klein's black outline: the outermost 2 px
   fell from a brightness of 51 to 19, the ink itself.

### ⭐ A CG OR NEW POSE FROM AN APPROVED SPRITE — the recipe, every time

The full lesson is "THE EXPRESSION RIDES ON THE REDRAW" in
`servers/visual-novel-mcp/WORKFLOW.md`. It lives HERE as well because that
file is not loaded at the start of a session and it was not read: on
2026-11-24 seven CG takes broke it, one way after another, until the author
asked what the workflow file was for.

1. **The approved sprite, PADDED on its own backdrop, is the only image.**
2. **Ask for a VIEW the sprite is not in** — side profile, three-quarter,
   from behind. Asked for the view it already has, Klein copies it, and the
   CG reads as the sprite pasted on a background.
3. **The place goes in WORDS. No plate image.** A plate brings its own
   camera: given a front-on plate and a front-facing sprite, four layouts in
   a row came back frontal however the words and boxes asked for a side view.
4. **One plain sentence.** No layout boxes, no piled-on pose wording.
5. **For a pose or angle words cannot reach, a SECOND reference supplies the
   pose** and the prompt names each image's job (BFL's own pose guidance:
   "The person from image 1 in the exact pose from image 2"). Use a render
   this stack made, never a found picture.

A creature's back view made this way was approved first time on the same day.

### Expressions on Klein — a whole new body, rendered from scratch

The author's rule, 2026-10-17: **"Body can move."** An expression is its own
full body, rendered from scratch and matted. Body language and posture follow
the mood, and a pose that shifts with the face makes the change easier to see.
`generate_expression` in the character server does this.

- **Render from the character's reference with the base body's pose and prompt,
  plus the expression words, on a DIFFERENT seed** — the approved expressions
  used the base's seed + 5000. Reusing the base's own seed froze the posture (a
  mean change of 0.5 of 255), which reads as static.
- **Never paste a face onto the base.** That was built the same day on the idea
  that the body must not move, and it broke: on bodies rendered from text alone
  the new render differed from its base by a mean of 7 to 46, and the pasted
  faces lost the hair strands crossing them.
- **A candidate "copied" from the base picture** — the base itself as the
  reference, asked to repeat it with a new face — was rejected on sight as "bad
  and unnatural". From scratch was "excellent and more natural".
- **Redrawing only the face in place came back cartoonish**: ~80 px wide in a
  full-body render, the same resolution failure as the childish face.
- **Ask for SMALL expressions.** "Cheeks raised" and "mouth dropped open" came
  back "way too cartoonish"; a closed-mouth smile with the corners lifted only
  slightly did not.
- **The game wires expressions by name** (`smile`, `anger`, `laugh`). Make
  exactly the ones it already has; a new name means rewiring every sprite.
- **Keep expression words OUT of a base body's pose** ("a calm neutral
  expression"), or the expression render is asked for two at once.

### FLUX.1 rules in this file that do NOT hold on Klein

- "Every mechanism binds one reference to one generation" — FLUX.1 only.
- The multi-character workflow's solo-figure step — on Klein, try both
  characters' references in one render first.
- "Profiles come from sheets; back views from single views" — one boxed
  Klein sheet gives both.
- Tiling an overhead floor to kill the spotlight — not needed.

Everything else stands until it is re-tested on Klein: the negation rules,
naming the state rather than the parts, "tall fills the canvas", the token
economy. Re-test before deleting any of it.

⚠ **The FLUX.1-era sections below name functions that no longer exist** —
`flux_workflow.generate()`, `edit_image()`, `img2img()`, `clean_backdrop`,
Kontext, ControlNet and the LoRAs went with the character server's v2.0.0.
They are kept for what they observed about prompts and pictures, not as
instructions to call anything. The Klein equivalents: `klein_workflow.generate()`
with `refs=` for anything that needs a likeness, `edit_region()` for a boxed
edit, and a reference image where a ControlNet guide or an img2img seed used
to go.

## Model quantization — what bit depth taught (FLUX.1, 2026-08-10)

FLUX.1 is retired, but the measurement behind its Q6_K choice is the general
rule for any quantized model here:

| task | Q3_K_S -> Q6_K |
|---|---|
| Kontext REPAIR of a damaged hand | fused blobs -> visibly better, but still only bases the artist drew on |
| Panel GENERATION, same seed and prompt | **identical — no visible difference, no character drift** |

**Quantization error surfaces when the task is HARD.** Repair reconstructs
destroyed structure from corrupted pixels, right at the edge of the model's
capability, and 3.3 bits per weight was not enough — hands came back as fused
blobs. Generation from a good prompt has headroom, and the extra precision
bought nothing visible. Q6 was also faster (225 s against Q3's 339 s) and
lighter: low K-quants are more expensive to unpack per operation. Klein runs
INT8 for the card's tensor cores, not for size — see its section above.

⚠ **VRAM IS NOT THE CONSTRAINT ON THIS CARD, and assuming it is has cost real
work three times now.** ComfyUI offloads to system RAM and streams weights: this
6 GB card ran a **14.2 GB** LTX-2.3 model daily, and runs LTX-2.5's 21.5 GB
transformer now. Online guidance that Q6 "needs
12 GB VRAM" describes holding weights resident, which is not what happens here.
The three occasions, for pattern recognition:

- LTX defaulted to `832x576` "for the 6 GB card" — cost 65 hand-redrawn frames
  on one scene. A later ceiling sweep found no out-of-memory point at ANY
  resolution tested.
- FLUX.1 Kontext at `Q3_K_S` — produced nothing usable across 18 repair attempts.
- FLUX.1 generation at `Q3_K_S` — harmless as it turned out, but chosen for the
  same bad reason.

**Before concluding a model "can't do" something, check its bit depth and check
whether the limit you are respecting was ever measured.**

### LTX-2.3 stayed at Q4_K_M — HISTORY, the model is gone

⚠ **LTX-2.3 was uninstalled 2026-10-22**; LTX-2.5 replaced it (see the video
chapter). This decision is kept for its reasoning about when more bits help,
which is the general rule above. It describes no file in use.

Deliberately deferred 2026-08-10. Do not "upgrade" it without working through
the order below first.

Sizes, for reference: in use `Q4_K_M` 14.2 GB (~4.85 bits) · `Q5_K_M` 15.9 GB ·
`Q6_K` 17.8 GB · `Q8_0` 22.8 GB. Add the Gemma-3-12B encoder (6.0 GB) that
loads alongside, and Q6 means **~23.8 GB of weights against 31.9 GB of system
RAM** — it should run, since ComfyUI streams from RAM, but expect paging and
slower takes. That is a different risk profile from the FLUX upgrade, which was
~15 GB total and comfortable.

Three reasons to leave it alone unless something forces the issue:

1. **The evidence points away from a benefit.** Bit depth mattered for Kontext
   REPAIR (reconstruction from corrupted pixels) and did NOTHING for FLUX
   generation. LTX animating a clean 1216x832 source is generation-shaped — it
   has good input and headroom.
2. **LTX's remaining failures are drift-shaped, not precision-shaped.** Tail
   degradation and the occasional bad hand at length 17. Drift is not something
   more bits fix.
3. **Cheaper techniques are untried.** `LTXVAddGuide` pins a final frame and
   attacks drift directly — that comes first.

ORDER OF ESCALATION, agreed with the author: run the series at Q4_K_M · if
quality is a problem, try LTXVAddGuide and prompt/resolution work · only if
those fail, test Q6_K — and test it on p07 of the martial-arts scene, where Q4's
sword-hand deformation across f11-f16 is a known, reproducible failure to
compare against.

## The one rule

**Character appearance is data, not something you write.** It lives in
`servers/character-panel-mcp/characters/<project>/characters.json` and in the
approved sheets under `output/<project>/<character>/_concepts/`. Never type a
character's hair, eyes, costume or footwear into a prompt from memory or from
looking at a panel.

What happened when this was broken: a hand-written prompt gave a character the
wrong hair color and dropped his eye color entirely. His bible had carried
both correctly the whole time. The wrong values propagated into a finished panel
and were only caught sessions later.

Resolve descriptions in code:

```python
import characters as ch
desc = ch.get_character("<character_id>", project="<project>")["description"]
```

A crossover scene puts its characters in **different projects**, so no single
lookup covers them all. That is exactly when retyping from memory feels
reasonable. Don't.

## Before generating, validate

```bash
python servers/character-panel-mcp/tools/check_bible.py --all
```

Non-zero exit means the bible cannot be trusted yet. Fix it first. This checks
that every registered ref exists, that no unlisted image is lurking in a
character folder, and that the primary reference traces back to an approved
sheet.

## Registering references

The primary ref (`refs[0]`) is what every generation conditions on. It must be a
crop from that character's approved `*_sheet_FINAL.png`, and its origin must be
recorded in `ref_sources`. Never register a one-off render or a story panel as
the primary.

If a ref predates that rule and the source render is genuinely not on disk, look
for it first, then record `"irrecoverable: <what you searched, when>"` instead of
a path. The check reports that as a NOTE and stays green. Do not write a
plausible-looking path to silence it — a wrong provenance is worse than a missing
one, because the next person believes it.

`ref_sources` accepts exactly three shapes, and inventing a fourth breaks the
checker rather than the data:

| shape | when |
|---|---|
| `path/to/file.png` | the normal case |
| `irrecoverable: <what you searched, when>` | the source is genuinely gone |
| `path/to/file.png (<how the provenance was established>)` | the path resolves, but somebody re-verified it and the reasoning is worth keeping |

The parenthetical is validated by splitting on the first `" ("` — the path in
front of it is still checked on disk, and a missing file still FAILS, narrative
or not. Use the third form when a source was reconstructed rather than found:
record what you compared (dimensions, saturation, hashes) so the next person can
tell verification from assumption.

⚠ Added 2026-08-22 after a session appended prose to a bare path and broke
`check_bible`, which resolved the whole string as a filename. The prose was
right and the format was wrong; the fix was to teach the checker the shape, not
to delete the evidence.

What happened when this was broken: a character's primary ref was a stray render
with the hair styled differently and the frame cropped above the ankles, so her
footwear did not appear in it at all. Her approved sheet had a full turnaround
showing it front and back. Every "why is this costume detail wrong" question
traced to that one bad path.

## Finished panels are canon

`FINAL_*.png` in `output/<project>/_scene1/` are approved and locked. Consult
them for how something has already been drawn, and check `canon_panels` in each
bible entry for which panel establishes which detail. **Never delete or
overwrite a `FINAL_*` file or an approved sheet.** Intermediate `edit_*.png`
renders under `output/` are disposable.

## Identity conditioning — know which path you are on

- `klein_workflow.generate(..., refs=[...])` — identity from each reference
  image, referred to in the prompt as "image 1", "image 2". Held two
  identities through a pose change with no bleed on 3 of 3 seeds. Every
  character tool passes the PRIMARY REFERENCE.
- `klein_workflow.generate()` with no `refs` — **no identity input.** Identity
  comes from the prompt text alone, so it *will* drift. Right for a concept or
  a from-scratch creature, wrong for anyone already in the bible.

What follows is FLUX.1's behavior, kept as history:

Every mechanism binds **one reference to one generation**. There is no way to
lock two different characters' identities in a single image. Attempting it gives
attribute bleed — in a live test, her glasses landed on him and his long hair on
her. For multi-character panels: generate each figure solo from its own sheet,
then composite with `tools/cutout.py` + `tools/place_cutout.py`.

### A full SCENE with the character's likeness — `edit_image()` UNMASKED

Settled 2026-08-23, building a landscape throne CG for the visual novel.

`generate()` has no identity input, and a Kontext EDIT cannot restructure — so
"a big pose change with the likeness held" looks impossible from those two
rules. It is not. **`edit_image()` without a `mask_box` is not an edit**: it
starts from `EmptySD3LatentImage` at `denoise 1.0` and injects the reference
through `ReferenceLatent`, so every pixel is generated with an identity bias and
there is nothing underneath to preserve. That is the same mechanism as the back
views. Pass `canvas_width`/`canvas_height` for a landscape frame from a portrait
reference; the reference is still encoded at its own scale for conditioning.

STANDING -> SEATED WORKED first time, with the throne hall, the lighting and the
low camera all generated around him, and the likeness held across six renders.
Do not assume a big silhouette change needs a redesign of the approach.

⚠ **What did NOT work, after 4 seeds x 2 wordings x 2 references: a
SELF-CONTACT pose.** "Head resting on his hand, elbow on the armrest" came back
with the hand on the armrest every single time. What the failures teach:

| change | result |
|---|---|
| more per-limb detail ("knuckles pressed into his cheek", "the classic bored king pose") | a SEASHELL appeared against the cheek, hand still down — it placed an OBJECT rather than routing the arm, the same family as the three-legged figure |
| reference cropped to head-and-shoulders, to strip the arms-down pose bias | pose and likeness came back IDENTICAL; only the robe changed (lost the jacket) |
| three fresh seeds | thrones and robes varied a lot — one came back a European throne — but not one hand reached the cheek |

So the ordering is: **a reference modulates SURFACE detail (robe, costume); the
seed decides COMPOSITION (throne, framing, drape); and a limb that must touch
the body is reachable by neither.** Wording is the weakest lever of the three,
and adding limb detail actively backfires.

This is the same shape as the rule that a mouth cannot be animated: a small,
high-frequency articulation against the body's own surface. If a CG needs
self-contact, budget for the author to paint the arm, and reach that conclusion
by MEASURING — one sample is not evidence, and he should never be handed a
manual job the tool was not fairly asked to do first.

### An EFFECT the scene needs — draw it, do not prompt it

Settled 2026-08-23 on a spellcasting CG. WHERE an element sits is not
steerable: "a magic circle directly in front of him, between him and the
viewer" put the seal off to one side twice, exactly like a shoulder emblem
refusing to change shoulders. And fine repeated detail — a band of runes —
comes back as texture, because that is what diffusion does to small repeated
marks.

So a geometric effect gets CONSTRUCTED: `tools/magic_circle.py` draws concentric
rings, an evenly spaced rune band and a {points/skip} star polygon to RGBA at
any size, with a proper bloom. Exact placement, exact scale, legible runes,
re-usable for every spell in the series, and `--color` separates one magic
system from another for free. This is the same principle as lettering a plaque
deterministically rather than asking Kontext for hanzi.

**Generating the plate that RECEIVES an effect — three rules:**

1. Do NOT negate the effect. "no magic circle" summons one, like every other
   negation here.
2. DROP THE PHRASE THAT CARRIES IT. "casting a spell" is what puts a seal in
   frame; describe the BODY instead ("both arms raised, palms turned forward").
   Removing the noun is not enough if the verb implies it.
3. MOTIVATE ITS LIGHTING ANYWAY, or the composite reads as pasted. State a
   light source in front of the figure, below eye level and outside the frame,
   throwing light UP onto the face and the front of the costume. That is what
   the effect would do, and it is stated without drawing one — so the author's
   layer lands in light that already agrees with it.

Bloom, for anything that must read as LIGHT rather than as a blurred copy: a
white-hot CORE with the hue surviving only in the halo, SEVERAL blur radii
summed rather than one, and ADDITIVE accumulation. All three, or it looks
painted. `add_glow` in the anime-production server is the moving-picture
equivalent and pulses a sigil over a clip; it does nothing for a still.

⚠ **BUT "DRAW GEOMETRY, GENERATE VOLUMETRIC OBJECTS" IS NOT ABOUT WHETHER THE
SHAPE IS CONSTRUCTIBLE.** Corrected 2026-09-13, after a throwing dagger was
drawn with PIL on exactly that reasoning — a blade is a polygon, a taper is a
formula, so it looked like the magic-circle case. The author's verdict on the
result was one line: "Dagger cannot be geometric. Generate it volumetrically.
It looks funny." He was right, and a second pass at the profile did not rescue
it; a generated one took a single render.

The line is **whether the thing is made of LIGHT ON A SURFACE**:

| | what it is | who makes it |
|---|---|---|
| magic circle, plaque lettering, rune band, fx geometry | FLAT SYMBOLIC MARKS. No thickness, no material, no light. A ring either is or is not a circle, and being exactly a circle is the whole requirement | DRAW it |
| a blade, a helmet, a lantern, any prop | a LIT SOLID — bevels, a specular that travels, cast shadow into its own concavities, a material that reads as steel rather than as gray | GENERATE it |

A drawn ring looks correct because there is nothing about a ring to get wrong.
A drawn blade looks like a diagram of a blade, because everything that makes
steel read as steel is shading, and shading by hand is a rendering problem you
have just moved out of the renderer. The tell in review: if the honest fix for
"it looks funny" is *more shading passes*, it was never geometry.

A prop is generated like any other subject — plain flat mid-gray field (bright
steel keys badly off white), style LoRA on, then matted. It carries no
identity, so a reroll is cheap and costs no likeness.

### STEAM, SPRAY AND FIRE — render on black, then turn brightness into alpha

Settled 2026-09-24 on a two-creature fight CG. These are the third category:
not flat marks and not lit solids, but LIGHT with no hard edge at all. So they
are generated (a drawn wisp looks drawn) and never matted, because a matting
model is worst exactly where steam lives — soft, semi-transparent edge.

Render the effect alone on pure black, then make brightness the opacity: alpha
is the pixel's BRIGHTEST CHANNEL, the color is divided by that alpha, and a
small floor zeroes the faint haze a "black" render always carries. The result
is an ordinary RGBA layer that needs no blend mode. Max channel, not
luminance: saturated orange flame has low luminance and would come out far
more transparent than it looks.

⚠ **`generate()` DEFAULTS `clean_backdrop=True`, AND IT OVERRIDES "BLACK".**
It silently appends ", solo, plain studio backdrop, standing pose, both hands
visible, relaxed open hands" to the prompt. That is right for a character
concept and wrong for everything else. Asked for "a pure flat solid black
background", steam came back with 1% of its pixels near-black and froth with
none; with `clean_backdrop=False` and nothing else changed, steam went to 58%.
Pass False for any render that is not a standing figure — effects, plates,
multi-figure scenes.

**Ask for many SMALL SEPARATE things, and ask for the gaps positively.**
"Thick billowing steam", "a roaring wall of flames" and "violent spray" each
came back as one mass that buried the subject. What worked named many thin
separate wisps or small separate flames "with wide stretches of black between
them". Same rule as every negation here: "not dense" names density.

⚠ **Drawing the effect INTO the finished CG did not work.** A masked Kontext
edit changed nothing inside the box; an unmasked one added a little froth to
one figure and nothing where it was asked. Deliver the effects as separate
layers and let the author place, size and fade them in his own editor. For a
still, placement and opacity are a compositing decision, not a generation one.

### A CHILDISH face is a RESOLUTION problem, and CROPPING THE OUTPUT is a fix

Seven renders on one sword CG, 2026-08-23.

**A full figure in a 896-tall frame gives the head ~90 px, and at that size the
model falls back to a rounded generic face that reads CHILDISH with an oversized
head.** It is not the style LoRA — the same LoRA at the same 1.5 produces mature
faces in 832x1216 portrait concepts, where the head is large. Give the face
pixels and it matures. Asking in words ("mature adult face", "eight heads tall")
does nothing; this is the same ordering as always, with wording weakest.

**Framing comes from the REFERENCE's crop, but it is a BIAS, not a dictate, and
cropping too tight costs costume.** Measured on the same character:

| reference | aspect | result |
|---|---|---|
| full body | 0.50 | "MEDIUM SHOT" in the prompt ignored entirely; full body returned |
| head-to-mid-thigh | 0.86 | worked — face large and mature |
| head-to-hip | 1.11 | composition went WIDER again, and with the skirt no longer visible in the reference the model invented TROUSERS for legs it still had to draw |

So crop the reference to the framing you want, keep it PORTRAIT, and make sure
every garment that must appear is still visible in it. A near-square reference
stops tightening the shot.

**When anatomy fails at the edge of frame, CROP THE OUTPUT.** One thigh came out
thicker than the other — relative limb thickness is not promptable, and per-limb
detail backfires (see the seashell and the three-legged figure). A deterministic
16:9 crop across the mid-thigh removed the problem in seconds, cost nothing, and
risked none of the face that six renders had bought. Check what the crop must
KEEP before promising it: a blade sweeping to the far edge and a hip-level cut
could not both fit, and that trade is worth naming rather than discovering.

⚠ Pose wording did not take either: "legs close together and straight" returned
a wide braced stance. Do not credit a prompt clause for an improvement without a
controlled comparison — what actually helped between two of these runs is still
unidentified.

### TWO CREATURES IN A NEW POSE — compose from scratch, then recolor on it

Settled 2026-09-23 on a CG of two serpentine creatures fighting, after four
routes failed. The general shape of the problem: a CG needs figures in a
pose their approved sprites are not in, and more than one of them.

**What failed, and the reason each one did:**

| route | result | why |
|---|---|---|
| `edit_image` on a panel built from both sprites, 3 seeds | where identity held, the pose did not move; where the pose moved, the creature was lost | the reference carries the POSE along with the identity. With two subjects there is not enough budget to hold both identities and re-pose both |
| solo `edit_image` re-pose, one creature each | anatomy destroyed — a tail grew out of a head | Kontext restyles, it does not restructure; coil-to-S is the largest silhouette change a body can undergo |
| crop the reference to head and neck | framing worked | the author: a cropped head implies a body continuing somewhere, and a CG has nowhere for it to go |
| canny ControlNet guide | bodies placed, anatomy and facing wrong, edges faded out | a guide says WHERE, never WHAT; loose guides lose their frame edges |

⚠ **Every one of those kept a REFERENCE or a GUIDE, and that is the finding.**
Four failures down one axis are one test, not four. The fifth route was the
author's, and it removed the common ingredient.

**What works, in two steps:**

1. **Compose from scratch — no reference, no guide.** Plain `generate()`
   with both descriptions resolved from the bible and the action stated as
   one scene line. Nothing pins the bodies, so the pose is free. This got the
   composition on the first batch of three seeds.
2. **Recolor by `edit_image` conditioned on that approved render.** The
   pose-inheritance that sank the first routes — static sprites in, static
   sprites out — now holds the composition while the instruction changes
   only the surface. A panel that already contains both figures is also the
   documented exception to one identity per generation. A recolor is the edit
   class Kontext does reliably.

⚠ **Step 1 will render whatever the DESCRIPTION says, not what the approved
sprite looks like.** One creature's bible said "ashen gray" while its
approved sprite had been darkened to charred black by later passes, and the
from-scratch render faithfully produced a pale beige animal. Check every
description against its approved art before a from-scratch pass — a detail
that exists only in the art is lost on every render made from the words.

⚠ **Strip parts you want exactly one of from the descriptions too.** Both
bible entries named the TAIL, and naming the tail is what gave two renders
two tails each. The same rule as limbs (see "state limb totals once").

**Matting a multi-figure CG: never keep only the largest component.** That
is the right cleanup for a single sprite and it deletes all but one figure
here. Keep every piece above a size floor, and keep the layer full-frame —
it has to register against a background, so do not crop it to the figures.

**Upscale a transparent CG with PREMULTIPLIED alpha.** Pixels under the
transparency still hold a color (here, white), and a plain Lanczos resize
bleeds it into every edge as a fringe.

### A REAR VIEW of a creature — generate it as a PHOTO, then restyle shape-locked

Settled 2026-09-07 after roughly forty renders on one spirit beast. Every
contracted beast needs one, because the player's party faces the enemy in
combat, so this is a mechanism, not a one-off.

**What does NOT produce a rear view of a non-human character, all measured:**

| route | what came back |
|---|---|
| txt2img with the style LoRA, any wording (7 tries, incl. the author's) | side view every time |
| Kontext restyle of a render, any wording, plain or with a camera LoRA | a horizontal FLIP of the source |
| the turnaround LoRA | replaced the animal with an elderly man |
| "Change Camera Angle" Kontext LoRA (rear view, tilt, both pans, alone or stacked, on a floor or a blank field) | mirror, no-op, or a head swap — yet it rotated a HUMAN in a scene fine |
| InScene LoRA | side view, serpent dropped |
| ControlNet from a constructed depth/canny guide | a glossy ball, a sundial — the guides had no back in them |
| a 24 GB Qwen multi-angle stack | rejected: not a pipeline anyone else could run |

The finding under all of it: **a diffusion model cannot rotate what it cannot
see.** Given a render with no back in it, the cheapest edit that satisfies
"the angle changed" is a mirror. The back has to already exist in the input.

**What works, in two stages:**

1. **Base FLUX with the style LoRA OFF, prompted as a `photograph of a <animal>
   walking away from the camera, seen from directly behind`.** The character
   LoRA's prior is front-facing illustration; base FLUX's photographic prior
   has seen thousands of animals from behind. Straight-behind held 2 of 2. A
   rear THREE-QUARTER held 1 of 2 — "walking away toward the upper right,
   seen from behind and slightly to its left, head visible beyond the far
   side" — and that one is the combat framing.
2. **Restyle it SHAPE-LOCKED** with `flux_workflow.img2img()` at denoise
   0.30–0.50, style LoRA 1.5, source pre-tinted toward the target palette.
   Kontext is the wrong tool here and it is worth knowing why: Kontext is
   always full denoise, so "keep the shape" is a wish; img2img makes it a
   constraint, and a heel cannot turn at 0.5. Three Kontext restyles of a
   real rear-view photo each redrew the feet with the claws at the camera.

**Surface detail still gets DRAWN, not prompted.** The registered shells are
large beveled plates; a masked Kontext pass asked for a "raised diamond
lattice" changed the shade and nothing else. `shell_plates.py` deepens the
render's OWN plate seams and adds a lit bevel — keep the layout the model
gave, give it the approved treatment. Drawing a NEW grid over it read as a
net, then as a waffle; a pattern that fights the render's layout loses.

The serpent is composited from the approved side view, per the standing
multi-figure rule: the two animals are two generation problems.

⚠ Two habits that cost hours here, so they are rules now: LOOK at a render
before describing its angle (three side views were reported as rear views
from wishful reading), and one sample never separates a setting from a seed —
the rage render held its serpent on 2 of 2 seeds while every calm variant
lost it, which is what finally isolated the cause.

### A CREATURE THE MODEL DOES NOT KNOW — one animal word, then traits

Settled 2026-09-26 on a folklore beast, after six attempts. FLUX has no
concept for most folklore creatures, so whatever it is given, it draws the
strongest thing it DOES know:

| prompt | came back as |
|---|---|
| the textbook composite, five animals' parts listed | a bear — the first animal named won |
| the creature's name alone | a girl: the name meant nothing, and the concept tool's person-shaped suffix filled the gap |
| "lion-dog like a" guardian statue | a dog |
| "hulking monster" | a horned wolf |
| restyling a reference painting | a copy of the painting, rejected: the creature must be the project's own |

**What worked: plain `generate()` with `clean_backdrop=False`, ONE animal
word for the body plan ("lion-like"), then the creature's defining TRAITS**
(scales, fur, mane color, fangs). One animal gives the silhouette something
to stand on; a list of animals is a vote, and one animal wins it.

⚠ **Never the character-concept tool for a creature.** It appends a
person-shaped suffix (the same `clean_backdrop` trap as the effects above),
and with an unfamiliar noun in front of it, a person is what comes back.

## The multi-character panel workflow

Run this in order for any panel with two or more characters. Every step exists
because skipping it cost a re-render.

1. **Validate the bible**, resolve descriptions in code (see above).
2. **Try both characters in ONE generation first.** `edit_image()` conditioned
   on an approved panel that already contains both of them carries both
   identities with no attribute bleed. One job settles it; solos cost a manual
   composite every time, so this is the cheaper thing to rule out first.
   - It **will** change the camera ANGLE on the same beat.
   - It will **not** change the camera DISTANCE, and will **not** change where
     the figures are relative to each other. If either must change, stop and go
     to step 3 rather than spending more seeds.
   - Where bodies touch, expect them to fuse. That is the signal to go solo.
3. **Generate each figure solo** from its own sheet with `edit_image()`.
   - Flat white backdrop, no ground line, no cast shadow — a generated shadow
     fights the one added at placement.
   - Same light direction in every figure ("lit from the upper left").
   - Match the canvas to the figure's axis: portrait for a standing figure,
     landscape for a lying one.
   - Name the terminal feature to avoid cropping: "clear empty space below his
     black shoes", not "full body in frame".
   - Specify EXPRESSION here. It cannot be reliably edited in afterwards.
4. **Key and trim** with `tools/cutout.py`, then crop to the alpha bbox.
   Tolerance is per-image and must be MEASURED, not guessed — a pale costume
   sits ~20 RGB from a white backdrop while a cast shadow sits ~100.
5. **The author composites the figures by hand.** Overlap, interleaving and
   contact are trivial manually and unsolved automatically.
6. **Build the background plate** and match its projection to the figures
   (see below). Measure its saturation against the locked panels; the
   correction factor is per-plate and never transfers.
7. **Generate shadows as a drop-in layer** — build them around the composite's
   own alpha on transparency, pad the canvas, and report the offset. Never try
   to re-derive the author's placement inside a finished file; doing so once
   pasted the figures twice.
8. **The author paints the final shadows**, then locks the panel as
   `FINAL_p<NN>_<slug>.png`.

### Projection: the background must match the figures

The single most expensive mistake in this pipeline. If the figures are drawn
flat and the plate is a corridor converging on a vanishing point, the panel
reads as pasted no matter how well the color and placement are matched — the
error is geometric, not tonal. A supine figure on a converging ground even reads
as lying on his *side*.

- Figures drawn flat need a ground plane PARALLEL to the picture plane: camera
  perpendicular, floor as a horizontal band or a full top-down surface.
- The ground's DIRECTION matters too, not just its projection. Measure the
  figures' principal axis (PCA over the composite's alpha) and rotate the plate
  to match. A top-down plate has no correct "up", so rotating it is free.
- Rotating needs headroom: upscale ~2.3x first, or the crop reaches past the
  rotated corners and leaves black wedges.

**SCALE: the architecture must be CROPPED BY THE FRAME, or the figure reads as a
giant.** Settled 2026-08-31 after getting this wrong twice in one session.

If a whole building, or a whole hall, fits inside the plate, then the building
is small in frame — and a full-height figure composited in front of it is
therefore enormous. The author's words: "three figures, medium shot, and somehow
I can see the whole throne room, including whole rows of pillars?"

A plate that RECEIVES a figure wants the camera at the distance that figure
implies:

| the shot | what the plate must show |
|---|---|
| full-body figure standing in a street | the LOWER STORY only — wall, door, shutters — with the roof above the top edge and out of frame, ground as a flat band along the bottom |
| medium shot of figures in a hall | two columns close to camera and cut off by the top, one wall behind. Not rows receding to a vanishing point |

State it positively — "towering far above the top edge of the picture so the
walls are cut off by the frame" — rather than asking for less.

⚠ **`location=` FIGHTS THIS**, because location img2img preserves composition.
The canonical plate for a place is usually a wide establishing view, so passing
`location=` faithfully reproduces the wide camera you are trying to escape. For
a figure-scale shot, generate FRESH using the location's vocabulary, and grade
afterwards to match if it must cut against the registered plate.

⚠ Also `match_canvas_to` used to cap the plate at 1024 on the long side, silently
downscaling a matched canvas. Fixed 2026-08-31 (MAX_SIDE 1600); the MCP server
must be restarted for it to take effect, so until then pass width/height
explicitly.

### A CONTROLNET GUIDE SAYS *WHERE*, NEVER *WHAT*

Settled 2026-09-13, building a forest plate to receive a full-height figure.

Some cameras are not reachable by wording, and this file already records the
evidence: three attempts at an enclosed forest shot all returned a central path
converging on a vanishing point, and so did two more here — one of them through
`location=`, whose img2img faithfully reproduced the canonical wide view. A
converging ground under a flat-drawn figure is the projection error above, so
the composition has to be IMPOSED. A drawn edge map through `sketch_path` is
how.

**The trap is drawing the SUBJECT instead of the LAYOUT.** The first guide put
evenly spaced parallel verticals across the full width at strength 0.75, and
the prompt agreed with it — "shoulder to shoulder, every culm vertical and
parallel". That sentence is the description of a striped curtain, and a curtain
is what came back: the author's words were "it doesn't look like bamboo at all.
It looks like a green wall or curtain."

Three changes together fixed it, and they are the recipe:

1. **Make the guide IRREGULAR.** Varied thickness, real gaps, each element
   leaning independently, and cross-marks (branches, leaf mass) that BREAK the
   verticals so they cannot resolve into stripes. A regular comb renders as a
   pattern, because a pattern is what it is.
2. **Hold it LOOSELY and release it EARLY** — ~0.45 strength ending by ~0.38,
   not 0.75 ending at 0.55. It then fixes the layout while composition is being
   decided and lets the model paint the subject afterwards.
3. **Delete any wording that ECHOES the guide.** The prompt must describe the
   thing naturally; when it restates the geometry, the two reinforce each other
   and you get the scaffold instead of the subject.

⚠ The cost is real and worth budgeting: at the lower strength, two large
foreground elements the guide placed at the frame edges did NOT survive. That
is the trade — a guide strong enough to guarantee every element is strong
enough to render as a diagram. Take the composition and accept some attrition.

⚠ And a guide only constrains what it draws. "Grass, no road" removed the road
and left boulders everywhere, because nothing in guide or prompt excluded them.

### PLATE SIZE: 1536x864, NOT 1600x896

Settled 2026-09-13 when the author asked "are these the right aspect ratios?"
and the answer was no.

**1600x896 is 1.7857. It is not 16:9.** Every plate built before that date used
it, because 16:9 at 1600 wide is 900 and 900 is not a multiple of 16. The error
is ~5 px in 1080 — small, but it is a real mismatch against a 16:9 delivery
frame, and one scene had already been redone once over an aspect mismatch
before anyone measured this one.

**Use 1536x864**: exactly 16:9, both sides divisible by 16, and a flat 1.25x
Lanczos to 1920x1080 with no stretch and no crop.

This matters more than the arithmetic suggests, because the VN engine declares
CGs with no transform on the assumption they are screen-sized: anything that is
not renders small in the middle of the frame.

⚠ **SURVEY THE INSTALLED ASSETS, NOT THE INTERMEDIATES.** The claim "1600x896
is the CG standard" was asserted twice in one session from the plates sitting
in the generator's output folder. The CGs actually installed in the game are
all 1920x1080. The output folder holds what was MADE; the game folder holds
what was ACCEPTED, and only the second is a standard.

### AN OVERHEAD FLOOR PLATE COMES BACK WITH A SPOTLIGHT. TILE IT.

Settled 2026-09-13, building a plank floor to receive a figure lying down.

**The pool is a PRIOR, not a prompt problem.** Two renders with opposite
wording, same result — a hard-edged bright disc in the middle of the frame:

| prompt | center/edge luma |
|---|---|
| "flat even dim daylight, the boards evenly lit corner to corner" | 150.6 / 65.2 — ratio 2.31 |
| no mention of light ANYWHERE in the prompt | 144.5 / 88.3 — ratio 1.64 |

Naming the light three times was its own mistake, the same family as writing
"soft" into a prompt you want sharp. But deleting every light word did not fix
it, which is what settles the question: an overhead floor is lit from above by
default and the model draws where the light lands.

⚠ **AND A FLAT-FIELD DIVIDE DOES NOT REMOVE IT.** Dividing the plate by a
heavily blurred copy of itself is the textbook fix for a vignette, and it
measured beautifully — ratio 2.31 down to 1.26, mean on canon. The author
looked at it and said the ring was still there. He was right: **in flat-color
art a light pool has a drawn EDGE**, often with a second concentric arc inside
it, and a blur-divide preserves every hard edge by construction. It took the
brightness out of the disc and left the disc. Reporting the ratio as if it
settled the matter was the actual error — the number answered a different
question from the one asked.

**What works: TILE A CLEAN PATCH.** A frame-scale pool cannot survive tiling,
because there is no frame for it to sit in the middle of. Scan the render for
the flattest window by LOW-FREQUENCY luminance (blur first, or the grain
dominates), mirror-tile it so every seam meets its own reflection, then
flat-field the result for any residual drift. Measured: ratio 1.00, dead flat,
grain intact, no GPU. Scaling the patch DOWN before tiling shrinks boards and
debris together, which is the single knob for "make it smaller".

Costs, both real: mirror-tiling produces visible butterfly pairs, and small
debris is what gives the repetition away — grain reads as texture, but a leaf
reads as an object you have seen before. Prefer a patch with no debris in it
and scatter the debris separately as its own matted layer.

⚠ Keep the SOURCE render even though it looks like a reject. The tile is a crop
of it, so it is the only thing that can rebuild the floor at another scale.

### A figure in CONTACT needs the thing it touches IN THE RENDER

A lean drawn against empty white comes back looking like a man falling over —
the model needs the wall present to get the body mechanics. So put a plain flat
wall behind him, then MATTE it away; the transparent PNG keeps the pose and
loses the wall. Prefer a PALE surface: keying a dark robe off dark timber is
where the matte chews edges.

⚠ This is NOT just about leaning. A figure asked to lie on the ground with "no
ground line and no cast shadow" — correct wording for a STANDING figure — came
back reading as FALLING, for exactly the same reason. Put the floor in the
render and matte it out afterwards.

**And then say it in as FEW words as possible.** Three faults (falling, eyes
open, head lifted) survived a prompt that had grown to ~250 words of enumerated
contact: shoulders, back and hips in contact, hair pooled, sleeves crumpled,
each closed eye described as a curved lid line with lashes at the outer corner.
The author cut it to "lying fast asleep on the floor, sprawled out on her back,
her arms and legs loose and flung out where they fell" — about 70 words — and
all three faults resolved at once, on a canvas whose edges also came back clean
where the long version had run the hair off both sides.

ASLEEP is one concept the prior already knows, and it carries closed eyes, a
head resting on the floor and slack limbs for free. Enumerating those
separately is the same failure as the per-limb pose description that produced a
three-legged figure and the added limb detail that produced a seashell against
a cheek: naming the parts competes with naming the thing.

⚠ **AND NOT EVERY STATE WORD CARRIES IT. `asleep` DOES; `unconscious` DOES
NOT.** Confirmed 2026-09-13 on a second collapsed figure, three renders:

| wording | eyes |
|---|---|
| "...her eyes are closed, her brows drawn together" (enumerated) | OPEN |
| "unconscious with fever ... her arms loose where they fell" | OPEN |
| "lying fast asleep ... her arms loose where they fell" | **closed** |

So the rule is narrower than "name the state, not the parts": the state has to
be one the prior has actually SEEN drawn, and sleep is drawn constantly while
unconsciousness mostly is not. When a state word fails, the next move is a
DIFFERENT word with the same body language, not a fourth adjective — and the
author's own sentence is the best source for it.

The costume/condition detail rides on top and survives fine: `asleep` set the
eyes while "cheeks flushed deep red with fever, forehead beaded with sweat,
lips parted" all landed in the same render. Use the known state for the POSE
and describe only what the state does not imply.

### Shadows depend on the camera

- **Eye-level** — a soft sheared pool running away from the light, plus a tight
  contact core. `lift` (the fraction of the shadow above the ground line) must
  be SMALL (~0.15) for standing figures; the larger values that suit a lying
  figure float the pool up to shin height and read as fog. Build the core from
  the FEET band only, not the whole silhouette.
- **Overhead** — no shear at all. The shadow sits almost under the body with a
  small offset toward the light's opposite corner. A sheared pool would read as
  a side view.
- Either way the offset must EXCEED any erosion of the silhouette, or the
  shadow never emerges from behind the figure.
- A shadow is only visible where the ground is PALE. Position figures for the
  shadow, not just the composition.

## Prompting rules that came from failures

- **Kontext restyles, it does not restructure.** Ask yourself: does this edit
  change the SILHOUETTE against skin or background? If yes, Kontext will fail
  however you word it — decide the shape deterministically instead. The sharper
  test is whether the model must invent what lies UNDERNEATH: raising a
  character's arms into open air worked, while spreading her knees beneath a
  skirt did not.
- **A MASKED Kontext edit KEEPS what is already inside its box.** Measured
  2026-09-26 on one figure, five passes: repairing feet, the old toes
  survived under newly drawn shoes, then the shoes came out as modern
  loafers with faded edges; a band painted over the eyes and restyled came
  back as a flat censor bar. The mask limits WHERE the model works, not
  WHAT it starts from, so it builds on the pixels underneath. ERASE the
  region to plain backdrop first, or do not mask. An UNMASKED pass is the
  opposite failure: the same eye band became a turban wrapped over the
  whole head.
- **Recoloring ONE PART of a creature: do it in code, not in Kontext.**
  Measured 2026-09-26 on a beast whose snake tail shared the body's brown:
  "make the snake black" three ways gave no change, the WHOLE body black,
  then the whole body brown again. Kontext cannot hold the boundary between
  two parts the same color. A region recolor in code is exact: box the part,
  select its hue, map luminance to the new color so the shading survives,
  and leave everything else (eyes, fangs) untouched. One small downscaled
  look to find the box is the only cost.
- **`edit_image()` inherits its FRAMING from the reference**, and no wording
  overrides it. Asking for a close-up off a full-length reference returns
  full-length. The fix is to crop the reference to the framing you want,
  enlarge it, and condition on that.
- **Crop the reference TIGHT before a turnaround sheet, and state the
  drift-prone details in `extra_prompt`.** Measured 2026-08-10 on the same
  character, three runs:

  | reference | seed | identity | back view | costume |
  |---|---|---|---|---|
  | raw concept, 0.68 aspect | 6001 | held, but TWO strangers inserted | none in 8 panels | drifted |
  | tight crop, 0.44 aspect | 6101 | face changed | yes | drifted badly |
  | **tight crop + `extra_prompt`** | **6001** | **holds throughout** | **two** | **correct** |

  A panel in a five-figure row on a 2048x1024 sheet is about 410x1024 — aspect
  **0.40**. A raw txt2img concept is 832x1216, aspect 0.68, with the figure
  filling only ~61% of the width. Crop to the figure's bbox and the aspect lands
  near 0.44, and the sheet stops inventing extra people and starts producing
  genuine back views. Same rule as the framing bullet above, applied one level
  up: the reference's SHAPE is inherited, not just its zoom.

  Note the middle row: at a different seed the tight crop lost the face
  entirely. That was seed variance, not the crop — the same crop at the original
  seed held identity fine. **One sample cannot separate a setting from a seed**,
  which is the same trap the LTX section documents. Change one thing at a time
  and keep the seed fixed.

  `extra_prompt` is the documented fix for anything the reference cannot show or
  keeps losing — glasses, a full-length hem, an emblem on the BACK that a
  front-view reference has no way to display. Patching a bad sheet afterwards
  reliably fails; stating the requirement upfront works.

  ⚠ **A "lean" extra_prompt naming only the losses DOES NOT WORK. Tested and
  falsified 2026-08-21, same day it was proposed.** The reasoning was: hair,
  eyes, silhouette and sash held across two sheets while the boots and back view
  failed, so restate only the failures. That inference was WRONG — those details
  held *because the full description was present*. There was never a run without
  it to justify calling them self-sustaining.

  Run with a lean prompt (boots geometry plus a back-view push, nothing else),
  the character came back in a **white t-shirt, denim shorts and slouchy
  boots, with short bobbed hair** — every trace of the design gone. That is the
  same collapse this file already records for running with NO extra_prompt at
  all. Naming only the losses is functionally the same as naming nothing: the
  prior fills every clause you leave out.

  So `extra_prompt` carries the WHOLE costume and identity description, every
  time, and the drift-prone details get stated *in addition* — not instead.
  The cost of a redundant clause is far smaller than the cost of an absent one.

- **⭐ WHEN A SHEET KEEPS LOSING ONE DETAIL: regenerate it with that detail
  corrected in `extra_prompt`, and consider conditioning on a render THIS STACK
  made itself.** Settled 2026-08-21 after six failed sheets.

  One character's knee-high smooth boots came back as LACED COMBAT BOOTS in
  every sheet conditioned on `ref_tight` (cropped from her FLUX-dev concept) —
  through four seeds, geometry wording, a stacked style LoRA and a full
  description. Her concept SHOWS the correct boots, so a correct reference was
  never sufficient on its own.

  The sheet that fixed it changed TWO things together, and they cannot be
  separated from one run:
    1. the boots were restated in `extra_prompt` as "exactly as shown: ...
       completely smooth unbroken uppers, flat soles with no heel" — the same
       shape of fix that corrected another character's costume; and
    2. the reference became `profile_6303`, a single view produced by the
       sheet's OWN stack (Kontext + turnaround LoRA + `manwha_style`) rather
       than by FLUX-dev.

  Result: correct boots in every panel, plus two genuine opposite-facing side
  profiles — an angle three single views had refused outright.

  The author's reading is that (1) is the operative fix, and it matches the
  earlier precedent. (2) has a plausible mechanism — a reference the sheet
  generator itself drew is in-distribution, so ReferenceLatent conditions more
  strongly — but it is UNTESTED ALONE. Try the corrected `extra_prompt` first;
  reach for the self-produced reference only if that is not enough, and if you
  do run them separately, record which one carried it.

  Either way the useful pattern is: **fix a stubborn detail once in a single
  view, then regenerate the sheet.** Single views render faithfully; sheets
  rotate.

- **Single views rotate to 180° but NOT to 90°.** Back views come out reliably.
  A side profile does not: three attempts on the same character collapsed to a
  near-front view with a slight turn — asking for "side profile view", then for
  geometry ("one shoulder directly behind the other, one eye and one ear
  visible, nose and chin in silhouette"), then in image space ("the toes
  pointing toward the left of the image"). None moved it. Profiles come from
  SHEETS; back views come from single views.

- **The turnaround LoRA cannot rotate an OBJECT.** Given a cropped pair of boots
  as its reference it invented an entire middle-aged man in a shirt and tie and
  put work boots on him, across nine panels. Its prior demands a character; hand
  it an object and it manufactures a person to wear it. Do not try to turn
  props, weapons or costume pieces this way.

- **Never write "soft" — or any negation — into a prompt you want sharp.**
  A standalone boot render came back blurred three times. The cause was in the
  prompt the whole time: it said "soft matte fabric" (asking for softness
  outright) and "no blur, no depth of field" (naming blur, which summons it, per
  the negation rule above). Replacing both with positives — "crisp black
  outlines and hard-edged flat color, every edge in sharp focus" — fixed it in
  one run. Two wrong diagnoses were chased first, the matting stage and the
  style LoRA's strength; neither was at fault.

- **⚠ BUT BLUR IS NOT ALWAYS THE PROMPT — MEASURE BEFORE YOU REWRITE.** The rule
  above is real and still first to check, but it is not the only cause, and
  assuming it is will send you rewriting a prompt that was already correct.

  Measured 2026-08-28 on a minor character. Three draws, **byte-identical
  wording**, only the seed changed. The prompt contained no "soft", no
  negation, and already carried the positives above:

  | seed | sharpness | clearance below the feet |
  |---|---|---|
  | first | **1.23** | 17 px |
  | second | 9.35 | **0 px — legs cut off** |
  | third | 7.36 | 43 px |

  The first was the softest figure in the entire cast; the rest sit between 6
  and 9. So a render can come back badly soft on wording that is already right,
  and the fix is a REROLL, not a rewrite. Same trap as the back-view aspect
  theory elsewhere in this file: one sample cannot separate a setting from a
  seed.

  **The measurement is cheap and free of token cost** — mean gradient magnitude
  over the OPAQUE INTERIOR (erode the alpha first, or a soft matte edge scores
  as a soft drawing). Compare against the other sprites rather than against an
  absolute: it is the outlier that matters, and the scale depends on the art.

  ⚠ **MEASURE THE MATTED BODY, NEVER THE RAW RENDER, AND SCORE A KNOWN-GOOD
  SPRITE IN THE SAME PASS.** Both halves of that were violated on 2026-09-13
  and it nearly cost a reroll the author had already approved.

  A raw concept is a figure on a large flat backdrop. Gradient averaged over
  the WHOLE canvas is therefore mostly measuring empty background, and it
  scales with how much of the frame the figure happens to fill — which is a
  framing statistic, not a sharpness one. Measured both ways on the same
  files:

  | sprite | matted interior | raw canvas |
  |---|---|---|
  | an elderly figure (the 7.36 reference) | 4.66 | — |
  | a second elderly figure | **4.16** | **2.07** |
  | two approved sprites | 3.40, 3.35 | — |

  The second was reported to the author as "2.07 against a cast of 6 to 9,
  the softest ever recorded" and proposed for a reroll. He looked at it and
  said it was fine. He was right: on a consistent metric it is SHARPER than
  two sprites already approved and installed.

  Note also that the interior numbers do not reproduce the 6–9 recorded
  above — the same figure scores 7.36 there and 4.66 here. The absolute
  scale depends on the erosion width and the gradient estimator, so **a
  number from a previous session is not a threshold**. Always measure a
  sprite the author has already accepted inside the same run and compare
  against that. Numbers filter; his eye judges.

  ⚠ **Check every gate on every reroll.** The second draw fixed the softness and
  broke the framing — the terminal-feature clause ("clear empty space below his
  shoes") is a bias, not a guarantee, and that draw ignored it and cropped the
  legs. Two rerolls failed on two DIFFERENT criteria. Score sharpness and
  clearance together before showing the author anything, or you trade one defect
  for another and burn a review round finding out.

  ⚠⚠ **AND WHEN A FIGURE CLIPS REPEATEDLY, READ ITS DESCRIPTION BEFORE
  BLAMING THE SEED. The word "tall" fills the canvas.** Measured 2026-09-13
  across six rolls of one character.

  One of three figures in a matching costume set clipped on every roll — topknot and boots both cut
  — while his two brothers, on a BYTE-IDENTICAL costume prompt and the same
  canvas, came back with clearance every time. The escalation went: name both
  terminal features (helped, not enough), then raise the canvas 1216 → 1344
  (he filled that too, 192 px of boot against the bottom edge).

  The only difference between the three was the build clause. He was "**tall**
  and lean"; they were "heavily built" and "slight and wiry". Deleting that one
  word took the bottom-edge contact from **192 px to 15** at the same canvas
  and the same wording otherwise.

  | roll | canvas | description | bottom-edge contact |
  |---|---|---|---|
  | 8401–8461, five rolls | 1216 then 1344 | "tall and lean" | 123–192 px, twice clipped at BOTH ends |
  | 8471 | 1344 | "lean" | **15 px** |

  The rule underneath: **the framing clause is a BIAS and the description is a
  FACT, so when they conflict the description wins.** "Clear empty space above
  his topknot" cannot win an argument against "tall", any more than "no magic
  circle" beats "casting a spell" — it is the same failure as every other
  clause that fights a noun already in the prompt.

  And a sprite does not need height in its RENDER at all: relative cast height
  is carried by `height_cm` at registration, which is what the scaler uses.
  Describing a character as tall encodes it twice and the second copy costs
  you the frame.

  ⚠ **"Well-muscled" undresses a figure.** Settled 2026-10-09 on a
  swordsman in a two-layer robe. The prompt named both layers -- "a long
  open outer robe ... over a crossed inner robe" -- and two renders came
  back bare-chested under the open robe, reading as a bandit rather than a
  noble heir. The build clause is the likeliest reason, by the same
  description-beats-clause rule as "tall": the model shows muscle by showing
  skin, and an inner robe is only a clause. With every build word deleted
  and the robe closed, it came back fully dressed first time. Leave build
  out of any clothed character's description unless the build IS the
  design; keep it for a character whose bulk is the point.

- **⚠ NEVER answer "the model will not turn this character" with "draw it
  yourself."** This server is for everyone, not just artists — anyone who can
  draw a back view on demand does not need a character generator. That answer is
  a failure of the tool, not a fallback for it. A prior session recorded the
  opposite, wrongly attributed to the author; see ARCHITECTURE.md's retraction.
  Related and equally binding: a character sheet WITHOUT a genuine back view is
  incomplete — do not propose dropping it.

- **When cropping a panel out of a wide sheet, a top-band-only gap search
  under-crops the bottom of the figure.** Splitting panels by column gaps in
  just the head/shoulder band (needed because trailing hems and pooled robes
  merge across the WHOLE canvas at floor level, defeating a full-height gap
  search) finds boundaries that are correct up top but too narrow lower down,
  where sleeves flare, hems drape forward, and hanging hands extend past the
  shoulder-width column. Cut into one floor-length figure three times in one sitting:
  a forward-draping hem, a dangling hand, and a full second figure accidentally
  merged in. Two floor-length figures can genuinely touch at the hem with no
  clean vertical gap between them at all — check a specific row band for an
  all-white column before assuming one exists.

  Verify a crop by looking at the actual saved file at real resolution before
  calling it done, not by trusting the code that produced it.

- **A crop-aspect theory of back-view success was tested in-session on
  2026-08-21 and FALSIFIED before it was ever written down here.** Five
  characters' first sheets seemed to fit a pattern: 0.47, 0.49 and 0.58 aspect
  all produced a back view, while 0.68 and 0.31 did not. Rerolling the two
  failures disproved it. One reroll used the IDENTICAL 0.68
  crop — the trim logic found the same bounding box — and only the seed
  changed; it then produced a clean back view. Same aspect, opposite outcome.
  The other reroll changed both the aspect (0.31 -> 0.48) and the
  seed together, so it cannot rescue the theory either — it is confounded.

  Conclusion: **whether a sheet produces a genuine back view is seed-dependent,
  not aspect-dependent.** If a sheet lacks one, reroll with a new seed (same
  stack: manwha_style stacked, full description in extra_prompt) rather than
  reshaping the reference crop first.

- **When a sheet's panels disagree with EACH OTHER, generate one view at a time
  instead.** A turnaround is a single generation across one canvas, and nothing
  ties panel 2's costume to panel 1's — consistency is emergent, and it only
  emerges when the reference is winning against the LoRA's own priors. When it
  is not, each panel resolves independently onto a different nearby archetype,
  and you get five variations rather than one character five times.

  Every character shows some of this; the normal workflow is to keep the three
  to five panels that agree and bin the rest. The question is the HIT RATE. One
  character in eleven dropped to roughly two usable panels per sheet and stayed
  there across **sixteen sheets** — every LoRA strength, both guidance values,
  four resolutions, and a dozen prompt rewrites.

  What finally worked: `create a [back|side profile|three-quarter] view of this
  exact character, one single full-body figure ...` at **832x1216, one figure
  per canvas**, keeping the turnaround LoRA (it is what supplies the rotation —
  plain Kontext will not rotate a viewpoint) and stacking `manwha_style`
  alongside it. One figure cannot be internally inconsistent, and each view is
  independently rerollable. Her back view — the panel sixteen sheets had failed
  to produce — came out clean on the first single-view attempt.

  Costs: the views will not match each other perfectly, and **facing direction
  still ignores instruction**, so opposite profiles cannot be requested — mirror
  one at composite time. Reach for this when a character's hit rate collapses,
  not as the default; sheets are cheaper when they work.

- **Beware the design that sits inside the LoRA's prior.** The character who
  failed wore a two-piece outfit (fitted top, long skirt) — the only one in the
  cast not in a full-length wrapped robe. Run with no `extra_prompt` at all she
  came back in a crop top, jeans and trainers; other rolls produced a school
  sailor uniform, laced combat boots and a mini skirt. A robed silhouette has no
  modern analog for the prior to pull toward, which is why every robed
  character worked first or second time. If a design maps onto common anime
  character-sheet wardrobe, expect to fight for it.

- **The reference carries POSE bias too.** Check what it actually shows before
  blaming the prompt — a "back turnaround" whose head is turned to
  three-quarter will keep producing a visible face.
- **Expression must be set at generation time.** (For a VN SPRITE that means a
  second full body; see the visual novel rules.) It is not a safe edit: two
  masked passes at 780px of face failed to turn a grin into alarm.
  ⚠ REFINED 2026-08-24: the boundary is narrower than "expression cannot be
  edited". A shouting mouth WAS successfully reduced to a speaking one with a
  tight 140x105 mask over the mouth and chin alone. Two things separate it
  from the failures: the mask was small, so there was little for the model to
  redecide (the failed passes repainted 780px of face and drifted everything
  in it), and the ask was a change of DEGREE — open wide to barely parted —
  rather than a change of MEANING, amused to afraid. Degree behaves like the
  recolor class that works; meaning behaves like the reconstruct class that
  does not. Still set expression at generation time by default; reach for a
  tight masked pass only to adjust the degree of one already-correct feature. Avoid
  "mouth open, eyes wide" — that describes laughing as well as shock. Say
  what the features DO ("corners pulled down, brows raised and pinched").
  ⚠ CORRECTED 2026-08-23: this rule used to end "and negate the wrong read
  explicitly", which contradicts the no-negation rule above it and lost. A
  threatening face prompted with "not amused, not pleased and not smiling"
  came back SMILING. Name muscle actions only the wanted expression can
  make — a sneer needs a raised upper lip, fury needs flared nostrils and a
  clenched jaw — and the wrong read becomes unsatisfiable without ever
  being mentioned. That worked first try on the same shot.
- **Facing direction and body angle never respond to instruction.** Every solo
  came out facing the sheet's direction, and a requested 35° turn produced a
  square-on figure twice. Mirror at composite time instead — and remember a
  mirror flips asymmetric costume detail, which must be repainted.
- **WHICH SIDE an asymmetric costume detail lands on is not steerable either —
  MIRROR THE IMAGE.** Settled 2026-08-22 on a character's back view, whose
  shoulder embroidery came out on the wrong side.

  Two attempts failed. Stating the side in the prompt did nothing, in image
  space ("the shoulder at the LEFT side of the image") as well as
  anatomically — the reroll put the embroidery back on the same shoulder and
  moved an unrelated dangling sash to the other hand instead. Then Kontext was
  asked to move it, which looked safe because an emblem RECOLOR had worked on
  another character. It did not move: measured over the upper body, the blue
  pixel count fell 33840 -> 24812 and the mean x slid from 453 to 412 against a
  figure center of 408, i.e. the marking diffused toward the spine and partly
  dissolved rather than relocating. A recolor changes a surface in place; a MOVE
  has to reconstruct plain fabric where the emblem was, which is the
  invent-what-lies-underneath problem that always fails.

  A horizontal flip fixes it exactly, instantly and for free. The usual
  objection — a mirror flips asymmetric costume detail — is not a cost here,
  it is the entire mechanism. On a back view the crossed collar barely reads,
  so there is nothing else to repaint.

  Check the side numerically rather than by eye: mask the emblem color, take
  its mean x over the upper body, compare against the figure's bbox center.

  ⚠ Note which way the author is reading "left". On a figure seen from behind,
  the character's own left shoulder appears on the VIEWER'S RIGHT. Measure where
  the emblem actually is before acting — on this render it was already on his
  anatomical left, which established that the author meant image space. Either
  way "move it to the other shoulder" is unambiguous, so prefer that wording.
- A "failed" render often contains USABLE ART. An object rendered correctly but
  detached from the body can be harvested and composited; a duplicated limb on
  an otherwise good frame is a cleanup, not a dead end.
- **State limb totals once.** "Exactly two legs and two boots altogether."
  Enumerating limbs individually reads as a request for more of them; a
  per-limb pose description produced a three-legged figure.

  ⚠ **BUT THAT ONLY HOLDS WHEN THE TOTAL AGREES WITH THE ARCHETYPE. Where it
  disagrees, NAMING THE LIMB AT ALL is what multiplies it -- delete the
  clause rather than rewording it.** Measured 2026-09-22 across nine renders
  of a serpentine creature wanted with one pair of limbs, against a prior
  where that silhouette is four-legged in essentially all reference art:

  | leg wording | renders | outcome |
  |---|---|---|
  | none at all | 3 | legless, two, two -- never four |
  | any leg clause | 6 | two once, four five times |

  The decisive evidence is a SAME-SEED control, which is the only thing that
  separates a setting from a draw: one seed rendered with no leg clause gave
  two legs, and the identical seed with a clause gave four, with the
  composition holding at 19.3 mean pixel distance -- so the pose survived and
  only the limbs changed.

  Three rewordings were tried first and all failed: the count ("exactly two
  legs altogether"), the placement ("set close behind the head"), and the
  prefix -- "foreleg" was suspected because it presupposes a rear pair, and
  dropping it changed nothing. None of it matters. A number attached to a
  noun caps nothing, because counting is what diffusion is worst at, and the
  noun still summons the part. Same family as the magic circle that appeared
  when it was negated.

  The model gives an unasked silhouette its own modest set. Asking makes it
  generous. So: for a HUMAN, where two legs IS the prior, state the total.
  For a creature whose archetype carries more limbs than the design wants,
  say nothing about limbs and let the silhouette decide.
- **Two surfaces at the same depth fuse.** Stage limbs against background, never
  across the character's own torso.
- Keep light direction identical across figures meant to be composited
  ("lit from the upper left") — mismatched lighting is the one thing manual
  compositing cannot fix cheaply.

## Video: LTX-2.5 image-to-video (local, 6 GB card)

**LTX-2.5 is the only LTX since 2026-10-22.** Added 2026-10-20; on an
eight-scene teaser of hand-drawn panels the author judged it "much better" than
2.3 (a real punch toward the viewer, a waltz turn, a prayer pose, two people
talking) and had 2.3 uninstalled. The current rules live in the anime-production
server: the docstring and the `LTX25` block of
`servers/anime-production-mcp/ltx_workflow.py`. Read those before animating. In
short:

- **Where it runs:** the Klein ComfyUI (v0.41, port 8189), not the main one; 2.5
  needs ComfyUI >= 0.32. Lightricks' own INT8 files from the gated
  `Lightricks/LTX-2.5` repo, natively, with no custom nodes. `animate_shot` and
  `animate_episode` queue it there; port 8188 does not need to be up.
- **RAM, not VRAM:** transformer 21.5 GB + text encoder 15.4 GB against 32 GB
  of system RAM. ComfyUI drops the encoder after reading the prompt.
- **Settings are 2.5's own: 24 fps, 49 frames (2 s) or 97 (4 s).** Frame count
  FLIPPED between versions: 2.3 was clean only at 17 frames, while 2.5 at 17
  sits still to frame 8, lurches at 9 and tears faces.
- **Size from `pick_size()`**, which matches the art's own aspect. Never a fixed
  default.
- **The prompt enhancer is OFF**, as Klein's upsampler is: every prompting rule
  assumes the model sees the prompt that was written. Camera first, then the
  motion, then what stays still, 4-8 sentences, phrased positively; the first
  motion named gets the motion budget.
- **An unusually LOW motion score means it REFUSED**, not that it is subtle.
- **Damage lands in the last few frames at this resolution**, where a cut costs
  nothing. Find the bad window; do not blind-truncate.
- Audio is generated jointly but never decoded; the soundtrack comes from the
  music server.

### LTX-2.3 findings — HISTORY, measured on a model that is gone

⚠ **Everything from here to the music chapter was measured on LTX-2.3**
(GGUF Q4_K_M, Gemma 3, `distilled`/`dev`, 48 fps, `strength` 0.8-0.9,
17-25 frames). Those SETTINGS do not apply to 2.5 and nothing in the server
reads them. Lessons about PICTURES (ask for a middle-sized motion, never
rotation, animate the environment, resolution protects fine linework, judge by
eye) were kept by the server as likely still true; re-test one before relying
on it.

Verified working 2026-08-04 — 25 frames @ 832x576 in **161 s** on the RTX 3060
Laptop (6.4 GB VRAM), distilled-1.1, 8 steps. No OOM, no special flags. Driver:
`servers/anime-production-skill/assets/tools/ltx_run.py`.

- **A GGUF text encoder will NOT load through the core node.**
  `LTXAVTextEncoderLoader` reads `models/checkpoints/`, and ComfyUI's
  `supported_pt_extensions` has no `.gguf` — so it can never list a GGUF Gemma,
  no matter where you move the file. That node is for *safetensors* encoders.
  Use city96's loader instead, with Gemma in `models/text_encoders/`:
  `DualCLIPLoaderGGUF(clip_name1=gemma-*.gguf,
  clip_name2=<variant>_embeddings_connectors.safetensors, type="ltxv")`.
- **Connector and VAE must match the checkpoint's variant** (distilled↔distilled,
  dev↔dev) *and* generation. Mixing them does not error — it silently produces
  garbage, which is a miserable thing to debug.
- **ComfyUI caches folder listings at startup.** After adding models, restart it;
  re-querying `/object_info` will keep returning the stale list.
- Hard constraints: width and height divisible by **32**; frame count must be
  **8n+1** (25, 49, 73, 97).
- **Never render below 540p** for this art. Dropping resolution is the obvious
  way to fit a small card, but fine linework and cel shading turn to mush below
  it — before any upscale can recover them. A VRAM test at 360p proves nothing.
- **Motion and fidelity trade off directly.** This is the constraint to design
  around, measured across three runs on the same hardware:

  | Prompt | Motion produced | Face fidelity |
  |---|---|---|
  | generic "subtle motion" | mild | mild drift |
  | ambient, portrait framing | minimal | **excellent** — glasses, linework intact |
  | directed "she kicks him" | **real, dynamic** | **badly degraded** — glasses dissolved, features mush |

  Prompting *does* direct the action — the kick happened. It costs identity to
  get it. So ask for the least motion that reads, and let the impact FX
  (speedlines, flash, shake) carry the rest. That is also what anime does: it
  sells a hit with the hit, not with the travel.
- **Style survives regardless** — cel shading, linework, color and background
  hold in every run; no drift toward photoreal. Verified on generated panels
  *and* hand-drawn illustrations. It is specifically **faces** that degrade.
- Favor mid/long shots for animation; keep close-ups static or nearly so. Keep
  clips short — drift compounds with generated time.
- **Use `distilled` for motion. `dev` barely moves.** Measured as mean absolute
  pixel difference between first and last frame (0-255 scale), same seed and
  prompt:

  | run | motion | peak |
  |---|---|---|
  | distilled, generic prompt | 13.8 | 3.3 |
  | distilled, ambient (portrait) | 6.9 | 2.9 |
  | **distilled, directed "she kicks him"** | **30.6** | **17.3** |
  | dev@25 steps, same prompt, cfg 3.0 | 2.6 | 1.9 |
  | dev@25 steps, same prompt, cfg 1.0 | 1.5 | 1.2 |
  | dev@25 steps, "ice grows rapidly" | 1.5 | 1.2 |

  This **inverts** the common "dev = production quality, distilled = fast draft"
  advice. That may hold for still-image fidelity; for *motion* dev is close to
  static (~1.5 is barely above noise) and no prompt moves it.

  ### ✅ The two levers that actually work

  **`strength` on `LTXVImgToVideo` is THE lever, and its default is the trap.**
  At `1.0` the first frames are pulled hard onto your image and the clip
  freezes — that *is* the notorious LTX I2V "slow zoom, no motion" failure, and
  it is what made `dev` look broken here for six experiments. Set it to **0.8**.

  **`frame_rate` on `LTXVConditioning`: use 48, not 24.** A known anti-static
  trick, and here it improved motion *and* fidelity simultaneously — the only
  change all day that did not just trade one for the other.

  Measured, dev, same prompt/seed, comparing frame 12 at native resolution:

  | config | motion | frame 12 faces |
  |---|---|---|
  | strength 1.0, fps 24 | 2.6 | perfect, but a still |
  | strength 0.8, fps 24 | 37.3 | glasses smeared, hand a blob |
  | **strength 0.8, fps 48** | **44.5** | **glasses readable, faces clean, fingers intact** |

  **Render near the source's native resolution.** At 576x832 a portrait
  illustration came back with scratchy noise through the fine hairline and
  eyebrows; at **768x1088** (same seed, same everything else) that vanished —
  clean eyes, clean strands. Fine linework needs pixels to survive, and this
  bites well above the 540p floor. Raising strength does NOT fix it: 0.90, 0.92
  and 0.95 all showed identical scratching. It is a resolution problem.

  Degradation is **progressive over the clip** — frame 8 is cleaner than 12,
  which is cleaner than 24. Generate 25 frames and use the first ~18; trimming
  is free.

  ### Working recipe for small character motion

      --variant dev --strength 0.9 --fps 48 --steps 25 --cfg 3.0
      --w 768 --h 1088 --len 25          # near-native aspect, both /32

  ~400 s per shot on a 6 GB card. Verified on a hand-drawn portrait asked to
  "close her eyes and lower her head": eyes shut cleanly by frame 16, head down
  by 24, face intact throughout.

  **Ask for small motion.** Big actions (a kick) still wreck faces and hands at
  any setting. Small ones — a blink, a head tilt, cloth drift — come out clean.

  **Never ask for ROTATION.** Turning a head or body needs an angle the drawing
  does not contain, so the model invents it and the face smears. Measured: a
  head *lowering* (a portrait shot) stayed clean; a head *turning from
  profile toward the viewer* (a second portrait) degraded the eye and hair.
  Word prompts must forbid it —
  "tilts her head down, still facing the same way" — because a loose phrase like
  "lowers and tilts his head" is enough for the model to rotate him.

  **Animate the ENVIRONMENT, not the character.** Cloth, hanging scrolls, hair,
  fire, water, foliage, particles and glow have no identity to preserve, so
  there is nothing to degrade — and they are what this model is best at. Give
  the character one small safe action (head lowering, eyes closing) and let the
  scene carry the life. This also lifts the total ask above the frozen
  threshold, so the character's small motion is less likely to be ignored.
  It is the same trick limited-animation anime uses to hide a held cel.

  > ⚠ **UNVERIFIED — the rules in this block need re-testing.** They were each
  > drawn from a single run, and the seed was changed between runs. The same
  > shot (that second portrait) moved at 35.6 with a diminutive-heavy prompt on 201
  > and FROZE at 2.29 with a plain prompt on seed 401 — the opposite of what
  > "diminutives freeze it" predicts. Seed variance is the uncontrolled
  > variable. Before trusting any of this, run the same prompt across 3+ seeds
  > and compare distributions, not single samples.

  **Do not stack diminutives, and never use negation.** Writing "slightly /
  slowly / gently / tiny" into a prompt — especially alongside a style suffix
  like "subtle gentle motion" — pushes the ask under the threshold and the clip
  comes back static. Measured: two shots froze at 1.87 and 1.27 for exactly this
  reason, while a plain "closes her eyes and lowers her head" worked at 20.8.
  State the action plainly. And phrase what you *want*, never what you don't —
  "without turning" tends to summon the turn.

  **There is a motion WINDOW — asks can be too small as well as too big.**
  Measured: "blinks slowly, hair drifts gently, tiny head movement" produced
  motion 1.87, i.e. a frozen clip with three identical frames. "Closes her eyes
  and lowers her head" produced 20-40 and worked. A kick produced 30+ and
  destroyed the faces. So aim for a middle-sized ask: a head lowering, a sway,
  ice growing. If a clip comes back static, the fix is a BIGGER ask, not a
  smaller one.

  **LTX will NOT animate a mouth.** Prompting "their mouths open and close as
  they talk" produced a mouth held open for all 25 frames — measured by cropping
  the mouth region and diffing every frame. Open/close is a small, high-frequency
  articulation and the model treats the mouth as fixed facial geometry. Do mouths
  (and blinks) with the engine's frame player instead: one drawn closed-mouth
  frame plus `animation: { mode: "mouth" }`. Instant, deterministic, no VRAM.

  Safe asks: eyes closing, head lowering/nodding, hair and
  cloth drift, fire/water/particles, glow pulsing.

  ⚠ **BUT "CLOTH AND HAIR DRIFT" DOES NOT HOLD ON FLAT CEL-SHADED ART.**
  Measured 2026-08-29 on a title illustration: four figures, crisp black
  linework, flat color. Two runs on the same figure, dev, strength 0.9,
  fps 48:

  | canvas | frames | motion | result |
  |---|---|---|---|
  | 768x1088 | 25 | 33.68 | face survived, HANDS destroyed |
  | 896x1280 | 17 | 29.24 | hands better, still tearing |

  Resolution IS the lever for hands, as recorded elsewhere in this file, and
  the extra 37% of pixels visibly helped — but the cloth never actually moved.
  What came back was a SHIMMER across the fabric, which the author identified
  precisely: it reads as heat haze, not as folds. The model has no fold
  structure to move on flat color, so it displaces pixels instead.

  A drawn sine displacement over the same regions produced the identical
  effect, which is the confirmation: a smooth periodic displacement over an
  area IS the standard heat-haze shader. Cloth reads as cloth because folds
  have EDGES that travel as a unit; nothing that moves pixels continuously
  can imitate that. Convincing fabric motion needs per-garment masks — real
  art work — not a better prompt or a bigger canvas.

  So for a static title screen the answer remains the additive glow ambience,
  which never touches the drawing at all.

  ⚠ ALSO: LTX SIZE IS A HARD CEILING, not a soft one. `pick_size` maximizes
  pixels within the card's budget, and a tall crop (0.59 aspect) drove it to
  1024x1728 — 1.77 MP against the working recipe's 0.84. That run made NO
  progress in 25 minutes: system RAM fell to 5.3 GB free and the working set
  went to disk. The same job at 768x1088 finished in 285 s. The budget that
  matters is pixels x frames, so resolution can be bought back by shortening
  the clip: 896x1280 at 17 frames (19.5 MP-frames) ran fine where 1024x1728
  at 25 (44) did not.
  Unsafe asks: head or body turning, limbs traveling far, anything revealing a
  surface not visible in the source.

  **Everything below was tested and FAILED. Do not retry them:**

  | attempted fix | result |
  |---|---|
  | steps 8 vs 25 | no motion (2.6) |
  | cfg 1.0 vs 3.0 | no motion; lower cfg was *worse* (1.5) |
  | `max_shift`/`base_shift` 4.0/1.5, 7.0/2.5 | no motion (1.5, 1.9) |
  | swap `LTXVScheduler` → `BasicScheduler` | no motion (2.66) |
  | low resolution (640x384) | image **destroyed** — characters dissolve |
  | hybrid split-sigma: distilled early → dev late | **broken** — frame 0 never denoises, quality worse than distilled alone |

  The hybrid is worth explaining since it sounds plausible: the idea is that
  early high-noise steps decide motion and late steps decide detail, so
  distilled commits the motion and dev cleans up. It does not work here — most
  likely the two variants' latents are not interchangeable mid-sample, having
  separate VAEs and connectors. (A version of this circulating online puts dev
  *first*; that ordering is worse still, since it locks in stillness during the
  steps where motion is decided.)

  **Conclusion: use `distilled`. The motion/fidelity trade-off survived six
  attempts to break it and looks like a property of the model, not a setting.**

  ⚠ **Judge output by eye, not by the motion metric.** Mean pixel difference
  measures *change*, so a frame dissolving into mush scores higher than a clean
  action: the destroyed 640x384 run scored 40.9 and the broken hybrid 105.2,
  against 30.6 for the good distilled take. Always look at the frames.
- **Directed prompting works, but only on distilled**: generic 13.8 -> directed
  30.6 (2.2x). Prompt wording is a real lever there and inert on dev.
- **cfg is not the motion knob.** Lowering it 3.0 -> 1.0 *reduced* motion
  (2.6 -> 1.5), the opposite of the obvious guess.
- **ComfyUI does not auto-start, and `Start-Process` ON THE .bat DOES NOT
  WORK.** Launch the interpreter directly, with the working directory set:

  ```powershell
  Start-Process -FilePath "C:/AI/ComfyUI_windows_portable/python_embeded/python.exe" -ArgumentList "-s","ComfyUI/main.py","--windows-standalone-build" -WorkingDirectory "C:/AI/ComfyUI_windows_portable" -WindowStyle Hidden
  ```

  ⚠ **IF IT DIES ON THE FIRST JOB, ADD `--disable-pinned-memory`.** Measured
  2026-10-09 after two weeks of uptime with sleep and resume: ComfyUI started
  fine, then died twice the moment a job loaded the text encoder -- "Windows
  fatal exception: access violation" in `model_patcher._load_list`, right
  after "Enabled pinned memory 13048". The client only sees a refused
  connection. Nothing had changed (same ComfyUI, same packages), and the same
  command with `--disable-pinned-memory` rendered first time. Capture the
  output with `-RedirectStandardOutput`/`-RedirectStandardError` when it
  misbehaves -- without that, the crash leaves no trace at all.

  The .bat's only command is `.\python_embeded\python.exe -s ComfyUI\main.py
  --windows-standalone-build` -- RELATIVE paths. Launched from anywhere but its
  own folder it finds no interpreter, prints its own "did ComfyUI not start?"
  line and sits on `pause` forever with nothing listening on 8188. The window
  is hidden, so the failure is SILENT: the symptom is a refused connection on
  8188 several minutes later, not an error. `-WorkingDirectory` is the whole
  fix. Corrected 2026-09-13 after it cost a morning -- the instruction that had
  stood here since August had evidently never been run.

  ⚠ It was also CORRUPTED IN THIS FILE, and the corruption recurred when
  this very warning was first written -- which is the lesson. The path was
  typed outside a code fence with a backslash directly before the word
  `run`. That two-character sequence is a carriage-return escape, it was
  interpreted as the control character, and the stored text lost the `r`
  to a line break -- so anything copied out of it was broken before it was
  typed. Keep every Windows path in this file inside a code fence, and
  prefer forward slashes; PowerShell accepts them either way.

## Music: ACE-Step text-to-music (local, 6 GB card)

Verified working 2026-08-06 — a 120 s vocal track at 48 kHz stereo in **87-105 s**
on the RTX 3060 Laptop, ACE-Step 1.5 turbo, 12 steps. Driver:
`servers/music-generation-mcp/` (MCP) or `tools/ace_run.py` (CLI).

- **No custom nodes.** ACE-Step 1.0 and 1.5 are both in ComfyUI core as of 0.25
  (`comfy_extras/nodes_ace.py`). Nothing to install but the weights — unlike LTX,
  which needed city96's GGUF loaders.
- **6 GB is enough, and no quantization exists or is needed.** Peak ~5.9-6.0 GB
  for a 120 s track. It runs FASTER THAN REAL TIME, which inverts the assumption
  that auditioning would be expensive: `generate_variations` at n=5 is ~9 minutes.
  Audition properly instead of settling for the first usable take.
- **`--lowvram` makes no measurable difference here — use the plain
  `run_nvidia_gpu.bat`.** Measured on the same 120 s graph and seed:
  with the flag 87 s / 5972 MiB peak, without it 91 s / 5904 MiB. Neither OOMs;
  the gap is run-to-run noise. Do not inherit the flag from a running process and
  assume it was a considered choice.
- **1.5 needs `DualCLIPLoader(type="ace")` with TWO text encoders.**
  `comfy/text_encoders/ace15.py` always builds a qwen3_06b for the base/lyrics
  embedding, and the larger Qwen is a *separate* autoregressive audio-code LLM.
  A single-file `CLIPLoader` does not error — it silently lands on ACE 1.0's T5
  path instead (`comfy/sd.py:1527` vs `:1692`). Same class of silent-garbage trap
  as mixing LTX connectors across variants.
- **`duration` and `seconds` are two inputs that must agree.**
  `TextEncodeAceStepAudio1.5` conditions on `duration`; `EmptyAceStep1.5LatentAudio`
  sets the real latent length from `seconds`. Nothing checks them, and a mismatch
  conditions for one length while sampling another. Derive both from one value.
- **Never let the negative conditioning run the audio-code LLM.**
  `generate_audio_codes` defaults to True; leaving it on for the negative pays for
  a second autoregressive pass that is discarded — and at cfg 1.0 the negative is
  not used at all.
- **1.5 is the LARGER download** (10.0 GB vs 1.0's 7.7 GB), not the smaller one,
  because of the second text encoder. Chosen anyway: it has an explicit
  `language` input including `ja`, plus `bpm`/key/time-signature. 1.0 has no way
  to declare a language and infers it from the lyric script.
- `memory_usage_factor` 4.7 (1.5) vs 0.5 (1.0) is **not** an OOM signal — the
  factors multiply different latent shapes. For 120 s the attention working sets
  come out comparable (~282 MB vs ~207 MB).
- **Judge by ear.** Compression ratio catches silence (<6% of raw) and noise
  (>92%), and real music sits between — 27% for a sparse lo-fi bed, ~60% for a
  full band with vocals. That is a *sanity* check, not a quality one. No
  statistic tells you whether the vocal is any good, which is the entire reason
  this server exists.

  ### Writing a song that actually sings (learned on a 120 s Japanese vocal track)

  ### ⚠ Getting the model to sing the words you actually wrote

  Learned the hard way on a 31 s haiku/tanka/chōka that took ~40 takes. Every
  one of these beat the parameters — no seed, temperature, cfg, duration or
  section marker fixed what these fix.

  **FEED IT SONG-LENGTH LINES. This is the big one.** ACE-Step was trained on
  sung lines of sentence length and loses its place in short poetic fragments —
  it drops them, merges them, or invents replacements.

  | lyric | avg morae/line | result |
  |---|---|---|
  | the working song | 15.8 | correct |
  | haiku 5-7-5 | 5.7 | badly wrong |
  | tanka 5-7-5-7-7 | 6.2 | badly wrong |
  | chōka (9 lines) | 6.1 | badly wrong |
  | **chōka, 5-7 pairs JOINED** | **11.0** | **correct** |

  The fix costs nothing: join each 5-7 pair into one line. Identical text,
  identical order, identical meter when read — only the line breaks move. Treat
  line breaks in the model input as PHRASING marks, not meter marks.

  **Keep two versions of every lyric.** The written one for humans (kanji,
  poetic line breaks) and a model-input one (singing-phrase line breaks,
  ambiguous words spelled out). They are different artifacts; nobody but the
  model sees the second.

  **Some words are simply misread, and kana fixes them — but NOT plain
  hiragana.** Confirmed failures: 転移 (read wrong; its dominant sense is
  medical *metastasis*, not isekai transfer), 異世界, 心, ありふれた.
  - Rewriting the WHOLE lyric in hiragana makes things WORSE. Japanese has no
    spaces; the kanji/kana alternation IS the word-boundary cue, and
    いせかいにてんいしたんだ is a wall the encoder has to guess through. Lines
    went missing when this was tried.
  - Spell out ONLY the offending word, and prefer **katakana** — it fixes the
    reading while keeping the script contrast that marks boundaries.
  - ありふれた-class cases are already kana, so there is no reading to fix; it
    just fails. Untested whether katakana perturbs it usefully.
  - **Rōmaji is expected to be worse** and was not tried: it is
    out-of-distribution for `language="ja"`, and it destroys mora timing (きゃ
    is one mora, `kya` is three letters; っ is a mora with no letter).

  **Short total durations sing badly.** 30-31 s requests mangled lyrics
  consistently while 62 s and 107 s did not — the model's own default is 120 s
  and it was trained on songs, not fragments. For short video music, **generate
  at song length and extract the window you need** (`tools/trim_audio.py
  --start`). Cut on a downbeat and fade both edges.
  ⚠ Do NOT over-read this: 62 s vs 93 s was one sample each and both had
  errors. What is solid is that 31 s is bad; the rest is draw variance.

  ### Lyric density

  **Density is arithmetic, but count MORAE, not lines.** One bar =
  `4 * 60 / bpm` seconds. The bars-per-line rule below was derived from one song
  and INVERTED on short-line poetry — it rated a working 16-line lyric
  "fragments" (4.18) and a failing tanka "good" (3.10). Morae per bar is the
  metric that transfers: **~3.5-4.0 morae/bar** is the working range
  (the working song measured 3.77; a failing tanka measured 2.00).

  Bars-per-line is still a useful secondary check when line lengths are
  song-like and roughly even:

  | bars/line | what you hear |
  |---|---|
  | ~4.7 | each line stretched across 2-3 fragments with gaps — sounds broken |
  | **~2.3** | **correct — lines sung as lines** |
  | <2 | lines run together with no breath, and trailing lines get DROPPED |

  Measured: 16 lines over 120 s at 150 BPM = 75 bars = 4.7 bars/line, and every
  line came back fragmented. The same lyric at 60 s = 2.34 bars/line sang
  cleanly. **If a clip sounds broken, do the division before touching anything
  else.**

  **Instrumental sections are NOT free duration — they compete with the lyric
  for the same bars.** Adding `[intro]`, three `[instrumental]` blocks and an
  `[outro]` to an 85 s track silently truncated the lyric: it sang lines 1-10 of
  16 and stopped. Budget **~6 bars per instrumental block**, not the ~4 that
  seems reasonable. The full-song budget that worked:
  `16 lines * 2.3 bars + 5 blocks * 6 bars = 67 bars = ~107 s at 150 BPM`.

  **A blank line between EVERY lyric line produces per-line pauses.** Bare
  newlines are weak punctuation to the Qwen encoder and lines get sung
  back-to-back with no breath. Putting a blank line between each one fixed it;
  phrasing instructions in the `tags` did not (tested separately).

  **Requesting a relative minor does nothing — it is the same seven notes.**
  Asking for `B minor` returns audio that measures as **D major** (its relative
  major); `E minor` measures as **G major**. This is not the analyzer failing,
  it is what a relative pair *is*. Picking B minor to "keep the tonal center
  related to the D major they liked" was exactly backwards: sharing a pitch
  collection is what made it unable to change the mood. To actually shift mood,
  count how many notes differ from the current key — D→B minor differs by 0,
  D→E minor or F# minor by 1, D→D minor by 3 (which overshot into "wrong").

  **`tools/analyze_reference.py` measures bpm and key** from any mp3/flac/wav —
  no ffmpeg needed. Use it on a reference track the author already likes instead
  of guessing at parameters, and on your own output to check what the model
  actually did. Validated against known inputs: 152.0 measured vs 150 requested.
  It cannot separate relative major/minor pairs (nothing chroma-based can) and
  it flags them when it sees one.

  **A measured tempo that is a HARMONIC of the requested one is a detection
  error, not a rendering.** Autocorrelation peaks at every harmonic of the true
  period, so half-time, double-time and the 3-against-4 subdivisions are all
  real peaks and choosing between them is a guess. Measured on the 31 s isekai
  chōka: the detector returned **161.50 BPM** for a track asked for 120, while
  envelope autocorrelation put the strongest peak at exactly **120.00** —
  161.5 is 120 x 4/3, a weaker peak it latched onto. That grid would have been
  simply wrong, not slightly off.

  So neither source is authoritative:

  | case | measured | requested | truth |
  |---|---|---|---|
  | model ignored the request | 117.45 | 120 | **measured** — a 120 grid drifts 0.78 s by 30 s |
  | detector picked a harmonic | 161.50 | 120 | **requested** — ratio is 4/3 |

  The discriminator is the RATIO. Close to 1 → agreement. Close to a simple
  harmonic (2, 3, 1/2, 1/3, 3/2, 2/3, 4/3, 3/4) → the detector is wrong, trust
  the request. Anything else → the model is wrong, trust the measurement.
  `extract_beats` does this automatically and reports `bpm_basis`; do the same by
  hand when using `analyze_reference.py`, which does not.

  ⚠ Both simpler rules were committed to this file at some point and both were
  wrong. Do not replace the above with either one.

  **Two things are NOT controllable, so sample and pick rather than tune:**
  - *Vocal gender/register.* Identical `deep male vocal, baritone, low register,
    male singer` tags produced a male vocal at 85 s and a female-sounding one at
    95 s. Confirmed at scale: of 5 same-config variations, **one came back
    female and one noticeably high-pitched**. Budget for roughly 1 in 5 takes
    being unusable on register alone, and generate accordingly — no wording
    tested fixed it.
  - *Half-time feel.* Measured across **6 seeds at an identical config**
    (`bpm=150`, 107 s, B minor): four came back at a measured 73.8-76 BPM
    (half-time), two at 152.0. So half-time is the majority outcome, not a coin
    flip — but not reliable either.
    ⚠⚠ **This whole observation is now in doubt, and probably wrong.** 73.8-76 is
    almost exactly HALF of 152 — precisely the harmonic-confusion pattern
    documented above. Those four takes may never have been in half-time at all;
    the detector may simply have picked the 1/2 peak. The reconciliation rule
    resolves 73.8-against-150 to 150. Nothing was re-verified because those
    tracks have since been deleted, so this stands as unresolved rather than
    corrected — do not cite the 4-of-6 figure as evidence of anything.
    ⚠ I briefly credited half-time for making the winning take "finally sound
    like regret". **That was wrong**: the author then preferred a 152.0 take as
    well. Tempo feel varies by seed and does NOT predict which take is liked.
    Do not build on it. (The key change was ALSO wrongly credited at the time —
    the audio measured as D major throughout, so it cannot have been the cause
    either. What actually fixed the mood is still unidentified; the honest
    account is that the winning takes were found by sampling, not by a lever.)

  This is the same lesson as LTX's seed variance: single samples produce
  confident conclusions that do not replicate. Note that the 6-seed sweep above
  is the ONLY claim in this section backed by a distribution — everything else
  came from one run per configuration, and should be treated accordingly. Once
  the config is musically right, use `generate_variations` and choose a
  performance rather than tuning further.

  ### Instrumental briefs: the REFERENCE sets style, the BRIEF sets mood

  Settled 2026-08-25 on an instrumental theme, after nine wasted renders.

  The author named a reference track and four mood words: energetic, inspiring,
  martial arts, East Asian. The tags written for the take that matched the
  reference's STYLE said "dark ... swagger" — neither word was in the brief.
  Both were generalized from the genre label, not from what was asked for and
  not from any real knowledge of how the reference actually sounds.

  The cost was not one bad tag string. Across four directions, "inspiring" and
  "heroic" appeared ONLY on the takes in the wrong style, and the one take in
  the right style carried the wrong mood — so the author's two requirements
  were never requested together in a single render. **That is a specification
  failure, and no amount of seed sweeping fixes it.** Six seeds were burned on
  the mis-specified recipe before the gap was spotted. Correcting the wording
  alone moved the verdict from "not it" to "much better than the previous
  batch" across a whole batch, which is what tells you it was the wording and
  not a luckier draw.

  So: a reference names INSTRUMENTS, PRODUCTION and GENRE. It does not license
  mood words the author never said. When the two disagree, the brief wins.
  Before generating, check every mood adjective in the tags against the brief
  and delete the ones that came from you.

  **⚠ Same seed + changed tags is NOT a controlled comparison.** Three takes
  reused the exact seed of a take the author liked, changing only the tags, on
  the assumption that this isolates the wording. Measured as log-spectrogram
  correlation against that take: **0.365, 0.406, 0.390** — where a genuine
  variation sits near 0.9. Tags condition the audio-code LLM, not merely a
  style embedding, so rewording re-rolls the COMPOSITION.

  The consequence is worth stating plainly, because it closes off an obvious
  wish: **there is no way to keep an arrangement and change its mood.** A
  reworded take is a new piece. Approve the arrangement you have, or accept a
  different one. To get more of an arrangement that works, sweep SEEDS on that
  exact tag string — never reword and hope.

  ### Describe the SCENE, not the arrangement

  Settled 2026-09-05 on an instrumental cue, after roughly thirty takes and six
  failed passes of tag engineering.

  Every failed attempt described INSTRUMENTS AND ADJECTIVES — a shopping list.
  Palette swaps, register control, mood-word surgery, harmonic-minor requests,
  tempo ranges. Each was an inference layered on top of what the author asked
  for. The take he approved came from his own sentence, used almost verbatim:

      "martial arts battle theme, tense, high energy, people getting ready to
       fight, instrumental"

  The difference is one of KIND, not of length. "People getting ready to fight"
  describes a SCENE. That is the shape of caption this model was trained
  against; an arrangement spec is not. So write the brief as a scene, add only
  key and tempo, and sweep seeds. Reach for an instrument list only when a
  specific instrument is genuinely required, and expect it to cost more than it
  buys.

  ⚠ **Set `keyscale` deliberately — the default is `C major`.** Leaving it there
  is a choice, not a neutral, and it is the "too happy" failure outright. Every
  cue that had to read as tense was set to a minor key explicitly.

  **STRUCTURE cannot be requested, but it can be drawn.** The recurring fault
  across those thirty takes was that they never built to anything — they
  repeated. Two fixes were tried and measured:

  | attempt | result |
  |---|---|
  | build language in tags (crescendo, escalating, climactic peak) | nothing: energy slope +0.10 against the benchmark's +0.93 |
  | section markers (`[intro]`, `[chorus]`, `[bridge]`) in the lyrics field | **worse** — up to **30% silence**, gaps of 16 s |

  The markers fail for a reason worth remembering: they exist to structure a
  song around a VOICE, and an instrumental has no voice to fill those sections,
  so the model leaves them empty. Do not put them in an instrumental lyric
  field.

  The scene prompt then produced build → sustain → breakdown → climax on its
  own, unasked. So structure is reachable, just not by asking for it directly.

  Where a take genuinely lacks shape, `tools/build_arc.py` constructs one
  deterministically from the material — a lowpass that opens over time, a gain
  envelope, a quiet section placed before the loudest for contrast, and an
  optional drop. Sections are specified in BARS so everything stays aligned. It
  cannot separate stems, so it changes how a passage FEELS, never what it plays;
  if the repetition is melodic rather than dynamic, it will not help. Same
  principle as drawing a magic circle rather than prompting for one, and it is
  deliberately not an MCP tool — §7a keeps that server to generation and beat
  analysis.

  ### A cue that must sound LIKE a known piece — sketch it, then restyle

  Settled 2026-12-05 on a main-title cue that had to evoke a famous theme.

  **Text prompts cannot reproduce a named tune.** Five text takes failed: the
  model has never heard the reference, so every take came back as a new piece,
  however closely the tags described it.

  **What worked on the first try: a rough sketch, then audio-to-audio.** Write
  a plain piano sketch in the reference's RHYTHM and METER with your own
  pitches, then `restyle_track` it. The sketch, VAE-encoded, is the sampler's
  starting latent, and the tags re-orchestrate it: the sketch carries the
  shape, the tags only dress it. The same principle as a reference image for a
  picture.

  `denoise` is the one dial, and the window is narrow:

  | denoise | envelope correlation with the sketch | result |
  |---|---|---|
  | **0.45** | **0.79** | rhythm and notes kept, fully re-orchestrated |
  | 0.65 | 0.12 | rhythm gone — a new piece again |

  Lower keeps more of the sketch's notes, and more of its piano. ⚠ The figures
  depend on how the envelope is measured: a 50 ms RMS envelope scores the same
  0.45 take at 0.86, not 0.79. Compare takes within one method; a number from
  another session is not a threshold.

  **For "deeper, lower", change the SKETCH:** move its melody down an octave
  and keep the seed and denoise.

  The audio-code LLM is off in a restyle, because the source carries the music.
  `seconds` must equal the source's length — the encoder conditions on it while
  the latent's length comes from the file — so trim the source rather than
  asking for a different length.

  ### NEW LYRICS on an existing song — restyle it, not extend it

  Settled 2026-12-13, lengthening an approved vocal theme with new verses.

  `extend_track` composes fresh music for the new stretch, so the result
  sounded like "two different songs sewn together", however the seam was
  treated. `restyle_track` on the approved song itself, at denoise 0.45 with the
  original tags, seed, bpm and key and only the lyrics changed, keeps the
  song's own band, melody and timing and re-sings the words. The author judged
  it "a much better way of extending the song". Then stitch the re-sung
  sections onto the original.

  Three rules, each learned by breaking it:

  1. **Every new section must fit an old slot by mora count.** Restyle sings
     over the OLD melody, so a section far longer than the slot it lands on is
     skipped outright, not crammed: 51 morae over a 30-mora pre-chorus vanished
     whole. Count the old sections, map each new one to the slot it fits
     (moving a section to a roomier slot is fine), and label it with the
     section marker of the music it sits on. Line for line within ±1 is the
     target. Never cut the author's lines to make them fit; he can rework
     words to an exact count.
  2. **The source must contain every slot the new lyrics use.** A source cut
     ten seconds short of the last chorus's slot looked like four bad seeds in
     a row (old words, dropped lines, a whole chorus missing) before anyone
     compared the slot times against the source's end. Check the original
     subtitles or vocal stem for where the last sung line ENDS, and run the
     source a few seconds past it, or the final word is cut off.
  3. **Start every take on the same bar of the original.** Then all takes
     share one clock and any section can be spliced from any take in a vocal
     gap. When two takes overlap at a splice, delay the second by exactly one
     beat, not a free amount, so it stays on the grid.

  When OLD words come back, suspect the source window first (rule 2):
  rerolling seeds does not fix it. Write two easily confused neighboring words
  in kanji rather than hiragana, which gives the encoder a clearer boundary.

  ⚠ The two ComfyUIs (music on 8188, Klein and LTX on 8189) share one 6 GB
  card. One ComfyUI queues its own jobs one at a time and is safe; a job on
  each AT ONCE is not: a restyle started while an LTX take was running
  crashed the take mid-load. Run one job across both at a time, and pause the
  other queue first.

  ### A LOOPING theme: whole bars, and OGG not MP3

  Three things, all measured 2026-08-25 on a VN title theme.

  **A loop must be a whole number of BARS**, where `bar = 4 * 60 / bpm`. A 90 s
  take at a measured 89.10 BPM is 33.41 bars, so every wrap shoves the downbeat
  a third of a bar sideways. Trimming to 33 bars (88.889 s) locks it forever,
  and costs only tail that was already silent. Verify the seam numerically:
  the step between last and first sample, plus head and tail RMS.

  **Deliver OGG, not MP3.** MP3 carries encoder delay and padding, so it
  inserts a short silence at every wrap — which undoes the bar alignment you
  just bought. Vorbis has none. `approve_track` publishes mp3/flac/beats only,
  so an OGG has to be copied across by hand.

  **⚠ libsndfile's Vorbis encoder overflows the stack on one big write.**
  Handing `sf.write()` an 88 s stereo 48 kHz array killed the interpreter
  outright (0xC00000FD) and left a plausible-looking **4 KB** file on disk —
  not an error, a truncated file that looks real. Write in blocks:

      with sf.SoundFile(path, "w", samplerate=sr, channels=data.shape[1],
                        format="OGG", subtype="VORBIS") as f:
          for i in range(0, len(data), sr):
              f.write(data[i:i + sr])

## ⚠ Token economy: DO NOT READ THE RENDERS

The whole point of ComfyUI on the GPU is that images are cheap. They stop being
cheap the moment Claude looks at them.

**Measured 2026-08-22.** One session read 768 distinct images; two earlier
sessions that produced a comparable amount of art read **zero** and **one**.
Transcript sizes: **827 MB** against 3 MB and 1 MB. 91.7% of the big one was
image payload. It burned a 5-hour Max-plan limit in under 2 hours; the earlier
sessions did a full day of concepts and turnaround sheets with limit to spare.

Why it compounds: image tokens are roughly `width x height / 750`, so a
2560x1024 sheet is ~3,500 tokens — but the first read is the cheap part.
**Images persist in context and are re-sent on every subsequent turn.** In that
session a single image appeared **112 times** across 1,583 total occurrences,
so late turns were carrying an enormous payload before any work happened.

### The rules

1. **Default to NOT looking. The author reviews the renders; act on his verdict.**
   He is faster at it and it costs nothing. In the session above he caught the
   wrong boots, the short arms, the missing topknots and a wrongly deleted file
   — Claude's own review mostly duplicated his at great expense.
2. **If you must look, DOWNSCALE FIRST.** "Is there a back view?" is answerable
   at 800x320 for ~340 tokens instead of ~3,500. Only go full resolution when
   the question genuinely needs pixels (a hand's digit count, a lineart edge).
3. **One composite, never N crops.** A single numbered contact strip beats eight
   panel reads. Do not read the strip AND the individual panels.
4. **Never re-read an image already in context.**
5. **Prefer numeric checks, which are free** — alpha coverage, bbox, aspect,
   image size, mean saturation, pixel diffs. ⚠ But they mislead on their own:
   an arm-proportion check "passed" numerically while the author could see the
   arms were stubby, because the canvas had been truncated and the
   normalization was wrong. Use numbers to filter, his eye to judge.
6. **When a session has read many images, COMPACT OR START FRESH.** The cost is
   already sunk into context and every further turn pays it again.

⚠ **AND ANYTHING THE AUTHOR MIGHT WANT GOES TO THE PROJECT OUTPUT, NEVER THE
SCRATCHPAD.** Two finished floor plates were generated into the session temp
directory and sent from there; they rendered fine in chat and existed nowhere
he could open — "I can't find them anywhere". The session scratchpad is for
intermediate steps only. If it is worth showing him, write it into the output
folder of the server that owns its kind first and send it from there, with a
name that says what it is rather than a seed number. His rule (2026-11-26),
by type:

| kind | folder |
|---|---|
| images (renders, masters, comparison sheets) | `servers/character-panel-mcp/output/<project>/` |
| videos and subtitles (`.mp4`, `.webm`, `.srt`) | `servers/anime-production-mcp/output/<project>/` |
| music and sound effects | `servers/music-generation-mcp/output/<project>/` |

There is no top-level `output/` any more; the same day, everything in it was
moved by these rules.
## Visual novel — where the rules are

The game lives under a gitignored `vn/<project>/`. **The working rules --
the verification sequence, the emitter traps, the sprite audit, the engine
traps, the web build, phones, and how expressions are made -- are the
"Working rules for the game itself" chapter of
`servers/visual-novel-mcp/WORKFLOW.md`.** Read it before touching the game.
Its private supplement, which needs names, is `vn/<project>/HANDOVER.md`.

Four things a session must carry without looking anything up:

1. **Run the whole verification sequence as ONE command** after a MAJOR
   change -- never the steps by hand:

   ```bash
   servers/visual-novel-mcp/.venv/Scripts/python.exe servers/visual-novel-mcp/tools/verify_all.py vn/<project> "<master.docx>"
   ```

   A green run is the only green worth reporting.

   ⚠ NOT after every small change -- the author's rule (2026-09-26): "we
   shouldn't be doing this verification check every time we rebuild the
   game or update something. We run it after a major rebuild or
   something." It takes about 80 s and opens the game five times. His
   list of what does NOT need it: emitting new content from his script,
   changing a line, updating expressions, inserting new CGs -- and by the
   same measure a layout number, a sound slot or a staging line. Rebuild
   and let him play it. Run it after a major rebuild: engine or emitter
   code changes, or before a build meant to ship.
2. **Every scene file is GENERATED from the author's document.** Never
   hand-edit one; the next re-emit wipes it. Staging lives in the emitter.
3. **Distrust any checker that shares a definition with what it checks.**
   Three faults shipped because the checker and the thing checked agreed
   with each other while both were wrong. Agreement is not execution.
4. **The author is the gate on every render.** Do not look at images to
   judge them; send them and act on his verdict (see the token economy
   section above).

## Practical

- **Pin `mcp<2` in every Python server.** mcp 2.0.0 REMOVED `mcp.server.fastmcp`,
  which all four servers import. An unbounded `mcp>=1.2.0` resolves to 2.0 on a
  fresh install and dies at import. Verified 2026-08-06: bounded → 1.29.0,
  unbounded → 2.0.0. Existing venvs are unaffected; this bites new installs only.
- **⚠ Every queued run gets a watcher, or the laptop sleeps mid-run.** Whenever
  work is queued -- an episode's animation line (`animate_episode`), a batch of
  stills (`render_frames`), anything that renders after the turn ends -- launch
  a background task in the SAME message that waits until the line is empty
  (poll `anim_queue.json`/`anim_runner.json`, or the stills queue), and
  relaunch one whenever a watcher ends while work remains (after a pause for
  music, say). Reporting each section as it lands is a bonus; the point is
  that it RUNS.

  ⚠ **Use `servers/anime-production-mcp/tools/watch_line.py <episode.json>`
  (`--each` to exit as each take lands), not a loop counting log lines.** A
  log counter cannot tell a slow take from a DEAD runner: on 2026-12-19 a bad
  queue entry killed the runner on pickup and the counter waited 15 minutes on
  nothing. The watcher restarts a dead runner, prints its log tail, and exits 2
  after three restarts so the agent hears of it.

  Why: the desktop app's "Keep computer awake while Claude works" holds only
  while a turn or a background task of the agent is running. The servers'
  runners are separate processes and do not count, and Windows sleeps after
  15 minutes idle on AC. Measured 2026-12-13: a 95-take run was queued with no
  watcher; 15 minutes after the last turn Windows logged "entering sleep,
  reason: System Idle", and one take sat frozen 87 minutes until the lid was
  touched. Every earlier run had a section watcher and never slept; the
  overnight stills run the same week was held by a monitor until 05:51 and the
  laptop slept at 05:56, which is the intended behavior: awake while there is
  work, asleep once it is done. A watcher started BY a server does not hold
  the app either -- it must be the agent's own background task.

  ⚠ **A watcher ALONE does not hold it either: call `request_keep_awake`
  (`until: "session_idle"`) in the same message, EVERY run.** Measured
  2026-12-20: the watcher was running, the last turn ended at 05:27, and the
  laptop slept ("System Idle") at 05:27 + 2 h 1 min, for two more hours,
  killing a take. So without the call the app's hold through a background
  task seems to end about two hours after the last turn (inferred from that
  one timing, not documented), and Windows sleeps at once, its idle timer
  long expired. The call itself lapses after 12 hours: the last one had been
  made a day and a half before, so a call from an earlier night covers
  nothing. Belt and braces since then:
  a small script of the agent's own, run as a background task, that calls
  Windows' `SetThreadExecutionState(ES_CONTINUOUS | ES_SYSTEM_REQUIRED)`
  every minute until the line is empty.
- ComfyUI runs prompts **serially**. Submit one job at a time; stacked jobs burn
  their timeouts waiting in queue.

  ⚠ This bit hard on 2026-08-11 and the failure looks like something else
  entirely. `_submit_and_wait` measures wall-clock **from submission**, so its
  timeout counts QUEUE WAITING as well as rendering. Two scripts were in flight,
  each submitting sequentially; every job in the second script sat behind the
  first script's work, blew its 600 s, and raised `Timed out after 600s`.

  ComfyUI rendered all of them perfectly. The *clients* gave up. So the symptom
  is "my renders vanished" — finished images that never reach the destination
  folder, while the job log shows nothing wrong until it exits.

  **Nothing is ever actually lost:** ComfyUI writes its own copy of every render
  to `ComfyUI/output/` under the graph's `filename_prefix`, whatever the client
  does. Recover by timestamp. Three renders were rescued this way in one night.

  Two habits that turn a 30-second check into a 20-minute stall, both self-
  inflicted the same night:
  - **Never pipe a background job through `tail` or `grep`.** Both buffer until
    the process exits, so the log stays empty while the job runs — and a `grep`
    filter silently discarded an error return that would have flagged a broken
    edit immediately. Write the full log; filter when reading it.
  - **Poll `ComfyUI/output/` directly, not the job log.** The output directory is
    ground truth and updates the moment a render finishes.

- **Chaining jobs on a log marker breaks silently if the upstream job is
  killed.** A downstream script that waits for `"=== upstream done ==="` will
  wait forever when that marker never prints, giving no error and no output —
  one sat idle for twenty minutes before anyone noticed. Prefer launching
  directly and letting ComfyUI's own serial queue order the work.
- **Machine lessons from setting up Klein, 2026-10-17.** Each cost a retry:
  - **`pkill` does not exist in this Git Bash**, and with its error sent to
    nowhere every "kill" silently did nothing — two downloads then wrote into
    one file and corrupted it. Stop a process with PowerShell's `Stop-Process`,
    then list processes again to confirm it is gone.
  - **Verify a download by its exact byte count and `7z t`**, never by "big
    enough": the corrupted archive was LARGER than the release.
  - **Hugging Face downloads go through `hf_xet`**, a separate downloader with
    its own TLS stack, so the fix for the inspecting proxy (`truststore`'s
    `inject_into_ssl()`, which makes Python trust what Windows trusts) never
    reaches it and it stalls at 0 bytes. Set `HF_HUB_DISABLE_XET=1`.
  - **`/tmp` is a different folder to bash and to Python here.** Pass files
    between them through a real path.
  - **A shell `while read` loop drops a final line with no newline after it**
    — one file survived a cleanup that way. End lists with a newline.
  - **Backslashes inside a shell heredoc can arrive halved.** A `\\n` written
    into Python code that way landed in the file as a real line break and broke
    an f-string. Write any script containing backslashes as a file through the
    editor, not as a heredoc.
- Use the repo venv: `servers/character-panel-mcp/.venv/Scripts/python.exe`.
- Klein on the 6 GB card: 18 s text-to-image, 38–78 s with references, 86 s
  for a 2560x1024 four-view sheet; ~4–8 s per matte.
