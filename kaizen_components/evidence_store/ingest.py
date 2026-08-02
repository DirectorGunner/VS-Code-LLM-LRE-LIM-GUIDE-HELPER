"""Bounded top-level function fragments for kaizen_components.evidence."""

from __future__ import annotations

from ..evidence_support import (
    KaizenDenied,
    MAX_PDF_BYTES,
    MAX_PDF_PAGES,
    MAX_TEXT_BYTES,
    _MAX_CHUNK_CHARS_FOR_WORD_BOUND,
    _MEDIA,
    _text_arg,
    file_sha256,
    html,
    math,
    new_id,
    now,
    path_in_repo,
    re,
    repo_relative,
    resolve_user_path,
    utc_text_hash,
    validate_record,
    validate_text_fields,
    write_tx,
)
from ..legacy_test_rows import product_row_flag
def _strip_html(raw: str) -> str:
    """Strip script/style then tags, unescape entities, collapse intra-line whitespace; lossy plain-text extraction."""
    no_scripts = re.sub(r"(?is)<(script|style)[^>]*>.*?</\1>", " ", raw)
    text = re.sub(r"(?s)<[^>]+>", " ", no_scripts)
    text = html.unescape(text)
    return re.sub(r"[ \t]+\n", "\n", re.sub(r"[ \t]{2,}", " ", text)).strip()
def _backend_unavailable(ext: str, package: str) -> KaizenDenied:
    """Builds DENIED_BACKEND_UNAVAILABLE for an absent optional doc backend (pypdf/python-docx/openpyxl)."""
    return KaizenDenied(
        "DENIED_BACKEND_UNAVAILABLE",
        {
            "ext": ext,
            "package": package,
            "required_action": f"install the opt-in doc backends: pip install -r requirements-docs.txt (provides {package})",
        },
        exit_code=2,
    )
def _extract_pdf(path: Path) -> tuple[str, str, str, float]:
    # Size gate first, BEFORE the pypdf import: it needs no optional dependency and
    # stops a hostile multi-GB file before any parsing work happens.
    """Document return tuple (text, backend, method, confidence) and the DENIED taxonomy (too-large/encrypted/too-many-pages/unreadable/no-text); size gate precedes pypdf import."""
    size = path.stat().st_size
    if size > MAX_PDF_BYTES:
        raise KaizenDenied(
            "DENIED_FILE_TOO_LARGE",
            {
                "path": str(path),
                "bytes": size,
                "max_bytes": MAX_PDF_BYTES,
                "required_action": "keep PDFs under the inline-ingestion size cap or pre-extract the text to .txt/.md",
            },
            exit_code=2,
        )
    try:
        import pypdf  # type: ignore
    except Exception as error:
        raise _backend_unavailable(".pdf", "pypdf") from error
    # pypdf reports malformed-PDF parser issues ("EOF marker not found", recovery notes, ...) via the
    # logging + warnings modules, which land on stderr -- which the CLI reserves for the --json
    # envelope. Contain the noise so machine-readable output stays clean.
    from ..quiet import quiet_stderr

    try:
        with quiet_stderr("pypdf"):
            reader = pypdf.PdfReader(str(path))
            if reader.is_encrypted:
                raise KaizenDenied(
                    "DENIED_PDF_ENCRYPTED",
                    {
                        "path": str(path),
                        "required_action": "decrypt or re-export the PDF without a password before ingesting",
                    },
                    exit_code=2,
                )
            pages = len(reader.pages)
            if pages > MAX_PDF_PAGES:
                raise KaizenDenied(
                    "DENIED_PDF_TOO_MANY_PAGES",
                    {
                        "path": str(path),
                        "pages": pages,
                        "max_pages": MAX_PDF_PAGES,
                        "required_action": "split the PDF or pre-extract the text to .txt/.md",
                    },
                    exit_code=2,
                )
            text = "\n\n".join(filter(None, (page.extract_text() or "" for page in reader.pages)))
    except KaizenDenied:
        raise
    except Exception as error:
        # Malformed PDFs surface as assorted pypdf/struct errors; keep them structured.
        raise KaizenDenied(
            "DENIED_PDF_UNREADABLE",
            {
                "path": str(path),
                "reason": str(error),
                "required_action": "repair the PDF or pre-extract the text to .txt/.md",
            },
            exit_code=2,
        ) from error
    if not text.strip():
        raise KaizenDenied(
            "DENIED_PDF_NO_TEXT",
            {
                "path": str(path),
                "required_action": "the PDF has no extractable text (likely scanned); OCR or pre-extract it externally",
            },
            exit_code=2,
        )
    return text, "pypdf", "pdftext", 0.8
