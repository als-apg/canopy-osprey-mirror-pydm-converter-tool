"""React/Canopy target entry point: dispatch ``.edl``/``.ui``/``.bob`` -> Screen IR JSON.

This is the ``--target react`` half of the converter. It picks the front-end adapter
by file suffix and writes ``*.screen.json``. The legacy ``--target pydm`` path
(``edm/converter.py``, which writes ``.ui``) is untouched.

TSX is intentionally not produced here — that is the Screen Builder's eject path
(``@canopy/emitters``); this side stops at the runtime-renderable IR JSON.
"""

from __future__ import annotations

import logging
import os
import shutil
import tempfile
from collections.abc import Iterable, Iterator
from importlib.resources import files
from pathlib import Path
from typing import Literal

from pydmconverter.bob.ir_adapter import bob_file_to_ir
from pydmconverter.caqtdm.ir_adapter import SOURCE_TYPE as CAQTDM_SOURCE_TYPE
from pydmconverter.caqtdm.ir_adapter import caqtdm_file_to_ir
from pydmconverter.caqtdm.parser import is_caqtdm_ui
from pydmconverter.caqtdm.widgets.include import prc_screen_source, prc_to_ui
from pydmconverter.caqtdm.widgets.misc_displays import MIME_ICON
from pydmconverter.caqtdm.widgets.navigation import MENU_ICON
from pydmconverter.colors import SchemeLike
from pydmconverter.edm.display_roots import path_below_root, resolve_display_roots
from pydmconverter.edm.ir_adapter import edm_file_to_ir
from pydmconverter.edm.parser_helpers import SearchPaths
from pydmconverter.ir.emit import write_screen_json
from pydmconverter.ir.model import Rule, RuleCondition, RulePV, ScreenIR, WidgetNode
from pydmconverter.ir.registry import RegistryClient
from pydmconverter.scheme import contains_color_role
from pydmconverter.ui.ir_adapter import ui_file_to_ir

logger = logging.getLogger(__name__)

_ADAPTERS = {".edl": edm_file_to_ir, ".ui": ui_file_to_ir, ".bob": bob_file_to_ir}
SUPPORTED_SUFFIXES = tuple(_ADAPTERS)

#: File suffixes an image prop names; a prop value ending in one is an image asset.
IMAGE_SUFFIXES = (".gif", ".png", ".jpg", ".jpeg", ".bmp", ".svg", ".xpm")
IMAGE_MISSING_WARNING = "image {file!r} is not found beside the source ({source}); not copied, so it will not show"
IMAGE_OUTSIDE_WARNING = "image {file!r} is not a path below the screen's folder; not copied, so it may not show"
#: Icons caQtDM draws from its own program: a caMimeDisplay's and a Menu caRelatedDisplay's.
PACKAGED_ICONS = (MIME_ICON, MENU_ICON)
PRC_MISSING_WARNING = (
    "prc file {file!r} is not found beside the source ({source}); its screen {screen!r} is not written"
)


