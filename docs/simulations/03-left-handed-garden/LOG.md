# Log: run C, left-handed gardening box

- **Finished first time** (432 calls, 0 failed calls). 26 minutes, about $0.50.
- **One automatic retry:** in pre-mortem round 2 the model returned JSON that could not be parsed; MiroFish's client
  retried without an output token cap and it worked.
- **All four fix re-runs kept all 20 people.**
- **The rejection case happened on its own:** the annual "Master Gardener" kit got one more yes (3 vs 2) but a gain of
  +0.06, inside the 0.08 margin, so it was rejected. Nothing was tuned to produce it.
- **Surprise: the subscription model, more than left-handedness, drew the objections.** 7 of the 20 stance quotes
  mention the $39 price, and several others would rather buy one durable tool than a monthly box.
- The repeat run with the same pitch is in `../04-left-handed-garden-repeat/`.
