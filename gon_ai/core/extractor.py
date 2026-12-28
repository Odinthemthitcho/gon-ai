"""ContentExtractor — Đọc hiểu an toàn nội dung thực tế mọi định dạng tài liệu (KHÔNG thực thi mã/macro)."""

from __future__ import annotations

from dataclasses import dataclass, field
import hashlib
import io
import json
import os
from pathlib import Path
import re
import tarfile
import zipfile

from gon_ai.config.logging_setup import get_logger
from gon_ai.core.ocr_engine import OCREngine

log = get_logger("extractor")

_TEXT_EXTS = {
    ".txt", ".md", ".markdown", ".csv", ".tsv", ".json", ".yaml", ".yml",
    ".toml", ".xml", ".ini", ".cfg", ".conf", ".env", ".tex", ".bib", ".rtf",
    ".py", ".pyw", ".js", ".mjs", ".cjs", ".ts", ".tsx", ".jsx", ".java",
    ".kt", ".cs", ".cpp", ".cc", ".cxx", ".c", ".h", ".hpp", ".go", ".rs",
    ".dart", ".swift", ".php", ".rb", ".sql", ".sh", ".ps1", ".bat", ".cmd",
    ".html", ".htm", ".css", ".scss", ".less", ".vue", ".svelte", ".r", ".m",
    ".vhd", ".v", ".log", ".ipynb",
}

_IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".tif", ".tiff", ".gif"}
_LTSPICE_EXTS = {".asc", ".asy", ".plt", ".cir", ".net", ".sub", ".lib"}
_CAD_TEXT_EXTS = {".dxf", ".step", ".stp", ".iges", ".igs", ".kicad_sch", ".kicad_pcb", ".kicad_pro", ".stl", ".obj"}
_AUDIO_VIDEO_EXTS = {
    ".mp3", ".wav", ".flac", ".aac", ".ogg", ".opus", ".m4a", ".wma",
    ".mp4", ".mkv", ".avi", ".mov", ".wmv", ".webm", ".m4v",
}
_ARCHIVE_EXTS = {".zip", ".7z", ".rar", ".tar", ".gz", ".tgz", ".bz2", ".xz"}


@dataclass
class ExtractedContent:
    text: str = ""
    ocr_used: bool = False
    metadata: dict = field(default_factory=dict)
    perceptual_hash: str = ""
    content_hash: str = ""
    status: str = "ok"  # ok, partial, skipped_large, unsupported, error
    error: str = ""


def compute_image_dhash(pil_img, hash_size: int = 8) -> str:
    """Tính perceptual difference hash (dHash 64-bit) siêu nhanh bằng BILINEAR."""
    from PIL import Image
    gray = pil_img.convert("L").resize((hash_size + 1, hash_size), Image.Resampling.BILINEAR)
    pixels = list(gray.get_flattened_data()) if hasattr(gray, "get_flattened_data") else list(gray.getdata())
    bits = []
    for row in range(hash_size):
        row_start = row * (hash_size + 1)
        for col in range(hash_size):
            bits.append(1 if pixels[row_start + col] > pixels[row_start + col + 1] else 0)
    val = 0
    for bit in bits:
        val = (val << 1) | bit
    return f"{val:016x}"


