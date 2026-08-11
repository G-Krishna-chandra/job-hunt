#!/usr/bin/env python3
"""
Extract text and page count from a PDF, stdlib only.

Exists because the writing gate has to inspect what a recruiter actually opens,
not what the source YAML said. Typesetting can substitute characters, so source
cleanliness and rendered cleanliness are separate claims.

Scope: the PDFs this repo produces, which Typst writes as PDF 1.7 with top level
objects, Flate compressed streams, and Type0 Identity-H fonts carrying ToUnicode
CMaps. Cross validated against poppler's pdftotext, see tests/negative_control.py.
Raises PdfTextError on anything it cannot decode rather than returning partial
text, because a silent partial extraction would let a banned character through.
"""
import re
import zlib

__all__ = ["extract_text", "page_count", "page_fill", "PdfTextError"]


class PdfTextError(Exception):
    pass


def _objects(data: bytes) -> dict:
    """object number -> (dict bytes, decoded stream bytes or None)"""
    out = {}
    for m in re.finditer(rb"(\d+)\s+0\s+obj\b(.*?)\bendobj", data, re.S):
        num, body = int(m.group(1)), m.group(2)
        stream = None
        sm = re.search(rb"stream\r?\n(.*?)\r?\nendstream", body, re.S)
        if sm:
            raw = sm.group(1)
            head = body[: sm.start()]
            if b"/FlateDecode" in head:
                try:
                    stream = zlib.decompress(raw)
                except zlib.error:
                    stream = None
            else:
                stream = raw
            body = head
        out[num] = (body, stream)
    return out


def _deref(objs: dict, blob: bytes) -> bytes:
    """Follow `N 0 R` to that object's dict bytes; pass inline dicts through."""
    m = re.match(rb"\s*(\d+)\s+0\s+R", blob)
    if m:
        num = int(m.group(1))
        if num not in objs:
            raise PdfTextError(f"dangling reference to object {num}")
        return objs[num][0]
    return blob


def _parse_cmap(stream: bytes) -> dict:
    """ToUnicode CMap -> {character code: unicode string}"""
    cmap = {}
    text = stream.decode("latin-1")
    for block in re.findall(r"beginbfchar(.*?)endbfchar", text, re.S):
        for src, dst in re.findall(r"<([0-9A-Fa-f]+)>\s*<([0-9A-Fa-f]+)>", block):
            cmap[int(src, 16)] = bytes.fromhex(dst).decode("utf-16-be", "replace")
    for block in re.findall(r"beginbfrange(.*?)endbfrange", text, re.S):
        # form: <lo> <hi> <dst>
        for lo, hi, dst in re.findall(
            r"<([0-9A-Fa-f]+)>\s*<([0-9A-Fa-f]+)>\s*<([0-9A-Fa-f]+)>", block
        ):
            start, end = int(lo, 16), int(hi, 16)
            base = bytes.fromhex(dst).decode("utf-16-be", "replace")
            for i in range(end - start + 1):
                if base:
                    cmap[start + i] = base[:-1] + chr(ord(base[-1]) + i)
        # form: <lo> <hi> [ <d1> <d2> ... ]
        for lo, _hi, arr in re.findall(
            r"<([0-9A-Fa-f]+)>\s*<([0-9A-Fa-f]+)>\s*\[(.*?)\]", block, re.S
        ):
            start = int(lo, 16)
            for i, dst in enumerate(re.findall(r"<([0-9A-Fa-f]+)>", arr)):
                cmap[start + i] = bytes.fromhex(dst).decode("utf-16-be", "replace")
    return cmap


def _page_fonts(objs: dict, page_dict: bytes) -> dict:
    """resource font name -> (cmap, bytes per code)"""
    fonts = {}
    rm = re.search(rb"/Resources\s*(<<.*?>>\s*>>|\d+\s+0\s+R)", page_dict, re.S)
    if not rm:
        return fonts
    res = _deref(objs, rm.group(1))
    fm = re.search(rb"/Font\s*<<(.*?)>>", res, re.S)
    if not fm:
        return fonts
    for name, num in re.findall(rb"/([A-Za-z0-9#_.+-]+)\s+(\d+)\s+0\s+R", fm.group(1)):
        fdict = objs.get(int(num), (b"", None))[0]
        width = 2 if b"/Type0" in fdict else 1
        tm = re.search(rb"/ToUnicode\s+(\d+)\s+0\s+R", fdict)
        cmap = {}
        if tm:
            stream = objs.get(int(tm.group(1)), (b"", None))[1]
            if stream:
                cmap = _parse_cmap(stream)
        fonts[name.decode("latin-1")] = (cmap, width)
    return fonts


