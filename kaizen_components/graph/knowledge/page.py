"""The whole-graph page: the template with the project's name as its title and the harness's own logo, read from the
engine root because renderer assets belong to the harness and never to the analyzed project, the payload as JSON inside
a data script element, and the view files concatenated in their run order inside a script element. Every ``<`` of the
payload is written as the JSON escape ``\\u003c`` and every ``</`` of the view as ``<\\/``, because an HTML parser
inside a script element that meets ``<!--`` and then ``<script`` stops recognizing the closing tag, which would swallow
the view into the data."""
import html
import json
import re
from pathlib import Path

from kaizen_components.json_text import json_text
from ...paths import ENGINE_ROOT
from .relationship_contract import validate_payload
from kaizen_components.message_display import capture, exception

COMPONENT = Path(__file__).resolve().parent
VIEW_DIR = COMPONENT / "view"
VIEW_FILES = ("constants.js", "scene.js", "plane.js", "glyphs.js", "view_state.js", "view_draw.js", "view_readout.js", "view_panel.js",
              "view_search.js", "view_control.js", "view_measure.js", "view_listeners.js", "view_install.js")
TEMPLATE = COMPONENT / "page_template.html"
LOGO = ENGINE_ROOT / "vscode_ext" / "media" / "kaizen.svg"
MARKERS = ("<!--TITLE-->", "<!--LOGO-->", "/*DATA*/", "/*SCRIPT*/")
MARKER_SPLIT = re.compile("(" + "|".join(re.escape(marker) for marker in MARKERS) + ")")
FALLBACK_MARK = '<span class="mark"></span>'
DATA_OPEN = '<script id="graph-data" type="application/json">'


def page_title(project):
    """The project's name, marked when it is a linked worktree, as the page's title."""
    return project["name"] + (" (linked worktree)" if project["worktree"] == "linked" else "") + " · repository graph"


def view_script():
    """The view files in run order as one script; a file in the directory that the order does not name is a defect."""
    present = sorted(path.name for path in VIEW_DIR.glob("*.js"))
    if present != sorted(VIEW_FILES):
        raise exception(RuntimeError, 'runtime.manage.graph.page.views', present=capture(present), declared=capture(sorted(VIEW_FILES)))
    return "\n".join((VIEW_DIR / name).read_text(encoding="utf-8").rstrip("\n") + "\n" for name in VIEW_FILES)


def payload_text(data):
    return json_text(data, separators=(",", ":"))


def embed_payload(text):
    return text.replace("<", "\\u003c")


def embed_script(script):
    return script.replace("</", "<\\/")


def embedded_payload(text):
    """The payload text between the data script's opening tag and the closing tag that follows it."""
    start = text.index(DATA_OPEN) + len(DATA_OPEN)
    return text[start:text.index("</script>", start)]


def verify_page(path, data):
    """Prove a rendered page embeds exactly the payload it was rendered from; a mismatch or a missing element is a defect."""
    text = Path(path).read_bytes().decode("utf-8")
    if DATA_OPEN not in text or not text.rstrip().endswith("</html>"):
        raise exception(RuntimeError, 'runtime.manage.graph.page.element')
    if json.loads(embedded_payload(text)) != data:
        raise exception(RuntimeError, 'runtime.manage.graph.page.payload')


def render_page(data, out_path):
    """Write the page for the payload to the path and answer its byte length. The template is split at its four
    markers once and the pieces joined, so a marker's text inside the payload or the view is never a marker."""
    validate_payload(data)
    pieces = MARKER_SPLIT.split(TEMPLATE.read_text(encoding="utf-8"))
    if [piece for piece in pieces if piece in MARKERS] != list(MARKERS):
        raise exception(RuntimeError, 'runtime.manage.graph.page.markers')
    mark = LOGO.read_text(encoding="utf-8").strip() if LOGO.is_file() else FALLBACK_MARK
    fill = {"<!--TITLE-->": html.escape(page_title(data["project"])), "<!--LOGO-->": mark, "/*DATA*/": embed_payload(payload_text(data)), "/*SCRIPT*/": embed_script(view_script())}
    page = "".join(fill.get(piece, piece) for piece in pieces)
    encoded = page.encode("utf-8")
    Path(out_path).write_bytes(encoded)
    return len(encoded)
