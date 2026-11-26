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

async def process_image(image):
    tmp_path = None
    try:
        if image.content_type not in {'image/png', 'image/jpeg'}:
            raise HTTPException(415, 'Only PNG and JPEG images are supported.')
        data = await image.read(MAX_IMAGE_BYTES + 1)
        if len(data) > MAX_IMAGE_BYTES:
            raise HTTPException(413, 'Image exceeds 10 MB.')
        png = data.startswith(b'\x89PNG\r\n\x1a\n')
        jpeg = data.startswith(b'\xff\xd8\xff')
        if not (png or jpeg):
            raise HTTPException(422, 'Invalid image signature.')
        if not Path(MODEL_PATH).is_file():
            raise HTTPException(503, 'Custom circuit model weights are missing.')
        try:
            from PIL import Image
            from io import BytesIO
            with Image.open(BytesIO(data)) as img:
                if img.width * img.height > 20_000_000:
                    raise ValueError('Image exceeds 20 megapixels.')
                img.verify()
        except ImportError:
            raise HTTPException(503, 'Install optional computer vision dependencies.')
        except Exception:
            raise HTTPException(422, 'Invalid or oversized image.')
        with tempfile.NamedTemporaryFile(delete=False, suffix='.png' if png else '.jpg') as tmp:
            tmp_path = tmp.name
            tmp.write(data)
        try:
            return await run_in_threadpool(image_to_circuit_json, tmp_path, MODEL_PATH)
        except ImportError:
            raise HTTPException(503, 'Install optional computer vision dependencies.')
        except Exception:
            logger.exception('CV inference failed')
            raise HTTPException(500, 'Image inference failed.')
    finally:
        await image.close()
        if tmp_path:
            Path(tmp_path).unlink(missing_ok=True)

@router.post('/image-to-circuit')
async def image_to_circuit(image: UploadFile = File(...)):
    return {'success': True, 'model_used': 'custom', 'data': await process_image(image)}

@router.post('/batch-process')
async def batch_process(images: list[UploadFile] = File(...)):
    if len(images) > 10:
        for image in images:
            await image.close()
        raise HTTPException(413, 'Maximum 10 images per batch.')
    results = []
    for image in images:
        try:
            results.append({'filename': image.filename, 'success': True, 'circuit_data': await process_image(image)})
        except HTTPException as exc:
            results.append({'filename': image.filename, 'success': False, 'error': exc.detail})
    count = sum(r['success'] for r in results)
    return {'total': len(results), 'successful': count, 'failed': len(results)-count, 'results': results}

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
