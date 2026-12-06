# The simulations

All runs use one fixed settings fingerprint, `68c05ee356`: model `google/gemini-3.1-flash-lite` (Vertex AI), 3
rounds, a crowd of 20 AI personas written from the pitch by one fixed neutral prompt, the simulated day starting at
12:00, one interview question that restates the pitch, and the pre-registered score "share of the 20 who would sign
up". Pre-mortems: 2 rounds × 2 candidate fixes, re-run on the same 20 people, adopted only if the calibrated gain
beats a noise margin of 0.08.

| # | Folder | Question | Would sign up | Undecided | Would not | Fix adopted | After fix | Time | Cost |
|---|---|---|---|---|---|---|---|---|---|
| 0 | [00-reality-check](00-reality-check/) | How good is the engine on 14 past launches? | grade **C**, AUC 0.745 (90% interval 0.51–0.956), n = 14 | | | | | 4.3–7.2 min per case | $1.60 total |
| A | [01-our-idea](01-our-idea/) | Our own idea | 7 of 20 (35%) | 12 | 1 | live smoke tests instead of the AI crowd (+0.14) | 11 of 18 (61%) | 29 min | $0.58 |
| B | [02-who-would-pay](02-who-would-pay/) | Who would pay, at Tunisian draft prices | 9 of 20 (45%) | 10 | 1 | no pre-mortem (by design) | | 7 min | $0.14 |
| C | [03-left-handed-garden](03-left-handed-garden/) | $39/month left-handed gardening box | 2 of 20 (10%) | 9 | 9 | ergonomic tool marketplace for everyone (+0.30) | 10 of 20 (50%) | 26 min | $0.50 |
| C′ | [04-left-handed-garden-repeat](04-left-handed-garden-repeat/) | Same as C, run again | 4 of 20 (20%) | 2 | 14 | left-handed professional tool marketplace (+0.16) | 9 of 20 (45%) | 23 min | $0.49 |

Herding was not measurable in A, C or C′ (fewer than 10 likes or reposts in 3 rounds); B: 0.46.
Model spend for everything, tests included: **$3.55** of the $20 limit (proxy usage log). Zep Cloud is billed
separately.

## Variation check: C vs its repeat C′

| | C | C′ | Difference |
|---|---|---|---|
| Would sign up | 2 of 20 (10%) | 4 of 20 (20%) | 0.10 |
| Calibrated probability | 0.34 | 0.45 | 0.11 |
| Undecided / would not | 9 / 9 | 2 / 14 | large |
| Top failure mode | CAC vs LTV for a niche | Low perceived value vs tools people already own | different words, overlapping themes |
| Fix adopted in round 1 | ergonomic tool marketplace, +0.30 | left-handed professional tool marketplace, +0.16 | same direction |
| After the fix | 10 of 20 (50%) | 9 of 20 (45%) | 0.05 |
| Round 2 | both ideas worse, rejected | both ideas worse, rejected | same |

**Honest reading.**

- **The direction was stable; the exact number was not.** Both runs said "few would subscribe", both disliked the
  price and the subscription model, and both pre-mortems converged on a marketplace pivot that lifted the yes share to
  45–50% on the same people.
- **The baseline moved by 0.11 on the calibrated scale between two identical runs, more than the 0.08 margin.** Those
  two runs had different crowds. Fix re-runs pin the crowd, which removes that source of noise, but how much noise is
  left with the crowd pinned was not measured (it would need the same fix re-run twice; about $0.12 a time). Until
  then, a gain just above 0.08 should not be trusted; the adopted gains here (+0.14, +0.16, +0.30) are above it.
- **The split between "undecided" and "would not" is unstable** (9/9 vs 2/14). Only the yes share is the
  pre-registered score; do not quote the other two as findings.
- **With n = 2 runs this is an illustration, not a measured spread.**

## What the presentation can and cannot claim

- **Can:** every number in this table, with "AI personas, not real customers" and "grade C" next to it.
- **Can:** "We ran the same idea twice: 10% then 20% would sign up; both times the pre-mortem found the same fix."
- **Cannot:** "our tool showed us Tunisian students don't spend money on extras" (run B is consistent with it but is
  not evidence; see [02-who-would-pay](02-who-would-pay/)).
- **Cannot:** "only the pitch is sent to the AI provider". The pitch and the roster written from it go to Google
  Vertex AI and to Zep Cloud (the memory graph); agent posts and interviews stay in the backend.
- **Cannot:** present any result as a forecast. Grade C means the ranking had a weak signal on 14 past launches and the
  probabilities did not beat a coin-flip baseline.
