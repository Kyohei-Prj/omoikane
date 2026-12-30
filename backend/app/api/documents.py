from fastapi import APIRouter, Form, HTTPException, UploadFile

from app.pipeline.ingest import IngestError, RunIdTaken, UnsupportedDocument, start_run

router = APIRouter(tags=["documents"])

MAX_UPLOAD_BYTES = 20_000_000


@router.post("/api/documents")
async def upload_document(file: UploadFile, run_id: str | None = Form(None)) -> dict:
    content = await file.read()
    if len(content) > MAX_UPLOAD_BYTES:
        raise HTTPException(413, f"document exceeds {MAX_UPLOAD_BYTES} bytes")
    try:
        return await start_run(file.filename or "", content, run_id)
    except UnsupportedDocument as exc:
        raise HTTPException(422, str(exc)) from exc
    except RunIdTaken as exc:
        raise HTTPException(409, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    except IngestError as exc:
        raise HTTPException(500, str(exc)) from exc