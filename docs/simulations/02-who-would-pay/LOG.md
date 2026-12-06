# Log: run B, who would pay

- **Seed built from sourced facts** (`sources.md`, each with a link and a verification note). The prices in the seed
  are drafts and are marked as assumptions in the seed itself.
- **Finished first time** (126 calls, 0 failed). 6.8 minutes, about $0.14.
- **Operator mistake, no effect on the result:** while checking whether the overnight script was still alive, I sent
  a `close-env` to this simulation, thinking it was orphaned. MiroFish's log shows the interview of all agents had
  completed in the same second, just before; the script then closed the environment itself and finished normally.
  All 37 interview answers are in `interviews.json`.
- **37 agents, 20 counted.** MiroFish also turned 17 groups and organisations from the seed (for example "student
  teams", "Université de Tunis", "Google Forms") into accounts. As pre-registered, only the 20 roster personas count.
  Several of those group accounts praised the prices; that is not counted anywhere.
- **Stance vs posts:** Mehdi Chaabane posted enthusiastically during the rounds but answered the interview with a
  "try before you buy" hedge, so he counts as undecided. Stances come from the interview answer only.
- **Inconsistency noticed:** Sami Belhaj named the 900 TND cohort price in one answer and the 29 TND founder tier in
  another.
- **No pre-mortem was run** for B, by design (the spec asks who would pay and at what price).
- The segment table is a hand analysis (`segments.json`), shown on the page with that label.
