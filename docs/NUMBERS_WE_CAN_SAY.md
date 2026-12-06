# Numbers we can say

Only facts verified from real runs on 6 December 2026. Source for each: the run folders in `docs/simulations/` and
the proxy usage log. Anything not here should not be on a slide.

## The engine

- Model: **Google Gemini 3.1 Flash-Lite** (`google/gemini-3.1-flash-lite`) on Vertex AI, through MiroFish (AGPL).
- Crowd: **20 AI personas** per run, written from the pitch by one fixed prompt. **3 rounds** of simulated social
  media (two platforms), then one interview question per persona.
- Score: share of the 20 who say they would sign up (decided before the reality check ran).

## Can we trust it? (reality check)

- Graded on **14 past launches** (7 found a market, 7 did not), names hidden.
- **Grade C**: weak signal. **AUC 0.745**, 90% interval **0.51 to 0.956** (0.5 = coin flip).
- Its calibrated probabilities did **not** beat always guessing 50% (Brier skill −0.023). Say "it ranks winners above
  losers slightly better than chance; its scores are not probabilities".
- Herding (crowd copying): mean 0.21 over the cases, not measurable in 5 of 14.

## Results

| Run | Would sign up | Fix adopted | After |
|---|---|---|---|
| A. Our own idea | 7 of 20 (35%) | live smoke tests on real people, gain +0.14 vs margin 0.08 | 11 of 18 (61%) |
| B. Who would pay (Tunisian draft prices) | 9 of 20 (45%) | no pre-mortem | |
| C. Left-handed gardening box, $39/month | 2 of 20 (10%) | ergonomic tool marketplace, +0.30 | 10 of 20 (50%) |
| C repeat (same pitch, same settings) | 4 of 20 (20%) | left-handed professional tool marketplace, +0.16 | 9 of 20 (45%) |

- Run C also rejected a fix: an annual kit got 3 of 20, gain +0.06, inside the 0.08 margin.
- Run B by segment: incubator, accelerator and university staff 3 of 3; funded professionals 4 of 6; self-funded
  freelancers 1 of 4; students and graduates without income 1 of 5; cash-on-delivery shop owners 0 of 2.
- Run-to-run: the same pitch gave 10% and then 20%; both pre-mortems chose a marketplace pivot.

## Cost and time

- One crowd run: **4 to 7 minutes**, about **$0.08 to $0.17** in model calls.
- A full run with a pre-mortem (4 fix re-runs): **23 to 29 minutes**, about **$0.49 to $0.58**.
- Reality check, 14 cases: **$1.60**.
- Everything for this demo, tests included: **$3.55** in model calls (Zep Cloud memory billed separately, free tier
  usage not measured here).

## Say with care

- "AI personas, not real customers": on every slide that shows a result.
- Do not say "only the pitch is sent to the AI". The pitch and the personas written from it go to Google Vertex AI and
  to Zep Cloud.
- Do not say "our tool showed us Tunisian students don't spend money on extras". Say: "In our rehearsal, student
  personas hesitated even at 15 TND a team; incubators and funded teams would pay. We will check with real students."
