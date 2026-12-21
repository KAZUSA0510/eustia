"""Map source display points to a physical page without reflowing the plot."""
from io import BytesIO
import base64
import zlib
import math
import re
import numpy as np
from PIL import Image
import matplotlib as mpl
from matplotlib.backend_bases import RendererBase
from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.figure import Figure
from matplotlib.transforms import Affine2D, Bbox, TransformedPath
from matplotlib.image import AxesImage
from matplotlib.text import Text
from matplotlib.legend import Legend
from matplotlib.offsetbox import AnnotationBbox, OffsetBox
from matplotlib import font_manager as fm


def prepare_fonts(fig, embed):
    """Keep the requested face if it covers the label. Prefer a full match."""
    preferred = ("DejaVu Sans", "STIXGeneral", "DengXian", "SimHei", "Noto Sans CJK SC",
                 "Noto Sans SC", "Microsoft YaHei", "WenQuanYi Zen Hei", "Arial Unicode MS")
    candidates = sorted(fm.fontManager.ttflist, key=lambda f: (
        preferred.index(f.name) if f.name in preferred else len(preferred),
        f.style != 'normal', f.weight != 400, f.fname))
    cache = {}

    def covers(path, chars):
        try:
            if path not in cache:
                font = fm.get_font(path)
                cache[path] = (font, font.scalable)
            face, usable = cache[path]
            return usable and all(face.get_char_index(c) for c in chars)
        except (OSError, RuntimeError, ValueError):
            return False

    for txt in fig.findobj(Text):
        txt.set_usetex(False)
        label = txt.get_text()
        if getattr(txt, "get_parse_math", lambda: True)():
            label = re.sub(r"(?<!\\)\$.*?(?<!\\)\$", "", label)
        chars = frozenset(ord(c) for c in label if not c.isspace())
        if not chars or max(chars) < 128:
            continue
        prop = txt.get_fontproperties().copy()
        if covers(fm.findfont(prop), chars):
            continue
        for entry in candidates:
            if embed and entry.fname.lower().endswith(".otf"):
                continue
            if covers(entry.fname, chars):
                prop.set_file(entry.fname)
                txt.set_fontproperties(prop)
                break


def layout(fig, spec):
    # Lay out once at source size. Include annotations and artists excluded
    # from the layout engine, but keep deliberate axes clipping.
    fig.set_dpi(144)
    canvas = FigureCanvasAgg(fig)
    canvas.draw()
    if hasattr(fig, "set_layout_engine"):
        fig.set_layout_engine("none")
    else:
        fig.set_tight_layout(False)
        fig.set_constrained_layout(False)
    r = canvas.get_renderer()
    boxes = [fig.bbox_inches, fig.get_tightbbox(r)]
    for obj in fig.findobj():
        if not obj.get_visible() or obj.get_in_layout():
            continue
        if isinstance(obj, (Text, Legend, AnnotationBbox, OffsetBox)) or not obj.get_clip_on():
            b = obj.get_tightbbox(r)
            if b is not None and b.width > 0 and b.height > 0 and np.isfinite(b.extents).all():
                boxes.append(b.transformed(fig.dpi_scale_trans.inverted()))
    b = Bbox.union(boxes).padded(max(.075, .012*fig.get_figwidth()))
    w = spec["width_mm"] / 25.4
    limit = spec["max_height_mm"] / 25.4
    h = min(w * b.height / b.width, limit)
    if spec["format"] == "TIFF":
        d = spec["dpi"]
        w = round(w * d) / d
        h = min(round(h * d), math.floor(limit*d + 1e-8)) / d
    elif spec["format"] == "EPS":
        w, h = round(w * 72) / 72, math.floor(h * 72) / 72
    scale = min(w / b.width, h / b.height)
    frame = Bbox.from_bounds(b.x0 - (w/scale - b.width)/2,
                             b.y0 - (h/scale - b.height)/2, w/scale, h/scale)
    return w, h, frame, scale


