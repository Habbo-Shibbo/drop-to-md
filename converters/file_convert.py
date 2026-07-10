"""功能 A（一般檔案轉 MD）＋ B（掃描件 OCR fallback）。

Pipeline:
  A. venv markitdown <path> -o work/<stem>.raw.md（timeout 300s）
     非 PDF/圖片 → 直接存 outputs/<原檔名>.md
     PDF/圖片 → 進 B 門檻判斷
  B. 純文字量低於門檻（PDF 每頁 <50 字、圖片 <20 字，config 可調）→ 判定掃描件：
     PDF：pdftoppm -r 300 -png 逐頁 → tesseract <page> stdout -l chi_tra+eng → 按頁拼接
     圖片：直接 tesseract
     OCR 文字併回，檔內加註解，meta.usedOcr=true，中間 PNG 用完即刪。
"""
import re
import shutil
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MARKITDOWN_BIN = ROOT / "venv" / "bin" / "markitdown"

PDF_EXTS = {".pdf"}
IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".tif", ".tiff", ".bmp", ".gif", ".webp"}
AUDIO_VIDEO_EXTS = {
    ".mp3", ".m4a", ".wav", ".aac", ".flac", ".ogg",
    ".mp4", ".mov", ".m4v", ".webm", ".mkv",
}

OCR_NOTE = "<!-- OCR 由 tesseract 產生，可能有辨識錯誤 -->"


def _run(cmd, timeout, **kw):
    return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, **kw)


def _pdf_page_count(pdf_path: Path) -> int:
    try:
        proc = _run(["pdfinfo", str(pdf_path)], timeout=30)
        m = re.search(r"^Pages:\s+(\d+)", proc.stdout, re.M)
        if m:
            return int(m.group(1))
    except Exception:
        pass
    return 1


def _ocr_pdf(pdf_path: Path, work_dir: Path) -> str:
    """pdftoppm 逐頁轉 PNG → tesseract 辨識 → 按頁拼接（## 第 N 頁）。用完即刪中間 PNG。"""
    stem = pdf_path.stem
    prefix = work_dir / f"{stem}-ocrpage"
    pages_text = []
    try:
        _run(["pdftoppm", "-r", "300", "-png", str(pdf_path), str(prefix)], timeout=300)
        png_files = sorted(work_dir.glob(f"{stem}-ocrpage*.png"))
        for i, png in enumerate(png_files, start=1):
            proc = _run(["tesseract", str(png), "stdout", "-l", "chi_tra+eng"], timeout=120)
            text = proc.stdout.strip()
            pages_text.append(f"## 第 {i} 頁\n\n{text}")
    finally:
        for png in work_dir.glob(f"{stem}-ocrpage*.png"):
            try:
                png.unlink()
            except OSError:
                pass
    return "\n\n".join(pages_text)


def _ocr_image(img_path: Path) -> str:
    proc = _run(["tesseract", str(img_path), "stdout", "-l", "chi_tra+eng"], timeout=120)
    return proc.stdout.strip()


def convert_file(src: Path, outputs_dir: Path, work_dir: Path, cfg: dict) -> dict:
    """轉檔主流程。回傳 {outputMd, content, meta:{charCount, usedOcr}}"""
    outputs_dir.mkdir(parents=True, exist_ok=True)
    work_dir.mkdir(parents=True, exist_ok=True)

    ext = src.suffix.lower()
    stem = re.sub(r'[\\/:*?"<>|]+', "", src.stem).strip() or "untitled"
    raw_md_path = work_dir / f"{stem}.raw.md"

    proc = _run([str(MARKITDOWN_BIN), str(src), "-o", str(raw_md_path)], timeout=300)
    if proc.returncode != 0 or not raw_md_path.exists():
        raise RuntimeError("markitdown 轉檔失敗：\n" + (proc.stderr or proc.stdout)[-2000:])

    md_text = raw_md_path.read_text(encoding="utf-8")
    try:
        raw_md_path.unlink()
    except OSError:
        pass

    used_ocr = False
    thresholds = cfg.get("ocr_threshold", {})
    pdf_thresh = thresholds.get("pdf_chars_per_page", 50)
    img_thresh = thresholds.get("image_chars", 20)

    if ext in PDF_EXTS:
        page_count = _pdf_page_count(src)
        char_count = len(re.sub(r"\s", "", md_text))
        avg_per_page = char_count / max(page_count, 1)
        if avg_per_page < pdf_thresh:
            ocr_text = _ocr_pdf(src, work_dir)
            md_text = (md_text.strip() + "\n\n" if md_text.strip() else "") + OCR_NOTE + "\n\n" + ocr_text
            used_ocr = True
    elif ext in IMAGE_EXTS:
        char_count = len(re.sub(r"\s", "", md_text))
        if char_count < img_thresh:
            ocr_text = _ocr_image(src)
            md_text = (md_text.strip() + "\n\n" if md_text.strip() else "") + OCR_NOTE + "\n\n" + ocr_text
            used_ocr = True

    out_path = outputs_dir / f"{src.stem}.md"
    out_path.write_text(md_text, encoding="utf-8")

    return {
        "outputMd": out_path.name,
        "content": md_text,
        "meta": {
            "charCount": len(re.sub(r"\s", "", md_text)),
            "usedOcr": used_ocr,
        },
    }
