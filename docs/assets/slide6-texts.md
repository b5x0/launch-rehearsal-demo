# Slide 6: our own simulation (run A), four short texts

All from run A (`docs/simulations/01-our-idea/`). Quotes are verbatim from the run output.

**1. What we tested (one sentence)**
A web tool that lets a founder rehearse a launch before building: an AI crowd says whether it would sign up, the
tool grades itself on 14 past startups, and a pre-mortem names the cheapest real-world tests.

**2. The crowd's top objection, in its own words**
> "…the only way to know if a machine works—or if a tool is useful—is to build the prototype and hold it in your own
> hands, not to ask a generative algorithm to simulate human desire."
> — Hans Müller, AI persona (would not sign up)

**3. Top risk, the fix and what changed**
Top risk: "The Hallucination Gap": AI personas mirror existing data, so they may miss truly new ideas (cheapest
test: 10 real customer interviews, compared with the simulation). Fix tried: add live smoke tests (landing pages and
small ads that collect real sign-ups) instead of relying on the AI crowd. Same people, re-run: 35% → 61% would sign
up (7 of 20 → 11 of 18); gain +0.14 beat the noise margin 0.08, so it was adopted.

**4. Trust grade and what it means**
Grade C: on 14 past startups it was weak at telling winners from losers (AUC 0.74, 90% interval 0.51–0.96). Treat
the score as a rough hint; trust the objections more.

## Slide 5 (run C), files

`slide5-crowd-before.svg` (2 of 20 would subscribe) and `slide5-crowd-after.svg` (10 of 20 after the fix "an
ergonomic tool marketplace for everyone"; gain +0.30 vs margin 0.08, adopted). Yellow = would sign up, outlined =
undecided, grey = would not, with legend. The rejected fix (annual kit, 3 of 20, +0.06 inside the margin) is in the
run C README.
