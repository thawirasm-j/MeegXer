# Usability round

M12's exit criterion includes a usability round (`docs/ROADMAP.md`, M12.9).
In it, 3 to 5 people from the lab each use MeegXer for the first time while
an observer watches. Each then fills in the System Usability Scale. The
problems found are fixed before the last release candidate.

Decided on 2026-12-07:

- **Build:** 1.0.0rc1, installed from PyPI as a new user would. Fixes go
  into rc2.
- **Format:** moderated think-aloud sessions of about 60 minutes.
- **Tasks:** the offline path and the live demo. Custom scripts and Sterile
  mode are not part of this round.

## Participants

- **Who:** 3 to 5 lab members who have not used MeegXer and did not build
  it. Mix the experience: someone who uses EEGLAB, someone who uses
  MNE-Python, and if possible someone who uses neither.
- **Machine:** each participant's own computer, on Windows, macOS or Linux,
  with Python 3.13 or 3.14 installed.
  - Sessions in which MeegXer's install fails still count. Record the
    failure as an issue. Then install it for them, so they can do the
    remaining tasks.
- **Privacy:**
  - Participants are named P1, P2, … everywhere. No names, emails or other
    personal details go into this repository.
  - Screen or audio recordings are made only with the participant's
    consent, are kept by the lab, and are never committed.
  - Only the sample datasets are used: no patient or study data.
- **Consent:** taking part is voluntary, and a participant can stop at any
  time. Say that the session tests the software, not them. If the scores
  are to appear in the paper, ask your institution whether this needs an
  IRB determination.

## Before each session (the moderator)

1. Check that rc1 installs on a clean environment of the participant's OS.
   On the participant's machine, the install itself is task 1.
2. Prepare the live demo. Its generator is in the repository, not in the
   package. Download `tools/ssvep_demo.py` from the `v1.0.0rc1` tag. After
   task 1 (in MeegXer's environment), run
   `python ssvep_demo.py ~/meegxer-demo`, which writes `ssvep_keys.json` and
   its recording.
3. Have ready a copy of this page's task cards (one task per card, without
   the *What to watch* notes), the observer sheet, and the SUS form.
4. On the participant's machine, open a plain text editor for task 6. The
   keyboard strip will type into it.

## The session (about 60 minutes)

1. **Introduction (5 min).** Say:
   - "MeegXer is a mixer for EEG processing. We want to find where it is
     hard to use."
   - "Please think aloud: say what you are looking for, what you expect,
     and what surprises you."
   - "I can't help while you work. If you are stuck, say so, and I will
     note it and help after a few minutes."
2. **Tasks (about 45 min).** Hand over one card at a time.
   - Help only after 3 minutes stuck, or when the participant gives up.
     Record each instance of help as an *assist*.
   - Don't explain the interface in between tasks.
3. **SUS (3 min).** The participant fills in the form alone, right after
   the tasks.
4. **Debrief (5 min).** Ask:
   - "What was the hardest part?"
   - "What did you expect to find that wasn't there?"
   - "Would you use it for your own data? What would stop you?"

## Tasks

Each card states a goal, not the steps. The *What to watch* notes are for
the observer only.

**Task 1: Install and start.** "Install MeegXer 1.0.0rc1 and open it."
*Success:* the MeegXer window is open.
*What to watch:* whether they find the install command (PyPI page, README),
which tool they use (pip, uv, conda), errors, how long it takes, and whether
they find `meegxer-gui`.

**Task 2: An ERP study from a template.** "Start a new ERP study on the
sample data. Find out how many channels the recording has."
*Success:* the *ERP study* template is loaded with the ERP CORE sample, and
they state the channel count. It is 33: 30 EEG and 3 EOG, so either answer
counts. The Input strip shows it ("33 ch · 1024 Hz"), and so does
*Recording…*.
*What to watch:* whether they find *New…*, the template list and *Use the
sample data*. Note whether the download wait is understood, and whether the
chain (strips) reads as a sequence of steps.

**Task 3: Change a setting and run.** "Make the low-pass 20 Hz instead of
30 Hz, run the study on subject 001, and find the ERP for the incompatible
flankers."
*Success:* the band-pass strip's upper edge is 20 Hz, the offline run
finishes, and they point at that ERP in a view.
*What to watch:*
- whether they find the setting on the strip. The strip calls the low-pass
  edge *High cut-off*;
- whether they see the change applied, and when;
- *Run offline* and *Subject*;
- how they read the log;
- whether they find the ERP view. It opens from the small *◇ Epochs* label
  above the chain;
- whether they tell the labels apart. The conditions are
  *stimulus/incompatible/target_left* and *…_right*, with no pooled
  *incompatible*.

**Task 4: Keep the work.** "Save this pipeline so you can open it tomorrow,
and export it as a Python script a colleague can run. Then find the epochs
file the run wrote."
*Success:* a pipeline `.json` is saved, a `.py` is exported, and they locate
the epochs file in the BIDS derivatives.
*What to watch:*
- whether *Save…* is found, and *Export as Python script…*, which is on the
  arrow next to *Save…*;
- whether the difference between the plain and the standalone script is
  clear;
- whether they use the log's *Saved …* lines to find the outputs.

**Task 5: Many subjects.** "Start a resting-state study on its sample data
and run it on subjects 001, 002 and 003 using several workers. Open the
quality report."
*Success:* three recordings are done, and `qc.html` is open.
*What to watch:*
- whether they find *Choose subjects…* in the Input strip's *Subject* list;
- whether they find *⚙ Settings → Processing → Workers (all subjects)*;
- whether they find the *QC summary* button or the path in the log.

