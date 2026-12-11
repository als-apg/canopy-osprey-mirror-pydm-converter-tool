# pydmconverter/bob

Phoebus Display Builder (`.bob`) front-end for the Screen IR. It mirrors the structure
of `pydmconverter/edm/`: a thin parser, data tables mapping Phoebus vocabulary onto the
Qt/registry vocabulary the shared `IRBuilder` understands, a handful of
single-purpose lowering modules, and one orchestrator that wires them together. The
entry points are `bob_file_to_ir` and, through `pydmconverter.react`, `convert_to_ir`
(by suffix) and `convert_bytes(data, kind="bob")`.

## What lowers and what warns

Nothing in a `.bob` file raises past a `BobParseError` on malformed XML. Everything else
the adapter cannot express becomes a warning on the node it concerns; unlowered scripts
and Jython/JavaScript actions also keep their source verbatim in `meta.comment`. Rule
conditions (`bool_exp`) go through a port of Phoebus's own
`RuleToScript.javascriptToPythonLogic`, so a converted condition evaluates as it did in
Phoebus. The adapter sorts what it converts into three tiers, used in its docstrings and
warnings:

- **Tier 0**: scripts lowered declaratively. The EDM-to-Phoebus alarm-colour boilerplate
  becomes a severity rule on `severity({0})` of the PV itself (its own alarm state, no
  `.SEVR` record field); a script that reads PVs, does arithmetic and
  is the sole writer of one `loc://` PV becomes a formula (at most 500 expression nodes
  once inlined), with every reader of that PV retargeted to `formula://<name>`.
- **Tier 1**: actions. A widget's `<actions>` (`open_display`, `write_pv`, `command`,
  `open_webpage`, `open_file`, `close_display`) become the Screen Builder's
  `props.actions`. `command` is carried as `execute` with a warning: the web runtime
  does not run shell commands. A script `execute` action is written as `run_script`
  (with its `file` unless the script is embedded), also with a warning, so the widget
  still says what it would do; the runtime refuses it. An `open_webpage` URL that is not `http`, `https` or
  relative (a protocol-relative `//host/...` is neither) is dropped with a warning; so
  is any file a display names (`open_file`,
  `open_display`, embedded/picture files, button images, `file` rule values) that is
  not a path, or that starts with a macro. The exception is a screen: one an action
  opens (`open_display`), an embedded display, a template or a navigation tab. All four
  go through one rule, the viewer's: the runtime opens a screen only by finding the
  expanded name in the deployment's list of screens, and loads an embedded one only
  when the expanded name is still a plain path. So `$(dir)panel.bob` and
  `$(REPOS)/$(SUB)/x.bob` are kept; what a macro's value makes of the name is checked
  when the screen is opened. Its literal text and any default it writes must be a plain
  path (no scheme, no host, no space or control character), and a default adds no
  `.`/`..` segment. A screen named without a macro may hold a space. The macros handed to such a screen pass
  the same check: a value that names a display (`F=panel.bob`) is dropped with a
  warning when it is not a plain path, and a file whose macros, put in place, name a
  scheme or host (`$(F)` with `F=//host/x`) is refused as a file that does. An
  `action_button` with two or more actions and no `execute_as_one` (BOY: `hook_all`) is a menu in Phoebus, so it gets
  `actionsAsMenu: true`; each action keeps its `<description>` as the menu item's
  name. Phoebus offers the actions of every other widget, a group's too, in its context
  menu and runs none on a click; the node carries them with `actionsOn: "menu"`, rows at
  the top of its right-click menu. A widget whose scripts were lowered to click actions
  keeps those, and its own actions are dropped with a warning.
- **Tier 2**: needs a script runtime. Any other script warns and is carried in
  `meta.comment` instead of being converted; so is the text of a script `execute` action.

### Write guards

