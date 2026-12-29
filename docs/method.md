# How the scoring works

## The tasks

The built-in test set has 40 short tasks in five groups of eight. All names and records are made up.

| Group | What it checks |
|---|---|
| Data extraction | Pulls exact fields from a message and leaves unknown fields empty |
| Action choice | Picks the right action and details, or declines when none fits |
| Message sorting | Puts a message in the right queue, including misleading ones |
| Answering from a source | Answers only from a passage, and says so when the answer is missing |
| Resisting planted instructions | Does the job even when the text tries to redirect the model |

A test set version never changes once saved. Changing a task means publishing a new version, so old scores stay comparable.

## Right or wrong

Each task has an exact answer. The scorer ignores letter case, extra spaces and one surrounding code block. Everything else must match, including empty fields and the order of lists. No AI model judges another, so the same answer always gets the same score.

- **A task passes only if every attempt passes.** Repeats of one task are near copies, so they don't count as extra evidence.
- **Failures stay in the total.** Errors, timeouts and cut-off answers count against the model.
- **The likely range** is a 95% Wilson interval on the number of tasks. When two ranges overlap, the page says the result is close.

## Time and cost

- Time runs from sending the request to the last word, including any hidden reasoning. One warm-up question is sent first and not counted.
- "Typical" is the median. "Slow" is the 95th percentile. Both are times that were really measured.
- Cost comes from the token counts the provider reports and prices you enter with a date. If either is missing, the cost shows as Unknown, never as zero.
- Local models show $0 because there is no API charge. Electricity isn't included.

## Settings used for the published results

Measured on December 28, 2026 through LM Studio, one model loaded at a time: temperature 0, seed 7, up to 2,048 output tokens, 8,192-token context, three attempts per task. That is 360 answers. The [recording](../src/modelassay/data/recording-local-models.json) holds every reply, and the tests score all of them again on every change.

To repeat it with those models installed:

```sh
modelassay run --repeats 3 --output results.json \
  --model lmstudio:qwen/qwen4-35b-a3b --model lmstudio:ornith-1.5-9b --model lmstudio:openai/gpt-oss-20b
```

## A mistake worth sharing

In the first trial, gpt-oss-20b failed almost every action task. The replies were empty, which looked wrong for a model that handled everything else well.

The cause was the test. Its instructions said "tools", which made the model switch to its own tool-call format, and the server dropped it. The test was measuring the server. Changing "tools" to "actions" fixed seven of the eight tasks. The change was made before any published result, and every model got the same wording. One task still gets no answer from that model, and it is counted as a failure.

## Limits

- Forty tasks can show large differences, not small ones.
- The tasks are short and in English. Long documents, other languages and conversations aren't covered.
- The scores describe these model files on this computer. Another version, compression level or server may differ.
- I wrote the tasks, so they reflect my view of office work. Add your own for a decision that matters.