def _read_text_safe(path: Path, max_bytes: int = 250_000) -> str:
    with open(path, "rb") as f:
        raw = f.read(max_bytes)
    for enc in ("utf-8-sig", "utf-8", "utf-16", "cp1258", "cp1252", "latin-1"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", errors="ignore")


class ContentExtractor:
    """Trích xuất văn bản & siêu dữ liệu thực tế cho PDF, Office, Ảnh+OCR, Code, CAD, LTspice, Media, Archive.

    An toàn tuyệt đối:
    - Chỉ đọc thụ động dạng dữ liệu (passive parsing), KHÔNG BAO GIỜ thực thi mã nguồn, macro,
      file thực thi (.exe/.msi/.bat/.ps1) hay chỉ dẫn nhúng trong tài liệu.
    - Giới hạn kích thước đọc vào RAM để đảm bảo ổn định với file lớn.
    """

    def __init__(self, ocr: OCREngine | None = None, max_file_mb: int = 25) -> None:
        self.ocr = ocr or OCREngine(enabled=True)
        self.max_file_bytes = max_file_mb * 1024 * 1024

    def extract(self, file_path: str | Path, *, run_ocr: bool = True, fast_mode: bool = False) -> ExtractedContent:
        p = Path(file_path)
        if not p.is_file():
            return ExtractedContent(status="error", error="Tệp không tồn tại.")

        ext = p.suffix.lower()
        try:
            size = p.stat().st_size
        except OSError as exc:
            return ExtractedContent(status="error", error=str(exc))

        if size == 0:
            return ExtractedContent(text="", metadata={"size_bytes": 0, "empty_file": True}, status="ok")

        # File thực thi / bộ cài đặt: tuyệt đối không thực thi, chỉ lấy metadata cơ bản
        if ext in (".exe", ".msi", ".msix", ".dll", ".sys", ".com", ".scr"):
            return self._extract_binary_metadata(p, size)

        try:
            if ext == ".pdf":
                res = self._extract_pdf(p, run_ocr=(run_ocr and not fast_mode), max_pages_cap=(8 if fast_mode else 40))
            elif ext == ".docx":
                res = self._extract_docx(p)
            elif ext == ".xlsx":
                res = self._extract_xlsx(p)
            elif ext == ".pptx":
                res = self._extract_pptx(p)
            elif ext in _IMAGE_EXTS:
                res = self._extract_image(p, run_ocr=(run_ocr and not fast_mode), size_bytes=size, fast_mode=fast_mode)
            elif ext in _LTSPICE_EXTS:
                res = self._extract_ltspice(p)
            elif ext in _CAD_TEXT_EXTS:
                res = self._extract_cad(p)
            elif ext in _ARCHIVE_EXTS:
                res = self._extract_archive(p, fast_mode=fast_mode, size_bytes=size)
            elif ext in _AUDIO_VIDEO_EXTS:
                res = self._extract_media(p)
            elif ext in _TEXT_EXTS:
                read_cap = 32_768 if fast_mode else 250_000
                if size > self.max_file_bytes:
                    txt = _read_text_safe(p, max_bytes=read_cap)
                    res = ExtractedContent(text=txt, metadata={"truncated": True, "size_bytes": size}, status="partial")
                else:
                    res = self._extract_text_or_code(p, ext, max_bytes=read_cap)
            else:
                res = ExtractedContent(
                    metadata={"extension": ext, "size_bytes": size},
                    status="unsupported",
                )
        except Exception as exc:
            log.debug("Extract error for %s: %s", p, exc)
            res = ExtractedContent(status="error", error=str(exc))

        if res.text:
            res.text = res.text[: (40_000 if fast_mode else 150_000)]
            res.content_hash = hashlib.sha256(res.text.encode("utf-8", errors="ignore")).hexdigest()[:32]
        return res

    def _extract_binary_metadata(self, p: Path, size: int) -> ExtractedContent:
        meta = {"extension": p.suffix.lower(), "size_bytes": size, "executable_not_run": True}
        return ExtractedContent(
            text=f"Tệp ứng dụng/cài đặt: {p.stem}",
            metadata=meta,
            status="ok",
        )

    def _extract_text_or_code(self, p: Path, ext: str, *, max_bytes: int = 250_000) -> ExtractedContent:
        txt = _read_text_safe(p, max_bytes=max_bytes)
        meta: dict = {"lines": txt.count("\n") + 1, "extension": ext}
        if ext == ".ipynb":
            try:
                nb = json.loads(txt)
                parts = []
                for cell in nb.get("cells", [])[:60]:
                    src = "".join(cell.get("source", []))
                    if src.strip():
                        parts.append(src)
                txt = "\n\n".join(parts)
                meta["notebook_cells"] = len(nb.get("cells", []))
            except Exception:
                pass
        return ExtractedContent(text=txt, metadata=meta, status="ok")

    def _extract_docx(self, p: Path) -> ExtractedContent:
        from docx import Document
        doc = Document(str(p))
        parts: list[str] = []
        headings: list[str] = []
        for para in doc.paragraphs:
            t = para.text.strip()
            if not t:
                continue
            parts.append(t)
            style_name = (para.style.name or "").lower() if para.style else ""
            if "heading" in style_name or "title" in style_name:
                headings.append(t)

        for table in doc.tables[:25]:
            for row in table.rows[:40]:
                cells = [c.text.strip().replace("\n", " ") for c in row.cells if c.text.strip()]
                if cells:
                    parts.append(" | ".join(cells))

        props = doc.core_properties
        meta = {
            "title": (props.title or "").strip(),
            "author": (props.author or "").strip(),
            "subject": (props.subject or "").strip(),
            "keywords": (props.keywords or "").strip(),
            "paragraphs": len(doc.paragraphs),
            "tables": len(doc.tables),
            "headings": headings[:8],
        }
        return ExtractedContent(text="\n".join(parts), metadata=meta, status="ok")

    def _extract_xlsx(self, p: Path) -> ExtractedContent:
        import openpyxl
        wb = openpyxl.load_workbook(str(p), read_only=True, data_only=True)
        parts: list[str] = []
        sheet_names = list(wb.sheetnames)
        try:
            for sname in sheet_names[:15]:
                ws = wb[sname]
                parts.append(f"[Sheet: {sname}]")
                row_count = 0
                for row in ws.iter_rows(values_only=True):
                    vals = [str(v).strip() for v in row[:20] if v is not None and str(v).strip()]
                    if vals:
                        parts.append(" | ".join(vals))
                    row_count += 1
                    if row_count >= 120:
                        break
        finally:
            wb.close()
        meta = {"sheets": sheet_names, "sheet_count": len(sheet_names)}
        return ExtractedContent(text="\n".join(parts), metadata=meta, status="ok")

    def _extract_pptx(self, p: Path) -> ExtractedContent:
        from pptx import Presentation
        prs = Presentation(str(p))
        parts: list[str] = []
        slide_titles: list[str] = []
        for idx, slide in enumerate(prs.slides, start=1):
            slide_texts: list[str] = []
            if slide.shapes.title and slide.shapes.title.text.strip():
                t = slide.shapes.title.text.strip()
                slide_titles.append(t)
                slide_texts.append(t)
            for shape in slide.shapes:
                if shape.has_text_frame:
                    txt = shape.text_frame.text.strip()
                    if txt and txt not in slide_texts:
                        slide_texts.append(txt)
                if shape.has_table:
                    for row in shape.table.rows[:20]:
                        cells = [c.text.strip() for c in row.cells if c.text.strip()]
                        if cells:
                            slide_texts.append(" | ".join(cells))
            if slide.has_notes_slide and slide.notes_slide.notes_text_frame:
                note = slide.notes_slide.notes_text_frame.text.strip()
                if note:
                    slide_texts.append(f"Ghi chú: {note}")
            if slide_texts:
                parts.append(f"[Slide {idx}] " + "\n".join(slide_texts))

        props = prs.core_properties
        meta = {
            "slides": len(prs.slides),
            "title": (props.title or (slide_titles[0] if slide_titles else "")).strip(),
            "author": (props.author or "").strip(),
            "slide_titles": slide_titles[:10],
        }
        return ExtractedContent(text="\n\n".join(parts), metadata=meta, status="ok")

    def _extract_pdf(self, p: Path, *, run_ocr: bool = True, max_pages_cap: int = 40) -> ExtractedContent:
        import pymupdf
        from PIL import Image

        parts: list[str] = []
        ocr_used = False
        ocr_pages = 0
        with pymupdf.open(str(p)) as doc:
            page_count = len(doc)
            raw_meta = doc.metadata or {}
            max_pages = min(page_count, max_pages_cap)
            for idx in range(max_pages):
                page = doc[idx]
                txt = (page.get_text("text") or "").strip()
                if len(txt) < 25 and run_ocr and ocr_pages < 5 and self.ocr.is_available():
                    # Trang có vẻ là PDF scan ảnh -> render 150 DPI rồi chạy OCR cục bộ
                    try:
                        pix = page.get_pixmap(dpi=150)
                        img = Image.open(io.BytesIO(pix.tobytes("png")))
                        ocr_txt, used = self.ocr.extract_text_from_pil_image(img)
                        if used and ocr_txt:
                            txt = ocr_txt
                            ocr_used = True
                            ocr_pages += 1
                    except Exception as exc:
                        log.debug("PDF page OCR failed (%s p.%d): %s", p.name, idx + 1, exc)
                if txt:
                    parts.append(txt)

            meta = {
                "pages": page_count,
                "title": (raw_meta.get("title") or "").strip(),
                "author": (raw_meta.get("author") or "").strip(),
                "subject": (raw_meta.get("subject") or "").strip(),
                "keywords": (raw_meta.get("keywords") or "").strip(),
                "ocr_pages": ocr_pages,
                "is_scanned_pdf": ocr_pages > 0,
            }
        return ExtractedContent(text="\n\n".join(parts), ocr_used=ocr_used, metadata=meta, status="ok")

    def _extract_image(self, p: Path, *, run_ocr: bool = True, size_bytes: int = 0, fast_mode: bool = False) -> ExtractedContent:
        from PIL import ExifTags, Image

        meta: dict = {}
        dhash = ""
        is_tiny_icon = 0 < size_bytes < 6144
        with Image.open(p) as img:
            meta["width"] = img.width
            meta["height"] = img.height
            meta["format"] = img.format or p.suffix.upper().lstrip(".")
            meta["mode"] = img.mode
            if img.width < 80 and img.height < 80:
                is_tiny_icon = True
            if not (fast_mode and is_tiny_icon):
                try:
                    dhash = compute_image_dhash(img)
                except Exception:
                    dhash = ""
            if not is_tiny_icon:
                try:
                    exif = img.getexif()
                    if exif:
                        for tag_id, val in exif.items():
                            tag_name = ExifTags.TAGS.get(tag_id, str(tag_id))
                            if tag_name in ("DateTime", "DateTimeOriginal", "Make", "Model", "Software"):
                                meta[tag_name] = str(val)[:120]
                except Exception:
                    pass

        ocr_text = ""
        ocr_used = False
        if run_ocr and not is_tiny_icon and self.ocr.is_available():
            ocr_text, ocr_used = self.ocr.extract_text_from_image_path(p)

        return ExtractedContent(
            text=ocr_text,
            ocr_used=ocr_used,
            metadata=meta,
            perceptual_hash=dhash,
            status="ok",
        )

    def _extract_ltspice(self, p: Path) -> ExtractedContent:
        """Phân tích mạch LTspice (.asc, .asy, .plt, .cir, .net) trích linh kiện & lệnh mô phỏng."""
        raw = _read_text_safe(p, max_bytes=180_000)
        symbols: set[str] = set()
        values: list[str] = []
        directives: list[str] = []
        notes: list[str] = []

        for line in raw.splitlines():
            s = line.strip()
            if s.startswith("SYMBOL "):
                parts = s.split()
                if len(parts) >= 2:
                    symbols.add(parts[1])
            elif s.startswith("SYMATTR Value "):
                values.append(s[len("SYMATTR Value "):].strip())
            elif s.startswith("TEXT "):
                m = re.search(r"([!;].+)$", s)
                if m:
                    body = m.group(1)
                    if body.startswith("!"):
                        directives.append(body[1:].strip())
                    else:
                        notes.append(body[1:].strip())
            elif s.startswith(".") and any(
                s.lower().startswith(d) for d in (".tran", ".ac", ".dc", ".step", ".param", ".model", ".meas")
            ):
                directives.append(s)

        summary_lines = [
            f"Mạch mô phỏng LTspice: {p.stem}",
            f"Linh kiện: {', '.join(sorted(symbols)[:30])}" if symbols else "",
            f"Thông số giá trị: {', '.join(values[:30])}" if values else "",
            f"Lệnh mô phỏng SPICE: {'; '.join(directives[:15])}" if directives else "",
            f"Ghi chú sơ đồ: {'; '.join(notes[:15])}" if notes else "",
        ]
        meta = {
            "tool": "LTspice",
            "components": sorted(symbols)[:40],
            "values": values[:40],
            "directives": directives[:20],
        }
        return ExtractedContent(
            text="\n".join(line for line in summary_lines if line),
            metadata=meta,
            status="ok",
        )

    def _extract_cad(self, p: Path) -> ExtractedContent:
        """Đọc siêu dữ liệu và mô tả sơ bộ từ file thiết kế kỹ thuật (DXF, STEP, KiCad, STL, OBJ)."""
        ext = p.suffix.lower()
        raw = _read_text_safe(p, max_bytes=120_000)
        meta: dict = {"cad_format": ext.lstrip(".").upper()}
        summary = [f"Tệp thiết kế kỹ thuật ({ext.upper()}): {p.stem}"]

        if ext in (".step", ".stp"):
            m_desc = re.findall(r"FILE_DESCRIPTION\s*\(([^)]+)\)", raw, flags=re.IGNORECASE)
            m_name = re.findall(r"FILE_NAME\s*\(([^)]+)\)", raw, flags=re.IGNORECASE)
            if m_desc:
                summary.append("Mô tả STEP: " + m_desc[0][:200])
            if m_name:
                summary.append("Thông tin STEP: " + m_name[0][:200])
        elif ext in (".kicad_sch", ".kicad_pcb", ".kicad_pro"):
            refs = re.findall(r'\(property\s+"(?:Reference|Value|Footprint)"\s+"([^"]+)"', raw)
            if refs:
                summary.append("Linh kiện KiCad: " + ", ".join(list(dict.fromkeys(refs))[:40]))
            meta["kicad_symbols"] = len(refs)
        elif ext == ".dxf":
            layers = re.findall(r"\n\s*8\n([^\n]+)", raw)
            uniq_layers = list(dict.fromkeys(l.strip() for l in layers if l.strip()))[:25]
            if uniq_layers:
                summary.append("Các lớp DXF: " + ", ".join(uniq_layers))
                meta["layers"] = uniq_layers
        elif ext == ".stl":
            first_line = raw.splitlines()[0].strip() if raw else ""
            if first_line.lower().startswith("solid"):
                summary.append(f"Mô hình 3D STL ASCII: {first_line}")
            else:
                summary.append("Mô hình 3D STL Binary")

        return ExtractedContent(text="\n".join(summary), metadata=meta, status="ok")

    def _extract_archive(self, p: Path, *, fast_mode: bool = False, size_bytes: int = 0) -> ExtractedContent:
        """Liệt kê nội dung bên trong file ZIP, 7Z, RAR, TAR mà KHÔNG giải nén ra đĩa."""
        ext = p.suffix.lower()
        entries: list[str] = []
        total_uncompressed = 0
        meta: dict = {"archive_type": ext.lstrip(".")}

        # Ở chế độ quét nhanh lô lớn: không đọc giải nén tuần tự các tệp tar.gz/7z > 25 MB để tránh nghẽn đĩa
        if fast_mode and ext != ".zip" and size_bytes > 25 * 1024 * 1024:
            meta["skipped_large_stream"] = True
            return ExtractedContent(text=f"Tệp nén lớn {p.name}", metadata=meta, status="partial")

        if ext == ".zip":
            with zipfile.ZipFile(p, "r") as zf:
                infos = zf.infolist()
                meta["entry_count"] = len(infos)
                for info in infos[:150]:
                    entries.append(info.filename)
                    total_uncompressed += info.file_size
        elif ext == ".7z":
            import py7zr
            with py7zr.SevenZipFile(p, mode="r") as zf:
                names = zf.getnames()
                meta["entry_count"] = len(names)
                entries.extend(names[:150])
        elif ext == ".rar":
            try:
                import rarfile
                with rarfile.RarFile(p, "r") as rf:
                    infos = rf.infolist()
                    meta["entry_count"] = len(infos)
                    for info in infos[:150]:
                        entries.append(info.filename)
                        total_uncompressed += getattr(info, "file_size", 0)
            except Exception as exc:
                meta["note"] = f"Không có trình giải mã UnRAR ngoài; chỉ đọc tiêu đề ({exc})"
        else:
            with tarfile.open(p, "r:*") as tf:
                members = tf.getmembers()
                meta["entry_count"] = len(members)
                for m in members[:150]:
                    entries.append(m.name)
                    total_uncompressed += m.size

        meta["total_uncompressed_bytes"] = total_uncompressed
        meta["sample_entries"] = entries[:40]
        text = f"Tệp nén {p.name} chứa {meta.get('entry_count', len(entries))} mục:\n" + "\n".join(entries[:80])
        return ExtractedContent(text=text, metadata=meta, status="ok")

    def _extract_media(self, p: Path) -> ExtractedContent:
        """Trích xuất metadata âm thanh & video bằng mutagen (thời lượng, bitrate, tag nghệ sĩ/tiêu đề)."""
        meta: dict = {"media_ext": p.suffix.lower()}
        parts = [f"Tệp đa phương tiện: {p.stem}"]
        try:
            import mutagen
            mf = mutagen.File(str(p), easy=True)
            if mf is not None:
                if getattr(mf, "info", None):
                    length = getattr(mf.info, "length", None)
                    bitrate = getattr(mf.info, "bitrate", None)
                    sr = getattr(mf.info, "sample_rate", None)
                    if length is not None:
                        meta["duration_sec"] = round(float(length), 2)
                        parts.append(f"Thời lượng: {int(length // 60)}m {int(length % 60)}s")
                    if bitrate:
                        meta["bitrate"] = int(bitrate)
                    if sr:
                        meta["sample_rate"] = int(sr)
                if getattr(mf, "tags", None):
                    for k in ("title", "artist", "album", "genre", "date"):
                        v = mf.tags.get(k)
                        if v:
                            val = ", ".join(str(x) for x in v) if isinstance(v, list) else str(v)
                            meta[k] = val
                            parts.append(f"{k.capitalize()}: {val}")
        except Exception as exc:
            meta["parse_note"] = str(exc)

        return ExtractedContent(text="\n".join(parts), metadata=meta, status="ok")
