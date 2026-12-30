from fastapi import APIRouter, HTTPException, UploadFile

from app.pipeline.ingest import IngestError, UnsupportedDocument, start_run

router = APIRouter(tags=["documents"])


@router.post("/api/documents")
async def upload_document(file: UploadFile) -> dict:
    content = await file.read()
    try:
        return await start_run(file.filename or "", content)
    except UnsupportedDocument as exc:
        raise HTTPException(422, str(exc)) from exc
    except IngestError as exc:
        raise HTTPException(500, str(exc)) from exc