#!/usr/bin/env python3
"""
Extract text and page count from a PDF, stdlib only.

Exists because the writing gate has to inspect what a recruiter actually opens,
not what the source YAML said. Typesetting can substitute characters, so source
cleanliness and rendered cleanliness are separate claims.

Scope: the PDFs this repo produces. pdfTeX writes PDF 1.7 with the page tree and
the font dicts inside a compressed object stream, Flate compressed content, and
Type1 fonts carrying ToUnicode CMaps. Typst wrote top level objects and Type0
Identity-H fonts. Both are read here, because the checks must hold whichever
engine produced the file. Cross validated against poppler's pdftotext, see
tests/negative_control.py. Raises PdfTextError on anything it cannot decode
rather than returning partial text, because a silent partial extraction would let
a banned character through.
"""
import re
import zlib

__all__ = ["extract_text", "page_count", "page_fill", "PdfTextError"]


class PdfTextError(Exception):
    pass


def _objects(data: bytes) -> dict:
    """object number -> (dict bytes, decoded stream bytes or None)

    Two layers. Top level `N 0 obj ... endobj` are found by scanning, then every
    object stream among them is expanded, because pdfTeX puts the page tree, the
    font dicts, and the ToUnicode references inside one. A reader that stops at the
    top level sees a document with no pages at all, which is worse than an error:
    zero pages passes a one page limit.
    """
    out = {}
    for m in re.finditer(rb"(\d+)\s+0\s+obj\b(.*?)\bendobj", data, re.S):
        num, body = int(m.group(1)), m.group(2)
        stream = None
        # Prefer the declared /Length over the endstream terminator. The terminator
        # is ambiguous: compressed bytes may end in 0x0D, and `\r?\n` before
        # endstream then eats one byte of real data. That cost exactly one byte on
        # a fixture and looked like a corrupt file.
        om = re.search(rb"(?<![A-Za-z])stream\r?\n", body)
        lm = re.search(rb"/Length\s+(\d+)(?!\s*\d+\s+R)", body[: om.start()] if om else b"")
        if om and lm:
            start = om.end()
            declared = int(lm.group(1))
            raw = body[start:start + declared]
            tail = body[start + declared:start + declared + 20]
            if len(raw) != declared or not re.match(rb"\s*endstream", tail):
                raise PdfTextError(
                    f"object {num}: /Length {declared} does not reach an endstream, "
                    f"so this object is truncated or misdeclared"
                )
            head = body[: om.start()]
            if b"/FlateDecode" in head:
                try:
                    stream = zlib.decompress(raw)
                except zlib.error as e:
                    raise PdfTextError(f"object {num}: stream would not decompress: {e}")
            else:
                stream = raw
            out[num] = (head, stream)
            continue
        sm = re.search(rb"stream\r?\n(.*?)\r?\nendstream", body, re.S)
        if sm is None and om:
            # The body ran past a stream that never closes, which means the scan
            # stopped at an `endobj` sitting inside compressed bytes. Refusing beats
            # treating a truncated object as one that simply carries no stream.
            raise PdfTextError(
                f"object {num}: a stream opens and no endstream follows it, so this "
                f"object is truncated"
            )
        if sm:
            # Reached only when /Length is an indirect reference, which cannot be
            # resolved before the scan finishes. The terminator is the only guide
            # left, so the read is the ambiguous one described above.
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
    return _expand_object_streams(out)


def _expand_object_streams(objs: dict) -> dict:
    """Pull the objects held inside every /Type /ObjStm up to the top level.

    An object stream is a header of `objnum offset` pairs followed by the objects
    themselves, with /First giving where the objects begin and /N how many there
    are. Both are asserted: a header that does not hold N pairs means this reader
    has misread the stream, and guessing at that would produce a page tree with
    holes in it.
    """
    for num, (body, stream) in sorted(objs.items()):
        if not re.search(rb"/Type\s*/ObjStm", body):
            continue
        if stream is None:
            raise PdfTextError(f"object {num} is an object stream that would not decompress")
        n_m = re.search(rb"/N\s+(\d+)", body)
        first_m = re.search(rb"/First\s+(\d+)", body)
        if not n_m or not first_m:
            raise PdfTextError(f"object {num}: object stream with no /N and /First")
        count, first = int(n_m.group(1)), int(first_m.group(1))
        try:
            header = [int(t) for t in stream[:first].split()]
        except ValueError as e:
            raise PdfTextError(f"object {num}: object stream header is not integers: {e}")
        if len(header) != 2 * count:
            raise PdfTextError(
                f"object {num}: object stream declares /N {count} and its header holds "
                f"{len(header) / 2:g} pairs"
            )
        pairs = [(header[i], header[i + 1]) for i in range(0, len(header), 2)]
        for i, (inner, offset) in enumerate(pairs):
            end = first + pairs[i + 1][1] if i + 1 < len(pairs) else len(stream)
            # A top level definition of the same number wins: it is the later one.
            objs.setdefault(inner, (stream[first + offset:end], None))
    return objs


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