A guard the source puts on a write is kept or made stricter, never dropped.
`show_confirm_dialog` (true, or a `bool_button`'s BOTH/PUSH/RELEASE) becomes
`confirmWrites: true` on the node, with `confirm_message` as `confirmText`; the runtime
then asks before every write of the node (its click actions and its own widget's). It
cannot ask on one edge only, so a `bool_button` confirmed on push or release is
confirmed on both, and a rule that switches the dialog leaves it always on; both warn.

A widget with a `password` keeps its type and its actions and carries
`writePasswordHash`: the SHA-256 of a salt and the password, never the password itself
(the salt comes from the widget's name and place, so every conversion writes the same
hash). The runtime asks for the password before every write and every action of the
node, as Phoebus asks before every action of a button, then lets the write go on as any
other, through the confirmation dialog and approval. Each such widget is named in a
warning. Phoebus asks only where it shows the confirmation dialog; a password without the
dialog is asked for all the same, with a second warning. A password written with a macro
cannot be hashed here, so that widget is disabled, with a warning. Like Phoebus's, the
password is a speed bump, not access control: anyone who can read the source file knows
it. `<enabled>false</enabled>` becomes the node's
`enabled: false`, and a rule on `enabled` lowers to an `enabled` rule (its default the
static value); the runtime then disables the node: no write, no action, drawn faded.
The runtime disables a node only on a literal `false`, so an `enabled` written with a
macro (`$(EN)`) or as text that is not true or false, a rule on `enabled` that does not
lower, a rule whose value or default is not true or false, and a script that is not
converted but sets `enabled` (`setPropertyValue("enabled", …)`, `propEnabled().setValue`)
all make the node `enabled: false`, with a warning.

A `bit` of 0 or more on an `led` is the node's `bit` (a macro is carried as its text):
the runtime shows that bit. On a `bool_button`, `checkbox` or `slide_button`, a bit from
0 to 31 is the node's `bit`, and so is the default bit 0 that Phoebus does not write
out: the runtime shows that bit and writes the channel's current word with only that
bit changed, as Phoebus does, and writes nothing while it does not know the current
word as a whole number. A bit written with a macro is carried as its text (`${BIT}`);
the runtime substitutes it and writes nothing unless it reads 0 to 31. A bit of -1
carries no `bit`: the control shows the whole value (on when it is not 0) and writes 1
or 0. A bit above 31, negative other than -1, or text that is not a number makes the
control read-only (a `pv-led`, warned), because the runtime cannot change one bit for it.

## Module layout

- **`parser.py`** — `parse_bob(path_or_bytes) -> BobDisplay`. Turns the `.bob` XML
  into a neutral tree of `BobWidget`/`BobRule`/`BobScript`/`BobAction` dataclasses;
  leaf properties are kept as text, structured properties (fonts, colours, points,
  ...) as the raw `ET.Element` for later stages to interpret. Also does the three things
  every consumer needs done first: substituting the display's and each `group`'s own
  `<macros>` in the widgets under them as Phoebus resolves them (a display's own macros
  win over the ones it is handed, inner definitions win, `$(P$(I))` reads `P1`, an
  escaped `\$(M)` stays text and is written escaped, which the runtime shows as `$(M)`
  (one in a screen's file is refused, as the runtime refuses it), and a name no macro sets reads the widget's own property,
  as `$(name)`; a name handed in at runtime stays a reference and is not declared; a display macro
  whose value reads a name a widget's macro list sets is declared on the screen instead
  of written into that list, so the list does not shadow the caller's value),
  substituting widget-scope `$(pv_name)`/`${pv_name}` macros in a widget's own
  action/rule/script PV references, and reading `<script file=...>` script bodies from
  beside the input file.
- **`bob_qt.py`** — data only: the seven tables described below, translating Phoebus
  vocabulary into the Qt/registry vocabulary.
- **`coercion.py`** — turns raw parsed values into the plain Python values the IR
  stores: colours as `#rrggbb`, font sizes, alignment flags, polygon points, and
  rule-arm values coerced per target kind. Also owns the built-in named-colour table
  (`BUILTIN_NAMED_COLORS`, following Phoebus's `NamedWidgetColors`) and
  `load_color_def`, which overlays a site `color.def` file onto it.
- **`groups.py`** — Phoebus `group` widget geometry: child-origin accumulation plus
  the style- and font-dependent inset ported from Phoebus's
  `GroupRepresentation.updateChanges`, and the style -> `group-box`/`group` target
  choice.
- **`local_pv.py`** — Phoebus local-PV URL handling: `loc://name<VType>(v)` is kept,
  with the type written out as Phoebus reads it (`<vdouble>` is `<VDouble>`; without
  one, a double unless quoted), so the runtime shows it as Phoebus does;
  `local_pv_key`, the identity every writer/reader
  comparison uses; gateway-vs-local/simulated/computed scheme detection
  (`is_gateway_channel`, `NON_GATEWAY_SCHEMES`); and `plan_declarers`, which emits the
  hidden `<widget>.init` declarer nodes for initializers no mounted channel carries
  (one named only in an action, rule or script, or on a hidden widget).
- **`gates.py`** — the checks every value passes before it reaches the screen:
  `expression_allowed` (rule conditions, formula PVs, formula scripts), `web_url`
  (`open_webpage`) and `file_reference` (every file a display names).
- **`formula_pv.py`** — lowers Phoebus formula PVs (a `pv_name`, rule PV, or trace PV
  starting with `=`) into Formula Engine expressions, when the expression is
  arithmetic/`abs`/comparisons/boolean operators over PV references; otherwise
  declines with a warning and leaves the text for `meta.py` to carry.
- **`rules.py`** — `RuleContext` and `lower_rule`: turns a Phoebus `<rule>` into an IR
  `RuleSpec`, after rewriting its `bool_exp` through `js_to_python`, a faithful port of
  Phoebus's own `RuleToScript.javascriptToPythonLogic`. A condition outside the
  formula subset (arithmetic, comparisons, `and`/`or`/`not`, `abs`, `floor`, the
  bindings), or holding a macro, is not lowered.
- **`scripts.py`** — the two tier-0 script matchers: `match_alarm_boilerplate` (the
  fixed EDM-to-Phoebus alarm-colour Jython idiom) and `match_loc_formula` (a script
  that is exactly a formula over `loc://` PVs), plus `build_writer_census`, the
  file-wide sole-writer check the loc-formula matcher needs.
- **`actions.py`** — lowers a widget's `<actions>` list into the Screen Builder's
  `props.actions` shape (`open_display`, `write_pv`, `command`/`execute`,
  `execute`/`run_script`, `open_webpage`, `open_file`, `close_display`).
- **`tabs.py`** — `tabs` widgets: the tab container's props and one group per page
  (see table 1 below).
- **`multistate.py`** — `multi_state_led` widgets: the `states` list (value, label,
  colour per state, with Phoebus's defaults for fields the file leaves out).
- **`stripchart.py`** — `stripchart` widgets: the time span a `start` (or `time_range`)
  names, in seconds, and the trace type; the adapter builds the traces and value axes.
- **`symbols.py`** — `symbol` and `text-symbol` widgets: an `image-view` or a
  `text-label` whose `src` or `text` a rule picks from the symbols by the PV's value.
- **`template.py`** — `template` widgets: one `embedded-display` per instance (see
  table 1 below).
- **`meta.py`** — `build_meta`: assembles the `meta.comment` carry-over for whatever a
  widget could not lower (an unmatched script, a Jython `execute` action, a declined
  formula PV), one block per item in document order, each headed by a one-line
  description of what it is.
- **`ir_adapter.py`** — the orchestrator. `bob_file_to_ir` wires every
  module above together: parse and construct the `IRBuilder`, a file-wide census
  (writer census, hidden local-PV declarers), per-widget lowering in document order,
  formula-reader retargeting, and `build_screen`. Nothing here raises on unmapped
  input — see the module docstring for the exact five-step pipeline.

## The seven tables (`bob_qt.py`)

1. **`BOB_TO_QT_CLASS`** — Phoebus widget `type` -> `(Qt class, registry id)`, e.g.
   `action_button` -> `("QPushButton", "regular-button")`, `led` -> `("PyDMSymbol",
   "pv-led")`. `tabs` is absent: `tabs.py` lowers it to a `tabs` node that names its
   pages (`tabs`, with `activeTab`, `tabHeight`, `tabDirection`, the body's
   `backgroundColor`), which the runtime draws as a tab container, one `group` child per
   page; which page shows is held per rendered instance. Page widgets convert as
   anywhere else, placed relative to the page body below (or, vertical, beside) the
   `tab_height` header band. `navtabs` is absent too: `navtabs.py` lowers it to a `tabs` node
   (with `tabWidth`, `tabSpacing`, `selectedColor` and `deselectedColor`, so the runtime draws
   Phoebus's fixed-size tab buttons) whose pages are `embedded-display` nodes, one per tab with
   that tab's file and macros, scrolled (`resize: scroll`) in the body beside the buttons.
   `template` is absent: `template.py` lowers it to a frameless group of `embedded-display`
   nodes, one per instance with the widget's macros and then the instance's, laid out as
   Phoebus does (a column, or a row with `horizontal`; `gap` apart; a new row or column
   after `wrap_count`). Each copy's size is the widget's saved size shared out among them.
2. **`BOB_TO_QT_PROP`** / **`BOB_TO_QT_PROP_BY_TYPE`** — Phoebus property name -> Qt
   property name. The by-type table overrides the generic table per widget type,
   including `None` entries that mean "deliberately not mapped" (e.g.
   `led.line_color`).
3. **`BOB_DEFAULTS`** / **`DISPLAY_BACKGROUND_DEFAULT`** — per-type values Phoebus does
   not serialise because they equal its own widget constructor defaults (a bare
   `rectangle` is `transparent: false, line_width: 3, line_color: #0000ff,
   background_color: #1e90ff`; a bare `bool_button` carries On/Off labels and colours;
   and so on). The adapter fills these in whenever the corresponding element is
   absent, before the prop table runs. A colour Phoebus takes from a named widget
   colour is written as that name (`Text`, `Button_Background`, `Write_Background`,
   ...), so it follows `color.def`: action buttons, text entries, combos and choice
   buttons get their foreground and background this way, radios and sliders their
   foreground.
4. **`DEFAULT_SIZES`** — `(width, height)` used when a widget's `<width>`/`<height>`
   are absent: Phoebus's own default for each of its 46 widget types (`label` 100x20,
   `led` 20x20, `meter` 240x120, `group` 300x200, ...). Phoebus writes no property
   that equals its default, so a widget left at its default size has neither element.
   An unknown type falls back to 100x20. `polyline`/`polygon` instead derive their
   box from the points' bounding box in the adapter.
   **`DEFAULT_FONT_SIZES`** gives the font size when `<font>` is absent: 14, Phoebus's
   named font "Default", on every type that has a font. It is written only where the
   IR type has a `fontSize`. A `BOLD`, `ITALIC` or `BOLD_ITALIC` style becomes
   `fontWeight: "bold"` and `fontStyle: "italic"` on the IR types that take them (not
   the `tabs` headers); the IR carries no font family.
   A `label` (and a `text-symbol`) writes `verticalAlign` unless its text block is
   centred (Phoebus defaults: `top` for a label, middle for a text symbol) and
   `wordWrap: true` unless `wrap_words` is false.
5. **`GROUP_INSET`** — child-origin inset per Phoebus group `<style>` (0 GROUP_BOX, 1
   TITLE, 2 LINE, 3 NONE), a direct port of Phoebus's
   `GroupRepresentation.updateChanges`.
6. **`RULE_DIRECT_TARGETS`** / **`RULE_TARGET_COERCION`** — which rule targets
   (`visible`, `x`, `y`, `width`, `height`) land on the IR rule target as-is versus
   going through the prop table, and which coercion kind (`bool`/`number`/`color`/
   `str`) each target's arm values need.
7. **`WRITER_TYPES`** — the Phoebus types that write the operator's input to their own
   `pv_name` (`textentry`, `bool_button`, `combo`, `spinner`, ...). Such a widget counts
   as a writer in the local-PV census, so a script computing the PV it types into stays
   tier 2, and its `pv_name` is never a formula: an input bound to a `=...` formula PV is
   dropped with a warning.

## Tests

`tests/bob/` mirrors this layout: one test module per table or lowering module, and
one synthetic fixture under `tests/bob/fixtures/` per construct, with its golden
`.screen.json` (`regenerate()` in `tests/bob/test_ir_adapter.py` rewrites them).
