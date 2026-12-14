# OpTune · Faster code. Prove it.

> **AI can make code look fast. OpTune makes it prove it is still right.**
> Agnes AI writes the rewrite. Code tries to break it. You sign it off.

**Team Obsidian** · BMS College of Engineering, Bengaluru · CODERED'26 · Track 3 (Agnes AI) · Idea 02, Operator Optimisation

### ▶ [Watch the demo video](https://github.com/colamonDXD/optimizz/raw/refs/heads/main/OpTune-Demo.mp4) · 📊 [Pitch deck](https://github.com/colamonDXD/optimizz/raw/refs/heads/main/OpTune-CODERED26-GitHub.pptx) · 🧒 [Explained from zero (26 slides)](https://github.com/colamonDXD/optimizz/raw/main/docs/OpTune_Explained.pptx) · 📦 [Source ZIP](https://github.com/colamonDXD/optimizz/raw/refs/heads/main/OpTune-Round2.zip)

![OpTune home page: a floating processor over a pastel valley, with the words Faster code, Prove it](docs/screenshots/01-home.jpg)

| 13 / 13 | 63× | 9 of 39 | $0.0038 |
|:---:|:---:|:---:|:---:|
| functions got a faster rewrite that passed every check | median speedup | AI rewrites **rejected** by our checks | estimated AI cost for the whole suite |

<sub>Live Agnes benchmark, 7 December 2026, one laptop CPU, against deliberately slow pure-Python originals. Full table in [RESULTS.md](RESULTS.md).</sub>

---

## The 30-second story

Scientific and machine-learning programs are built from small maths functions that run millions of times. Make one faster and everything on top of it gets faster.

AI models can rewrite them. The catch: a rewrite can be **fast and wrong**. Our favourite example, live in the app:

```python
# The AI's first try: short, fast, looks correct
e = np.exp(x)
return e / e.sum(axis=1, keepdims=True)

# Large scores overflow to infinity, so the answer becomes NaN.

# The version that survives: subtract the row maximum first
e = np.exp(x - x.max(axis=1, keepdims=True))
return e / e.sum(axis=1, keepdims=True)
```

On everyday inputs both look right. Only a hostile input tells them apart. **OpTune generates that input, catches the failure, shows it to you, and only then talks about speed.**

## How it works

```mermaid
flowchart LR
    A[Slow but correct original] --> B[Profile it]
    B --> C[Agnes AI proposes a rewrite]
    C --> D[Safety screen]
    D --> E[Sandbox: visible, hidden and hostile tests]
    E -- fails --> R[Failure notes go back to Agnes]
    R --> C
    E -- passes --> F[Fair speed race plus control run]
    F --> G{You decide}
    G -->|Approve| H[Export winner.py]
    G -->|Revise| C
    G -->|Reject| I[Nothing ships]
```

The AI **never writes its own tests, never sees the hidden shapes and never grades itself.** Every verdict is computed by code.

---

## See it in action

**13 real functions hang on a rail.** Hover a tag and it turns to face you.

![Operator tags hanging on a rail, one turned to face the viewer](docs/screenshots/03-card-rail.jpg)

**Open one:** what it is on the front, the original slow code on the back. That code is the answer key every rewrite must match.

| Front | Back |
|---|---|
| ![Log-softmax card with its description and checks](docs/screenshots/04-card-front.jpg) | ![The back of a card showing the original Python code](docs/screenshots/05-card-code.jpg) |

**Then the AI gets tested.** Here its first rewrite is caught by two hostile inputs (red), and a later one wins at 81.7× faster.

![Run view with a rejected first attempt and the measured speed of the winner](docs/screenshots/06-run.jpg)

<sub>Screenshots are from offline replay: saved proposals, with every check and timing run live. The app also has a failure inspector, side-by-side code comparison, Verify, Benchmarks and run history. <a href="docs/screenshots">More screenshots</a>.</sub>

---

## The part we are proudest of: the checker

**Correctness.** Each rewrite is compared with the original on every input:

- NaN and ±infinity must appear in exactly the same places.
- Finite values must satisfy `|err| ≤ max(1e-6·scale, 1e-10) + 1e-5·|ref|`.
- Inputs are rebuilt for every call, so a rewrite that edits its input fails.

**Tests.** 18 to 20 per function:

- 2 visible shapes
- 3 hidden shapes, chosen per run, never sent to the browser or the model
- 12 to 14 attacks: zeros, constant rows, huge, tiny, large negative, large offset, NaN row, infinity row, single row, single column, wide, tall, strided and Fortran-order memory
- a re-check on the exact data that was timed, so a cached answer cannot win

**Fair timing.**

- Original and rewrite race in the same process, in alternating order; the median of 9 samples counts.
- Maths libraries are pinned to one thread.
- A **control run** races the original against a copy of itself. It should read about 1.0; outside 0.9 to 1.1 everything is measured again.
- Peak memory is shown next to speed, even when the rewrite uses more.

**Safety.** An AST screen allows only NumPy, `math` and a few SciPy modules, and blocks file access, reflection, globals and decorators. Code then runs in a separate isolated Python process with a stripped environment and a timeout.

