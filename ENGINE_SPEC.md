# ClipCutter engine spec: fact lock and graphics director

Written December 21, 2026, against `main` at `4e5fa97`. Line numbers refer to that commit.

**Status:** Part 1 is built and uncommitted in the working tree. See 1.12 for what differs from the plan and what still needs a check. Part 2 has its own status line.

## What to build

1. **Fact lock.** No number or quote reaches the screen unless Tevis said it, scripted it, or approved a source for it. It covers long-form and Shorts.
2. **Graphics director v2.** It plans the whole video at once, picks fewer moments, looks at its own frames and fixes them before Tevis sees them.

Build them in that order. The fact lock ships on its own, and the director depends on it.

**Rules for this work**
- Tevis decides when to deploy. Don't run `./deploy.sh` without a yes.
- Test with `tests/run_isolated.py`, never against the live database or `~/ClipCutter_Shorts/`.
- Keep the current director available as v1 until v2 wins the blind test in Part 3.

## Why

| Finding | Evidence |
|---|---|
| Invented numbers reach finished videos | A prototype of the check below blocked 44 of 161 big-number graphics in 41 rendered Shorts, spread over 23 Shorts |
| One Short marked "posted" is mostly invented stats | "Cyber Raw" (`sh_f046f1dc4a`): all 10 of its big numbers are unsupported, including "1B+ Devices Exposed" and "$5T AI Monopoly Market Cap". Its quality check scored 100 |
| The prompts already forbid this | `cc_motion.py:1001` and `cc_shorts_director.py:743` both say never invent numbers. Prompt wording alone has not worked |
| The existing audit can't see most of them | `audit_motion_cues_against_transcript` caught none of the 10 in Cyber Raw. Its only flag was text on a checklist card |
| Third-party quotes are mostly paraphrases | 27 Shorts quote cards name someone other than Tevis. 18 are not even word for word what Tevis said, and no source is stored for any of them |
| There are too many graphics | 45 to 76 enabled cues in each full-length video, for 9 to 15 minutes of kept footage |

**Why the existing audit misses them**
- `_iter_cue_strings` (`cc_motion.py:1880`) collects only strings. Big numbers are stored as numbers (`statNumber`, `toValue`, `slices[].weight`, `bars[].value`), so they are never checked.
- `_extract_spoken_numbers` (`cc_motion.py:1958`) drops units, so "$5T" can match a spoken "5%". It also accepts the difference between any two spoken numbers, and that difference times 100.
- A number said anywhere in the video passes, even if it was about something else.
- A failure is only a warning. Rendering goes ahead.
- Shorts never call it.

---

## Part 1: Fact lock

Create one module, `cc_factlock.py`, and use it for both formats. The appendix has a tested reference matcher.

### 1.1 What counts as evidence

| Source | Good for |
|---|---|
| Kept transcript, after cuts | Numbers, and Tevis's own quotes |
| Approved script (`_get_job_script_text`, `clipcutter.py:4511`) or a Short's `research_notes` | Numbers. The script wins when Tevis rounds aloud |
| Market data the app fetched itself | Only the fields the app filled in, such as `pricePoints` |
| A source Tevis attached: link or file, plus the passage | Numbers and third-party quotes |
| Text Tevis typed into a graphic | That exact text |

Text written by a model is never evidence. That includes titles, banners, `producer_brief` and a cue's own `footerNote`.

### 1.2 Verdict for each claim

| Verdict | When | What happens |
|---|---|---|
| `verified` | Value and unit match in the cited passage or the script (see 1.3) | Renders |
| `check` | The value matches but the unit is missing, or the match is elsewhere in the video | Not rendered until Tevis taps **Correct** |
| `blocked` | No match | Not rendered. Tevis can fix the text, add a source or remove it |

A cue takes its worst claim's verdict.

### 1.3 Matching rules

