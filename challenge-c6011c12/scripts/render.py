"""Render the final SVG, never a second sketch. Uses existing local backends."""
import io
import shutil
import struct
import subprocess
import tempfile
from pathlib import Path
import zlib

from svgkit import add, need, parse_svg, tag, view, xml
from geometry import style_for


def png_check(raw, pixels=None):
    need(raw.startswith(b"\x89PNG\r\n\x1a\n"), "not a PNG")
    at, tags = 8, []
    while at + 12 <= len(raw):
        size, key = struct.unpack(">I4s", raw[at:at+8])
        end = at + 8 + size
        need(end + 4 <= len(raw), "truncated PNG")
        need(zlib.crc32(raw[at+4:end]) == int.from_bytes(raw[end:end+4], "big"), "PNG checksum error")
        tags.append(key)
        at = end + 4
    need(tags and tags[0] == b"IHDR" and b"IDAT" in tags and tags[-1] == b"IEND", "invalid PNG chunks")
    w, h = struct.unpack(">II", raw[16:24])
    need(w and h and (not pixels or [w, h] == list(pixels)), f"unexpected PNG {w}x{h}, expected {pixels}")
    result = {"pixels": [w, h], "checked": "chunks"}
    try:
        from PIL import Image
    except ImportError:
        return result
    im = Image.open(io.BytesIO(raw)).convert("RGBA")
    bounds = im.getchannel("A").getbbox()
    need(bounds is not None, "fully transparent PNG")
    flat = Image.new("RGB", im.size, "white")
    flat.paste(im, mask=im.getchannel("A"))
    need(any(a != b for a, b in flat.getextrema()) or im.getchannel("A").getextrema()[0] < 255, "solid PNG")
    result["checked"] = "chunks+decode"
    return result


def local_command(args, raw=None):
    p = subprocess.run(args, input=raw, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=45)
    need(p.returncode == 0, (p.stderr or p.stdout).decode(errors="replace")[:350])
    return p.stdout


def sampling(name, raw, width, height):
    if name == "resvg_py" and b"data:image/" in raw and width*height <= 3200000:
        try:
            import PIL
            return 3 if width*height <= 1400000 else 2
        except ImportError:
            pass
    return 1


def engine(name, raw, width, height, factor=None):
    if name == "cairosvg":
        import cairosvg
        return cairosvg.svg2png(bytestring=raw, output_width=width, output_height=height)
    if name == "resvg_py":
        import resvg_py
        factor = factor or sampling(name,raw,width,height)
        png = resvg_py.svg_to_bytes(svg_string=raw.decode("utf-8-sig"), width=width*factor, height=height*factor)
        if factor > 1:
            from PIL import Image
            buffer = io.BytesIO()
            Image.open(io.BytesIO(png)).resize((width, height), Image.Resampling.LANCZOS).save(buffer, "PNG")
            return buffer.getvalue()
        return png
    if name == "rsvg-convert" and shutil.which(name):
        return local_command([name, "-w", str(width), "-h", str(height)], raw)
    if name == "inkscape" and shutil.which(name):
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / "final.svg"
            dest = Path(tmp) / "preview.png"
            source.write_bytes(raw)
            local_command([name, str(source), "--export-type=png", "--export-filename=" + str(dest),
                           "--export-width=" + str(width), "--export-height=" + str(height)])
            return dest.read_bytes()
    if name == "sharp" and shutil.which("node"):
        program = """const s=require('sharp'),b=require('fs').readFileSync(0);
s(b,{density:144}).resize(+process.argv[1],+process.argv[2],{fit:'fill'})
.png().toBuffer().then(x=>process.stdout.write(x)).catch(e=>{console.error(e);process.exit(1)})"""
        return local_command(["node", "-e", program, str(width), str(height)], raw)
    raise ImportError(name)