def white(rgba, forced=None):
    if rgba is None or (len(rgba) > 3 and rgba[3] <= 0):
        return None
    a = forced if forced is not None else (rgba[3] if len(rgba) > 3 else 1)
    if a <= 0:
        return None
    return tuple(float(1-a+a*c) for c in rgba[:3]) + (1.,)


def flatten_pixels(arr):
    if arr.shape[-1] == 3:
        return arr
    rgb = np.empty(arr.shape[:2] + (3,), dtype=np.uint8)
    # Bounded scratch space, even for large micrographs.
    for i in range(0, len(arr), 256):
        a = arr[i:i+256].astype(np.uint16)
        rgb[i:i+256] = 255 - ((255-a[..., :3])*a[..., 3:4]+127)//255
    return rgb


class PlateRenderer(RendererBase):
    """Receive source-space primitives, dispatch native paths, text and images."""
    def __init__(self, real, fig, spec, frame, scale):
        super().__init__()
        self.real = real
        self.size = fig.bbox.size
        self.raster = spec["format"] == "TIFF"
        self.dpi = fig.dpi
        self.k = scale
        self.map = Affine2D().translate(-72*frame.x0, -72*frame.y0).scale(scale)
        # A small guard covers renderer floating point and PS decimal rounding.
        self.lw = float(spec["min_line_width_pt"] or 0) + (0 if self.raster else .002)
        self.eps = spec["format"] == "EPS"
        self.flat = self.eps or not spec["transparency_allowed"]
        self.outline = spec["fonts"] == "outline"

    def flipy(self):
        return self.real.flipy()

    def points_to_pixels(self, points):
        return self.real.points_to_pixels(points)

    def get_canvas_width_height(self):
        return self.size

    def get_text_width_height_descent(self, *a, **kw):
        return self.real.get_text_width_height_descent(*a, **kw)

    def get_image_magnification(self):
        return self.k * self.real.get_image_magnification()

    def option_image_nocomposite(self):
        return True

    def state(self, gc, face=None):
        copy = self.real.new_gc()
        copy.copy_properties(gc)
        box = gc.get_clip_rectangle()
        if box is not None:
            copy.set_clip_rectangle(box.transformed(self.map))
        path, trans = gc.get_clip_path()
        if path is not None:
            copy.set_clip_path(TransformedPath(path, trans + self.map))
        width = gc.get_linewidth()
        if width > 0:
            copy.set_linewidth(max(self.lw, self.k*width))
        if gc.get_hatch() and hasattr(copy, 'set_hatch_linewidth'):
            copy.set_hatch_linewidth(max(self.lw, self.k*gc.get_hatch_linewidth()))
        offset, dash = gc.get_dashes()
        if dash is not None:
            copy.set_dashes(offset*self.k, [x*self.k for x in dash])
        if self.flat:
            forced = gc.get_alpha() if gc.get_forced_alpha() else None
            color = white(gc.get_rgb(), forced)
            face = white(face, forced)
            copy.set_alpha(None)
            if color is None:
                copy.set_linewidth(0.)
            copy.set_foreground(color or (0., 0., 0., 1.), isRGBA=True)
            if gc.get_hatch():
                copy.set_hatch_color(white(gc.get_hatch_color(), forced) or (1.,)*4)
        return copy, face

    def draw_path(self, gc, path, transform, rgbFace=None):
        ctx, face = self.state(gc, rgbFace)
        if ctx.get_linewidth() or face is not None or ctx.get_hatch():
            self.real.draw_path(ctx, path, transform + self.map, face)

    def draw_markers(self, gc, marker_path, marker_trans, path, trans, rgbFace=None):
        ctx, face = self.state(gc, rgbFace)
        if ctx.get_linewidth() or face is not None:
            self.real.draw_markers(ctx, marker_path, marker_trans + Affine2D().scale(self.k),
                                   path, trans + self.map, face)

    def colors(self, src):
        if not self.flat or src is None or not len(src):
            return src
        data = np.array(src, dtype=float, copy=True)
        if data.shape[-1] == 4:
            alpha = data[..., 3:4]
            data[..., :3] = 1 - (1-data[..., :3])*alpha
            data[..., 3] = alpha[..., 0] > 0
        return data

    def draw_quad_mesh(self, gc, master_transform, meshWidth, meshHeight,
                       coordinates, offsets, offsetTrans, facecolors,
                       antialiased, edgecolors):
        if self.raster:
            ctx, _ = self.state(gc)
            return self.real.draw_quad_mesh(ctx, master_transform, meshWidth, meshHeight,
                coordinates, offsets, offsetTrans, self.colors(facecolors),
                antialiased, self.colors(edgecolors))
        return super().draw_quad_mesh(gc, master_transform, meshWidth, meshHeight,
            coordinates, offsets, offsetTrans, facecolors, antialiased, edgecolors)

    def draw_path_collection(self, gc, master_transform, paths, all_transforms,
                             offsets, offset_trans, facecolors, edgecolors, linewidths,
                             linestyles, antialiaseds, urls, offset_position):
        # Keep native repeated-path reuse. Translate the base path once,
        # applying only the linear part of the map to its offsets.
        ctx, _ = self.state(gc)
        lw = np.asarray(linewidths)
        widths = np.where(lw > 0, np.maximum(self.lw, self.k*lw), 0.)
        styles = [(o*self.k, [v*self.k for v in dash]) if dash is not None else (o, None)
                  for o, dash in linestyles]
        self.real.draw_path_collection(ctx, master_transform + self.map, paths, all_transforms,
            offsets, offset_trans + Affine2D().scale(self.k), self.colors(facecolors),
            self.colors(edgecolors), widths, styles, antialiaseds, urls, offset_position)

    def draw_text(self, gc, x, y, s, prop, angle, ismath=False, mtext=None):
        if not s.strip():
            return
        ctx, color = self.state(gc, gc.get_rgb())
        if color is None:
            return
        x, y = self.map.transform((x, y))
        fp = prop.copy()
        fp.set_size(prop.get_size_in_points()*self.k)
        if self.outline:
            RendererBase._draw_text_as_path(self.real, ctx, x, y, s, fp, angle, ismath)
        else:
            self.real.draw_text(ctx, x, y, s, fp, angle, ismath, mtext)

    def draw_image(self, gc, x, y, im, transform=None):
        ctx, _ = self.state(gc)
        if self.flat and im.shape[-1] == 4:
            im = flatten_pixels(im)
        x, y = self.map.transform((x, y))
        if self.raster:
            if im.shape[-1] == 3:
                rgba = np.empty((*im.shape[:2], 4), dtype=np.uint8)
                rgba[..., :3], rgba[..., 3] = im, 255
                im = rgba
            return self.real.draw_image(ctx, x, y, im)
        if transform is not None:
            transform = transform + Affine2D().scale(self.k)
        self.real.draw_image(ctx, x, y, im, transform)

    def draw_gouraud_triangles(self, gc, triangles_array, colors_array, transform):
        ctx, _ = self.state(gc)
        if self.flat and colors_array.shape[-1] == 4:
            colors_array = colors_array.copy()
            colors_array[..., :3] = 1 - (1-colors_array[..., :3])*colors_array[..., 3:]
            colors_array[..., 3] = 1
        self.real.draw_gouraud_triangles(ctx, triangles_array, colors_array, transform+self.map)