- **Which passage to check.** Director v2 cites transcript units. Graphics from v1 and older jobs cite nothing, so use the kept transcript from 30 seconds before the graphic to 30 seconds after it, as the current audit does. A match in the approved script counts wherever it appears.
- Read the number as the viewer sees it: join `prefix`, `statNumber` or `toValue`, `suffix` and `statUnit`. `$` + `5` + `T` is 5 trillion dollars.
- Compare value, scale and unit. Allow rounding only to the precision on screen: "$6.3B" matches 6.28 billion, not 6.9 billion.
- Read spoken forms: "twenty five percent", "a hundred million", and Whisper's "$6 .3 billion".
- Ignore layout values that never appear on screen: `delaySec`, `decimals`, `lat`, `lon`, `fromValue` when it is only an animation start.
- **Each template declares its displayed number fields** in `cc_motion_registry.py`, with an equivalent map for Shorts templates. A test fails if a template has a numeric field that is neither declared as displayed nor declared as layout. This is what stops the same blind spot returning.
- **Calculated numbers** need `derived: {op, inputs}` with `op` one of `difference`, `percent_change`, `sum`, `ratio`. Code recomputes the result, and every input must itself be verified. Remove the "any difference passes" shortcut.
- Keep the existing stale-year check and its auto-fix. Move it into the new module.
- 0%, 100%, "0 Price Floor" and "1 Shared Risk" are claims like any other. They were the most common filler.

### 1.4 Quotes

- **Someone other than Tevis:** needs an attached source, and the quote must appear word for word in it. Tevis saying the words is not proof that the other person said them. The Dario Amodei card in Cyber Raw passes a transcript match, and it is still Tevis's paraphrase.
- **Tevis:** must be a continuous word-for-word run from the kept transcript, ignoring case and punctuation.
- A company, filing or law can't be the "speaker" of a paraphrase. Use a headline or plain text card instead.

### 1.5 Charts

- Bar and slice sizes come from the number shown, calculated in code. Don't use a separate model-supplied `value`.
- One chart, one unit. Block the BMNR waterfall that puts $80, $100, $9.50 and $33.25M on the same scale.
- Portfolio weights must each be verified and add up to 100. Of the 26 slices in the 9 allocation charts, 17 matched nothing Tevis said or scripted.
- "Change over time" needs the same metric at two dates.
- A fall can't be coloured as a gain.

### 1.6 Internal notes on screen

`build_hybrid_context` (`cc_motion.py`, `media_showcase` block near line 280) copies the visual map's `caption` straight into the on-screen `headline`. That is how "BitMine original. Keep the full frame for both chart axes." ended up in the BMNR video at 3:43.

Leave `headline` blank unless the visual map has a separate field meant for viewers. Keep the caption as the cue's internal `label`.

### 1.7 Where it runs

| Point | Location |
|---|---|
| After long-form generation | `generate_motion_cues` (`cc_motion.py:2203`), `parse_pasted_cue_plan` (`:2321`), `api_motion_generate` (`clipcutter.py:4586`) |
| After Shorts generation | `direct_short_job` (`cc_shorts_director.py:1360`), after `resolve_directed_beats`. Also check `banner`, `text_behind_head` and `suggested_slots` |
| After an edit | `api_motion_update` (`clipcutter.py:4777`), `patch_short_job_spec` (`cc_shorts.py:255`) |
| **Before every render** | `_motion_render_worker` (`clipcutter.py:5276`), `render_short_job_sync` (`cc_shorts.py:2591`) |

The render check is the one that counts, because it also catches jobs made before this change. It recomputes verdicts and never trusts stored ones.

A blocked graphic is skipped. It must not fail the whole render. Show "3 graphics held back: numbers not found" with a link to them.

Also remove these two sources of invented numbers:
- `_heuristic_direct_short` (`cc_shorts_director.py:855`) falls back to a 40% stat when the transcript has no number. The offline fallback should produce no stat cards.
- `resolve_directed_beats` (`:992`) turns any unknown template into `short_stat_punch`. Drop the beat instead.

### 1.8 Trap: a removed beat leaves a blank navy panel

