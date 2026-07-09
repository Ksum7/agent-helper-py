"""
Semantic text chunking with sliding-window overlap.

Strategy:
1. Split on paragraph breaks (double newlines) — preserves semantic units.
2. Pack paragraphs into chunks up to max_tokens.
3. Long paragraphs are split on sentence → word boundaries.
4. Each chunk (except the first) gets a suffix of the previous chunk
   prepended so context is not lost at boundaries.
"""

AVG_CHARS_PER_TOKEN = 4


def chunk_text(text: str, max_tokens: int = 300, overlap_tokens: int = 48) -> list[str]:
    max_chars = max_tokens * AVG_CHARS_PER_TOKEN
    overlap_chars = overlap_tokens * AVG_CHARS_PER_TOKEN

    paragraphs = [p.strip() for p in text.split("\n\n") if p.strip()]
    if not paragraphs:
        return []

    raw_chunks: list[str] = []
    current = ""

    for para in paragraphs:
        if len(para) > max_chars:
            if current:
                raw_chunks.append(current.strip())
                current = ""
            raw_chunks.extend(_split_long(para, max_chars))
        elif (len(current) + 2 if current else 0) + len(para) <= max_chars:
            current = f"{current}\n\n{para}" if current else para
        else:
            if current:
                raw_chunks.append(current.strip())
            current = para

    if current.strip():
        raw_chunks.append(current.strip())

    return _apply_overlap(raw_chunks, overlap_chars)


def _split_long(para: str, max_chars: int) -> list[str]:
    chunks: list[str] = []
    offset = 0

    while offset < len(para):
        end = min(offset + max_chars, len(para))

        if end < len(para):
            best = max(
                para.rfind(". ", offset, end),
                para.rfind("! ", offset, end),
                para.rfind("? ", offset, end),
            )
            if best > offset + max_chars * 0.4:
                end = best + 1
            else:
                space = para.rfind(" ", offset, end)
                if space > offset + max_chars * 0.4:
                    end = space

        chunk = para[offset:end].strip()
        if chunk:
            chunks.append(chunk)
        offset = end + 1

    return chunks


def _apply_overlap(chunks: list[str], overlap_chars: int) -> list[str]:
    if len(chunks) <= 1 or overlap_chars <= 0:
        return chunks

    result: list[str] = []
    for i, chunk in enumerate(chunks):
        if i == 0:
            result.append(chunk)
        else:
            tail = chunks[i - 1][-overlap_chars:].strip()
            result.append(f"{tail}\n\n{chunk}" if tail else chunk)
    return result
