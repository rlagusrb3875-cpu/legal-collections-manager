# -*- coding: utf-8 -*-
"""PDF 읽기 — pypdfium2 로 PyMuPDF(fitz) 에서 쓰던 기능만 같은 모양으로 제공한다.

엔진은 `import pdfdoc as fitz` 로 쓰므로 아래 이름을 맞춘다.
  fitz.open(stream=bytes, filetype="pdf") / fitz.open(path) → Doc
  Doc.page_count, len(doc), doc[i], for page in doc
  Page.rect(x0, y0, x1, y1, width, height) — 왼쪽 위가 (0,0), 단위 pt
  Page.get_text("text", sort=True, clip=Rect)  → 줄 단위 글자 (위→아래, 왼→오)
  Page.get_pixmap(dpi=300, clip=Rect) → .width .height .samples (RGB 바이트)
  fitz.Rect(x0, y0, x1, y1)
"""
import pypdfium2 as pdfium


class Rect:
    def __init__(self, x0, y0, x1, y1):
        self.x0, self.y0, self.x1, self.y1 = float(x0), float(y0), float(x1), float(y1)

    @property
    def width(self):
        return self.x1 - self.x0

    @property
    def height(self):
        return self.y1 - self.y0

    def __repr__(self):
        return f"Rect({self.x0:.1f}, {self.y0:.1f}, {self.x1:.1f}, {self.y1:.1f})"


class Pixmap:
    def __init__(self, pil):
        img = pil.convert("RGB")
        self.width, self.height = img.size
        self.samples = img.tobytes()
        self._img = img

    def tobytes(self, fmt="png"):
        import io
        buf = io.BytesIO()
        self._img.save(buf, "PNG")
        return buf.getvalue()


def _lines(segments, height):
    """[(x0, y_top, x1, y_bottom, text)] → 줄로 묶은 글자 (PyMuPDF sort=True 와 비슷한 순서)"""
    segs = sorted(segments, key=lambda s: ((s[1] + s[3]) / 2, s[0]))
    lines, cur, cur_c, cur_h = [], [], None, None
    for s in segs:
        c, h = (s[1] + s[3]) / 2, max(s[3] - s[1], 1.0)
        if cur and abs(c - cur_c) > max(cur_h, h) * 0.55:
            lines.append(cur)
            cur = []
        if not cur:
            cur_c, cur_h = c, h
        cur.append(s)
    if cur:
        lines.append(cur)
    out = []
    for ln in lines:
        ln.sort(key=lambda s: s[0])
        parts, last_x1 = [], None
        for s in ln:
            t = s[4].replace("\r", "").replace("\n", " ")
            if not t:
                continue
            if last_x1 is not None:
                gap = s[0] - last_x1
                h = max(s[3] - s[1], 1.0)
                parts.append(" " * (3 if gap > h * 2 else 1) if gap > h * 0.15 else "")
            parts.append(t)
            last_x1 = s[2]
        out.append("".join(parts).rstrip())
    return "\n".join(out) + ("\n" if out else "")


class Page:
    def __init__(self, doc, index):
        self._doc, self.number = doc, index
        self._page = doc._pdf[index]
        w, h = self._page.get_size()
        self.rect = Rect(0, 0, w, h)

    def get_text(self, mode="text", sort=True, clip=None):
        tp = self._page.get_textpage()
        try:
            H = self.rect.height
            segs = []
            for i in range(tp.count_rects()):
                left, bottom, right, top = tp.get_rect(i)
                y0, y1 = H - top, H - bottom  # 위쪽 기준 좌표로
                if clip is not None:
                    cy = (y0 + y1) / 2
                    if not (clip.y0 <= cy <= clip.y1 and clip.x0 <= (left + right) / 2 <= clip.x1):
                        continue
                t = tp.get_text_bounded(left, bottom, right, top)
                if t and t.strip():
                    segs.append((left, y0, right, y1, t))
            if not segs and clip is None:  # 사각형 정보가 없는 PDF
                return tp.get_text_range() or ""
            return _lines(segs, H)
        finally:
            tp.close()

    def get_pixmap(self, dpi=150, clip=None, alpha=False):
        scale = dpi / 72.0
        crop = (0, 0, 0, 0)
        if clip is not None:  # pdfium crop = 각 변에서 잘라낼 양 (왼, 아래, 오른, 위)
            W, H = self.rect.width, self.rect.height
            crop = (max(0, clip.x0), max(0, H - clip.y1), max(0, W - clip.x1), max(0, clip.y0))
        bmp = self._page.render(scale=scale, crop=crop)
        return Pixmap(bmp.to_pil())


class Doc:
    def __init__(self, src):
        self._pdf = pdfium.PdfDocument(src)
        self.page_count = len(self._pdf)

    def __len__(self):
        return self.page_count

    def __getitem__(self, i):
        if i < 0:
            i += self.page_count
        if not 0 <= i < self.page_count:
            raise IndexError(i)
        return Page(self, i)

    def __iter__(self):
        for i in range(self.page_count):
            yield Page(self, i)

    def close(self):
        self._pdf.close()


def open(src=None, stream=None, filetype=None):  # noqa: A001 — fitz.open 과 같은 이름
    data = stream if stream is not None else src
    if isinstance(data, (bytes, bytearray)):
        if bytes(data[:4]) != b"%PDF" and b"%PDF" not in bytes(data[:1024]):
            raise RuntimeError("PDF 형식이 아님")
        return Doc(bytes(data))
    return Doc(str(data))