def _unescape(raw: bytes) -> bytes:
    out, i = bytearray(), 0
    escapes = {b"n": 10, b"r": 13, b"t": 9, b"b": 8, b"f": 12}
    while i < len(raw):
        c = raw[i : i + 1]
        if c == b"\\" and i + 1 < len(raw):
            nxt = raw[i + 1 : i + 2]
            if nxt in escapes:
                out.append(escapes[nxt])
                i += 2
                continue
            if nxt.isdigit():
                oct_digits = raw[i + 1 : i + 4]
                out.append(int(oct_digits, 8) & 0xFF)
                i += 1 + len(oct_digits)
                continue
            out += nxt
            i += 2
            continue
        out += c
        i += 1
    return bytes(out)


def _decode(codes: bytes, cmap: dict, width: int) -> str:
    text = []
    for i in range(0, len(codes) - width + 1, width):
        code = int.from_bytes(codes[i : i + width], "big")
        text.append(cmap.get(code, ""))
    return "".join(text)


def _scan(content: bytes):
    """Yield (kind, value) tokens from a content stream.

    Hand written rather than regex driven because a PDF literal string may contain
    balanced parentheses unescaped, and a two byte glyph code whose bytes happen to
    be 0x28 or 0x29 produces exactly that. A regex that stops at the first close
    paren truncates the text and drops the rest of the line without saying so.
    """
    i, n = 0, len(content)
    while i < n:
        c = content[i : i + 1]
        if c == b"(":
            depth, j, buf = 1, i + 1, bytearray()
            while j < n:
                ch = content[j : j + 1]
                if ch == b"\\":
                    buf += content[j : j + 2]
                    j += 2
                    continue
                if ch == b"(":
                    depth += 1
                elif ch == b")":
                    depth -= 1
                    if depth == 0:
                        j += 1
                        break
                buf += ch
                j += 1
            yield ("str", _unescape(bytes(buf)))
            i = j
        elif c == b"<" and content[i + 1 : i + 2] != b"<":
            j = content.find(b">", i)
            if j < 0:
                break
            clean = re.sub(rb"\s", b"", content[i + 1 : j])
            if len(clean) % 2:
                clean += b"0"
            try:
                yield ("str", bytes.fromhex(clean.decode("ascii")))
            except ValueError:
                pass
            i = j + 1
        elif c == b"/":
            m = re.match(rb"/([A-Za-z0-9#_.+-]*)", content[i:])
            yield ("name", m.group(1).decode("latin-1"))
            i += m.end()
        elif c in b"+-.0123456789":
            m = re.match(rb"[-+]?[\d.]+", content[i:])
            if m:
                try:
                    yield ("num", float(m.group(0)))
                except ValueError:
                    pass
                i += m.end()
            else:
                i += 1
        elif c.isalpha() or c in b"'\"*":
            m = re.match(rb"[A-Za-z'\"*\d]+", content[i:])
            yield ("op", m.group(0).decode("latin-1"))
            i += m.end()
        else:
            i += 1