def glyph_warnings(doc, name):
    """Look for blank or identical .notdef glyphs in a short same-backend specimen."""
    try:
        from PIL import Image
    except ImportError:
        return ["Pillow unavailable, check scientific symbols visually"]
    import unicodedata
    parents = {e:p for p in doc.iter() for e in p}
    sets = {}
    for elem in doc.iter():
        if tag(elem) not in ("text","tspan","textPath"):
            continue
        text = (elem.text or "")+"".join(c.tail or "" for c in elem)
        special = {c for c in text if ord(c)>126 and unicodedata.category(c)[0] not in "ZCM"}
        if not special:
            continue
        a = style_for(elem,parents)
        style = (a.get("font-family","sans-serif"), a.get("font-weight","normal"), a.get("font-style","normal"))
        sets.setdefault(style,set()).update(special)
    if not sets:
        return []
    rows, warnings = [], []
    for style, chars in sets.items():
        for c in ("\u0378","\u0379",*sorted(chars)):
            rows.append((style,c))
    if len(rows)>256:
        warnings.append("glyph probe limited to first 256 font/character pairs")
        rows = rows[:256]
    n = 16
    w,h = 64*n,64*((len(rows)+n-1)//n)
    sheet = add(None,"svg",width=w,height=h,viewBox=f"0 0 {w} {h}")
    for i,((family,weight,slant),c) in enumerate(rows):
        add(sheet,"text",x=(i%n)*64+10,y=(i//n)*64+44,font_family=family,
            font_size=32,font_style=slant,font_weight=weight,fill="black").text=c
    sample = Image.open(io.BytesIO(engine(name,xml(sheet),w,h))).convert("RGBA").getchannel("A")
    missing, bad = {}, {}
    for i,(style,c) in enumerate(rows):
        x,y = (i%n)*64,(i//n)*64
        tile = sample.crop((x,y,x+64,y+64))
        if c in ("\u0378","\u0379"):
            missing.setdefault(style,set()).add(tile.tobytes())
        elif not tile.getbbox() or tile.tobytes() in missing[style]:
            bad.setdefault(style,[]).append(f"{c} U+{ord(c):04X}")
    for style, chars in bad.items():
        warnings.append(f"possible missing glyphs ({name}, {style[0]}): " + ", ".join(chars[:15]))
    return warnings


def preview(raw, pixels=None, renderer="auto"):
    doc = parse_svg(raw)
    _, _, w, h = view(doc)
    if isinstance(pixels, int):
        pixels = [pixels, round(pixels * h / w)]
    width, height = pixels or [round(w), round(h)]
    need(all(isinstance(i, int) and i > 0 for i in (width, height)), "PNG needs positive integer pixels")
    need(abs(width * h - height * w) <= max(w, h), "PNG aspect differs from SVG viewBox")
    errors, fallback = [], None
    names = ["resvg_py", "rsvg-convert", "inkscape", "cairosvg", "sharp"] if renderer == "auto" else [renderer]
    for name in names:
        try:
            data = engine(name, raw, width, height)
            stats = png_check(data, (width, height))
            try:
                notes = glyph_warnings(doc,name)
            except Exception as exc:
                notes = ["glyph probe unavailable, inspect visually: "+str(exc)[:120]]
            log = dict(stats, renderer=name, glyph_review=notes, sampling=sampling(name,raw,width,height))
            if renderer == "auto" and any("missing glyphs" in n for n in notes):
                if fallback is None:
                    fallback = data, log
                errors.extend(notes)
                continue
            if fallback and notes:
                continue
            if fallback:
                log["font_fallback"] = fallback[1]["glyph_review"]
            return data, log
        except Exception as exc:
            errors.append(name + ": " + str(exc)[:160])
    if fallback:
        return fallback
    raise ValueError("PNG export failed. " + " | ".join(errors))


if __name__ == "__main__":
    import argparse
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("svg", type=Path)
    p.add_argument("png", type=Path)
    p.add_argument("--width", type=int)
    p.add_argument("--renderer", default="auto")
    args = p.parse_args()
    data, info = preview(args.svg.read_bytes(), args.width, args.renderer)
    args.png.parent.mkdir(parents=True, exist_ok=True)
    args.png.write_bytes(data)
    print(info)