def _extract_docx(path: Path) -> tuple[str, str, str, float]:
    try:
        import docx  # type: ignore
    except Exception as error:
        raise _backend_unavailable(".docx", "python-docx") from error
    from ..quiet import quiet_stderr

    with quiet_stderr("docx"):  # keep any python-docx warnings off the --json stderr
        document = docx.Document(str(path))
        text = "\n\n".join(p.text for p in document.paragraphs)
    return text, "python-docx", "native", 0.9
def _extract_xlsx(path: Path) -> tuple[str, str, str, float]:
    try:
        import openpyxl  # type: ignore
    except Exception as error:
        raise _backend_unavailable(".xlsx", "openpyxl") from error
    from ..quiet import quiet_stderr

    lines: list[str] = []
    # openpyxl emits UserWarnings ("Data Validation extension is not supported", ...) to stderr on many
    # real-world workbooks; keep them off the --json envelope.
    with quiet_stderr("openpyxl"):
        workbook = openpyxl.load_workbook(str(path), read_only=True, data_only=True)
        for sheet in workbook.worksheets:
            lines.append(f"# {sheet.title}")
            for row in sheet.iter_rows(values_only=True):
                cells = [str(c) for c in row if c is not None]
                if cells:
                    lines.append(", ".join(cells))
    return "\n".join(lines), "openpyxl", "native", 0.9
def _extract_text(path: Path) -> tuple[str, str, str, str, float]:
    """Return (text, media_type, backend, extraction_method, confidence)."""
    ext = path.suffix.lower()
    media = _MEDIA.get(ext, "application/octet-stream")
    if ext in {".txt", ".md", ".markdown", ".csv", ".html", ".htm"} and path.stat().st_size > MAX_TEXT_BYTES:
        raise KaizenDenied(
            "DENIED_FILE_TOO_LARGE",
            {
                "path": str(path),
                "bytes": path.stat().st_size,
                "max_bytes": MAX_TEXT_BYTES,
                "required_action": "split or pre-process the text file before ingesting it",
            },
            exit_code=2,
        )
    if ext in {".txt", ".md", ".markdown", ".csv"}:
        return path.read_text(encoding="utf-8-sig", errors="replace"), media, "native", "native", 1.0
    if ext in {".html", ".htm"}:
        return _strip_html(path.read_text(encoding="utf-8-sig", errors="replace")), media, "native", "native", 0.9
    if ext == ".pdf":
        text, backend, method, conf = _extract_pdf(path)
        return text, media, backend, method, conf
    if ext == ".docx":
        text, backend, method, conf = _extract_docx(path)
        return text, media, backend, method, conf
    if ext == ".xlsx":
        text, backend, method, conf = _extract_xlsx(path)
        return text, media, backend, method, conf
    raise KaizenDenied(
        "DENIED_UNSUPPORTED_MEDIA",
        {
            "ext": ext,
            "required_action": "supported natively: .txt .md .html .csv; .pdf/.docx/.xlsx via the optional doc backends (pip install -r requirements-docs.txt)",
        },
        exit_code=2,
    )
