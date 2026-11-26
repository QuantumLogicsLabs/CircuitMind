# CircuitMind 2.0 upgrade

## Fedora quick start

```bash
sudo dnf install python3 python3-pip unzip
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements-dev.txt
cp .env.example .env
# Edit .env and set CIRCUITMIND_OFFLINE=1 for offline use,
# or provide a real GROQ_API_KEY and set CIRCUITMIND_OFFLINE=0.
streamlit run app_streamlit.py
```

The Streamlit UI is self-contained and runs at http://localhost:8501. In a second terminal, activate the same environment and run `uvicorn api.app:app --reload` for the optional API (http://localhost:8000/docs).

## Changes
- Dark engineering workspace, shared active circuit, JSON import/edit/download, session-only revision history, analysis dashboard and exports. UI service and workspace helpers live under `ui/`.
- Combinational truth table evaluator (1–8 inputs, acyclic two-input gates plus unary NOT/BUFFER). Try generating a half adder then opening Truth table. Unsupported graphs, incomplete wiring and cycles are rejected. This is not an analog or sequential simulator.
- API `/truth-table`, mounted `/cv` routes, common circuit validation, bounded request lists and constant-time API key comparison. Configure `CIRCUITMIND_API_KEY` for protected routes; unset means local development open access. The standalone CV service is not authenticated; use the main API for authentication. Do not expose local services publicly without additional controls. CV uploads have per-file and batch limits, but reverse-proxy body limits and production rate limits are still recommended.
- Configurable Groq model, timeouts, deterministic offline mode, isolated rule-template lists, corrected XNOR rule and additional logic input/output classification.
- Docker ignores `.env` and publishes ports on loopback. One API worker by default so in-memory rate limits are shared within that process. Redis is optional for distributed rate limiting.
- CV upload signature/size/dimension validation, missing-weight status and threadpool inference. Install `cv_requirements.txt` only if needed. Put trusted custom weights at `cv_module/models/best.pt` or set `CIRCUITMIND_MODEL_PATH`. Inferred connections are proximity heuristics, not verified wiring.

## Verification
Run `CIRCUITMIND_OFFLINE=1 python -m pytest -q`. The environment used to prepare this package passed 63 tests; the main API integration test was skipped because slowapi was unavailable. All Python files compile. Streamlit, live Groq calls, schemdraw rendering, Docker deployment and YOLO inference were not runtime-tested here. SVG/SPICE remain illustrative exports that do not preserve full electrical connectivity. The source dump did not include the original website submodule, Git history, trained weights or dataset. The new UI replaces the previous Streamlit interface, not the missing website. Session revisions are not permanent; download JSON to retain them.