def compress_eps(raw):
    """Replace only Matplotlib's hex RGB streams with Level 3 lossless filters."""
    header = b"{\ncurrentfile DataString readhexstring pop\n} bind false 3 colorimage\n"
    def encode(match):
        pixels = bytes.fromhex(match[1].decode("ascii"))
        payload = base64.a85encode(zlib.compress(pixels, 9), wrapcol=110)
        return (b"currentfile /ASCII85Decode filter /FlateDecode filter false 3 colorimage\n"
                + payload + b"~>\n")
    return re.sub(re.escape(header) + rb"([a-fA-F0-9\n]+)(?=grestore)", encode, raw)


def vector(fig, spec, dest, geom):
    w, h, frame, k = geom
    fig.set_dpi(72)
    for obj in fig.findobj():
        if obj.get_rasterized():
            obj.set_rasterized(False)
        if isinstance(obj, AxesImage) and obj.get_interpolation() == 'none':
            obj.set_interpolation('nearest')
    for ax in fig.axes:
        ax.set_rasterization_zorder(None)
    page = Figure(figsize=(w, h))
    page.draw = lambda real: fig.draw(PlateRenderer(real, fig, spec, frame, k))
    fmt = spec["format"].lower()
    buf = BytesIO()
    page.savefig(buf, format=fmt, dpi=spec["dpi"]+1, transparent=False)
    raw = buf.getvalue()
    if fmt == "eps":
        # Older PS backends round marker widths to tenths of a point.
        floor = spec["min_line_width_pt"] or 0
        def enforce(m):
            return ("%g setlinewidth" % max(float(m[1]), floor)).encode("ascii")
        raw = re.sub(rb"(?m)^[ \t]*([0-9.]+) setlinewidth\b", enforce, raw)
        if b"%%Pages:" not in raw:
            raw = raw.replace(b"%%EndComments", b"%%Pages: 1\n%%EndComments", 1)
        if len(raw) > spec["max_file_size_mb"]*1048576 and b"%%LanguageLevel: 3" in raw:
            raw = compress_eps(raw)
    dest.write_bytes(raw)


