"""Bounded, text-only document ingestion."""
from io import BytesIO
from pathlib import Path

from checker import CheckError


def read_document(data: bytes, filename: str, max_chars: int = 40_000) -> str:
    if len(data) > 4 * 1024 * 1024:
        raise CheckError("单个文件最多 4 MiB，请拆分后上传。")
    extension = Path(filename).suffix.lower()
    if extension in (".txt", ".md"):
        text = None
        for encoding in ("utf-8-sig", "gb18030", "utf-16"):
            try:
                text = data.decode(encoding)
                break
            except UnicodeError:
                continue
        if text is None:
            raise CheckError("文本编码无法识别，请另存为 UTF-8 的 TXT 文件。")
    elif extension == ".pdf":
        from pypdf import PdfReader
        try:
            reader = PdfReader(BytesIO(data))
            if reader.is_encrypted and not reader.decrypt(""):
                raise CheckError("PDF 已加密，请上传可读取的版本。")
            if len(reader.pages) > 40:
                raise CheckError("本版每个 PDF 最多 40 页，请先摘取需要核对的部分。")
            chunks = []
            total = 0
            for page in reader.pages:
                chunk = page.extract_text() or ""
                chunks.append(chunk)
                total += len(chunk)
                if total > max_chars:
                    raise CheckError(f"提取文本超过 {max_chars:,} 字，请拆分文件。")
            text = "\n\n".join(chunks)
        except CheckError:
            raise
        except Exception:
            raise CheckError("PDF 无法解析，请换用文本型 PDF，或粘贴原文。") from None
    else:
        raise CheckError("目前支持 TXT、Markdown 和文本型 PDF。")
    if not text.strip() or "\x00" in text:
        raise CheckError("未读取到有效文本；扫描件需要先做 OCR，或直接粘贴文字。")
    if len(text) > max_chars:
        raise CheckError(f"文件文本超过 {max_chars:,} 字，请拆分后核对。")
    return text.replace("\r\n", "\n").replace("\r", "\n").strip()
