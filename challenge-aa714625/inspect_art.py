"""Read the serialized file. Measurements here never depend on requested values."""
import base64
import zlib
import math
import re
from PIL import Image, ImageOps


def ink_status(im):
    """Flag ink on the outermost pixels without treating a colored page as text."""
    preview = im
    if max(im.size) > 2000:
        preview = im.reduce(math.ceil(max(im.size) / 2000))
    gray = ImageOps.grayscale(preview.convert("RGB"))
    lo, hi = gray.getextrema()
    if hi == lo:
        return "uniform"
    edge = gray.point(lambda x: 255 if x < 245 else 0).getbbox()
    if edge and (0 in edge[:2] or edge[2] == gray.width or edge[3] == gray.height):
        return "check_edges"
    return "clear"


def raster(path):
    with Image.open(path) as im:
        im.load()
        tag = im.tag_v2
        unit = {2: 1, 3: 2.54}.get(tag.get(296, 2), 0)
        dx, dy = [float(tag[n])*unit for n in (282, 283)]
        channels = im.getbands()
        return dict(format=im.format, pages=im.n_frames, ink=ink_status(im),
                    width_mm=im.width*25.4/dx, height_mm=im.height*25.4/dy,
                    dpi=min(dx, dy), both=(dx, dy),
                    color_mode={"L":"Grayscale"}.get(im.mode, im.mode),
                    compression={1:"none", 5:"LZW", 8:"Deflate", 32773:"PackBits"}.get(
                        tag.get(259, 1), str(tag.get(259))),
                    transparency="present" if "A" in channels or tag.get(338) else "none")


def pdf(path):
    try:
        import pymupdf as fitz
    except ImportError:
        import fitz
    from pypdf import PdfReader
    src = PdfReader(str(path))
    page = src.pages[0]
    resources = page["/Resources"]
    fontlist = resources["/Font"] if "/Font" in resources else {}
    embedded = []
    for ref in fontlist.values():
        font = ref.get_object()
        descs = font.get("/DescendantFonts", [font])
        for obj in descs:
            item = obj.get_object()
            desc = item["/FontDescriptor"] if "/FontDescriptor" in item else {}
            embedded.append(item["/Subtype"] != "/Type3" and any(
                key in desc and len(desc[key].get_data()) > 0
                for key in ("/FontFile2", "/FontFile3", "/FontFile")))
    alpha = False
    states = resources["/ExtGState"] if "/ExtGState" in resources else {}
    for ref in states.values():
        state = ref.get_object()
        alpha |= any(float(state.get(k, 1)) < 1 for k in ("/ca", "/CA"))
        alpha |= state.get("/SMask", "/None") != "/None"
    with fitz.open(stream=path.read_bytes(), filetype="pdf") as doc:
        p = doc[0]
        pix = p.get_pixmap(matrix=fitz.Matrix(1.5, 1.5), alpha=False)
        if pix.width < 1 or pix.height < 1:
            raise ValueError("empty PDF rendering")
        ink = ink_status(Image.frombytes("RGB", (pix.width, pix.height), pix.samples))
        text = p.get_text().strip()
        fonts = "unverified"
        if not embedded and not p.get_fonts() and not text:
            fonts = "outline"
        elif embedded and all(embedded) and text and "\ufffd" not in text:
            fonts = "TrueType" if all(f[2] in ("Type0","TrueType") for f in p.get_fonts()) else "embedded"
        alpha |= any(t[1] != 0 for t in p.get_images(full=True))
        widths = [float(d["width"]) for d in p.get_drawings()
                  if "s" in d["type"] and d.get("width") is not None]
        patterns = resources["/Pattern"] if "/Pattern" in resources else {}
        for ref in patterns.values():
            pattern = ref.get_object()
            if pattern.get("/PatternType") == 1:
                for w in re.findall(rb"([\d.]+)\s+w\b", pattern.get_data()):
                    widths.append(float(w))
        dpis = []
        # A Gouraud shading may appear as a synthetic 72 dpi preview in
        # get_image_info. Matplotlib emits bitmaps only as image XObjects.
        images = {t[0] for t in p.get_images(full=True)}
        for item in p.get_image_info(xrefs=True) if images else ():
            if item.get("xref") not in images:
                continue
            a, b, c, d, _, _ = item["transform"]
            dpis.extend((72*item["width"]/math.hypot(a,b),
                         72*item["height"]/math.hypot(c,d)))
        if images and not dpis:
            for img in p.get_images(full=True):
                for _, mat in p.get_image_rects(img[0], transform=True):
                    dpis.extend((72*img[2]/math.hypot(mat.a, mat.b),
                                 72*img[3]/math.hypot(mat.c, mat.d)))
            if not dpis:
                raise ValueError("image placements could not be measured")
        return dict(format="PDF" if doc.is_pdf else "unknown", ink=ink,
                    pages=len(doc), width_mm=p.rect.width*25.4/72,
                    height_mm=p.rect.height*25.4/72, fonts=fonts,
                    min_line_width_pt=min(widths, default=None),
                    transparency="present" if alpha else "none", dpi=min(dpis, default=None))


