# Deck → prototype mapping (keep these identical in Round 2)

Rule: if the deck says it, the prototype shows it. If the prototype can't do it by 12 Dec, edit the deck, not the demo.

| Deck claim (v3) | Where it lives | Status |
|---|---|---|
| Agnes AI proposes a rewrite | `agnes.propose()` | coded, verified live (30 Nov) |
| ★1 Red Team (Agnes attacks its own code) | `agnes.red_team()` + safe grammar in `gate.py` | coded, verified live (30 Nov) |
| ★2 Hidden-shape tests | `operators.py` `hidden`, `gate.run_gate` | coded + tested |
| ★3 Control run reads about 1.0x | `pipeline._time_all` | coded + tested |
| ★4 Memory next to speed, plain failure table | `runner.py` tracemalloc, `web/index.html` | coded |
| Bounded retries with feedback | `pipeline.run` loop, `OPTUNE_MAX_ATTEMPTS` | coded + tested |
| Approve / revise / reject | `pipeline.review`, UI buttons | coded + tested |
| 3 baselines (original, single-shot Agnes, domain tool: SciPy) | `pipeline._time_all` | coded (domain tool for 3 of 5 operators) |
| 429/503 bounded retries + backoff, clear failure state | `agnes._post` | coded + tested |
| Invalid-input handling | `screen.py`, `pipeline.run` | coded + tested |
| Keys server-side | `config.py`, `.env`, sandbox empty env | coded |
| Optional: improve across attempts | `pipeline._history_notes` | coded |
| Optional: run history | `runs/*.json` | coded |
| Optional: Agnes Image explainer | `server.explainer` | coded, verified live (30 Nov) |
| KernelBench / torch.compile / Numba | NOT in deck v3 (KernelBench is cited only as background) | add to deck only if built |
| "Demo on about 20 operators" (Round 3) | 5 operators today | TODO by 28 Dec |