def convert_to_ir(
    input_path: str | Path,
    *,
    registry: RegistryClient | None = None,
    color_list_path: str | Path | None = None,
    calc_list_path: str | Path | None = None,
    site: str | None = None,
    color_def_path: str | Path | None = None,
    scheme: SchemeLike | None = None,
    search_paths: SearchPaths = None,
    confine_file_refs: bool = False,
    display_roots: SearchPaths = None,
) -> ScreenIR:
    """Parse an ``.edl``, ``.ui`` or ``.bob`` file into a Screen IR, dispatching by suffix.

    A ``.ui`` file holding any caQtDM widget class (:func:`~pydmconverter.caqtdm.parser.is_caqtdm_ui`)
    goes to :func:`~pydmconverter.caqtdm.ir_adapter.caqtdm_file_to_ir`; every other ``.ui`` file
    goes to :func:`ui_file_to_ir`.

    ``color_list_path`` (``.edl`` inputs only) points at an EDM ``colors.list`` palette
    used to resolve "index N" color props; when omitted it is located via (in order)
    the ``EDMCOLORFILE`` env var, ``$EDMFILES/colors.list``, then ``/etc/edm/colors.list``.
    ``color_def_path`` (``.bob`` inputs only) names a Phoebus ``color.def`` whose entries
    overlay the built-in named colours; when omitted only the built-in names resolve.
    ``scheme`` (``.edl`` and ``.bob`` inputs) is a flattened colour scheme whose imported names
    (``import.edm`` / ``import.phoebus``) become colour roles: any object exposing ``.flat``,
    ``.imports``, ``.sources`` and ``.meta`` with the shapes :mod:`pydmconverter.scheme`
    documents (:class:`~pydmconverter.colors.SchemeLike`), such as the converter's own
    :func:`~pydmconverter.scheme.load_scheme` result or the flattening result Canopy passes.
    The result is stamped ``schema_version`` ``"1.1"`` iff it carries a
    role (:func:`pydmconverter.scheme.stamp_schema_version`); it is never validated here.

    ``search_paths`` (``.edl`` inputs only) are extra directories (a single directory
    or a sequence) searched, like ``EDMDATAFILES``, for symbol files and ``calc.list``.
    ``confine_file_refs`` is for untrusted input: file names taken from it (``.edl``
    symbol files, a ``.ui`` PyDMTemplateRepeater's ``dataSource``/``templateFilename``,
    a ``.bob`` script or execute-action ``file``) are read only from inside the file's
    own directory or, for ``.edl``, ``search_paths``, never ``EDMDATAFILES`` (see
    :func:`convert_bytes`, :func:`edm_file_to_ir`, :func:`ui_file_to_ir` and
    :func:`bob_file_to_ir`).

    ``display_roots`` are absolute directories whose display names become root-relative
    in an ``.edl`` input (see :mod:`pydmconverter.edm.display_roots`), and which a caQtDM
    file's ``metadata.source.sourceFile`` is relative to (the file's name when none holds
    it); when omitted they come from the ``PYDMCONVERTER_DISPLAY_ROOTS`` env var.
    """
    # By name, not Path.suffix, which is "" for a file named just ".edl".
    suffix = next((s for s in _ADAPTERS if Path(input_path).name.lower().endswith(s)), Path(input_path).suffix.lower())
    adapter = _ADAPTERS.get(suffix)
    if adapter is None:
        raise ValueError(f"--target react supports {', '.join(SUPPORTED_SUFFIXES)} inputs, not {suffix!r}")
    if suffix == ".edl":
        ir = edm_file_to_ir(
            input_path,
            registry=registry,
            color_list_path=color_list_path,
            calc_list_path=calc_list_path,
            site=site,
            search_paths=search_paths,
            confine_file_refs=confine_file_refs,
            scheme=scheme,
            display_roots=display_roots,
        )
    elif suffix == ".bob":
        ir = bob_file_to_ir(
            input_path,
            registry=registry,
            color_def_path=color_def_path,
            scheme=scheme,
            confine_file_refs=confine_file_refs,
        )
    elif is_caqtdm_ui(input_path):
        # caQtDM shares the .ui suffix with PyDM, so the content decides: any caQtDM widget class.
        ir = caqtdm_file_to_ir(
            input_path, registry=registry, confine_file_refs=confine_file_refs, display_roots=display_roots
        )
    else:
        ir = ui_file_to_ir(input_path, registry=registry, confine_file_refs=confine_file_refs)
    # Stamp here, the one point every entry point flows through, so callers that take the ScreenIR (not the
    # written JSON) see the right version. Role-free screens keep "1.0" and are byte-identical to before.
    ir.schema_version = "1.1" if _has_color_role(ir) else "1.0"
    return ir


def _has_color_role(ir: ScreenIR) -> bool:
    """Whether the screen carries a well-formed ``ColorRole``: what :func:`pydmconverter.scheme.stamp_schema_version`
    decides on the wire doc, read off the model instead, so stamping does not serialise the screen a second time.

    A role can sit only in a widget's ``props`` (at any depth), in a rule's condition values or in a rule's
    ``default``: every other field of the model is typed as a string, a number or a model of those, so this walk
    sees everything the wire doc would show.
    """

    def walk(node: WidgetNode) -> bool:
        if contains_color_role(node.props):
            return True
        for rule in node.rules:
            if contains_color_role(rule.default) or any(contains_color_role(c.value) for c in rule.conditions):
                return True
        return any(walk(child) for child in node.children)

    return walk(ir.root)


