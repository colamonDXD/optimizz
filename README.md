# OpTune · Faster code. Prove it.

**[Watch the 60-second demo (MP4)](https://github.com/colamonDXD/optimizz/raw/refs/heads/main/OpTune-Demo.mp4)**  ·  [Download the pitch deck](https://github.com/colamonDXD/optimizz/raw/refs/heads/main/OpTune-CODERED26-GitHub.pptx)

[![OpTune home page with the interactive processor and Softmax demo](Home.jpg)](https://github.com/colamonDXD/optimizz/raw/refs/heads/main/OpTune-Demo.mp4)

What if faster code gives you the wrong answer? OpTune checks AI rewrites of numerical Python functions against the original before recommending one. Agnes AI proposes changes. Python runs the checks and measures speed. You decide what to keep.

## Try it locally

**[Download the latest Round 2 source](https://github.com/colamonDXD/optimizz/raw/refs/heads/main/OpTune-Round2.zip)**. Extract the ZIP and open the folder containing RUN_OPTUNE.bat. This archive contains the version shown in the video. The older source tree on this page is from Round 1.

- **Windows** — double-click `RUN_OPTUNE.bat`.
- **macOS or Linux** — run `sh run_optune.sh`.
- Open [localhost:8000](http://127.0.0.1:8000). The first launch installs dependencies.

For offline replay, leave the API key blank. OpTune uses saved proposals and runs the checks and timings on your machine. For live proposals, set `AGNES_API_KEY` in the local server’s `.env` and restart. Keep the key private.

## Follow the demo

1. Click **Explore layers** to see Rewrite, Test and Approve. Scroll to the rail and select **Softmax**, which converts scores into probabilities.
2. Click **Optimise with Agnes**. In offline replay, open the red **Huge** check. In our recording, the original returned zero at one position, while the first rewrite returned an undefined number (NaN).
3. Open **Compare code** to inspect the winning rewrite. It passed all 20 checks and ran 71.5× faster in the filmed run. Review the evidence before approving.
4. Open **Benchmarks** for comparisons across operators. **Runs** lets you revisit earlier decisions.

## What the numbers mean

In a separate live Agnes benchmark on 7 December 2026, all 13 functions had a passing rewrite. The median speedup was **63×** over deliberately slow pure-Python originals. OpTune rejected 9 of 39 proposals. Estimated API cost for the suite was **$0.0038** for 44,977 tokens.

These are CPU measurements on one laptop. Results vary by machine. Passing the suite does not guarantee correctness on every input or predict the speedup of an entire application.

## Verification

With the project environment active, run `python -m pytest -q` and `python tools/validate_suite.py`. Only run trusted code locally. The isolated worker is not designed for public execution of untrusted programs.

See DEMO.md and RESULTS.md inside the Round 2 download.

**Team Obsidian** · BMS College of Engineering, Bengaluru · CODERED’26 · Track 3, Agnes AI · Idea 02

