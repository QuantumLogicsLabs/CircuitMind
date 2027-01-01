import sys
import os
import logging
import time
import json
import secrets

sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from fastapi import FastAPI, HTTPException, Request, Depends, Header
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel, field_validator, Field, model_validator
from dotenv import load_dotenv

load_dotenv()
from typing import Optional

# ── RATE LIMITING ───────────────────────────────────────────────
from slowapi import Limiter
from slowapi.util import get_remote_address
from slowapi.errors import RateLimitExceeded
from slowapi.middleware import SlowAPIMiddleware
from slowapi.extension import _rate_limit_exceeded_handler

# ── LOCAL MODULES ───────────────────────────────────────────────
from utils.circuit_schema import validate_circuit
from generate.generate import generate_circuit, generate_from_truth_table, modify_circuit
from generate.synth import CircuitError
from explain.explain_module import explain_circuit
from diagnose.diagnose_module import diagnose_circuit
from export.export_module import export_module, generate_gate_json_from_logic
from hint.hint_module import generate_hint

# ── LOGGING ──────────────────────────────────────────────────────
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
)
logger = logging.getLogger("circuitmind")

# ── APP ──────────────────────────────────────────────────────────
app = FastAPI(
    title="CircuitMind API",
    description="AI-powered circuit generator, explainer, and diagnostics tool",
    version="9.0.0",
    docs_url="/docs",
    redoc_url="/redoc",
)

# ── RATE LIMITER SETUP ──────────────────────────────────────────
# storage_uri points at Redis (e.g. Upstash) in production so limits hold
# across serverless instances; falls back to in-memory when unset (local dev).
limiter = Limiter(
    key_func=get_remote_address,
    storage_uri=os.environ.get("RATE_LIMIT_REDIS_URL"),
)
app.state.limiter = limiter

app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)
app.add_middleware(SlowAPIMiddleware)

# ── API KEY SECURITY ─────────────────────────────────────────────
API_KEY = os.environ.get("CIRCUITMIND_API_KEY")

def verify_api_key(x_api_key: str = Header(default=None)):
    if not API_KEY:
        return  # dev mode (open access)

    if not x_api_key or not secrets.compare_digest(x_api_key.encode(), API_KEY.encode()):
        raise HTTPException(
            status_code=401,
            detail="Invalid or missing API key"
        )

# ── CORS ─────────────────────────────────────────────────────────
allowed_origins = os.environ.get(
    "ALLOWED_ORIGINS",
    "http://localhost:8501,http://129.0.0.1:8501,http://localhost:3000,http://129.0.0.1:3000"
).split(",")
allowed_origins = [origin.strip() for origin in allowed_origins if origin.strip()]

app.add_middleware(
    CORSMiddleware,
    allow_origins=allowed_origins,
    allow_credentials=True,
    allow_methods=["GET", "POST"],
    allow_headers=["*"],
)

# ── MIDDLEWARE ───────────────────────────────────────────────────
@app.middleware("http")
async def log_requests(request: Request, call_next):
    start = time.time()
    response = await call_next(request)
    duration = round((time.time() - start) * 1000, 1)
    logger.info(f"{request.method} {request.url.path} → {response.status_code} ({duration}ms)")
    return response

# ── GLOBAL ERROR HANDLER ─────────────────────────────────────────
@app.exception_handler(Exception)
async def global_exception_handler(request: Request, exc: Exception):
    logger.error(f"Unhandled error on {request.url.path}: {exc}", exc_info=True)
    return JSONResponse(
        status_code=500,
        content={"error": "Internal server error. Please try again."},
    )

# ── RATE LIMIT SHORTCUT ──────────────────────────────────────────
def rl(limit: str):
    return limiter.limit(limit)