def convert_bytes(
    data: bytes,
    *,
    kind: Literal["edl", "ui", "bob"],
    registry: RegistryClient | None = None,
    color_list_path: str | Path | None = None,
    calc_list_path: str | Path | None = None,
    site: str | None = None,
    color_def_path: str | Path | None = None,
    scheme: SchemeLike | None = None,
    filename: str | None = None,
    search_paths: SearchPaths = None,
    confine_file_refs: bool = True,
    display_roots: SearchPaths = None,
) -> ScreenIR:
    """Parse raw ``.edl``/``.ui``/``.bob`` bytes into a Screen IR, keyed on ``kind``.

    For HTTP callers (the Screen Builder uploads screens as bytes, a browser cannot
    hand the backend a server path), so callers need not spill uploads to disk. The
    EDM parser reads from a path, so the bytes are staged in a temp file scoped to
    this call rather than in every caller.

    ``filename`` is the upload's original file name. Its basename (directories are
    stripped; a missing ``.{kind}`` suffix is appended) names the staged file, so the
    screen id and EDM title come from it. Without it, or when the filesystem cannot
    hold that name, they are ``"screen"``.

    ``search_paths`` (``kind="edl"`` only) are extra directories (a single directory or
    a sequence) searched, like ``EDMDATAFILES``, for symbol files (activeSymbolClass)
    and ``calc.list``: the staged file's own directory is a private temp dir, so
    siblings of the original file are only found through here (e.g. the directory of
    an extracted archive).

    ``confine_file_refs`` is on by default, because ``data`` is usually untrusted (a
    user upload). File names inside the input come verbatim from the bytes, so without
    it an absolute name or ``..`` can read any file the process can reach and inline it
    into the returned IR. Pass ``False`` only for trusted input that needs EDM's own
    lookups (``EDMDATAFILES``, the CWD). With the flag on:

    - ``kind="edl"``: an activeSymbolClass ``file`` is read only if it resolves inside
      the private staging dir or one of ``search_paths`` (any of them: a
      ``../sibling/x`` name between two search paths is fine). Absolute names, and
      anything resolving outside all of them (``..``, a symlink pointing elsewhere),
      are rejected before any existence check and never read. The symbol is left as
      an empty group, warned as "outside the search paths" when no directory could
      hold the name and as not found otherwise. ``EDMDATAFILES`` and its ``.`` (CWD)
      default are not searched, and empty ``search_paths`` entries are ignored: pass
      every allowed root explicitly.
    - ``kind="ui"``: a PyDMTemplateRepeater's ``dataSource`` and ``templateFilename``
      must resolve inside the staged file's directory, which holds only the upload,
      so in practice the repeater becomes a placeholder with a warning.
    - ``kind="bob"``: a ``<script file=...>`` or execute-action script ``file`` is read
      only if it resolves inside the staged file's directory; any other name is carried
      as its path, never read, with a warning on its node.

    ``color_list_path`` (``kind="edl"`` only) points at an EDM ``colors.list`` palette
    used to resolve "index N" color props; when omitted it falls back to the
    ``EDMCOLORFILE`` env var, then ``$EDMFILES/colors.list``, then ``/etc/edm/colors.list``.
    ``color_def_path`` (``kind="bob"`` only) names a Phoebus ``color.def`` whose entries
    overlay the built-in named colours; when omitted only the built-in names resolve.
    ``scheme`` is a flattened colour scheme, any :class:`~pydmconverter.colors.SchemeLike`
    (Canopy passes its own flattening result here); see :func:`convert_to_ir`.

    ``display_roots`` (``kind="edl"`` only) are absolute directories whose display
    names become root-relative (see :mod:`pydmconverter.edm.display_roots`); when
    omitted they come from the ``PYDMCONVERTER_DISPLAY_ROOTS`` env var. An uploaded caQtDM
    screen has no place under one: it records the upload's file name.
    """
    if kind not in ("edl", "ui", "bob"):
        raise ValueError(f"convert_bytes kind must be 'edl', 'ui' or 'bob', not {kind!r}")
    # Fixed basename in a private temp dir -> a deterministic screen id (not a random
    # temp stem), and conversion of identical bytes is byte-stable.
    tmp_dir = Path(tempfile.mkdtemp(prefix="pydmconv-"))
    try:
        staged = tmp_dir / _staged_name(filename, kind)
        try:
            staged.write_bytes(data)
        except OSError as exc:
            # The upload's name can be too long or hold characters this filesystem
            # reserves; fall back to the fixed name rather than failing the conversion.
            if staged.name == f"screen.{kind}":
                raise
            logger.warning("Cannot stage upload as %r (%s); using screen.%s", filename, exc, kind)
            staged = tmp_dir / f"screen.{kind}"
            staged.write_bytes(data)
        ir = convert_to_ir(
            staged,
            registry=registry,
            color_list_path=color_list_path,
            calc_list_path=calc_list_path,
            site=site,
            color_def_path=color_def_path,
            scheme=scheme,
            search_paths=search_paths,
            confine_file_refs=confine_file_refs,
            display_roots=display_roots,
        )
        if ir.metadata.source.type == CAQTDM_SOURCE_TYPE:
            ir.metadata.source.source_file = staged.name  # never the staging folder, also under a display root
        return ir
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)


