# Log: reality check (14 past launches)

What went wrong, retries and surprises, in order. Earlier engineering fixes found by test runs are in
`docs/PROGRESS.md`.

- **The original 14-case file was missing** from the materials. The cases were rebuilt from public sources
  (Wikipedia, see `CASES_SOURCES.md`), 7 that found a market and 7 that did not, shuffled to c01–c14. Doubts about how
  clean the outcome is for c07, c09 and c14 are written down there. The pitches were written after the fact.
- **Smoke test first (4 cases: c01, c05, c09, c14).** Grade F as expected for n < 8 (AUC 0.75, interval 0.0 to 1.0).
  Those four results were cached under the same settings fingerprint and reused by the full run, so they were not
  paid for twice.
- **Full run: 14 of 14 cases finished, none failed, no retries.** About 4.5 to 7 minutes per case; $1.60 in all.
- **Two cases had 19 people instead of 20 (c05, c11).** MiroFish builds agents from a knowledge graph of the seed
  text; once in a while one roster persona does not come out of that step as its own agent. The share is computed on
  the people who exist (13 of 19, 8 of 19), as pre-registered.
- **Herding was not measurable in 5 of 14 cases** (fewer than 10 likes or reposts in 3 rounds). Those show 0.0 in
  the table; the mean 0.211 includes them and understates herding.
- **Surprise: grade C, not D.** The AUC (0.745) passed the C threshold, but the leave-one-out calibrated probabilities
  scored slightly worse than always guessing 50% (Brier skill −0.023). So the ranking has some signal; the
  probabilities do not. The grade text says the same.
- **Possible leak:** famous launches may be recognised from the description even with the names hidden. Not tested.