# ── REQUEST MODELS ───────────────────────────────────────────────
class GenerateRequest(BaseModel):
    prompt: str
    # Set by the DLS website, whose canvas can only show logic gates.
    digital_only: bool = False
    # With a truth table the circuit is built from it, without AI.
    inputs: list[str] = Field(default_factory=list, max_length=6)
    outputs: list[str] = Field(default_factory=list, max_length=32)
    truth_table: list[dict] = Field(default_factory=list, max_length=64)
    # {"title", "logic"} of a circuit. The prompt is then a change to it.
    current: Optional[dict] = None

    @field_validator("prompt")
    @classmethod
    def prompt_not_empty(cls, v: str) -> str:
        if not v or not v.strip():
            raise ValueError("prompt cannot be empty")
        if len(v) > 1000:
            raise ValueError("prompt must be under 1000 characters")
        return v.strip()

class CircuitRequest(BaseModel):
    circuit_json: dict
    _validate_circuit = field_validator("circuit_json")(validate_circuit)

class ExportRequest(CircuitRequest):
    export_format: str = "spice"

    @field_validator("export_format")
    @classmethod
    def valid_format(cls, v: str) -> str:
        allowed = {"spice", "svg", "gate_json"}
        if v not in allowed:
            raise ValueError(f"export_format must be one of {allowed}")
        return v

class HintRequest(BaseModel):
    request_type: str = "hint"
    problem_title: str = ""
    problem_description: Optional[str] = ""
    inputs: list[str] = Field(default_factory=list, max_length=64)
    outputs: list[str] = Field(default_factory=list, max_length=64)
    truth_table: list[dict] = Field(default_factory=list, max_length=500)
    gates: list[dict] = Field(default_factory=list, max_length=500)
    wires: list[dict] = Field(default_factory=list, max_length=500)
    last_result: Optional[dict] = None
    # What the circuit does now, simulated by the website: [{"inputs": {}, "outputs": {}}]
    current_table: list[dict] = Field(default_factory=list, max_length=64)
    equations: list[str] = Field(default_factory=list, max_length=32)
    has_memory: bool = False
    learner_level: str = "beginner"
    finding: str = Field(default="", max_length=2000)  # a fix the website has simulated

    @model_validator(mode="after")
    def validate_graph(self):
        from ui.services import validate_hint_ui
        validate_hint_ui(self.model_dump())
        return self

# ── HEALTH ───────────────────────────────────────────────────────
@app.get("/", tags=["health"])
def root():
    return {
        "status": "running",
        "message": "CircuitMind API is live!",
        "version": "9.0.0",
    }

@app.get("/health", tags=["health"])
def health():
    return {"status": "ok"}

# ── CORE ENDPOINTS ───────────────────────────────────────────────

# All website users reach this API through one backend address, so this limit is
# shared between them; the backend applies its own limit per user.
GENERATE_RATE_LIMIT = os.environ.get("GENERATE_RATE_LIMIT", "60/minute")

@app.post("/generate", tags=["core"])
@rl(GENERATE_RATE_LIMIT)
def generate(
    request: Request,
    req: GenerateRequest,
    _: None = Depends(verify_api_key),
):
    logger.info("Generate request received")

    if req.inputs and req.outputs and req.truth_table:
        try:
            result = generate_from_truth_table(req.prompt, req.inputs, req.outputs, req.truth_table)
        except CircuitError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
    elif req.current:
        result = modify_circuit(req.prompt, req.current)
    else:
        result = generate_circuit(req.prompt, digital_only=req.digital_only)
    if "error" in result:
        unavailable = result.get("error_code") == "AI_UNAVAILABLE"
        raise HTTPException(status_code=503 if unavailable else 422, detail=result["error"])

    # Saves the website a second call to /export.
    if req.digital_only:
        result["gate_json"] = generate_gate_json_from_logic(result["logic"])
    return result


@app.post("/explain", tags=["core"])
@rl("10/minute")
def explain(
    request: Request,
    req: CircuitRequest,
    _: None = Depends(verify_api_key),
):
    logger.info("Explain request received")
    return explain_circuit(req.circuit_json)


@app.post("/diagnose", tags=["core"])
@rl("10/minute")
def diagnose(
    request: Request,
    req: CircuitRequest,
    _: None = Depends(verify_api_key),
):
    logger.info("Diagnose request received")
    return diagnose_circuit(req.circuit_json)