def _staged_name(filename: str | None, kind: str) -> str:
    """Basename for a staged upload: ``filename`` without its directories (it must
    not escape the temp dir), with the ``.{kind}`` suffix the dispatcher keys on;
    ``screen.{kind}`` when no usable name is given."""
    name = Path(filename.replace("\\", "/")).name if filename else ""
    if name in ("", ".", "..") or "\x00" in name:
        return f"screen.{kind}"
    if Path(name).suffix.lower() != f".{kind}":
        name = f"{name}.{kind}"
    return name


def _screen_json_path(input_path: Path, output_path: Path) -> Path:
    """Normalize the output to a ``*.screen.json`` path."""
    if output_path.suffix.lower() == ".json":
        return output_path
    return output_path.parent / f"{output_path.stem or input_path.stem}.screen.json"


def _with_source_file(ir: ScreenIR, source: Path, root: Path, display_roots: SearchPaths = None) -> ScreenIR:
    """Stamp ``metadata.source.source_file`` on a screen converted from a ``.bob`` or caQtDM file:
    ``source``'s path relative to the conversion ``root``, with forward slashes. A caQtDM file
    under one of ``display_roots`` is relative to that instead. Other input types are left as
    they are."""
    is_caqtdm = ir.metadata.source.type == CAQTDM_SOURCE_TYPE
    if not is_caqtdm and not source.name.lower().endswith(".bob"):
        return ir
    below = path_below_root(source, resolve_display_roots(display_roots)) if is_caqtdm else None
    ir.metadata.source.source_file = below or source.relative_to(root).as_posix()
    return ir


def convert_file(
    input_path: str | Path,
    output_path: str | Path,
    *,
    override: bool = False,
    registry: RegistryClient | None = None,
    color_list_path: str | Path | None = None,
    calc_list_path: str | Path | None = None,
    site: str | None = None,
    color_def_path: str | Path | None = None,
    scheme: SchemeLike | None = None,
    display_roots: SearchPaths = None,
) -> Path:
    """Convert one ``.edl``/``.ui``/``.bob`` file to ``*.screen.json``; return the output path.

    ``color_list_path`` (``.edl`` inputs only) points at an EDM ``colors.list`` palette
    used to resolve "index N" color props; when omitted it falls back to the
    ``EDMCOLORFILE`` env var, then ``$EDMFILES/colors.list``, then ``/etc/edm/colors.list``.
    ``color_def_path`` (``.bob`` inputs only) names a Phoebus ``color.def`` whose entries
    overlay the built-in named colours; when omitted only the built-in names resolve.
    ``scheme`` is a flattened colour scheme; see :func:`convert_to_ir`.

    ``display_roots`` are absolute directories whose display names become root-relative
    in an ``.edl`` input (see :mod:`pydmconverter.edm.display_roots`), and which a caQtDM
    file's own recorded path is relative to (below); when omitted they come from the
    ``PYDMCONVERTER_DISPLAY_ROOTS`` env var.

    A ``.bob`` or caQtDM input's screen records the file's name as
    ``metadata.source.sourceFile``: the conversion root of a single file is its own directory.
    A caQtDM file under a display root records its path relative to that root.
    """
    inp = Path(input_path)
    out = _screen_json_path(inp, Path(output_path))
    if out.is_file() and not override:
        raise FileExistsError(f"Output file '{out}' already exists. Use --override or -o to overwrite it.")
    ir = convert_to_ir(
        inp,
        registry=registry,
        color_list_path=color_list_path,
        calc_list_path=calc_list_path,
        site=site,
        color_def_path=color_def_path,
        scheme=scheme,
        display_roots=display_roots,
    )
    return _write_screen(_with_source_file(ir, inp, inp.parent, display_roots), inp, out, registry)