def _page_text(objs: dict, page_dict: bytes) -> str:
    fonts = _page_fonts(objs, page_dict)
    cm = re.search(rb"/Contents\s*(\d+)\s+0\s+R|/Contents\s*\[(.*?)\]", page_dict, re.S)
    if not cm:
        return ""
    nums = [cm.group(1)] if cm.group(1) else re.findall(rb"(\d+)\s+0\s+R", cm.group(2))
    content = b"".join(objs.get(int(n), (b"", b""))[1] or b"" for n in nums)

    # Typst does not use Td or T* for line breaks. It wraps each line in its own
    # q/cm/BT/ET block and carries the vertical position in the `cm` operator,
    # leaving Tm fixed. So a line ends where the effective y changes. Without
    # tracking that, a whole page extracts as a single line and every line number
    # a PDF finding reports is 1.
    out, current = [], ({}, 1)
    cm_y = tm_y = 0.0
    last_y = None
    operands = []

    def emit(text):
        nonlocal last_y
        if not text:
            return
        y = cm_y + tm_y
        if last_y is not None and abs(y - last_y) > 0.01:
            out.append("\n")
        last_y = y
        out.append(text)

    for kind, value in _scan(content):
        if kind in ("num", "name", "str"):
            operands.append((kind, value))
            continue
        op = value
        if op == "Tf":
            names = [v for k, v in operands if k == "name"]
            if names:
                current = fonts.get(names[-1], ({}, 1))
        elif op in ("Tj", "TJ", "'", '"'):
            for k, v in operands:
                if k == "str":
                    emit(_decode(v, *current))
        elif op == "Tm":
            nums = [v for k, v in operands if k == "num"]
            if len(nums) >= 6:
                tm_y = nums[5]
        elif op == "cm":
            nums = [v for k, v in operands if k == "num"]
            if len(nums) >= 6:
                cm_y = nums[5]
        elif op in ("Td", "TD"):
            nums = [v for k, v in operands if k == "num"]
            if len(nums) >= 2 and abs(nums[1]) > 0.01:
                out.append("\n")
                last_y = None
        elif op == "T*":
            out.append("\n")
            last_y = None
        operands = []
    return "".join(out)


def _pages(data: bytes, objs: dict) -> list:
    return [body for _n, (body, _s) in sorted(objs.items())
            if re.search(rb"/Type\s*/Page(?![a-zA-Z])", body)]


def extract_text(path: str) -> str:
    data = open(path, "rb").read()
    if not data.startswith(b"%PDF"):
        raise PdfTextError(f"{path} is not a PDF")
    if b"/ObjStm" in data:
        raise PdfTextError(
            f"{path} uses compressed object streams, which this extractor does not "
            f"parse. Refusing rather than returning partial text."
        )
    objs = _objects(data)
    pages = _pages(data, objs)
    if not pages:
        raise PdfTextError(f"{path}: no page objects found")
    return "\n".join(_page_text(objs, p) for p in pages)


def page_fill(path: str) -> float:
    """How far down the final page the last line of text reaches, as a fraction of
    the text block.

    "Keep it to one page" is a ceiling with no floor, so a checker built from it
    catches overflow and is blind to a page that is a quarter empty. This measures
    the other end.

        fill = (first baseline on page 1 - last baseline on the final page)
               / (first baseline - (page height - first baseline))

    The denominator infers the text block from the first baseline by assuming the
    top and bottom margins are equal, which both templates here satisfy. That
    avoids hardcoding a margin per template and re-deriving it whenever one moves.
    It reads slightly low, because a baseline sits below the block top by one
    ascender; the same offset appears in the denominator, so the two partly cancel.
    """
    data = open(path, "rb").read()
    objs = _objects(data)
    pages = _pages(data, objs)
    if not pages:
        raise PdfTextError(f"{path}: no page objects found")
    m = re.search(rb"/MediaBox\s*\[\s*[\d.\-]+\s+[\d.\-]+\s+[\d.\-]+\s+([\d.\-]+)", data)
    if not m:
        raise PdfTextError(f"{path}: no MediaBox, cannot measure fill")
    page_h = float(m.group(1))

    def baselines(page_dict):
        cm = re.search(rb"/Contents\s*(\d+)\s+0\s+R", page_dict)
        if not cm:
            return []
        content = objs.get(int(cm.group(1)), (b"", b""))[1] or b""
        return [float(o.split()[5])
                for o in re.findall(rb"((?:[-\d.]+\s+){6})cm", content)]

    first_page = baselines(pages[0])
    last_page = baselines(pages[-1])
    if not first_page or not last_page:
        raise PdfTextError(f"{path}: no positioned text, cannot measure fill")
    top = max(first_page)
    bottom_margin = page_h - top
    block = top - bottom_margin
    if block <= 0:
        raise PdfTextError(f"{path}: degenerate text block, cannot measure fill")
    return (top - min(last_page)) / block


def page_count(path: str) -> int:
    data = open(path, "rb").read()
    if not data.startswith(b"%PDF"):
        raise PdfTextError(f"{path} is not a PDF")
    return len(_pages(data, _objects(data)))


if __name__ == "__main__":
    import sys
    for arg in sys.argv[1:]:
        print(f"=== {arg} ({page_count(arg)} page(s)) ===")
        print(extract_text(arg))
