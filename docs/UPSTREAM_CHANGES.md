# Upstream files changed

Base: `666ghj/MiroFish` at `7657031ac01184afe2cb220f5ee3545573b5e843`. Everything else in this repository is new files.

| File | Change | Why |
|---|---|---|
| `backend/scripts/run_parallel_simulation.py` | Two identical lines: the simulated hour adds `SIM_START_HOUR` (env var, default 0 = upstream behaviour). | A real run showed the clock starts at 00:00, where the generated config gives every agent an activity multiplier of 0.05, so a 2-3 round run produced no agent actions at all. |
| `backend/app/__init__.py`, `backend/app/api/__init__.py` | Register the `validation` blueprint (from the earlier `validation-layer.patch`). | Exposes `/api/validation/*`. |
| `README.md` | Moved unchanged to `README-MIROFISH.md`; a new `README.md` describes this demo. | The repository is the demo. |
| `.gitignore`, `.dockerignore`, `.env.example` | Lines appended (secrets, caches, run folders, new variables). Upstream lines kept. | No secrets in the repo or image; document new settings. |

Not changed: OASIS, the frontend, prompts and services of the core engine. Behaviour that depended on upstream's REST
contract was adapted on the client side (`backend/app/services/validation/pipeline.py`): `Accept-Language: en`,
calling `close-env` after both platforms finish, interviewing agents through the existing `/interview/all` endpoint,
and reading names from `/profiles`.
