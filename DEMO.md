# OpTune: Round 2 demo script and Q&A

## Interactive opening

Drag the floating processor or use its arrow keys. Select **Rewrite**, **Test** and **Approve** to walk through the decision. The processor is an illustration. Only the run view reports actual results. Pause motion with the round control at the lower right.

**Run Softmax demo** starts an actual run in the mode shown at the top. In offline replay, select the red **Huge** check and compare the outputs. Close the inspector and review the passing alternatives. In live mode Agnes may get the first attempt right. Use **Explore operators** to reach the original rail and choose Attention for the longer presentation.

## Compare the winning rewrite

Open **Studio** and run the Softmax demo, or choose a completed run in **Runs**. Once a winner exists, select **Compare code**. Pink lines were removed from the original and mint lines were added in the winner. Toggle **Changes only** to focus on the edits. Point out the measured speedup and check results before deciding whether to approve. Press Escape to return to the run. If no rewrite wins, there is no winning comparison.



This is written for the Google Meet pitch on 13–14 Dec. Share the browser tab, not the whole screen, and zoom the page to 110%.

## Before the call (10 minutes ahead)

1. Start `RUN_OPTUNE.bat` and open http://localhost:8000.
2. Check the chip in the top-right corner. It should read **Live · agnes-3.0-flash**. If the Wi-Fi is shaky, click it and switch to **Offline replay**; every check and timing is still measured live.
3. Run one operator (GELU, about 20 s) so the Agnes connection is warm. Keep that run open in a second tab as a fallback.
4. Have the Benchmarks page loaded with a finished suite.

## The 4-minute script

**0:00 – The problem (home page, top).**
"AI is very good at making numerical code *look* faster. KernelBench found that frontier models wrote kernels that were both correct and faster on fewer than 20% of tasks on the first try. robust-kbench found that one system's average speedup halved once benchmark loopholes were removed. A speedup is only as believable as the checks that tried to break it."

**0:40 – The rail (scroll to it).**
Hover across the tags. "These are 13 real operators from machine learning and science: softmax, attention, N-body gravity, heat diffusion. Each is a correct but slow original."
Click **Scaled dot-product attention**, then flip to **Original code**: "This is the thing to beat."

**1:10 – Live run.** Click **Optimise with Agnes**.
- Point at the blue "Agnes wrote this" label: "Blue is always what Agnes wrote."
- Point at the cells as they flip: "Green and red are always code. V is a visible shape, H a hidden shape Agnes never saw, A an attack: NaN rows, huge values, a large offset, Fortran memory order. T re-checks the answers on the exact data we timed, so a cached answer can't win."
- If an attempt fails: "Watch: the failing checks go back to Agnes as repair notes. That loop is what KernelBench found doubles the success rate."

**2:30 – Evidence (side column).**
- Speed: "Measured, not claimed: the median of 9 alternating runs."
- Control gauge: "We also time the original against itself. If that isn't about 1.0, the machine was noisy and we re-measure. So you can trust the number."
- Memory: "We show the trade-off, even when it is against us."
- Verdict: "This was written by code. The blue box underneath was written by Agnes, from the measured facts, and it is labelled that way."

**3:15 – Human decision.** Type a note and click **Approve the winner**, then **Ship the winner (.py)**.
"Nothing ships without a person. The exported file carries its own provenance and re-checks itself against the original when you run it."

**3:40 – Scale (Benchmarks page).** "Here is the whole suite, scored the way the research scores it: fast₁, fast₂ and the Agnes cost to the fraction of a cent."

**3:55 – Close.** "Agnes writes the rewrite. Code tries to break it. You sign it off."

## Backup moves

- **Agnes is slow or down:** switch the chip to Offline replay and rerun. Say: "Same gate, pre-written proposals." The run never invents results; if Agnes fails it says so.
- **A judge asks "can I try my own code?":** open **Verify**. The sample there shows a forum softmax being rejected for overflow while a colleague's version passes, with no AI involved.

## Likely questions

**Why not just trust the model's tests?**
Because the model writing the code and the tests is grading itself. In OpTune, code builds every input from a seed, the hidden shapes never leave the server and the model never sees a verdict it could argue with.

**How do you know the speedup is real?**
Same process, alternating order, rotating inputs, median of 9 samples, single-threaded BLAS, and a control twin that must read 0.9–1.1. Otherwise we re-measure with 15 samples and flag it.

**What stops reward hacking: caching, special-casing shapes, editing the input?**
- Inputs are rebuilt for every call.
- An input-mutation check runs on every call.
- The timed data is re-checked after timing.
- Hidden shapes are drawn per run.
- The AST screen blocks globals, attribute stores, file access, reflection and mutable default arguments.

**Is the sandbox secure?**
It is a separate isolated Python process with restricted builtins, an import allow-list, a stripped environment and a timeout. We say plainly that this is not a security boundary for deliberately hostile code; production would add a container or seccomp.

**Why CPU NumPy and not CUDA?**
It runs on any laptop a judge has, and the verification ideas are identical. GPU kernels are the obvious next target; the gate does not depend on the backend.

**How much does Agnes cost here?**
Every call is logged. A full 13-operator suite costs a fraction of a cent at list price ($0.05 / $0.15 per million tokens), and $0 during the trial.

**Where exactly is Agnes used?**
Three places: the proposal, the repair from failing checks, and the plain-language summary, which is labelled as AI-written. It is never used to grade.

**What happens when nothing passes?**
The run ends as "Nothing passed", shows every failing check and offers nothing to ship. That is the correct outcome.

## Corrections to make in the slide deck

- KernelBench: with feedback, DeepSeek-R1 Level 2 fast₁ went from **36% to 72%**. The deck says 62%; change it to 72%.
- Remove any claim about a Sakana "retraction". It could not be verified from a primary source.
- robust-kbench: 3.13× fell to 1.49× after removing contaminated tasks. "Stale memory reuse" is not in the paper; say "overfitting to the test's input settings" instead.

### Show a real failure on demand

Choose Offline replay and run Softmax. Select the red **Huge** check on the first attempt. Drag the plot and open **View input values**. Point to the expected number and the rewrite’s NaN at the same output position. Explain that exponentiating large scores directly can overflow. Close with Escape, then show the later attempt that passed if one did. In live mode Agnes may get it right immediately. Use Verify’s sample if you need a reproducible failure.

## Diagnose a slow video or incomplete PDF

Run RUN_DIAGNOSE.bat to open http://127.0.0.1:8015/diagnose separately, or restart the main server and select Diagnose. Works in both modes. Describe the symptom without secrets or private document text. Local rules suggest checks. OpTune cannot connect to the external app or read the file.

- Video practice example only. Click Slow video and enter queue=12, generation=60 and export=8 on separate lines. Generation takes 75% of the 80 seconds entered. Use non-overlapping measurements from one run.
- PDF practice example only. Reload, click Incomplete PDF and enter 8 pages with text IDs 1-3,5,7-8. Pages 4 and 6 are unlisted. Verify those pages manually. Even full ID coverage does not guarantee complete text.
- For a supported numerical function, use live Studio for AI suggestions or Verify with your own alternatives.