38 of the 41 rendered Shorts use `presenter_cutout`. That layout calls `_build_beat_reel` with `fallback_video=None`, so any stretch without a graphic becomes an empty navy background behind Tevis. `resolve_directed_beats` and `_enforce_intro_and_beat_non_overlap` hide this by stretching each graphic to the next one.

Before the lock can drop beats:
- In a gap, show the normal face-tracked camera shot full screen (`cam_916`, as `full_bleed_cutaway` already does).
- Turn the cutout overlay off during those gaps. Otherwise Tevis appears twice.
- Stop stretching a graphic past its planned end, including the last one.
- Give `split_media_top` the same treatment for its top panel.

### 1.9 Saved data

Add to each cue or beat, inside the existing JSON. No database change is needed.

```json
"evidence": {"unit_ids": ["u41", "u42"], "text": "revenue grew twenty five percent"},
"fact": {
  "verdict": "verified | check | blocked",
  "claims": [{"field": "statNumber", "shown": "25%", "verdict": "verified", "source": "transcript"}],
  "approved": {"by": "tevis", "source": "https://…", "claim_hash": "…", "at": "…"}
}
```

An approval covers one exact claim. If the shown value, unit, label or speaker changes, `claim_hash` changes and the approval no longer applies. Only an action by Tevis in the app can create one.

### 1.10 Screen changes

- **Long-form** (`index.html`, cue rows near line 11067): reuse the existing flag chips. Show the claim, the nearest thing Tevis said, and three buttons: **Correct**, **Edit**, **Remove**.
- **Shorts** (`ShortsStudioView.jsx`): the same chips on each beat.
- `run_short_visual_qa` (`cc_shorts_qa.py:440`): any unverified claim in the rendered spec is a `fail`.

### 1.11 Done when

- [ ] Cyber Raw: all 10 big numbers and the Dario Amodei quote are blocked.
- [ ] BMNR (`783 - bmnr.mp4`): the 45/55 split, the mixed-scale waterfall and the "Keep the full frame" headline can't render.
- [ ] A job created before this change is checked at render.
- [ ] A Short with every beat blocked still renders, showing Tevis full screen with captions and no navy gaps.
- [ ] Approving a claim, then changing its number, blocks it again.
- [ ] The cases in the appendix pass as unit tests.
- [ ] Every template's numeric fields are declared, and the test for that passes.
- [ ] Tevis reviews every newly blocked graphic from the last three videos. Fix any that were wrongly blocked before release.

### 1.12 As built

| Topic | What the code does |
|---|---|
| Verdicts | Worked out fresh on every load and before every render. They are never saved |
| Approvals | Saved as `fact_approvals` beside the plan (long-form `motion_json`, Shorts `spec_json`), keyed by a hash of the claim, its neighbouring text and its speaker |
| Who can approve | `POST /api/roughcut/jobs/<id>/motion/approve`, `POST /api/shorts/jobs/<id>/approve`, and text Tevis types. The Shorts save sends `typed_ids` for that |
| Someone else's quote | Correct asks for the passage. The quote must appear in it word for word. Typing the quote does not approve it |
| Tevis's own quote | Correct is enough |
| Custom graphics and supplied exhibits | Not checked. They are Tevis's to vouch for |
| Empty graphics | Held. Many templates draw invented sample figures when a field is empty |
| Broken charts | Can't be approved, only edited or removed |
| Calculated numbers (`derived`) | Not built. They are held until Tevis confirms them |
| Exhibit headlines | Editor notes are replaced by the file's title at the next render |

Also fixed: the "Big Metric" box in Shorts edited a field the card ignores, and a new blank graphic started with a made-up "+40%".

**Known gap:** AI Fill in the custom graphic builder can suggest numbers. Saving them there counts as Tevis's own text.

