# How it is built, and why

One Python process serves the API and the interface, does the work in the background and stores everything in one SQLite file.

## What happens during a run

1. The browser sends a test set, the models and the number of attempts.
2. The request guard checks where the request came from. Pydantic then checks every field.
3. The run is saved as **queued**. One background thread claims it, so two workers can't run the same job.
4. For each model, the runner sends one warm-up question and then the tasks, one at a time.
5. Each answer is scored and saved before the next question is sent.
6. If the app closes, the run is marked **interrupted**. Resuming skips everything already saved.

## Where things are

| File | Job |
|---|---|
| [`security.py`](../src/modelassay/security.py) | Refuses other hosts, other websites and oversized requests |
| [`schemas.py`](../src/modelassay/schemas.py) | The allowed shape of every input |
| [`providers.py`](../src/modelassay/providers.py) | The only code that contacts a model server |
| [`runner.py`](../src/modelassay/runner.py) | Runs, stops, resumes and enforces spending limits |
| [`scoring.py`](../src/modelassay/scoring.py) | Decides right or wrong, and says why |
| [`stats.py`](../src/modelassay/stats.py) | Every figure shown on screen |
| [`routing.py`](../src/modelassay/routing.py) | Applies the rules to choose a model |
| [`web/src`](../web/src) | The interface |

## Decisions

**SQLite instead of PostgreSQL.** This is a tool for one person, so a database server would add a setup step and no benefit. The cost is that it can't serve a team. That would need PostgreSQL and sign-in.

**Exact answers instead of an AI judge.** A judge model can score writing, but it can be wrong, it costs money and its scores drift. Exact answers are repeatable. The cost is that open-ended work can't be scored.

**Recorded answers instead of made-up demo data.** The app opens with real results, so anyone can explore it without a graphics card. Verdicts are worked out again from the saved text when a recording is loaded, so an edited score has no effect.

**Model addresses come from settings, never from a request.** This removes a whole class of attack where a page tricks a server into contacting other machines.

**One request at a time.** Running several at once would be quicker, but the models would slow each other down and the timings would mean nothing.
