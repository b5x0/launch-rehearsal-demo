# Reality check: graded on 14 past launches

Before the engine may judge a new idea, it is run on 14 real past launches with known outcomes (7 that found a market, 7 that did not), with exactly the same settings as every other run. The engine never sees the names: each case is sent as an opaque title (`backtest-c01` ...) and the pitch text names no company. The 14 cases were **rebuilt on 2026-12-06** because the original file was missing from the patch; they were committed before any run (`git log` shows the order). Sources: [CASES_SOURCES.md](CASES_SOURCES.md).

## Result, as it is

- **Grade: C.** The grading code's own sentence: "Weak signal. The engine is only slightly better than a coin flip on past launches. Trust the objections it surfaces more than its score."
- **AUC 0.745** (90% bootstrap interval 0.51 to 0.956), n = 14, base rate 0.5.
- Brier score of raw scores 0.2143; leave-one-out calibrated 0.2558 vs 0.25 for always guessing the base rate, so **Brier skill -0.0232** (calibrated probabilities do not beat a coin-flip guess). That is why it is C and not B: B needs AUC ≥ 0.7, interval lower bound > 0.5 **and** skill > 0.
- Herding index, mean over cases: 0.211 (share of likes/reposts landing on the top 10% most-engaged posts).
- Plain meaning: the crowd ranked past winners above past failures more often than not, but the evidence is thin (the interval almost touches 0.5) and its scores should not be read as probabilities. Trust the objections more than the score.

## Per case

| Case | Launch (hidden from the model) | Outcome | Would sign up | Crowd | Share | Herding | Run time | Cost |
|---|---|---|---|---|---|---|---|---|
| c01 | Buffer (2010) | found a market | 9 | 20 | 0.45 | 0.257 | 332.1 s | $0.166 |
| c02 | Juicero (2016) | did not | 8 | 20 | 0.40 | 0.0 | 278.2 s | $0.097 |
| c03 | Zune (2006) | did not | 0 | 20 | 0.00 | 0.0 | 308.2 s | $0.104 |
| c04 | Warby Parker (2010) | found a market | 10 | 20 | 0.50 | 0.312 | 429.9 s | $0.126 |
| c05 | Reverb (2013) | found a market | 13 | 19 | 0.68 | 0.294 | 315.1 s | $0.135 |
| c06 | Google Wave (2009) | did not | 10 | 20 | 0.50 | 0.273 | 369.0 s | $0.116 |
| c07 | Lytro (2012) | did not | 6 | 20 | 0.30 | 0.0 | 351.2 s | $0.091 |
| c08 | Oura Ring (2015) | found a market | 3 | 20 | 0.15 | 0.0 | 256.5 s | $0.083 |
| c09 | Vessel (2015) | did not | 2 | 20 | 0.10 | 0.263 | 306.5 s | $0.112 |
| c10 | Dollar Shave Club (2012) | found a market | 6 | 20 | 0.30 | 0.3 | 369.1 s | $0.109 |
| c11 | Trello (2011) | found a market | 8 | 19 | 0.42 | 0.0 | 294.5 s | $0.104 |
| c12 | Amazon Fire Phone (2014) | did not | 0 | 20 | 0.00 | 0.273 | 338.0 s | $0.108 |
| c13 | Duolingo (2012) | found a market | 16 | 20 | 0.80 | 0.455 | 356.0 s | $0.101 |
| c14 | Munchery (2010) | did not | 10 | 20 | 0.50 | 0.529 | 427.5 s | $0.144 |

Total cost of the 14 cases: $1.60. Settings fingerprint `68c05ee356`: `{"model": "google/gemini-3.1-flash-lite", "max_rounds": 3, "crowd_size": 20, "sim_start_hour": 12, "interview_platform": "reddit", "score": "share_of_roster_would_sign_up/v1", "roster_prompt": "5dd7735234", "interview_prompt": "5da7936435"}`.

## Caveats

- Herding 0.0 in the table means **not measurable** (fewer than 10 likes/reposts in that run), not "no herding". The mean above includes those zeros, so it understates herding.

- 14 cases is a small sample; one or two cases moving would change the grade.
- Famous launches (for example the media player, the phone, the language app) may be recognised by the model from the description alone, which can inflate accuracy. Titles and names are hidden to reduce this, not to eliminate it.
- Pitches were written after the fact from public knowledge, not taken from real pre-launch documents.
- Some failures had mixed causes (see doubts in CASES_SOURCES.md: c07, c09, c14).
- A simulation is not real customers.