def _split_blocks(text: str) -> list[tuple[str, str]]:
    """Split into (block_type, block_text) on blank lines; markdown headings -> SectionHeader."""
    blocks: list[tuple[str, str]] = []
    for raw in re.split(r"\n\s*\n", text):
        chunk = raw.strip()
        if not chunk:
            continue
        block_type = "SectionHeader" if chunk.lstrip().startswith("#") else "Text"
        blocks.append((block_type, chunk))
    return blocks
def _heading_before(text: str, position: int) -> str:
    head = text[:position]
    matches = re.findall(r"(?m)^#{1,6}\s+(.+)$", head)
    return matches[-1].strip() if matches else ""
def _recursive_chunk(text: str, max_chars: int = 1024) -> list[tuple[str, int, int]]:
    """Deterministic char-window chunker that prefers paragraph/sentence breaks."""
    max_chars = min(max_chars, _MAX_CHUNK_CHARS_FOR_WORD_BOUND)
    chunks: list[tuple[str, int, int]] = []
    n = len(text)
    i = 0
    while i < n:
        end = min(i + max_chars, n)
        if end < n:
            window = text[i:end]
            cut = window.rfind("\n\n")
            if cut == -1:
                cut = window.rfind(". ")
            if cut > max_chars * 0.5:
                end = i + cut + 1
        raw = text[i:end]
        body = raw.strip()
        if body:
            # start/end bound the stored (stripped) text, not the raw window, so reopening
            # text[start:end] returns exactly the persisted chunk.
            start = i + (len(raw) - len(raw.lstrip()))
            chunks.append((body, start, start + len(body)))
        i = end
    return chunks
