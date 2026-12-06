# Log: run C repeat

- **Finished first time** (433 calls, 0 failed). 23 minutes, about $0.49.
- **Same pitch, same fingerprint, different crowd.** The roster prompt wrote a new set of 20 people (5 names happen to
  repeat, with different descriptions). That is intended: it is part of the noise being measured.
- **Surprise 1: the stance mix moved a lot.** First run: 2 yes, 9 undecided, 9 no. Repeat: 4 yes, 2 undecided, 14 no.
  The headline (share of yes) moved from 10% to 20%; the undecided/no split moved far more.
- **Surprise 2: the baseline difference is larger than the noise margin.** On the calibrated scale the two baselines
  differ by 0.11, more than the 0.08 margin used to adopt fixes. Fix re-runs pin the crowd (same people), which
  removes the roster part of this noise, but we did not measure how much noise is left with the crowd pinned. See
  `../INDEX.md`.
- **Surprise 3: the pre-mortem landed in the same place.** Both runs adopted a "marketplace" pivot in round 1 (+0.30
  and +0.16), both reached 45–50%, and in both runs every round-2 idea did worse.
- A candidate with gain +0.075 was rejected for being 0.005 inside the margin: the rule is applied mechanically.