**Checked on real renders (December 22, 2026, isolated output — no live DB edits)**
- Full `split_media_top` Short render with Clean Look card + held beat: inspected frames confirm full-screen fallback and captions dropping cleanly below the face during full-screen moments.
- Full `presenter_cutout` Short render with Clean Look card + `camera_between_beats` gap + invalid ticker (`ZZZZINVALID999`) + captions + sound: inspected frames confirm captions at `1120` above the head during cards, and full-screen Tevis with lowered captions during gaps and missing-price beats.
- Long-form v1 batch render (`783 - bmnr.mp4`) and Resolve `.fcpxml` export with held graphics: confirmed held cues skipped at render and omitted from FCPXML, `-clean` file naming active, and `_is_pip_cutout_visual` returning `False` for `-clean` PiP frames.
- `ui_dist/` rebuilt cleanly via `cd frontend && npm run build`.

**Not checked yet**
- Opening the exported `.fcpxml` directly inside DaVinci Resolve itself.
- Tevis's sign-off on the newly held graphics from his last 3 full-length videos (`783 - bmnr.mp4`: 8 held, `782 - market bottom.mp4`: 12 held, `781 - rklb.mp4`: 5 held).

---

## Part 2: Graphics director v2

> **Changed December 22, 2026 (6.6.0).** Tevis likes v1's frequency, so v2 no longer aims for fewer graphics. Where the text below disagrees with this box, this box is right.
> - **Pace:** `high` is one per 11 s before losses, which lands near v1's 11.7 s average. `balanced` is one per 32 s, `hook_only` up to 6. Most screen time covered: 68% and 40%. Shorts use v1's `sec_per_beat`.
> - **Choosing:** `choose()` finds the arrangement that fits the most good moments (priority 1 counts most), then thins evenly. Gaps go back to the model (`fill`), at most twice, and moments left out for lack of room replace designs that fail (`more`).
> - **Designs:** 28, listed in `_FIELDS`. The same design twice in a row gets one retry. Per-video caps from the registry apply.
> - **Model:** `gemini-helium`, which has a free tier, or Claude Opus 5.6.
> - **Measured with a stand-in AI on copies of 12 videos:** one graphic every 12.6 s on average (v1: 11.7 s), no overlaps, 6 to 9 model calls each. Not yet run with a real model.

**Status:** Built for long-form and Shorts, uncommitted, and off by default. Tested only with a stand-in AI. See 2.8.

### 2.1 What is wrong with v1

- `_chunk_kept_units` (`cc_motion.py:1657`) splits the video into roughly 4-minute pieces directed in parallel. No piece knows what the others chose. BMNR has two near-identical "135,000 ETH" cards 23 seconds apart.
- `_call_gemini_director` (`:1101`) sets `thinkingBudget: 0` for Flash, and all 18 saved plans used Flash.
- The prompt asks for one graphic every 14 to 20 seconds, plus 5 or 6 in the opening minute.
- It never sees the footage or its own output.

A whole video is only about 1,850 to 2,960 words, so it fits in one request.

### 2.2 Steps

**Step 1. Read the whole video.** One call to a strong model with thinking on. Input: every kept unit with its ID, the script, and the exhibits Tevis attached. Output: the thesis in one sentence, the sections, and up to 30 candidate moments:

```json
{"unit_ids": ["u41"], "why": "viewer can't hold three quarters of revenue in their head",
 "kind": "number | comparison | trend | source | sequence", "priority": 1, "claim": "…"}
```

Tell it that Tevis on camera is the default, and that a graphic must show something speech can't. Returning few candidates is a good answer.

**Step 2. Choose, in code.** No model call.
- Tevis's own exhibits always stay and count toward the limit.
- Fill the rest by priority, up to the ceiling. Never add a graphic to reach a number.
- Drop candidates that repeat a claim already chosen.
- Keep at least 8 seconds of Tevis between full-screen graphics, except back-to-back exhibits Tevis placed.

| Setting | Ceiling | Most screen time covered |
|---|---|---|
| `hook_only` | 4, in the first minute | n/a |
| `balanced` | 1 per 60 seconds kept | 30% |
| `high` | 1 per 40 seconds kept | 40% |

At `high`, a 10-minute video gets at most 15. These are starting values. Adjust them after the blind test.

**Step 3. Design the chosen set together.** One call that sees all of them, so it can vary the look and avoid repeats. Every cue must cite `evidence.unit_ids`.

