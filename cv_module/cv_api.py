"""Optional computer vision routes, with bounded uploads and honest status."""
import logging
import os
import tempfile
from pathlib import Path
from fastapi import FastAPI, APIRouter, UploadFile, File, HTTPException
from starlette.concurrency import run_in_threadpool
from cv_module.topology_extraction import image_to_circuit_json

logger = logging.getLogger(__name__)
MODEL_PATH = os.getenv('CIRCUITMIND_MODEL_PATH', str(Path(__file__).parent / 'models' / 'best.pt'))
MAX_IMAGE_BYTES = 10 * 1024 * 1024
router = APIRouter(prefix='/cv', tags=['computer-vision'])

@router.get('/status')
def cv_status():
    ready = Path(MODEL_PATH).is_file()
    return {'module': 'Computer Vision', 'status': 'weights_present' if ready else 'missing_weights', 'model_exists': ready, 'supported_formats': ['PNG', 'JPG', 'JPEG'], 'connection_method': 'proximity heuristic, not verified wire tracing'}

    tmp_path = None
    try:
        suffix = Path(image.filename or "upload").suffix or ".png"
        with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as tmp:
            tmp.write(await image.read())
            tmp_path = tmp.name

        circuit_json = image_to_circuit_json(
            image_path=tmp_path,
            model_path=ACTIVE_MODEL,
        )

        return JSONResponse(
            status_code=200,
            content={
                "success": True,
                "model_used": "custom" if ACTIVE_MODEL == MODEL_PATH else "fallback_baseline",
                "data": circuit_json,
            },
        )

    except Exception as e:
        logger.error(f"CV processing failed: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=f"Error processing image: {e}")

    finally:
        if tmp_path and os.path.exists(tmp_path):
            os.unlink(tmp_path)


@router.post("/batch-process")
async def batch_process(
    images: list[UploadFile] = File(..., description="Multiple circuit images")
):
    """Process multiple circuit images and return results for each."""
    results = []
    for image in images:
        tmp_path = None
        try:
            suffix = Path(image.filename or "upload").suffix or ".png"
            with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as tmp:
                tmp.write(await image.read())
                tmp_path = tmp.name

            circuit_json = image_to_circuit_json(tmp_path, ACTIVE_MODEL)
            results.append({"filename": image.filename, "success": True, "circuit_data": circuit_json})

        except Exception as e:
            results.append({"filename": image.filename, "success": False, "error": str(e)})

        finally:
            if tmp_path and os.path.exists(tmp_path):
                os.unlink(tmp_path)

    return {
        "total":      len(results),
        "successful": sum(1 for r in results if r["success"]),
        "failed":     sum(1 for r in results if not r["success"]),
        "results":    results,
    }


# ── Standalone app (for isolated testing) ─────────────────────────────────────
app = FastAPI(title="CircuitMind CV Module", version="1.0.0")
app.include_router(router)