def eps(path):
    s = path.read_bytes().decode("latin1")
    if not re.match(r"%!PS-Adobe-[\d.]+ EPSF-", s) or "%%EndProlog" not in s:
        raise ValueError("not a DSC EPS file")
    prolog, body = s.split("%%EndProlog", 1)
    bbox = re.search(r"(?m)^%%HiResBoundingBox:\s*([^\r\n]+)", prolog)
    if not bbox:
        bbox = re.search(r"(?m)^%%BoundingBox:\s*([^\r\n]+)", prolog)
    x0, y0, x1, y1 = map(float, bbox[1].split())
    # Check the payload of each compressed colorimage before parsing operators.
    def decode(match):
        encoded = match[1].encode("ascii")
        data = zlib.decompress(base64.a85decode(encoded, adobe=True))
        nx, ny = map(int, re.findall(r"(?m)^(\d+) (\d+) 8 \[", body[:match.start()])[-1])
        if len(data) != nx*ny*3:
            raise ValueError("invalid EPS RGB byte count")
        return "false 3 colorimage\n"
    body = re.sub(r"(?s)currentfile /ASCII85Decode filter /FlateDecode filter false 3 colorimage\n(.*?~>)", decode, body)
    for block in re.finditer(r"(?m)^(\d+) (\d+) 8 \[.*\]\s+\{\s*currentfile DataString readhexstring pop\s*\} bind false 3 colorimage\s+([a-fA-F0-9\n]+)", body):
        if len(bytes.fromhex(block[3])) != int(block[1])*int(block[2])*3:
            raise ValueError("incomplete EPS RGB data")
    if not re.search(r"(?m)^showpage\s*(?:%%EOF)?\s*$", body):
        raise ValueError("incomplete EPS")
    types = re.findall(r"/FontType\s+([0-9]+)", prolog)
    glyphs = re.search(r"\b(?:glyphshow|show|xshow|ashow)\b", body)
    fonts = "unverified"
    if glyphs and types and set(types) == {"42"} and "/sfnts" in prolog:
        fonts = "TrueType"
    elif not types and not glyphs and not re.search(r"\b(?:selectfont|findfont|setfont)\b", body):
        fonts = "outline"
    widths = [float(x) for x in re.findall(r"(?m)^[ \t]*([\d.eE+-]+)\s+setlinewidth\b", body)]
    alpha = re.search(r"(?i)\.?(?:setopacityalpha|setshapealpha|setalpha|setblendmode)\b", body)
    dpis = []
    for m in re.finditer(r"(?m)^([\d.eE+-]+) ([\d.eE+-]+) scale\s+/DataString \d+ string def\s+(\d+) (\d+) 8 \[", body):
        sx, sy, nx, ny = map(float, m.groups())
        dpis.extend((nx*72/sx, ny*72/sy))
    if len(dpis) != 2*body.count("colorimage"):
        raise ValueError("unrecognized EPS image transform")
    return dict(format="EPS", pages=len(re.findall(r"(?m)^showpage\b", body)),
                width_mm=(x1-x0)*25.4/72, height_mm=(y1-y0)*25.4/72,
                fonts=fonts, min_line_width_pt=min(widths, default=None),
                transparency="present" if alpha else "none", dpi=min(dpis, default=None))


def preflight(path, req, details=None):
    with path.open("rb") as f:
        magic = f.read(8)
    reader = pdf if magic.startswith(b"%PDF") else eps if magic.startswith(b"%!") else raster
    got = reader(path)
    got["file_size_mb"] = path.stat().st_size/1048576
    if details is not None:
        details.update(pages=got["pages"], ink=got.get("ink", "EPS_structure_only"))
        if "compression" in got:
            details["compression"] = got["compression"]
        if "min_line_width_pt" in got and got["min_line_width_pt"] is None:
            details["strokes"] = "none detected"
        if got["format"] != "TIFF" and got["dpi"] is not None:
            details["dpi_basis"] = "placed bitmap pixels per inch, not native source detail"
    checks = {}

    def check(key, required, passed):
        measured = got[key]
        checks[key] = {"required":required, "measured":measured, "pass":bool(passed)}

    check("format", req["format"], got["format"] == req["format"] and got["pages"] == 1)
    check("width_mm", req["width_mm"], abs(got["width_mm"]-req["width_mm"]) <= .5)
    for k in ("height_mm", "file_size_mb"):
        cap = req["max_"+k]
        check(k, f"<= {cap}", got[k] <= cap + (1e-5 if k == "height_mm" else 0))
    if got["format"] == "TIFF":
        check("dpi", req["dpi"], all(abs(v-req["dpi"]) < .01 for v in got["both"]))
        check("color_mode", req["color_mode"], got["color_mode"] == req["color_mode"])
        if req["compression"] is not None:
            check("compression", req["compression"], got["compression"] == req["compression"])
    else:
        wanted = req["fonts"]
        check("fonts", wanted, got["fonts"] in (("TrueType","embedded") if wanted=="embed" else ("outline",)))
        minimum = req["min_line_width_pt"] or 0
        line = got["min_line_width_pt"]
        check("min_line_width_pt", f">= {minimum}", line is None or line+1e-6 >= minimum)
        if got["dpi"] is not None:
            check("dpi", f">= {req['dpi']}", got["dpi"] >= req["dpi"])
    if not req["transparency_allowed"]:
        check("transparency", "none", got["transparency"] == "none")
    return {"file":path.name, "checks":checks, "all_pass":all(c["pass"] for c in checks.values())}