def tiff(fig, spec, dest, geom):
    w, h, frame, k = geom
    dpi = spec["dpi"]
    class Buffer(BytesIO):
        # Keep a view of Agg's rendered pixels instead of duplicating the canvas.
        def write(self, block):
            self.view = memoryview(block)
            return self.view.nbytes
    buf = Buffer()
    draw = fig.draw
    if not spec["transparency_allowed"]:
        origin = Bbox.from_bounds(0, 0, w, h)
        fig.draw = lambda r: draw(PlateRenderer(r, fig, spec, origin, 1.))
    try:
        fig.savefig(buf, format="rgba", dpi=k*dpi*(1+1e-10), bbox_inches=frame,
                    transparent=False, facecolor=fig.get_facecolor())
    finally:
        fig.draw = draw
    dims = (round(w*dpi), round(h*dpi))
    if buf.view.nbytes != dims[0]*dims[1]*4:
        raise ValueError("unexpected Agg canvas dimensions")
    im = Image.frombuffer("RGBA", dims, buf.view, "raw", "RGBA", 0, 1)
    base = Image.new("RGB", dims, "white")
    base.paste(im, mask=im.getchannel("A"))
    del im, buf
    FigureCanvasAgg(fig)
    mode = {"RGB":"RGB", "CMYK":"CMYK", "Grayscale":"L"}[spec["color_mode"]]
    if mode != "RGB":
        base = base.convert(mode)
    # A null compression requirement leaves the codec open.
    raw_bytes = dims[0]*dims[1]*len(base.getbands()) + 256
    compress = spec["compression"] == "LZW" or raw_bytes > spec["max_file_size_mb"]*1048576
    codec = "tiff_lzw" if compress else "raw"
    base.save(dest, format="TIFF", compression=codec, dpi=(dpi, dpi))


def export(fig, spec, dest):
    with mpl.rc_context({"pdf.fonttype":42, "ps.fonttype":42, "pdf.use14corefonts":False,
                         "ps.useafm":False, "ps.usedistiller":None, "pdf.compression":9,
                         "text.usetex":False, "savefig.bbox":None,
                         "savefig.transparent":False, "image.composite_image":False,
                         "hatch.linewidth":max(mpl.rcParams['hatch.linewidth'],
                                              spec['min_line_width_pt'] or 0)}):
        prepare_fonts(fig, spec['fonts'] == 'embed')
        geom = layout(fig, spec)
        (tiff if spec["format"] == "TIFF" else vector)(fig, spec, dest, geom)
