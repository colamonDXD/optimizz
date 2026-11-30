# Round 2 demo script (Google Meet, about 5 minutes) — rehearse with the real key

1. One sentence: user, bottleneck, outcome (slide 2).
2. Run `softmax` live. Point at the colour tags: orange generated, purple measured.
3. Show the single-shot baseline result next to the OpTune result.
4. Show the Red Team inputs and the hidden-shape rows in the gate table.
5. Show the control run ratio (about 1.0) and the speed + memory panel.
6. Click **Revise** with a note, show the attempt history.
7. Failure handling: choose "simulate 429", run, show the retry events; choose "API down", show the clear failure state and that no result is invented. Say the switch is a labelled simulation.
8. Paste bad code (`import os`) and show the rejection.
9. Click **Approve**, open `runs/<id>.md`.
10. Say the limits out loud: CPU-scale, mock-free numbers, what remains.

If live generation is slow, show a recording of a real earlier run and label it as prerecorded (the brief requires this).
