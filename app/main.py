import os
import mimetypes
import uuid
from pathlib import Path
from typing import Optional

from fastapi import FastAPI, UploadFile, File, BackgroundTasks, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, FileResponse
from fastapi import status

from .models import DocumentStatus, DocumentUploadResponse, DocumentWords, DocumentTokens, DocumentAskRequest, DocumentAskResponse
from .storage import db, init_db, insert_document_record, list_documents, update_document_after_processing, get_document_meta, update_last_read_page, delete_document_record, load_tokens_cache, update_progress
from .processing import process_pdf
from .processing import extract_pages
import re
import unicodedata


BASE_DIR = Path(__file__).resolve().parent.parent
UPLOADS_DIR = BASE_DIR / "uploads"
UPLOADS_DIR.mkdir(parents=True, exist_ok=True)


app = FastAPI(title="Leitor Rápido PDF API", version="0.1.0")

_ABSTENTION = "não encontrei evidência no documento"
_WORD_RE = re.compile(r"[\w]+", re.UNICODE)
_STOPWORDS = {
    "a", "ao", "aos", "as", "at", "be", "been", "by", "com", "como", "da", "das", "de", "do", "dos",
    "e", "em", "entre", "é", "foi", "from", "has", "have", "how", "identify", "in", "is", "it", "me",
    "many", "na", "nas", "name", "no", "nos", "o", "of", "on", "or", "os", "ou", "para", "por", "que",
    "participate", "se", "sem", "seen", "tell", "the", "this", "that", "to", "um", "uma", "was", "were", "what", "when",
    "where", "which", "who", "why", "with",
}


def _terms(text: str) -> set[str]:
    normalized = unicodedata.normalize("NFKD", text.casefold())
    normalized = "".join(ch for ch in normalized if not unicodedata.combining(ch))
    terms = set()
    for term in _WORD_RE.findall(normalized):
        if len(term) > 4 and term.endswith("s") and not term.endswith(("ss", "us", "is")):
            term = term[:-1]
        if len(term) > 1 and term not in _STOPWORDS:
            terms.add(term)
    return terms


def _find_evidence(question: str, pages: list[str]) -> tuple[int, str] | None:
    query_terms = _terms(question)
    if not query_terms:
        return None
    best: tuple[int, int, str] | None = None
    for page_number, text in enumerate(pages, start=1):
        for sentence in re.split(r"(?<=[.!?])\s+|\\n+", text.strip()):
            sentence = " ".join(sentence.split())
            sentence_terms = _terms(sentence)
            overlap = len(query_terms & sentence_terms)
            # One coincident word is weak evidence (e.g. "launch city" vs
            # "launch window"). Require support for more than half of the
            # content terms, while allowing precise one-term queries.
            if overlap / len(query_terms) > 0.5:
                candidate = (overlap, -page_number, sentence)
                if best is None or candidate[:2] > best[:2]:
                    best = candidate
    if best is None:
        return None
    return -best[1], best[2][:500]


def _is_summary_intent(question: str) -> bool:
    normalized = " ".join(_terms(question))
    # Detecta as formas comuns, incluindo "oq", após normalização de acentos.
    return any(phrase in question.casefold() for phrase in (
        "sobre oq é o documento", "sobre o que é o documento",
        "qual o assunto do documento", "qual é o assunto do documento",
    )) or ("documento" in _terms(question) and bool(_terms(question) & {"assunto", "resumo", "sobre"}))


def _http_error(status_code: int, code: str) -> HTTPException:
    return HTTPException(status_code=status_code, detail=code)


def _safe_upload_path(document_id: str, file_path: str | None) -> Path | None:
    if not file_path:
        return None
    try:
        candidate = Path(file_path).resolve(strict=True)
        root = UPLOADS_DIR.resolve(strict=True)
        candidate.relative_to(root)
    except (OSError, ValueError):
        return None
    if candidate.stem != document_id or not candidate.is_file():
        return None
    return candidate


