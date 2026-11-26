# Repair notes and Fedora setup

From this directory:

```bash
sudo dnf install python3 python3-pip
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements-dev.txt
cp .env.example .env
python -m pytest -q
uvicorn api.app:app --reload
```

In a second terminal, activate the same environment and run `streamlit run app_streamlit.py`. API docs: http://127.0.0.1:8000/docs; UI: http://localhost:8501. Add a real Groq key to .env for live LLM calls; rule-based generation works without it.

## Changes
- Restored omitted electrical checks; preserve structured `issues` and text `legacy_issues`. Errors block passing; warnings and info do not.
- Updated Streamlit diagnosis rendering and tests for the structured response.
- Added API circuit validation, environment loading, and independent hint list defaults.
- Validated LLM output and malformed export inputs.
- Removed fabricated CV detections and unrelated generic YOLO fallback; retain unique component identifiers. Fixed local dataset YAML path.
- Added regression tests and development dependencies.

## Limitations
The text dump does not contain the website submodule, trained model weights, dataset, Git history or LICENSE. The original README describes proprietary terms; obtain the original license from the project owner. The CV server remains separate: install `cv_requirements.txt`, place trained `best.pt` in `cv_module/models/`, and run `uvicorn cv_module.cv_api:app --port 8001`. No trained-model inference, live Groq requests, Streamlit runtime, or FastAPI endpoint runtime were verified here because dependencies/credentials/weights were unavailable. SPICE/SVG remain simplified illustrative exporters, not validated simulations; topology and electrical checks are heuristic. Existing JSON test results in the source dump are historical, not fresh validation.
