"""The panel drawn over a 3D view while the updater reads a model (#15).

Only drawing: a dark panel in the middle of the view with a title, a detail
line, a bar and what is being done. The operator in `__init__.py` decides what
it shows and when.
"""

import blf
import gpu
from gpu_extras.batch import batch_for_shader

BACKGROUND = (0.11, 0.11, 0.11, 0.94)
TRACK = (0.24, 0.24, 0.24, 1.0)
FILL = (0.28, 0.45, 0.78, 1.0)          # close to the blue of Blender's selected buttons
TEXT = (0.93, 0.93, 0.93, 1.0)
DIM = (0.68, 0.68, 0.68, 1.0)


def _rect(x, y, w, h, colour):
    shader = gpu.shader.from_builtin('UNIFORM_COLOR')
    batch = batch_for_shader(shader, 'TRIS', {"pos": [(x, y), (x + w, y), (x + w, y + h), (x, y + h)]},
                             indices=[(0, 1, 2), (0, 2, 3)])
    shader.bind()
    shader.uniform_float("color", colour)
    batch.draw(shader)


def _text(x, y, text, size, colour):
    blf.size(0, size)
    blf.color(0, *colour)
    blf.position(0, x, y, 0)
    blf.draw(0, text)


def _fit(text, size, width):
    """The text, shortened with … to fit the width."""
    blf.size(0, size)
    if blf.dimensions(0, text)[0] <= width:
        return text
    while len(text) > 1 and blf.dimensions(0, text + "…")[0] > width:
        text = text[:-1]
    return text + "…"


def draw_panel(region, title, detail, label, fraction, scale=1.0):
    """Draw the panel centred in the region; fraction 0-1 fills the bar."""
    pad, bar_h = 16 * scale, 6 * scale
    title_size, text_size = 14 * scale, 11 * scale
    w = min(region.width - 2 * pad, 380 * scale)
    h = pad * 2 + title_size + text_size * 2 + bar_h + 26 * scale
    if w < 60 * scale or region.height < h:
        return
    x, y = (region.width - w) / 2, (region.height - h) / 2
    inner = w - 2 * pad

    gpu.state.blend_set('ALPHA')
    _rect(x, y, w, h, BACKGROUND)
    top = y + h - pad - title_size
    _text(x + pad, top, _fit(title, title_size, inner), title_size, TEXT)
    top -= text_size + 8 * scale
    _text(x + pad, top, _fit(detail, text_size, inner), text_size, DIM)
    top -= bar_h + 12 * scale
    _rect(x + pad, top, inner, bar_h, TRACK)
    _rect(x + pad, top, inner * max(0.0, min(1.0, fraction)), bar_h, FILL)
    top -= text_size + 10 * scale
    _text(x + pad, top, _fit(label, text_size, inner), text_size, TEXT)
    gpu.state.blend_set('NONE')
