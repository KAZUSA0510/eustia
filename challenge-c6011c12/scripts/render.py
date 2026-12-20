"""Render the final SVG, never a second sketch. Uses existing local backends."""
import io
import shutil
import struct
import subprocess
import tempfile
from pathlib import Path
import zlib

from svgkit import need, parse_svg, view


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


def engine(name, raw, width, height):
    if name == "cairosvg":
        import cairosvg
        return cairosvg.svg2png(bytestring=raw, output_width=width, output_height=height)
    if name == "resvg_py":
        import resvg_py
        factor = 1
        if b"data:image/" in raw and width * height <= 3200000:
            try:
                from PIL import Image
                factor = 3 if width * height <= 1400000 else 2
            except ImportError:
                pass
        png = resvg_py.svg_to_bytes(svg_string=raw.decode("utf-8-sig"), width=width*factor, height=height*factor)
        if factor > 1:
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


def preview(raw, pixels=None, renderer="auto"):
    _, _, w, h = view(parse_svg(raw))
    if isinstance(pixels, int):
        pixels = [pixels, round(pixels * h / w)]
    width, height = pixels or [round(w), round(h)]
    need(all(isinstance(i, int) and i > 0 for i in (width, height)), "PNG needs positive integer pixels")
    need(abs(width * h - height * w) <= max(w, h), "PNG aspect differs from SVG viewBox")
    errors = []
    names = ["resvg_py", "rsvg-convert", "inkscape", "cairosvg", "sharp"] if renderer == "auto" else [renderer]
    for name in names:
        try:
            data = engine(name, raw, width, height)
            stats = png_check(data, (width, height))
            return data, dict(stats, renderer=name)
        except Exception as exc:
            errors.append(name + ": " + str(exc)[:160])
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