@app.post("/export", tags=["core"])
@rl("10/minute")
def export(
    request: Request,
    req: ExportRequest,
    _: None = Depends(verify_api_key),
):
    logger.info(f"Export request: format={req.export_format}")

    json_str = json.dumps(req.circuit_json)
    result = export_module(json_str, export_format=req.export_format)

    if result.get("status") == "error":
        raise HTTPException(status_code=422, detail=result["message"])

    return result


@app.post("/hint", tags=["core"])
@rl("10/minute")
def hint(
    request: Request,
    req: HintRequest,
    _: None = Depends(verify_api_key),
):
    logger.info(f"Hint request: '{req.problem_title[:60]}'")
    return generate_hint(req.model_dump())


@app.post("/generate-and-explain", tags=["core"])
@rl("3/minute")
def generate_and_explain(
    request: Request,
    req: GenerateRequest,
    _: None = Depends(verify_api_key),
):
    logger.info("Generate-and-explain request received")

    circuit = generate_circuit(req.prompt)
    if "error" in circuit:
        raise HTTPException(status_code=422, detail=circuit["error"])

    return {
        "circuit": circuit,
        "explanation": explain_circuit(circuit),
        "diagnosis": diagnose_circuit(circuit),
    }


# Optional: .vercelignore leaves cv_module/ out of the hosted build, and a missing
# image module must not take the whole API down.
try:
    from cv_module.cv_api import router as cv_router
except ImportError as exc:
    logger.warning("Computer vision routes are off: %s", exc)
else:
    app.include_router(cv_router, dependencies=[Depends(verify_api_key)])


@app.post("/truth-table", tags=["core"])
@rl("10/minute")
def simulate(request: Request, req: CircuitRequest, _: None = Depends(verify_api_key)):
    from utils.logic_simulator import truth_table
    try:
        result = export_module(json.dumps(req.circuit_json), "gate_json")
        return {"truth_table": truth_table(result["gate_json"])}
    except (ValueError, KeyError) as exc:
        raise HTTPException(422, detail=str(exc)) from exc


@app.post('/simulate/dc', tags=['simulation'])
@rl('10/minute')
def simulate_dc(request: Request, netlist: dict, _: None = Depends(verify_api_key)):
    from utils.analog import solve_dc
    try:
        return solve_dc(netlist)
    except (ValueError, OverflowError) as exc:
        raise HTTPException(422, detail=str(exc)) from exc


class ACRequest(BaseModel):
    netlist: dict
    frequency_hz: float = Field(ge=0.001, le=1e9)


class SweepRequest(BaseModel):
    netlist: dict
    start_hz: float = Field(ge=0.001, le=1e9)
    stop_hz: float = Field(ge=0.001, le=1e9)
    points: int = Field(default=40, ge=2, le=100)
    node: str = Field(default='out', max_length=80)
    reference: str = Field(default='in', max_length=80)


@app.post('/simulate/ac', tags=['simulation'])
@rl('10/minute')
def simulate_ac(request: Request, req: ACRequest, _: None = Depends(verify_api_key)):
    from utils.ac_analysis import solve_ac
    try:
        return solve_ac(req.netlist, req.frequency_hz)
    except (ValueError, OverflowError) as exc:
        raise HTTPException(422, detail=str(exc)) from exc


@app.post('/simulate/sweep', tags=['simulation'])
@rl('5/minute')
def simulate_sweep(request: Request, req: SweepRequest, _: None = Depends(verify_api_key)):
    from utils.ac_analysis import frequency_sweep
    try:
        return {'rows': frequency_sweep(**req.model_dump())}
    except (ValueError, OverflowError) as exc:
        raise HTTPException(422, detail=str(exc)) from exc


class TransientRequest(BaseModel):
    netlist: dict
    stop_s: float = Field(ge=1e-9, le=1e4)
    steps: int = Field(default=200, ge=2, le=1000, strict=True)