**Task 6: Live.** "Open `ssvep_keys.json` from the demo folder, run it live,
and see which target the person is looking at. Then let it press arrow keys
in the text editor, and stop it."
*Success:* the live run starts, they read the SSVEP strip's scores, the
keyboard strip is armed and keys reach the editor, and the run is stopped.
*What to watch:*
- whether *Open…* is found;
- whether they find live mode. A pipeline opens offline, and its mode
  button shows the current state: *◼ OFFLINE*, click for *● LIVE*;
- whether they find *▶ Start*;
- whether they find the scores, which open from the *◇ SSVEP* label above
  the chain;
- whether the *Armed* card is found; it may need scrolling in the strip's
  panel;
- whether the arming and its warning are understood;
- how they stop it: the *Arm* toggle, Esc, or *Stop*.

## Dry run (Claude, 2026-12-07)

Before the round, Claude did every task itself:

- **Command line:** with the real sample downloads.
- **GUI:** driving the real window offscreen against the daemon.
- **Timings:**
  - The template loads in about 3 s once the sample is fetched.
  - The ERP CORE sample is 88 MB.
  - The ERP run takes about 10 s.
  - The three resting subjects take 15 s with 3 workers.
  - The live start takes under 1 s.
- **Arming:** arming the keyboard needs a real display. It was refused
  offscreen, as expected, so it is left to the sessions.

The dry run found three problems, fixed before rc1:

- With *Subject* 001 and *Task* left at *Any task*, the ERP run failed at the
  end ("BIDS output needs task").
- The window never said where a run saved its files, and a rerun silently
  kept the old file.
- The window could run one subject or every one, not a list. This is now
  *Choose subjects…*.

Left for the round to judge (note when a participant hits one):

1. After a failed run, the ERP view still shows its epochs as "(offline
   run)". The failure shows only in the status text and the log.
2. The ERP and SSVEP views open only from the small *◇ Epochs* / *◇ SSVEP*
   labels, not from the taps on the signal line.
3. A pipeline file opens offline, and the mode button shows the current
   state (*◼ OFFLINE*), not the action.
4. The keyboard strip's *Armed* card is below the visible part of the panel
   at 1440×900.
5. Some wording does not match what participants may expect:
   - *low-pass* vs *High cut-off*;
   - the template says "30 EEG channels and EOG" while the strip says
     "33 ch";
   - the SSVEP scores are drawn as a "spectrum" with "value (x0.001)".
6. The ERP butterfly includes the EOG channels, which the filters leave
   alone (they process EEG, as MNE does), so they look unfiltered.
7. After a run, the signal view shows the raw input (±15 mV) with dense
   *BAD_flat* marks.
8. The resting-state chain is wider than a 1440 px window.

## Observer sheet (one per participant)

| Task | Outcome (unaided / assisted / failed) | Time (min) | Assists | Errors and hesitations | Quotes |
|---|---|---|---|---|---|
| 1 Install and start | | | | | |
| 2 ERP study from a template | | | | | |
| 3 Change a setting and run | | | | | |
| 4 Keep the work | | | | | |
| 5 Many subjects | | | | | |
| 6 Live | | | | | |

Also record the OS, the Python and install tool, the participant's EEG
software experience (EEGLAB / MNE / other / none), and anything that crashed
or froze, with the time.

## The System Usability Scale

The SUS has ten items (Brooke 1996), each answered 1 (strongly disagree)
to 5 (strongly agree). Give the items in English, as published. If one has
to be explained, note which.

1. I think that I would like to use this system frequently.
2. I found the system unnecessarily complex.
3. I thought the system was easy to use.
4. I think that I would need the support of a technical person to be able
   to use this system.
5. I found the various functions in this system were well integrated.
6. I thought there was too much inconsistency in this system.
7. I would imagine that most people would learn to use this system very
   quickly.
8. I found the system very cumbersome to use.
9. I felt very confident using the system.
10. I needed to learn a lot of things before I could get going with this
    system.

**Scoring:** for items 1, 3, 5, 7 and 9, take the answer − 1. For items 2,
4, 6, 8 and 10, take 5 − the answer. Add the ten values and multiply by 2.5,
for a score from 0 to 100. Across many studies the average is about 68
(Bangor, Kortum & Miller 2008). With 3 to 5 people, report each score and
the mean, not a confidence claim.

## Issues and fixes

After each session, put each problem in the table below.

- **Severity** follows Nielsen's 0–4 scale:
  - 0: not a problem;
  - 1: cosmetic;
  - 2: minor;
  - 3: major, so fix before release;
  - 4: catastrophe, so fix now.
- When several participants hit the same problem, it is one row, with all
  of them listed.

The round is done when at least 3 sessions are recorded and every severity
3–4 issue is fixed in a merged PR, or decided otherwise by the maintainer.
Fixes go into the next release candidate.

## Results

*(Filled in after the sessions.)*

| Participant | OS | Experience | Tasks unaided / assisted / failed | SUS |
|---|---|---|---|---|
| P1 | | | | |
| P2 | | | | |
| P3 | | | | |

Mean SUS:

| # | Task | What happened | Participants | Severity | Fix |
|---|---|---|---|---|---|

## References

- Brooke, J. (1996). SUS: a "quick and dirty" usability scale. In P. W.
  Jordan, B. Thomas, B. A. Weerdmeester & I. L. McClelland (Eds.),
  *Usability Evaluation in Industry* (pp. 189–194). Taylor & Francis.
- Bangor, A., Kortum, P. T., & Miller, J. T. (2008). An empirical evaluation
  of the System Usability Scale. *International Journal of Human-Computer
  Interaction*, 24(6), 574–594.
- Nielsen, J. (1994). Severity ratings for usability problems. Nielsen
  Norman Group.
