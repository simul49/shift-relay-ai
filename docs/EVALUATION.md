# Measuring missed handover issues

**Question** — When the operator's latest note sounds reassuring, how often can a sensor observation identify work that the incoming shift still needs to review?

## Reproduce the exercise

From the project root, after setup, run

```sh
.venv/bin/python -m scripts.evaluate --output .data/evaluation.json
```

The script uses [45 labeled scenarios](../eval/scenarios.csv), the local note interpreter and the same LangGraph reconciliation function used by the API. It disables Ollama to keep results reproducible. No microphone or external service is needed.

Each row contains a note written ten minutes before the evaluation, its intended state, a sensor reading and its age, and the expected review reason. An empty reading means no observation arrived. Each language has 15 related examples. Ten are labeled for review and five are labeled clear.

- **Notes only** flags every inferred state other than running. It cannot see the sensor, timing or missing-data conditions.
- **Combined** compares the inferred state with the sensor and the 60-minute expiry policy. Every issue code except `clear` counts as a positive decision.
- **Ground truth** is a hand-authored decision about whether a person should review this row. It is separate from the physical state of a machine.

## Observed results

| Method | Correctly flagged | Missed | False alarms | Correctly clear | Precision | Recall | F1 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Notes only | 18 | 12 | 3 | 12 | 85.7% | 60.0% | 0.706 |
| Notes and sensor data | 30 | 0 | 3 | 12 | 90.9% | 100.0% | 0.952 |

The local interpreter recovered the intended state in 42 of 45 rows. The three paraphrases EN11, BN11 and ZH11 describe a moving belt without one of the recognized state phrases. The system asked for review. These false alarms are worth examining when expanding the vocabulary.

The examples deliberately include stale readings and sensor disagreements that the notes-only baseline cannot observe. The languages use parallel scenarios, so the rows are correlated. The experiment verifies the implemented rules on these examples. It cannot estimate real-world effects or rank languages.

## Run your own comparison

1. Copy the CSV to `.data/my-cases.csv`. Add held-out situations before updating the phrase list. Keep each case to a single machine and one current status claim.
2. Set `expected_claim` to `running`, `stopped`, `idle` or `unknown`. Use an issue code from [the policy](../shiftrelay/analysis.py). Label independently of the system's output.
3. Run `.venv/bin/python -m scripts.evaluate --cases .data/my-cases.csv --output .data/my-results.json`.
4. Inspect false negatives first. Report false alarms per shift alongside recall. For speech, separately measure transcription word or character error rate, line-number errors, state errors and the time required for correction.

For a research study, predefine the evaluation protocol, use approved and de-identified examples, obtain consent for recordings and ask two independent reviewers to label cases before adjudicating differences. Split training and testing by speaker, line and day. Include a sensor-only baseline and measurements of how long real users take to review handovers. Run in observation mode before relying on any output.