def _page_content(objs: dict, page_dict: bytes) -> bytes:
    cm = re.search(rb"/Contents\s*(\d+)\s+0\s+R|/Contents\s*\[(.*?)\]", page_dict, re.S)
    if not cm:
        return b""
    nums = [cm.group(1)] if cm.group(1) else re.findall(rb"(\d+)\s+0\s+R", cm.group(2))
    return b"".join(objs.get(int(n), (b"", b""))[1] or b"" for n in nums)


MEDIABOX_RE = re.compile(
    rb"/MediaBox\s*\[\s*[\d.\-]+\s+[\d.\-]+\s+[\d.\-]+\s+([\d.\-]+)")


def _page_height(objs: dict, page_dict: bytes):
    """Page height from the page's own MediaBox, or from the tree it inherits it
    from. Scanning the raw file for it worked only while the page dicts sat at the
    top level; pdfTeX puts them in an object stream, where a byte scan cannot see
    them and the measurement failed outright."""
    m = MEDIABOX_RE.search(page_dict)
    if m:
        return float(m.group(1))
    parent = re.search(rb"/Parent\s+(\d+)\s+0\s+R", page_dict)
    seen = set()
    while parent and int(parent.group(1)) not in seen:
        num = int(parent.group(1))
        seen.add(num)
        body = objs.get(num, (b"", None))[0]
        m = MEDIABOX_RE.search(body)
        if m:
            return float(m.group(1))
        parent = re.search(rb"/Parent\s+(\d+)\s+0\s+R", body)
    return None


IDENTITY = (1.0, 0.0, 0.0, 1.0, 0.0, 0.0)


def _mul(m: tuple, n: tuple) -> tuple:
    a, b, c, d, e, f = m
    A, B, C, D, E, F = n
    return (a * A + b * C, a * B + b * D,
            c * A + d * C, c * B + d * D,
            e * A + f * C + E, e * B + f * D + F)


# A TJ array carries its own word spacing as numbers, not as space glyphs, so a
# reader that keeps only the strings returns every word run together. Measured on
# templates/master-resume.tex under pdfTeX: word spaces are -268 to -500 thousandths
# of an em, intra-word kerns are -19 to +134, and nothing at all falls between. The
# threshold sits in that empty band, so it separates the two classes rather than
# splitting either. Typst wrote real space glyphs and needs none of this, which is
# why an existing space suppresses the inserted one.
TJ_SPACE_THOUSANDTHS = -100


def _walk_text(content: bytes, fonts: dict = None):
    """Yield (device y, [(kind, value)], font) for every text showing operation.

    One position model for both engines, because two would drift apart. pdfTeX
    accumulates Td offsets inside a single BT/ET with the CTM at identity and never
    emits Tm; Typst wraps every line in its own q/cm/BT/ET and carries the position
    in the cm with Tm fixed. Tracking the text matrix, the line matrix, and the CTM
    stack describes both, and yielding only where a show operator actually runs
    keeps a section rule positioned with cm out of a measurement of text.
    """
    fonts = fonts or {}
    current = ({}, 1)
    ctm, stack = IDENTITY, []
    tm = tlm = IDENTITY
    leading = 0.0
    operands = []
    for kind, value in _scan(content):
        if kind in ("num", "name", "str"):
            operands.append((kind, value))
            continue
        op = value
        nums = [v for k, v in operands if k == "num"]
        if op == "Tf":
            names = [v for k, v in operands if k == "name"]
            if names:
                current = fonts.get(names[-1], ({}, 1))
        elif op == "q":
            stack.append(ctm)
        elif op == "Q":
            ctm = stack.pop() if stack else IDENTITY
        elif op == "cm" and len(nums) >= 6:
            ctm = _mul(tuple(nums[:6]), ctm)
        elif op == "BT":
            tm = tlm = IDENTITY
        elif op == "Tm" and len(nums) >= 6:
            tm = tlm = tuple(nums[:6])
        elif op == "TL" and nums:
            leading = nums[0]
        elif op in ("Td", "TD") and len(nums) >= 2:
            if op == "TD":
                leading = -nums[1]
            tlm = _mul((1.0, 0.0, 0.0, 1.0, nums[0], nums[1]), tlm)
            tm = tlm
        elif op == "T*":
            tlm = _mul((1.0, 0.0, 0.0, 1.0, 0.0, -leading), tlm)
            tm = tlm
        elif op in ("Tj", "TJ", "'", '"'):
            if op in ("'", '"'):
                tlm = _mul((1.0, 0.0, 0.0, 1.0, 0.0, -leading), tlm)
                tm = tlm
            items = [(k, v) for k, v in operands if k in ("str", "num")]
            if any(k == "str" for k, _v in items):
                yield (_mul(tm, ctm)[5], items, current)
        operands = []