**Step 4. Run the fact lock.** Return blocked cues once with the reason. If a cue fails again, drop it.

**Step 5. Look at the result.**
- Render one still per cue. `batch_render.mjs` already supports `still: true`, and Shorts already use it through `render_short_remotion_stills`.
- Place overlays on the real video frame from that moment.
- Send contact sheets with the matching spoken line to a vision model. It answers `keep`, `fix` or `drop` for each, with a reason.
- Apply one round of fixes, run the fact lock again, then stop.

The reviewer checks:
1. Can it be read on a phone?
2. Is there one idea?
3. Does it match the line being spoken?
4. Is the chart scale honest?
5. Does it cover Tevis's face?
6. Is any internal note or placeholder visible?
7. Does it repeat another graphic?

**Step 6. Show Tevis.** List the final set, plus a collapsed "Considered but left out" list with a one-tap **Add**. An added graphic still goes through the fact lock.

### 2.3 Eight signature designs

Let the director choose only from these. The other templates stay available for Tevis to add by hand. Nothing is deleted.

| Use | Template |
|---|---|
| Stock price | `stock_price_trace` |
| One big number | `stat_hero` |
| News headline, with a real source | `news_callout` |
| Real chart, filing or post | `media_showcase` |
| Several periods | `revenue_bars` |
| Before and after | `metric_compare` |
| Order of events | `timeline_milestones` |
| Light touch while Tevis talks | `lower_third_stat` |

For these eight:
- One headline, one focal point and at most one supporting line.
- Remove decorative badges and kickers that add no information.
- No text smaller than 36 px on a 1920×1080 frame.
- Use a real exhibit instead of a generated card whenever Tevis attached one for that moment.

Use one visual family. Today navy cards, a white newspaper and serif documents appear in the same video. Show Tevis a still of each design with real content before building animation changes.

`ensure_mandatory_stock_price_trace` (`cc_motion.py:1756`) still applies, but its chart counts toward the ceiling.

### 2.4 Shorts

Use the same steps, with these differences:
- Replace the beat counts in `MOTION_DENSITY_PROFILES` (`cc_shorts_director.py`, near line 553) with ceilings, and set `min_beats` to 0. Suggested ceilings: `light` 1 per 20 s, `balanced` 1 per 12 s, `high` 1 per 8 s, `every_stat` one per verified spoken number.
- Rewrite the density text in `_build_shorts_director_prompt` (`:601`). It currently demands a target number of beats and forbids holding on Tevis.
- `_call_director_llm` (`:808`) tries the fastest model first. Use the configured director model.
- Every upload Tevis attached must still appear.
- Tevis picks the moments. This spec does not add automatic clip picking.

### 2.5 Model and failure rules

- `motion_director_model` already exists and v1 uses it. Add `motion_director_v2_model` for steps 1 and 3, and `motion_review_model` for step 5, so changing v2 can't alter v1. Compare one strong model from each provider Tevis has connected, using the test set in Part 3. Check each provider's current documentation for model names and thinking settings, because the existing calls use older ones.
- Allow several minutes and show which step is running. Quality matters more than the old 10-second target.
- If the chosen model fails, say so and offer **Try again** or **Use quick director (v1)**. Never switch to a weaker model silently.
- Save the model, prompt version, token count and time with each plan, so results can be compared.
- Send API keys in a header. `_call_gemini_director` puts the key in the URL.
- Step 5 sends still frames of Tevis's videos to the model provider. The Shorts quality check already does this with Gemini. Say so in Settings.

### 2.6 Release switch

Add `motion_director_version`, `v1` by default. `v2` stays opt-in until Part 3 passes. The fact lock applies to both.

### 2.7 Done when

- [ ] One plan covers the whole video, and no two graphics make the same claim.
- [ ] No plan exceeds its ceiling, and a plan with few or no graphics is accepted.
- [ ] Every cue cites transcript units that exist and were kept.
- [ ] The review step catches these planted faults: tiny text, an overlay on the face, an internal note, a duplicate and a mixed-scale chart.
- [ ] Graphics Tevis added or edited survive a re-run.
- [ ] A model failure shows an error and keeps the previous plan.

