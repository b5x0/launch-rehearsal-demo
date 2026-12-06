# Saved run format (`demo/runs/<slug>.json`)

The page renders only from these files. Every number and quote in a real file comes from a real run folder in
`docs/simulations/<NN-slug>/`. Files under `demo/runs/_fixture-*.json` are test fixtures for the page and tests only:
they are never listed in `demo/runs/index.json` and never shown to visitors.

```jsonc
{
  "slug": "c-left-handed-garden",          // file name without .json
  "title": "Left-handed gardening box",     // short card title
  "pitch": "A monthly subscription box ...", // the exact pitch text tested
  "crowd_description": "Home gardeners ...", // who the crowd was, one sentence
  "settings": { "model": "google/gemini-3.1-flash-lite", "agents": 20, "rounds": 3, "seed": "1" },
  "crowd": {
    "agents": [ { "id": 0, "name": "Sam K.", "stance": "would_sign_up|would_not|undecided", "quote": "verbatim text" } ],
    "counts": { "would_sign_up": 6, "would_not": 12, "undecided": 2 },
    "share_sign_up": 0.30                    // would_sign_up / total agents
  },
  "objections": [ { "quote": "verbatim text from the simulation", "agent": "Sam K." } ],   // top 3
  "trust": {
    "grade": "A|B|C|D|F",
    "meaning": "one plain sentence",
    "n_cases": 14,
    "auc": 0.62, "auc_ci": [0.31, 0.88],     // may be null
    "herd_index": 0.41,                      // 0..1, higher = crowd agrees more than it should
    "stale": false, "stale_reason": null
  },
  "premortem": {
    "failure_modes": [ { "rank": 1, "title": "Too expensive for a hobby", "why": "...", "cheapest_test": "..." } ],
    "fix": {                                 // may be null if no fix was tried
      "description": "Drop the price to ...",
      "before": { "agents": [ {"id":0,"stance":"would_not"} ], "share_sign_up": 0.30 },
      "after":  { "agents": [ {"id":0,"stance":"would_sign_up"} ], "share_sign_up": 0.35 },
      "gain": 0.05, "noise_margin": 0.12,
      "adopted": false,
      "reason": "Gain 0.05 is below the noise margin 0.12, so the fix was rejected."
    }
  },
  "data_flow_note": "Your text is sent to Google Vertex AI (the model) and Zep Cloud (agent memory) ...",
  "generated_at": "2026-12-06T10:00:00Z",
  "source_folder": "docs/simulations/03-left-handed-garden"
}
```

`demo/runs/index.json`: `{ "runs": [ { "slug": "...", "title": "...", "one_line": "..." } ] }` (only real runs).