**We tested the tester.** Each function ships with one deliberately flawed rewrite and two correct ones. All 13 flawed ones must be caught and all 26 correct ones must pass:

```
python tools/validate_suite.py      # ends with PROBLEMS: 0
python -m pytest -q                 # 36 tests
```

Two of them, layer norm and electrostatic energy, look perfect on ordinary data and fail **only** when every value is shifted by ten million.

## Where Agnes AI is used

Model `agnes-3.0-flash`, through [`server/agnes.py`](server/agnes.py):

1. **Proposes** a rewrite under a named strategy (vectorise, fuse, library kernel), given the original code and the profiler's hotspot.
2. **Repairs** it: failing code and failing checks are sent back.
3. **Summarises** the winner in plain English from measured facts. It is labelled as AI-written and is never used as evidence.

Every call is logged with tokens, latency, retries and cost. The API key stays on the server.

## Results, function by function

| Function | Original | Winner | Speedup |
|---|---:|---:|---:|
| Scaled dot-product attention | 65.7 ms | 0.09 ms | 707× |
| RMS norm | 46.3 ms | 0.10 ms | 455× |
| FIR filter | 248 ms | 1.39 ms | 179× |
| Heat diffusion | 217 ms | 1.22 ms | 177× |
| Layer norm | 59.3 ms | 0.61 ms | 97.5× |
| N-body gravity | 79.3 ms | 1.23 ms | 64.6× |
| Pairwise distances | 323 ms | 5.12 ms | 63.1× |
| Softmax | 37.6 ms | 0.88 ms | 42.9× |
| Running integral | 76.3 ms | 2.06 ms | 37.0× |
| Cross-entropy | 41.6 ms | 1.40 ms | 29.7× |
| Log-softmax | 30.9 ms | 1.41 ms | 22.0× |
| Electrostatic energy | 51.0 ms | 2.78 ms | 18.4× |
| GELU | 30.0 ms | 1.91 ms | 15.8× |

## How we built it

1. **Started from the research.** [KernelBench](https://arxiv.org/abs/2502.10517) found models got under 20% of kernel tasks both correct and faster in one shot. [robust-kbench](https://arxiv.org/abs/2509.14279) showed a reported 3.13× average speedup fall to 1.49× once benchmark loopholes were removed. So the product is the **checker**, not the generator.
2. **Round 1 prototype** (30 November): a proof that Agnes proposals could be gated. Kept in [`round1/`](round1/).
3. **Round 2 rebuild:** 13 operators, a stricter gate, the sandbox, fair timing with a control run, human approval, reports and benchmarks.
4. **Made it understandable:** the card rail, the failure inspector, side-by-side comparison and the processor home page.

**Stack:** Python, FastAPI, NumPy, SciPy, SQLite, server-sent events, and plain HTML, CSS and JavaScript with no build step. AI coding assistants helped write the code and documentation.

```
server/   FastAPI app, pipeline, gate, sandbox worker, Agnes client, operators
web/      the website
tests/    offline tests
tools/    suite validator and live Agnes probe
docs/     screenshots and the beginner explainer deck
round1/   the earlier prototype
```

## Installation guide

**You need** [Python 3.10 or newer](https://www.python.org/downloads/) (on Windows, tick "Add Python to PATH") and internet for the first run. No GPU, Docker or Node.

### Windows

1. Click the green **Code** button above, then **Download ZIP**.
2. Extract it to a short folder such as `C:\OpTune`.
3. Double-click **`RUN_OPTUNE.bat`**. The first run takes a few minutes to install.
4. Open **http://127.0.0.1:8000** (the browser opens by itself). Keep the black window open while you use it.

Or with Git:

```powershell
git clone https://github.com/colamonDXD/optimizz.git C:\OpTune
cd C:\OpTune
.\RUN_OPTUNE.bat
```

### macOS or Linux

```sh
git clone https://github.com/colamonDXD/optimizz.git
cd optimizz
sh run_optune.sh
```

Then open http://127.0.0.1:8000.

### Turn on live AI (optional)

Without a key, OpTune runs in **offline replay**: rewrites are pre-written, but every test and timing is real. For live Agnes rewrites:

1. Open `.env` in the folder (created on the first run).
2. Put your key after `AGNES_API_KEY=` and save.
3. Restart OpTune. The top-right corner should say **Live**.

Never upload `.env` or share your key.

### Troubleshooting

| Problem | Fix |
|---|---|
| "Please install Python" | Install Python, then run the file again |
| Port 8000 already in use | Close the other OpTune window |
| SciPy or DLL error | Move the folder to a shorter path |
| Says offline although you added a key | Check `.env`, then restart |

## Honest limits

- The sandbox is process isolation, **not** a security boundary. Run only code you trust.
- CPU NumPy only. These numbers are not comparable with GPU benchmarks.
- Passing the tests does not prove a rewrite correct on every possible input.
- Speedups are against slow pure-Python originals, not hand-tuned C, and vary by machine.

## What's next

Speedup charts across input sizes, easier custom-function input, and a pilot with students in a machine-learning lab.

## Built by

**Prateek TH**

MIT licence.