def _write_screen(ir: ScreenIR, source: Path, out: Path, registry: RegistryClient | None) -> Path:
    """Write ``ir`` to ``out`` with the files a caQtDM screen needs beside it (images, ``.prc`` screens)."""
    copy_image_assets(ir, source.parent, out.parent)
    write_prc_screens(ir, source.parent, out.parent, registry=registry)
    return write_screen_json(ir, out)


def copy_image_assets(ir: ScreenIR, source_dir: Path, output_dir: Path) -> list[Path]:
    """Copy the image files a caQtDM screen names to the same relative path beside its output.

    caQtDM loads a ``caImage`` file, a ``QLabel`` pixmap or a button icon from the screen's
    folder at run time; the runtime fetches it relative to the ``.screen.json``. Every prop
    value that names an image (a relative path ending in an image suffix, no macro, no URL) is
    copied from ``source_dir`` to ``output_dir``; one missing at the source, or that leaves the
    screen's folder, warns on its node instead. One of :data:`PACKAGED_ICONS`
    missing at the source is written from the converter's package data instead, once per output
    directory. Other front-ends are untouched. Returns the files written.
    """
    if ir.metadata.source.type != CAQTDM_SOURCE_TYPE:
        return []
    copied: list[Path] = []
    for node in _walk_nodes(ir.root):
        for value in node.props.values():
            if not isinstance(value, str) or not value.lower().endswith(IMAGE_SUFFIXES):
                continue
            if "${" in value or "$(" in value or "://" in value:
                continue
            relative = Path(value.replace("\\", "/"))
            if relative.is_absolute() or ".." in relative.parts:
                _note(node, IMAGE_OUTSIDE_WARNING.format(file=value))
                continue
            source = source_dir / relative
            if not source.is_file():
                if value in PACKAGED_ICONS and node.type == "regular-button":
                    if (written := _write_packaged_icon(value, output_dir)) is not None:
                        copied.append(written)
                    continue
                _note(node, IMAGE_MISSING_WARNING.format(file=value, source=source_dir.absolute().name))
                continue
            target = output_dir / relative
            if target.exists() and target.samefile(source):
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source, target)
            copied.append(target)
    return copied


def packaged_icon(name: str) -> bytes:
    """The bytes of one of :data:`PACKAGED_ICONS`."""
    return files("pydmconverter.caqtdm").joinpath("data", name).read_bytes()


def _write_packaged_icon(name: str, output_dir: Path) -> Path | None:
    """Write a packaged icon as ``output_dir/name``; the path, or ``None`` when it is already there."""
    data = packaged_icon(name)
    target = output_dir / name
    if target.is_file() and target.read_bytes() == data:
        return None
    output_dir.mkdir(parents=True, exist_ok=True)
    target.write_bytes(data)
    return target


def prc_file_to_ir(
    input_path: str | Path,
    *,
    registry: RegistryClient | None = None,
    macro_sets: list[dict[str, str]] | None = None,
) -> ScreenIR:
    """Convert a caQtDM ``.prc`` file to the Screen IR of the screen ``<stem>.prc.screen.json``.

    caQtDM's prc parser turns the file into a ``.ui`` document;
    :func:`~pydmconverter.caqtdm.widgets.include.prc_to_ui` does the same, and that document is
    converted like any caQtDM screen. What the generation cannot carry warns on the root.
    ``macro_sets`` are the macros of the includes that show the file; labels are sized for them.
    """
    path = Path(input_path)
    document, warnings = prc_to_ui(path.read_text(encoding="utf-8", errors="replace"), path.name, macro_sets)
    with tempfile.TemporaryDirectory() as directory:
        staged = Path(directory) / f"{path.name}.ui"  # its stem, test.prc, is the screen id
        staged.write_text(document, encoding="utf-8")
        ir = caqtdm_file_to_ir(staged, registry=registry)
    for message in warnings:
        _note(ir.root, message)
    _prc_major_text(ir)
    ir.schema_version = "1.1" if _has_color_role(ir) else "1.0"
    return ir


