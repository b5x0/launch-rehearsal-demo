# Log: run A, our own idea

- **Finished first time, no retries, no errors** (522 model calls, 0 failed calls). 29 minutes, about $0.58.
- **Two fix re-runs had 18 people, not 20** (round 1 "Real-World Friction Laboratory" and round 2 "Integrated
  Marketplace API"). The roster was pinned, but MiroFish's graph step did not turn two personas into agents in those
  runs. The before/after comparison and the card use only the 18 people present in both, and say so.
- **Calibrated scale used for the decision.** The reality check is grade C, which the validation layer counts as
  usable, so the pre-mortem compared calibrated probabilities with a noise margin of 0.08 (it would use the raw share
  with 0.12 below C). The adopted fix beats both: +0.14 calibrated, +0.26 raw.
- **Surprise: the winning fix argues against the product.** It replaces the AI crowd with live smoke tests on real
  people. We kept it as it is; it is the most honest single finding of this run.
- **12 of 20 undecided.** Many answers start "Not sure" and ask for proof the simulation is accurate.
- **Quotes:** every quote in the README, page and card was checked to be a verbatim substring of the run output before
  anything was written (`export_run.py`). Long quotes are cut with "…" outside the quotation marks.