def _estimate_tokens(text: str) -> int:
    return max(1, len(text) // 4)
def _split_segments(text: str) -> list[tuple[str, int]]:
    """Paragraph-ish segments with their start offset in ``text`` (for semantic chunking)."""
    segments: list[tuple[str, int]] = []
    for match in re.finditer(r"[^\n].*?(?=\n\s*\n|\Z)", text, re.DOTALL):
        raw = match.group()
        seg = raw.strip()
        if seg:
            start = match.start() + (len(raw) - len(raw.lstrip()))
            segments.append((seg, start))
    return segments
def _cosine_distance(a: list[float], b: list[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    if na == 0.0 or nb == 0.0:
        return 1.0
    return 1.0 - dot / (na * nb)
def _semantic_chunk(
    segments: list[tuple[str, int]],
    embeddings: list[list[float]],
    *,
    max_chars: int = 1024,
    threshold: float = 0.35,
) -> list[tuple[str, int, int]]:
    """Merge consecutive segments into chunks, breaking where the adjacent-segment embedding
    distance exceeds ``threshold`` or the running chunk would exceed ``max_chars``."""
    chunks: list[tuple[str, int, int]] = []
    cur_text = ""
    cur_start: int | None = None
    cur_end: int | None = None
    max_chars = min(max_chars, _MAX_CHUNK_CHARS_FOR_WORD_BOUND)
    for index, (seg, start) in enumerate(segments):
        if cur_start is None:
            cur_text, cur_start, cur_end = seg, start, start + len(seg)
            continue
        boundary = _cosine_distance(embeddings[index - 1], embeddings[index]) > threshold
        too_big = len(cur_text) + len(seg) + 2 > max_chars
        if boundary or too_big:
            chunks.append((cur_text, cur_start, cur_end or cur_start + len(cur_text)))
            cur_text, cur_start, cur_end = seg, start, start + len(seg)
        else:
            cur_text = cur_text + "\n\n" + seg
            cur_end = start + len(seg)
    if cur_start is not None:
        chunks.append((cur_text, cur_start, cur_end or cur_start + len(cur_text)))
    return chunks
def ingest_file(args: Any) -> dict[str, Any]:
    """E1 entry: resolve/gate path, extract text, one-tx write of source_lock + evidence_document + evidence_blocks; external ingests store sanitized `external:<basename>` origin; OK envelope shape."""
    is_test = product_row_flag(args)
    allow_external = bool(getattr(args, "allow_external", False))
    path = resolve_user_path(
        getattr(args, "path", None),
        require_file=True,
        repo_only=not allow_external,
        allow_external_hint=not allow_external,
    )

    text, media_type, backend, extraction_method, confidence = _extract_text(path)
    sha = file_sha256(path)
    # External ingests store a sanitized origin (basename + content hash), never an
    # absolute machine path: text fields are redaction-gated, so the path column and
    # the derived summary must honor the same private-by-default rule.
    rel = repo_relative(path) if path_in_repo(path) else f"external:{path.name}"
    blocks = _split_blocks(text)

    summary = _text_arg(args, "summary", f"Ingested {rel} ({len(blocks)} blocks).")
    validate_text_fields({"summary": summary, "body": ""})

    source_id = getattr(args, "source_id", None) or path.name
    authority_tier = getattr(args, "authority_tier", None) or "implementation"
    validate_record(
        "source_lock",
        {
            "source_id": source_id,
            "authority_tier": authority_tier,
            "url_or_repository": rel,
            "content_hash": sha,
            "summary": summary,
        },
    )
    document_id = new_id("ed")
    source_lock_id = new_id("s")
    created = now()
    doc_hash = utc_text_hash({"id": document_id, "ref": rel, "sha256": sha, "blocks": len(blocks)})

    doc_payload = {
        "source_lock_id": source_lock_id,
        "task_id": getattr(args, "task_id", None),
        "origin_kind": "file",
        "origin_ref": rel,
        "media_type": media_type,
        "backend": backend,
        "extraction_method": extraction_method,
        "extraction_confidence": confidence,
        "block_count": len(blocks),
        "chunk_count": 0,
        "summary": summary,
    }
    validate_record("evidence_document", {k: v for k, v in doc_payload.items() if v is not None})

    def op(conn: Any, _attempt: int) -> None:
        conn.execute(
            "INSERT INTO source_locks "
            "(id, created_at, source_id, authority_tier, url_or_repository, version_or_commit, retrieved_at, "
            "content_hash, license, supersedes, summary, body, is_test) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                source_lock_id,
                created,
                source_id,
                authority_tier,
                rel,
                getattr(args, "version_or_commit", None),
                created,
                sha,
                getattr(args, "license", None),
                getattr(args, "supersedes", None),
                summary,
                "",
                is_test,
            ),
        )
        conn.execute(
            "INSERT INTO evidence_documents "
            "(id, created_at, source_lock_id, task_id, origin_kind, origin_ref, media_type, backend, "
            "backend_version, extraction_method, extraction_confidence, block_count, chunk_count, summary, body, content_hash, is_test) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                document_id,
                created,
                source_lock_id,
                getattr(args, "task_id", None),
                "file",
                rel,
                media_type,
                backend,
                None,
                extraction_method,
                confidence,
                len(blocks),
                0,
                summary,
                "",
                doc_hash,
                is_test,
            ),
        )
        for index, (block_type, block_text) in enumerate(blocks):
            block_id = new_id("eb")
            block_hash = utc_text_hash({"id": block_id, "text": block_text})
            conn.execute(
                "INSERT INTO evidence_blocks "
                "(id, created_at, document_id, block_index, block_type, page_no, bbox_json, section_path, "
                "text, image_ref, extraction_method, confidence, content_hash) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    block_id,
                    created,
                    document_id,
                    index,
                    block_type,
                    None,
                    None,
                    None,
                    block_text,
                    None,
                    extraction_method,
                    confidence,
                    block_hash,
                ),
            )

    write_tx(op)
    return {
        "status": "OK",
        "id": document_id,
        "source_lock_id": source_lock_id,
        "origin_ref": rel,
        "sha256": sha,
        "backend": backend,
        "extraction_confidence": confidence,
        "block_count": len(blocks),
    }