def _prc_major_text(ir: ScreenIR) -> None:
    """Give each prc readout caQtDM's text colour at MAJOR.

    The prc readouts are caLineEdit Alarm_Default onBackground (parseprcfile.cpp:743-745). At MAJOR
    caQtDM sets the stylesheet's text colour to the widget's own background, white in a prc file
    (calineedit.cpp:193-201, the ``caLineEdit {background: white}`` sheet the parser writes), so the
    text is white on red; the alarm rule recolours only the background. A second rule on
    ``foregroundColor`` carries it.
    """
    nodes = list(_walk_nodes(ir.root))
    used = [int(rule.id[2:]) for node in nodes for rule in node.rules if rule.id[2:].isdigit()]
    next_id = max(used, default=0) + 1
    for node in nodes:
        background, foreground = node.props.get("backgroundColor"), node.props.get("foregroundColor")
        alarm = next(
            (r for r in node.rules if r.name == "alarm color" and r.target_property == "backgroundColor"), None
        )
        if alarm is None or not isinstance(background, str) or not isinstance(foreground, str):
            continue
        if any(rule.target_property == "foregroundColor" for rule in node.rules):
            continue
        node.rules.append(
            Rule(
                id=f"r-{next_id:03d}",
                name="alarm text color",
                target_property="foregroundColor",
                pvs=[RulePV(name=pv.name, trigger=pv.trigger) for pv in alarm.pvs],
                conditions=[RuleCondition(expression="severity({0})==2", value=background)],
                default=foreground,
            )
        )
        next_id += 1


def write_prc_screens(
    ir: ScreenIR, source_dir: Path, output_dir: Path, *, registry: RegistryClient | None = None
) -> list[Path]:
    """Write the screen of every caQtDM ``.prc`` file ``ir`` embeds or opens, beside its output.

    A caInclude or caRelatedDisplay of ``test.prc`` names the screen ``test.prc.screen.json``
    (:data:`~pydmconverter.caqtdm.widgets.include.PRC_SCREEN_SUFFIX`); the ``.prc`` file is read
    from ``source_dir`` at the same relative path and its screen written there below
    ``output_dir``. A ``.prc`` file not found warns on the node naming it. Other front-ends and
    screens without ``.prc`` references are untouched. Returns the files written.
    """
    if ir.metadata.source.type != CAQTDM_SOURCE_TYPE:
        return []
    written: list[Path] = []
    # The macros each .prc screen is shown with here, so its labels fit the substituted text.
    macro_sets: dict[str, list[dict[str, str]]] = {}
    for node in _walk_nodes(ir.root):
        name = node.props.get("file")
        macros = node.props.get("macros")
        if isinstance(name, str) and isinstance(macros, dict) and macros:
            macro_sets.setdefault(name, []).append({str(k): str(v) for k, v in macros.items()})
    for node in _walk_nodes(ir.root):
        names = [node.props.get("file")]
        names += [a.get("file") for a in node.props.get("actions") or [] if isinstance(a, dict)]
        for name in names:
            source_name = prc_screen_source(name) if isinstance(name, str) else None
            if source_name is None or "${" in source_name or "://" in source_name:
                continue
            relative = Path(source_name)
            target = output_dir / f"{source_name[: -len('.prc')]}.prc.screen.json"
            if relative.is_absolute() or ".." in relative.parts or target in written:
                continue
            source = source_dir / relative
            if not source.is_file():
                _note(
                    node, PRC_MISSING_WARNING.format(file=source_name, source=source_dir.absolute().name, screen=name)
                )
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            write_screen_json(prc_file_to_ir(source, registry=registry, macro_sets=macro_sets.get(name)), target)
            written.append(target)
    return written


def _walk_nodes(node: WidgetNode) -> Iterator[WidgetNode]:
    yield node
    for child in node.children:
        yield from _walk_nodes(child)


def _note(node: WidgetNode, message: str) -> None:
    if message not in node.warnings:
        node.warnings.append(message)


def _folder_sources(root: Path) -> Iterator[Path]:
    """Every path under ``root``, depth-first with each directory's entries sorted by name.

    A link to a directory is entered when its target lies inside ``root`` and is not a
    directory the walk is already inside (a link back up would loop); the paths below it
    are given through the link, so each converted file lands at the path that names it.
    A link to a directory is entered only from a real path, never from inside a linked
    folder (warned): folders that link to each other would otherwise be walked once per
    ordering. A link that leads out of ``root`` is not entered (warned), and a link to a
    file out of ``root`` is not given (warned).
    """
    real_root = root.resolve()

    def walk(directory: Path, inside: tuple[Path, ...], through: Path | None) -> Iterator[Path]:
        try:
            entries = sorted(os.scandir(directory), key=lambda entry: entry.name)
        except OSError as exc:
            logger.warning("Cannot list %s: %s", directory, exc)
            return
        for entry in entries:
            path = directory / entry.name
            if not entry.is_dir():
                if entry.is_symlink() and not path.resolve().is_relative_to(real_root):
                    logger.warning("Not converted: %s links to %s, outside %s", path, path.resolve(), root)
                else:
                    yield path
                continue
            yield path
            if not entry.is_symlink():
                yield from walk(path, (*inside, path.resolve()), through)
                continue
            target = path.resolve()
            if through is not None:
                logger.warning("Not entered: %s is a link inside the linked folder %s", path, through)
            elif not target.is_relative_to(real_root):
                logger.warning("Not entered: %s links to %s, outside %s", path, target, root)
            elif target not in inside:
                yield from walk(path, (*inside, target), path)

    yield from walk(root, (real_root,), None)