def _rehydrate_document(document_id: str) -> dict | None:
    """Carrega apenas o metadado e arquivo associados ao ID solicitado."""
    meta = get_document_meta(document_id)
    if not meta:
        return None
    safe_path = _safe_upload_path(document_id, meta.get("file_path"))
    entry = {"status": meta.get("status", "processing"), "file_path": str(safe_path) if safe_path else None,
             "page_count": meta.get("page_count", 0), "words": []}
    cached = load_tokens_cache(document_id)
    if cached is not None:
        entry.update(tokens=cached.get("tokens", []), token_pages=cached.get("pages", []),
                     token_weights=cached.get("weights", []), page_count=cached.get("page_count", entry["page_count"]))
    if entry["status"] == "completed" and safe_path is not None and safe_path.suffix.lower() == ".pdf":
        try:
            # Reprocessa o PDF vinculado ao mesmo ID para reconstruir words e texto por página.
            process_pdf(document_id, str(safe_path))
            return db.get(document_id)
        except Exception:
            pass
    db[document_id] = entry
    return entry

# CORS para permitir acesso local e via IP de rede
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:5173",
        "http://127.0.0.1:5173",
        "http://localhost:3000",
        "http://127.0.0.1:3000",
    ],
    allow_origin_regex=r"^http://(localhost|127\.0\.0\.1|10\.[0-9.]+|192\.168\.[0-9.]+|172\.(1[6-9]|2[0-9]|3[0-1])\.[0-9.]+):\d+$",
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*", "Range"],
    expose_headers=["Accept-Ranges", "Content-Length", "Content-Range"],
)


@app.get("/health")
def health() -> JSONResponse:
    return JSONResponse({"status": "ok"})


@app.post("/documents/{document_id}/ask", response_model=DocumentAskResponse)
def ask_document(document_id: str, payload: DocumentAskRequest):
    """Busca lexicalmente somente no PDF identificado e já enviado ao serviço."""
    entry = db.get(document_id)
    if entry is None:
        entry = _rehydrate_document(document_id)
    if entry is None:
        raise _http_error(404, "document_not_found")
    if entry.get("status") != "completed":
        raise _http_error(422, "document_not_found")
    meta = get_document_meta(document_id)
    file_path = entry.get("file_path") or (meta or {}).get("file_path")
    safe_path = _safe_upload_path(document_id, file_path)
    if safe_path is None:
        raise _http_error(404, "document_not_found")
    if safe_path.suffix.lower() != ".pdf":
        raise _http_error(415, "unsupported_format")
    try:
        pages = entry.get("page_texts")
        if pages is None:
            pages = extract_pages(str(safe_path))
            entry["page_texts"] = pages
    except Exception:
        raise _http_error(422, "extraction_failed")
    if not any(text.strip() for text in pages):
        raise _http_error(422, "pdf_without_text")
    if _is_summary_intent(payload.question):
        first = next(((n, text) for n, text in enumerate(pages, start=1) if text.strip()), None)
        if first is None:
            return DocumentAskResponse(document_id=document_id, found=False, answer=_ABSTENTION, citation=None)
        page, text = first
        sentences = [" ".join(s.split()) for s in re.split(r"(?<=[.!?])\s+|\n+", text.strip()) if s.strip()]
        excerpt = (sentences[0] if sentences else " ".join(text.split()))[:500]
        return DocumentAskResponse(document_id=document_id, found=True, answer=excerpt, citation={"page": page, "excerpt": excerpt})
    evidence = _find_evidence(payload.question, pages)
    if evidence is None:
        return DocumentAskResponse(document_id=document_id, found=False, answer=_ABSTENTION, citation=None)
    page, excerpt = evidence
    return DocumentAskResponse(
        document_id=document_id,
        found=True,
        answer=excerpt,
        citation={"page": page, "excerpt": excerpt},
    )


@app.on_event("startup")
def on_startup() -> None:
    init_db()


@app.post("/documents", response_model=DocumentUploadResponse, status_code=202)
async def upload_document(
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
):
    allowed = {"application/pdf", "text/plain", "text/markdown", "application/epub+zip"}
    if file.content_type not in allowed:
        raise HTTPException(status_code=400, detail="Formato não suportado")

    document_id = str(uuid.uuid4())
    # Determina extensão correta
    from pathlib import Path as _Path
    original_suffix = _Path(file.filename or "").suffix.lower()
    mime_to_ext = {
        "application/pdf": ".pdf",
        "text/plain": ".txt",
        "text/markdown": ".md",
        "application/epub+zip": ".epub",
    }
    ext = original_suffix if original_suffix in {".pdf", ".txt", ".md", ".epub"} else mime_to_ext.get(file.content_type, ".bin")
    dest_path = UPLOADS_DIR / f"{document_id}{ext}"

    content = await file.read()
    with open(dest_path, "wb") as f:
        f.write(content)

    db[document_id] = {"status": "processing", "words": []}
    insert_document_record(document_id, file.filename, str(dest_path), file.content_type, status="processing")

    background_tasks.add_task(process_pdf, document_id, str(dest_path))

    return DocumentUploadResponse(document_id=document_id, status="processing")