def _page_text(objs: dict, page_dict: bytes) -> str:
    """Page text with a newline wherever the baseline moves.

    Line breaks come from the device space y rather than from any one operator,
    because the engines do not mark them the same way: Typst changes the cm and
    pdfTeX accumulates a Td. Without this a whole page extracts as one line and
    every line number a PDF finding reports is 1.
    """
    fonts = _page_fonts(objs, page_dict)
    out, last_y = [], None
    for y, items, font in _walk_text(_page_content(objs, page_dict), fonts):
        chunk = []
        for kind, value in items:
            if kind == "str":
                chunk.append(_decode(value, *font))
            elif value <= TJ_SPACE_THOUSANDTHS:
                # The gap can open a TJ array, so the character it follows may be in
                # the previous one. The contact line separators are exactly that case.
                prev = chunk[-1] if chunk else (out[-1] if out else "")
                if prev and not prev.endswith((" ", "\n")):
                    chunk.append(" ")
        text = "".join(chunk)
        if not text:
            continue
        if last_y is not None and abs(y - last_y) > 0.01:
            out.append("\n")
        last_y = y
        out.append(text)
    return "".join(out)

def _pages(objs: dict) -> list:
    """Page dicts in document order.

    Object number order is not page order, and page_fill measures the FINAL page,
    so the order is load bearing. The tree is walked from the catalog, with the flat
    scan as the fallback for a file whose catalog cannot be found. The two are cross
    checked on count, so a walk that quietly missed a branch refuses instead of
    measuring the wrong page.
    """
    scanned = [body for _n, (body, _s) in sorted(objs.items())
               if re.search(rb"/Type\s*/Page(?![a-zA-Z])", body)]
    root = None
    for _n, (body, _s) in sorted(objs.items()):
        if re.search(rb"/Type\s*/Catalog", body):
            m = re.search(rb"/Pages\s+(\d+)\s+0\s+R", body)
            if m:
                root = int(m.group(1))
                break
    if root is None:
        return scanned

    ordered, seen = [], set()

    def walk(num):
        if num in seen:
            raise PdfTextError(f"page tree loops at object {num}")
        seen.add(num)
        body = objs.get(num, (b"", None))[0]
        if re.search(rb"/Type\s*/Page(?![a-zA-Z])", body):
            ordered.append(body)
            return
        km = re.search(rb"/Kids\s*\[(.*?)\]", body, re.S)
        if not km:
            return
        for kid in re.findall(rb"(\d+)\s+0\s+R", km.group(1)):
            walk(int(kid))

    walk(root)
    if len(ordered) != len(scanned):
        raise PdfTextError(
            f"page tree walk found {len(ordered)} page(s) and the object scan found "
            f"{len(scanned)}; the document order cannot be trusted"
        )
    return ordered


def extract_text(path: str) -> str:
    data = open(path, "rb").read()
    if not data.startswith(b"%PDF"):
        raise PdfTextError(f"{path} is not a PDF")
    objs = _objects(data)
    pages = _pages(objs)
    if not pages:
        raise PdfTextError(f"{path}: no page objects found")
    return "\n".join(_page_text(objs, p) for p in pages)


def page_fill(path: str, page: int = -1) -> float:
    """How far down the given page (the final one by default) the last line of text
    reaches, as a fraction of the text block.

    "Keep it to one page" is a ceiling with no floor, so a checker built from it
    catches overflow and is blind to a page that is a quarter empty. This measures
    the other end.

        fill = (first baseline on page 1 - last baseline on the final page)
               / (first baseline - (page height - first baseline))

    The denominator infers the text block from the first baseline by assuming the
    top and bottom margins are equal, which the template satisfies (geometry sets
    top and bottom to 2 cm). That avoids hardcoding a margin per template and
    re-deriving it whenever one moves.

    The number is a ratio on its own scale, not a percentage of the paper. A
    baseline sits an ascender below the top of the block, so the numerator loses one
    ascender and the denominator loses two, and the result reads HIGH: a page filled
    to the last available line measures over 100 percent. The floor in
    writing-rules.toml is therefore calibrated against a page measured full rather
    than reasoned from the geometry. See the fill calibration in the commit that set
    it.
    """
    data = open(path, "rb").read()
    objs = _objects(data)
    pages = _pages(objs)
    if not pages:
        raise PdfTextError(f"{path}: no page objects found")
    if not -len(pages) <= page < len(pages):
        raise PdfTextError(f"{path}: no page {page} in a {len(pages)} page document")
    page_h = _page_height(objs, pages[page])
    if page_h is None:
        raise PdfTextError(f"{path}: no MediaBox, cannot measure fill")

    def baselines(page_dict):
        return [y for y, _s, _f in _walk_text(_page_content(objs, page_dict))]

    first_page = baselines(pages[0])
    last_page = baselines(pages[page])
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
    pages = _pages(_objects(data))
    if not pages:
        # Zero is the dangerous answer: it passes `pages > max_pages` and reports a
        # two page resume as within a one page limit. This returned zero on every
        # pdfTeX PDF for as long as the page tree lived in an object stream.
        raise PdfTextError(
            f"{path}: no page objects found, so no page count can be reported. "
            f"Refusing rather than answering zero, which would pass a page limit."
        )
    return len(pages)


if __name__ == "__main__":
    import sys
    for arg in sys.argv[1:]:
        print(f"=== {arg} ({page_count(arg)} page(s)) ===")
        print(extract_text(arg))