### 2.8 As built

The code is in `cc_director_v2.py`. The Shorts half is section 4b of `cc_shorts_director.py`. The switch is `motion_director_version`, under Settings → AI Motion Graphics Studio → Director version.

| Topic | What the code does |
|---|---|
| Models | Gemini 4 Carbon or Claude Opus 5.6, whichever provider Tevis has chosen, with thinking on. `motion_director_v2_model` and `motion_review_model` override them. They have no field in Settings |
| Cost | Gemini 4 Carbon has no free tier, so v2 needs a paid key. Tokens, model, prompt version and seconds are saved in `director_run` |
| OpenAI | Not supported by v2. It says so, and v1 still works with it |
| Failures | A busy model is tried three times. After that Tevis gets an error with **Try again** and **Use quick director (v1)**, and the previous plan is untouched |
| Designs | The AI may fill in seven of the eight. `media_showcase` only comes from Tevis's own exhibits |
| Slides marked Upgrade | Always redrawn, at the time Tevis gave them, even when the limit is full |
| Limit | Tevis's exhibits count toward it, as written above. See the open question below |
| Left out | Saved as `left_out` (Shorts: `left_out_beats`), with the reason. **Add** puts a graphic in, and the fact lock still applies |
| Edits | Graphics Tevis added or edited are marked `user_edited`. v2 keeps them and plans around them |

**Shorts differ in three ways**
- One call reads the Short and designs its graphics, with one more call if any fail the fact lock. There is no separate look at the stills. The existing Shorts quality check still looks at the finished Short.
- v2 sets `camera_between_beats`, so Tevis fills the screen whenever no graphic is up. Without it, the cutout layout shows an empty navy background.
- Shorts mined in a batch always use v1, because a paid run lasting minutes for each one adds up. Tevis can run v2 on the ones worth keeping.

**Open question: should exhibits count toward the limit?** On 24 copied videos at `high`, Tevis's own exhibits already fill the limit on 15, so v2 can add nothing new there. Counting exhibits only toward screen time and spacing would leave 7 videos with no new AI graphics instead of 17. These counts come from the stand-in AI, so treat them as a guide.

**Checked with a stand-in AI**
- `tests/test_director_v2.py`, including: v1 by default, a failure keeps the old plan, and edits survive.
- The planning rules on 24 copied videos at all three settings: no wrong number, uncited graphic, repeat, crowding or excess got through.
- Both screens in a browser: progress, failure, left-out list, Add and Settings.
- The v1 Shorts prompt is identical to the last commit.

**Graphics that follow his words.** Moments of kind `money` and `target` use `money_flow` and `price_math`. They may cover the whole explanation (45 and 75 seconds at most) instead of the usual limit, once per video each. `cc_speech_sync.py` times each part to the word he says it on. The fact lock always asks Tevis to confirm these two before they render, because verified numbers can still be joined up wrongly.

**Checked on real renders (December 22, 2026, isolated output)**
- Drew real reviewer stills (`director_v2.draw_stills` + `contact_sheets`) composited onto real `783 - bmnr.mp4` frames and rendered real Clean Look cues through the refactored `_stage_cue_media` + `render_motion_cues_batch` (also fixed `OSError`/`PermissionError` handling in `_stage_cue_media` so one unreadable exhibit marks that cue as `error` without aborting the batch).
- Full `presenter_cutout` and `split_media_top` Short renders with `camera_between_beats` verified visually frame-by-frame.

**Not checked yet**
- Whether a real model fills in `money_flow` and `price_math` correctly. The tests and the sample renders used answers written by hand.
- Any run with a real model (needs paid API call + verification of live Gemini/Claude model IDs in `DEFAULT_MODELS`). This includes whether the reviewer catches the planted faults in 2.7.
- Text size. Some of the eight designs still use text smaller than 36 px. Changing them waits for Tevis to approve stills.