@app.get("/documents")
def list_all_documents():
    return list_documents()


@app.get("/documents/{document_id}/status", response_model=DocumentStatus)
def get_document_status(document_id: str):
    if document_id not in db:
        # Pode ter reiniciado o servidor; tenta pegar do meta e indicar status
        meta = get_document_meta(document_id)
        if not meta:
            raise HTTPException(status_code=404, detail="Documento não encontrado")
        status = meta.get("status", "processing")
        # Caso completed mas tokens não estejam em memória, força word_count 0
        return DocumentStatus(status=status, word_count=0)
    entry = db[document_id]
    words = entry.get("words") or []
    status = entry.get("status", "processing")
    word_count = len(words) if status == "completed" else 0
    return DocumentStatus(status=status, word_count=word_count)


@app.get("/documents/{document_id}/words", response_model=DocumentWords)
def get_document_words(document_id: str):
    if document_id not in db:
        if _rehydrate_document(document_id) is None:
            raise HTTPException(status_code=404, detail="Documento não encontrado")
    entry = db[document_id]
    status = entry.get("status", "processing")
    if status != "completed":
        raise HTTPException(status_code=422, detail="Documento ainda não processado")
    words = entry.get("words") or []
    return DocumentWords(words=words)


@app.get("/documents/{document_id}/tokens", response_model=DocumentTokens)
def get_document_tokens(document_id: str):
    if document_id not in db:
        if _rehydrate_document(document_id) is None:
            raise HTTPException(status_code=404, detail="Documento não encontrado")
    entry = db[document_id]
    status = entry.get("status", "processing")
    if status != "completed":
        raise HTTPException(status_code=422, detail="Documento ainda não processado")
    tokens = entry.get("tokens") or []
    token_pages = entry.get("token_pages") or [1] * len(tokens)
    token_weights = entry.get("token_weights") or [1] * len(tokens)
    page_count = entry.get("page_count", 0)
    return DocumentTokens(tokens=tokens, pages=token_pages, page_count=page_count, weights=token_weights)


@app.get("/documents/{document_id}/file")
def get_document_file(document_id: str):
    # Procurar em memória e depois em meta
    entry = db.get(document_id)
    file_path = entry.get("file_path") if entry else None
    if not file_path:
        meta = get_document_meta(document_id)
        if meta:
            file_path = meta.get("file_path")
    if not file_path or not os.path.exists(file_path):
        raise HTTPException(status_code=404, detail="Arquivo não disponível")
    # Determina o tipo MIME correto
    meta = get_document_meta(document_id)
    mime = (meta or {}).get("mime_type")
    if not mime:
        guessed, _ = mimetypes.guess_type(file_path)
        mime = guessed or "application/octet-stream"
    headers = {"Accept-Ranges": "bytes"}
    return FileResponse(file_path, media_type=mime, headers=headers)


@app.post("/documents/{document_id}/progress")
def set_last_read_page(document_id: str, page: int, token_index: int | None = None):
    meta = get_document_meta(document_id)
    if not meta:
        raise HTTPException(status_code=404, detail="Documento não encontrado")
    if page < 1 or (meta.get("page_count") and page > meta.get("page_count")):
        raise HTTPException(status_code=400, detail="Página inválida")
    update_progress(document_id, last_read_page=page, last_token_index=token_index)
    return JSONResponse({"ok": True, "last_read_page": page, "last_token_index": token_index})


@app.delete("/documents/{document_id}")
def delete_document(document_id: str):
    meta = get_document_meta(document_id)
    if not meta:
        raise HTTPException(status_code=404, detail="Documento não encontrado")
    file_path = meta.get("file_path")
    # remove do armazenamento em memória
    if document_id in db:
        try:
            del db[document_id]
        except Exception:
            pass
    # remove do disco
    if file_path and os.path.exists(file_path):
        try:
            os.remove(file_path)
        except Exception:
            pass
    # remove do banco
    delete_document_record(document_id)
    return JSONResponse({"ok": True}, status_code=status.HTTP_200_OK)

if __name__ == "__main__":
    import uvicorn

    uvicorn.run("app.main:app", host="0.0.0.0", port=8000, reload=True)