@app.post('/simulate/transient', tags=['simulation'])
@rl('3/minute')
def simulate_transient(request: Request, req: TransientRequest, _: None = Depends(verify_api_key)):
    from utils.transient import solve_transient
    try:
        return solve_transient(**req.model_dump())
    except (ValueError, OverflowError) as exc:
        raise HTTPException(422, detail=str(exc)) from exc

class SchematicRequest(BaseModel):
    schematic: dict


@app.post('/schematic/compile', tags=['simulation'])
@rl('10/minute')
def schematic_compile(request: Request, req: SchematicRequest, _: None = Depends(verify_api_key)):
    from utils.schematic import compile_schematic
    try:
        return compile_schematic(req.schematic)
    except ValueError as exc:
        raise HTTPException(422, detail=str(exc)) from exc

@app.post('/simulate/nonlinear', tags=['simulation'])
@rl('3/minute')
def simulate_nonlinear(request: Request, netlist: dict, _: None = Depends(verify_api_key)):
    from utils.nonlinear import solve_nonlinear
    try:
        return solve_nonlinear(netlist)
    except (ValueError, OverflowError) as exc:
        raise HTTPException(422, detail=str(exc)) from exc

from pathlib import Path
from fastapi.staticfiles import StaticFiles
_schematic_dir = Path(__file__).resolve().parent.parent / 'website' / 'schematic'
if _schematic_dir.is_dir():
    app.mount('/studio', StaticFiles(directory=str(_schematic_dir), html=True), name='studio')


class SpiceImportRequest(BaseModel):
    text: str = Field(max_length=50000)


@app.post('/spice/import', tags=['simulation'])
@rl('10/minute')
def spice_import(request: Request, req: SpiceImportRequest, _: None = Depends(verify_api_key)):
    from utils.spice import import_spice
    try: return import_spice(req.text)
    except ValueError as exc: raise HTTPException(422, detail=str(exc)) from exc


@app.post('/spice/export', tags=['simulation'])
@rl('10/minute')
def spice_export(request: Request, netlist: dict, _: None = Depends(verify_api_key)):
    from utils.spice import export_spice
    try: return {'text': export_spice(netlist)}
    except ValueError as exc: raise HTTPException(422, detail=str(exc)) from exc


class ParameterSweepRequest(BaseModel):
    netlist: dict
    element_id: str = Field(max_length=80)
    start: float
    stop: float
    points: int = Field(default=21, ge=2, le=60, strict=True)
    node: str = Field(default='out', max_length=80)
    logarithmic: bool = False


@app.post('/simulate/parameter-sweep', tags=['simulation'])
@rl('3/minute')
def sweep_parameter(request: Request, req: ParameterSweepRequest, _: None = Depends(verify_api_key)):
    from utils.parameter_sweep import parameter_sweep
    try: return parameter_sweep(**req.model_dump())
    except (ValueError, OverflowError) as exc: raise HTTPException(422, detail=str(exc)) from exc


class ToleranceRequest(BaseModel):
    netlist: dict
    tolerances: dict[str, float]
    node: str = Field(default='out', max_length=80)
    samples: int = Field(default=30, ge=2, le=200, strict=True)
    seed: int = Field(default=42, ge=0, le=4294967295, strict=True)
    lower: float | None = None
    upper: float | None = None


@app.post('/simulate/tolerance', tags=['simulation'])
@rl('3/minute')
def simulate_tolerance(request: Request, req: ToleranceRequest, _: None = Depends(verify_api_key)):
    from utils.design_analysis import tolerance_study
    try: return tolerance_study(**req.model_dump())
    except (ValueError, OverflowError) as exc: raise HTTPException(422, detail=str(exc)) from exc


class OptimizeRequest(ParameterSweepRequest):
    target: float


@app.post('/simulate/optimize', tags=['simulation'])
@rl('3/minute')
def simulate_optimize(request: Request, req: OptimizeRequest, _: None = Depends(verify_api_key)):
    from utils.design_analysis import optimize_value
    try: return optimize_value(**req.model_dump())
    except (ValueError, OverflowError) as exc: raise HTTPException(422, detail=str(exc)) from exc