---

## Part 3: Proving it is better

**Test set.** Copies of three videos: `783 - bmnr.mp4`, `782 - market bottom.mp4` and `775 - nvda.mp4`. Add three Shorts: Cyber Raw, "Nvidia's $118 Billion OpenAI Risk" and "Why BitMine Is Retiring Its Preferred". Keep the set fixed so results can be compared over time.

**Blind test.** For each one, render v1 and v2, both with the fact lock on. Label them A and B at random. Tevis picks the better one and gives a reason in a few words.

**Make v2 the default when:**
- Tevis prefers it in at least 5 of the 6, and
- no unverified claim appears in any render, and
- Tevis would publish at least 2 of the 3 long-form versions with no more than three graphic changes each.

If it falls short, use the written reasons to change the prompts or designs, then run the same test again. Six items is a small sample, so treat a pass as permission to switch, not final proof.

---

## Decisions for Tevis

Build with the defaults below unless Tevis says otherwise.

| Question | Default |
|---|---|
| What happens to an unverified number? | Held back until Tevis approves it |
| How many graphics at the `high` setting? | At most 1 per 40 seconds. Today it is about 1 per 12 seconds |
| Are the eight designs the right ones? | Yes, once Tevis has approved a still of each |
| What fills a Short when there is no graphic? | Tevis, full screen |

## Not in this spec

- Learning from Tevis's edits, and comparing the finished Resolve edit with the app's version. That is the next piece of work.
- Changes to rough-cut decisions.
- Automatic Shorts picking. In a blind test, transcript-only guesses at which clips Tevis posted were right 8 times out of 23, no better than chance.
- Captions covering the face in Shorts. This needs its own fix, and the caption position question in `AUDIT_HANDOFF.md` is still open.

## Build order

1. `cc_factlock.py`, the template field map and unit tests.
2. The Shorts gap fix (1.8).
3. The render-time check for both formats, then the generation and edit checks.
4. The screen changes, then Tevis's review of blocked graphics. **Release the fact lock.**
5. Stills of the eight designs for Tevis to approve.
6. Director v2 for long-form, behind the switch.
7. Director v2 for Shorts.
8. The blind test, then the default change.

Run the full test suite before you start and record the result, so you can tell old failures from new ones.

---

## Appendix: reference matcher

This is the prototype behind the numbers above. It is a starting point, not production code.

| Set checked | Verified | Unit unclear | Unsupported |
|---|---|---|---|
| Big numbers in 41 rendered Shorts | 110 | 7 | 44 |
| `stat_hero`, `revenue_bars` and `portfolio_allocation` values in 18 long-form jobs | 102 | 4 | 26 |

"Unsupported" means not found in the transcript, notes or script. A few may be true facts that need a source, such as "275K Subscribers".

**What it doesn't do yet**
- It checks the whole video, not the cited passage.
- It doesn't check that the label matches what the number was about.
- It ignores unit words such as days, users and shares.
- When the screen shows a bare number, it accepts any spoken unit.
- It reads "10Q" as a number, and it doesn't handle calculated numbers.

**Test cases**

| On screen | Evidence | Expected |
|---|---|---|
| `$6.3B` | "about $6 .3 billion" | verified |
| `25%` | "twenty five percent" | verified |
| `$100M` | "a hundred million dollars" | verified |
| `$47B` | "47 billion" | check |
| `$5T` | "5 percent" | blocked |
| `$6.9B` | "$6.3 billion" | blocked |
| `800 bps` | "8 percent" | verified |
| `H100` | anything | not a claim |
| `100% Thesis Shift` | no "100" spoken | blocked |

