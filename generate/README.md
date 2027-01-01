# Generate Module

**Developer:** M-Haseeb  
**Task:** Convert user text into Circuit JSON

---

## What it does

User types anything like:
- `make me a LED circuit`
- `temperature sensor circuit banao`
- `bluetooth speaker circuit`

Module returns a clean Circuit JSON:

```json
{
  "circuit_name": "LED Circuit",
  "components": ["battery", "resistor", "led"],
  "connections": ["battery -> resistor -> led"],
  "confidence": "high",
  "description": "Basic LED circuit with current limiting resistor",
  "source": "llm"
}
```

---

## How it works

Digital logic prompts go through these steps, and the first match wins:

| Step | File | Example |
|------|------|---------|
| Equation typed by the user | `library.py` | `Y = A'B + C`, `F(A,B,C) = Σm(1,3,5)` |
| Standard circuit, any size | `library.py` | `4-bit adder`, `8-to-1 mux`, `mod 5 counter` |
| AI writes equations or a table of states | `designer.py` | `traffic light controller` |

- `synth.py` turns the logic into gates and wires, so the AI never draws anything itself.
- AI answers must build without errors and pass their own test rows. Otherwise the
  reason is sent back to the AI, up to 3 designs, and then an error is returned.
- Ending a prompt with `using only NAND gates` (or NOR) converts the circuit exactly.
  This works only for circuits without memory.
- Results include a `logic` field. `/export` with `gate_json` rebuilds the exact gates from it.

Prompts that are not digital logic (LED, motor, ...) use the AI's component list, then
the rule-based fallback.

**DLS website:** its backend calls `POST /generate` with `digital_only: true`, and the
answer then also contains `gate_json` for the BoolForge canvas. Sending `inputs`, `outputs`
and `truth_table` builds the circuit from that table, without AI.

| Setting | Meaning |
|---------|---------|
| `GROQ_GENERATE_MODEL` | Model tried first. `openai/gpt-oss-120b`, `openai/gpt-oss-20b` and `GROQ_MODEL` follow. |
| `GENERATE_RATE_LIMIT` | Limit for `/generate`, default `60/minute`, shared by all website users. |
| `CIRCUITMIND_OFFLINE=1` | No AI. Equations, standard circuits and the fallback still work. |

---

## Setup

### 1. Install dependencies
```bash
pip install -r requirements.txt
```

### 2. Get free Groq API Key
- Go to **https://console.groq.com**
- Sign up with Google (free)
- Click API Keys → Create API Key
- Copy your key

### 3. Create `.env` file in root folder
GROQ_API_KEY=your_key_here



### 4. Run tests
```bash
cd generate
python test_manual.py
```

---

## Supported Circuits (rule-based fallback)

| Circuit | Keywords |
|---------|----------|
| LED Circuit | led, light |
| Motor Circuit | motor |
| Buzzer Circuit | buzzer |
| Fan Circuit | fan |
| Temperature Sensor | temperature, sensor |
| Solar Charging | solar |
| 555 Timer | 555, timer |
| RC Filter | rc, filter |

---

## Features

- ✅ Groq AI, with more than one model to fall back on
- ✅ Rule-based fallback — works without internet
- ✅ Input validation — no crashes
- ✅ Safe JSON parsing with try-catch
- ✅ API key loaded from .env — never hardcoded
- ✅ Works on any system with or without API key

---

## Error Handling

| Situation | Result |
|-----------|--------|
| Empty input | Error: Input cannot be empty |
| Too short (< 3 chars) | Error: Input too short |
| Too long (> 1000 chars) | Error: Input too long |
| LLM fails | Rule-based fallback kicks in |
| No API key | Rule-based fallback kicks in |
| Groq not installed | Rule-based fallback kicks in |

---

## Files

| File | Purpose |
|------|---------|
| `generate.py` | Entry point, component circuits and fallback |
| `library.py` | Equations and standard digital circuits |
| `designer.py` | AI-designed digital circuits |
| `synth.py` | Logic to gates, and the simulator used for checking |
| `test_manual.py` | Manual test runner |
| `README.md` | This file |

---

## Progress


- Basic rule-based generate function 
- Input validation, more circuits, confidence score 
- Groq LLM integration, .env support, safe JSON parsing 