def convert_folder(
    input_dir: str | Path,
    output_dir: str | Path,
    *,
    override: bool = False,
    registry: RegistryClient | None = None,
    color_list_path: str | Path | None = None,
    calc_list_path: str | Path | None = None,
    site: str | None = None,
    color_def_path: str | Path | None = None,
    scheme: SchemeLike | None = None,
    display_roots: SearchPaths = None,
    suffixes: Iterable[str] | None = None,
) -> tuple[int, list[str]]:
    """Recursively convert every ``.edl``/``.ui``/``.bob`` under ``input_dir``.

    Returns ``(files_found, files_failed)``.

    ``suffixes`` (for example ``[".bob"]``) limits the run to those input types; by
    default every supported type converts. Links to directories inside ``input_dir`` are
    followed (see :func:`_folder_sources`). Two inputs that would write the same output
    (``a.bob`` and ``a.edl`` side by side) are a failure: the first one converted keeps
    the output and the other is reported, never written over it.

    ``color_list_path`` (``.edl`` inputs only) points at an EDM ``colors.list`` palette
    used to resolve "index N" color props; when omitted it falls back to the
    ``EDMCOLORFILE`` env var, then ``$EDMFILES/colors.list``, then ``/etc/edm/colors.list``.
    ``color_def_path`` (``.bob`` inputs only) names a Phoebus ``color.def`` whose entries
    overlay the built-in named colours; when omitted only the built-in names resolve.
    ``scheme`` is a flattened colour scheme; see :func:`convert_to_ir`.

    ``display_roots`` are absolute directories whose display names become root-relative
    in an ``.edl`` input (see :mod:`pydmconverter.edm.display_roots`), and which a caQtDM
    file's own recorded path is relative to (below); when omitted they come from the
    ``PYDMCONVERTER_DISPLAY_ROOTS`` env var.

    Each screen converted from a ``.bob`` or caQtDM file records that file's path relative to
    ``input_dir``, with forward slashes, as ``metadata.source.sourceFile``. A caQtDM file under
    a display root records its path relative to that root.
    """
    input_dir = Path(input_dir)
    output_dir = Path(output_dir)
    wanted = SUPPORTED_SUFFIXES if suffixes is None else tuple(s.lower() for s in suffixes)
    found = 0
    failed: list[str] = []
    written: dict[Path, Path] = {}
    for source in _folder_sources(input_dir):
        # By name, as in convert_to_ir: a file named just ".edl" has no Path.suffix.
        name = source.name.lower()
        if not name.endswith(SUPPORTED_SUFFIXES) or not name.endswith(wanted) or not source.is_file():
            continue
        found += 1
        relative = source.relative_to(input_dir)
        out = (output_dir / relative).parent / f"{source.stem}.screen.json"
        if out in written:
            failed.append(str(source))
            logger.warning("Skipped: %s and %s both convert to %s; kept the first", written[out], source, out)
            continue
        if out.is_file() and not override:
            failed.append(str(source))
            logger.warning("Skipped: %s already exists. Use --override or -o to overwrite it.", out)
            continue
        try:
            ir = convert_to_ir(
                source,
                registry=registry,
                color_list_path=color_list_path,
                calc_list_path=calc_list_path,
                site=site,
                color_def_path=color_def_path,
                scheme=scheme,
                display_roots=display_roots,
            )
            _write_screen(_with_source_file(ir, source, input_dir, display_roots), source, out, registry)
            written[out] = source
        except Exception as exc:  # noqa: BLE001 - report and continue the walk
            failed.append(str(source))
            logger.warning("Failed to convert %s: %s", source, exc)
    return found, failed