```python
import re
SCALE = {"k": 1e3, "thousand": 1e3, "m": 1e6, "mm": 1e6, "million": 1e6,
         "b": 1e9, "bn": 1e9, "billion": 1e9, "t": 1e12, "trillion": 1e12}
ONES = dict(zip("zero one two three four five six seven eight nine ten eleven twelve thirteen "
                "fourteen fifteen sixteen seventeen eighteen nineteen".split(), range(20)))
TENS = dict(zip("twenty thirty forty fifty sixty seventy eighty ninety".split(), range(20, 100, 10)))
BIG = ("hundred", "thousand", "million", "billion", "trillion")
NUMBER = re.compile(
    r"(?P<cur>[$€£])?\s?(?P<n>\d[\d,]*(?:\.\d+)?|\.\d+)\s?"
    r"(?P<scale>trillion|billion|million|thousand|bn|mm|[kmbt](?![a-z]))?\+?\s?-?"
    r"(?P<unit>%|percent|per cent|percentage|bps|basis points|x(?![a-z])|times|gigawatts?|gw|megawatts?|mw|dollars?|bucks)?",
    re.I)
MONTH = re.compile(r"\b(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?\s*$", re.I)
NAME = re.compile(r"(?:[A-Za-z]|[A-Z]-|S&P |Nasdaq[- ]|Russell )$")  # H100, Q3, S&P 500


def words_to_digits(text):
    out, toks, i = [], re.findall(r"[A-Za-z]+|[^A-Za-z]+", text), 0
    while i < len(toks):
        w = toks[i].lower()
        a_big = w == "a" and i + 2 < len(toks) and toks[i + 2].lower() in BIG
        if not (w in ONES or w in TENS or a_big):
            out.append(toks[i]); i += 1
            continue
        total, cur, j, last = 0, 0, i, i
        while j < len(toks):
            x = toks[j].lower()
            if x == "a" and j == i: cur = 1
            elif x in TENS: cur += TENS[x]
            elif x in ONES:
                if cur % 10 and cur % 100: break
                cur += ONES[x]
            elif x == "hundred": cur = max(cur, 1) * 100
            elif x == "thousand": total += max(cur, 1) * 1000; cur = 0
            elif x == "and" and cur >= 100: pass
            elif re.fullmatch(r"[\s\-]+", toks[j]): j += 1; continue
            else: break
            last = j; j += 1
        out.append(str(total + cur)); i = last + 1
    return "".join(out)


def unit_kind(cur, unit):
    u = (unit or "").lower()
    if cur or u.startswith(("dollar", "buck")): return "$"
    if u in ("%", "percent", "per cent", "percentage"): return "%"
    if u.startswith(("bps", "basis")): return "bps"
    if u in ("x", "times"): return "x"
    if u.startswith(("gw", "gigawatt")): return "gw"
    if u.startswith(("mw", "megawatt")): return "mw"
    return ""


def claims(text, display=False):
    """Return (value, unit, smallest step shown, original text) for each number."""
    text = words_to_digits(re.sub(r"(\d)\s+\.\s*(\d)", r"\1.\2", text or ""))
    out = []
    for m in NUMBER.finditer(text):
        before = text[:m.start("n")]
        if m.group("cur") is None and NAME.search(before): continue
        raw = m.group("n").replace(",", "")
        if display and MONTH.search(before[-12:]) and float(raw) <= 31: continue
        if before[-1:] in ("'", "’"): continue
        scale = SCALE.get((m.group("scale") or "").lower(), 1)
        decimals = len(raw.split(".")[1]) if "." in raw else 0
        out.append((float(raw) * scale, unit_kind(m.group("cur"), m.group("unit")),
                    10 ** -decimals * scale, m.group(0).strip()))
    return out


def check(claim, evidence):
    """claim: one item from claims(shown, display=True). evidence: claims(spoken + script)."""
    value, unit, step, _ = claim
    result = "blocked"
    for ev, ev_unit, _, _ in evidence:
        options = [(ev, ev_unit)]
        if ev_unit == "%": options.append((ev * 100, "bps"))
        if ev_unit == "bps": options.append((ev / 100, "%"))
        if ev_unit == "gw": options.append((ev * 1000, "mw"))
        for v, u in options:
            if abs(v - value) <= step * 0.5 + 1e-9 * abs(value):
                if unit in ("", u): return "verified"
                if u == "": result = "check"
    return result
```
