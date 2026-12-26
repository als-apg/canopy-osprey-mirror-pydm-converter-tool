# pydmconverter/caqtdm

caQtDM screen front-end for the Screen IR (`--target react`). caQtDM screens are Qt Designer
`.ui` files built from caQtDM's own widget classes (`caLineEdit`, `caLed`, `caInclude`, ...).
This package turns them into CANOPY screens, the same way `pydmconverter/edm/` and
`pydmconverter/bob/` do for EDM and Phoebus files. It reads one file at a time and never
follows a sub-screen; the screens a file includes or opens are converted on their own.

There is no separate flag. A `.ui` file goes to this front-end when it holds at least one caQtDM
widget class, or when its top widget is a `QMainWindow` and it holds no PyDM widget (PyDM cannot open
such a form). Every other `.ui` file goes to the existing Qt Designer/PyDM path, unchanged:

```bash
pydmconverter motors.ui motors.screen.json --target react
```

A folder works the same way, and so does an upload through
`pydmconverter.react.convert_bytes(data, kind="ui")`. The output's `metadata.source.type` says
which path ran: `caqtdm-converter` for this front-end, `ui-converter` for the other. The
Phoebus options `--color-def` and `--scheme` do not apply: a caQtDM screen's colours are
written as literal colours, and no site stylesheet is read. From Python the entry point is
`caqtdm_file_to_ir` (or `pydmconverter.react.convert_to_ir`, which decides by content).

## What converts and what warns

Only malformed XML stops a conversion (`CaqtdmParseError`). Everything else the converter
cannot express becomes a warning on the node it concerns, so every file that parses gives a
screen, and its warnings say where it differs from caQtDM.

- **Dropped properties.** A source property the target widget has no place for is dropped.
  The dropped names are kept with the conversion in memory, not written into the
  `.screen.json`; the [corpus sweep](#tests) prints them per class. A dropped property warns
  only when losing it changes what an operator sees or can do; the tables below name those.
- **Plain Qt and PyDM widgets** in a caQtDM file (`QLabel`, `PyDMLabel`, ...) come out as they
  do on the `.ui` path, except those in [Plain Qt widgets](#plain-qt-widgets). Window chrome
  (`QMenuBar`, `QMenu`, `QStatusBar`) is not drawn: each menu warns with its actions, and so does
  a status bar. A `QMainWindow`'s central widget (whatever its name) becomes the screen body, and its stylesheet background the screen background. A `.ui` with no caQtDM or PyDM widget whose top widget is a `QMainWindow` is converted as a caQtDM screen. The screen title is the window's `Title` property, else the file name.
- **Geometry** is absolute on the screen canvas, nested children included. The canvas is the
  `.ui` window's size. As in Qt, a widget is clipped to its parent: one wholly outside is not
  drawn (warned), one that overhangs warns. A `QScrollArea`'s content keeps every child; the
  viewer scrolls to them.
- **Stylesheets and palettes** follow Qt's cascade: the widget's own sheet, then each
  ancestor's (by specificity), then the palette. Colours (`color`, `background`, `border-color`,
  `border-width`) land on the node's colour props. A gradient is drawn as its mean colour. A
  caQtDM class with a colour mode takes them only in `Default`/`Alarm_Default`; in `Static` its
  own colours win, as in caQtDM. Any other declaration warns on the sheet's owner (states such
  as `:hover` and rounded corners, for example). A push button's `border` (its width, colour and
  style) is its frame, below.
- **Push-button frames.** Qt draws every push button with a frame, so a button reads as one on a
  canvas of its own colour. A `QPushButton`, a `caMessageButton` in colour mode `Default` and a
  `caScriptButton` without colours get Qt's frame: a 1 px resting outline (`outlineColor`,
  `outlineWidth`) in the button colour's dark shade (`darker(200)`, Qt's `QPalette::Dark`;
  `#777777` on Qt's grey button), so a coloured button keeps a fitting edge. The other caQtDM
  buttons get caQtDM's own sheet border as an outset outline (`outlineStyle: outset`) in
  `background.darker(150)`: 3 px on a `caMessageButton` outside `Default`, a coloured
  `caScriptButton` and the button of a `caRelatedDisplay` or `caShellCommand` Menu of one entry;
  2 px on every Row or Column button of those two and on a Menu of several entries. A `flat`
  button and a Hidden-stacked `caRelatedDisplay` or `caShellCommand` (an invisible area) get
  none. A button that
  a `.ui` stylesheet `border` reaches keeps that border instead, in its width and colour (the text
  colour when it names none), or no outline when its style is `none` or it sets no width; a
  `caRelatedDisplay` or `caShellCommand`, and a `caMessageButton` or a coloured `caScriptButton`
  outside colour mode `Default`, put their own sheet on the button, so a `.ui` border never
  reaches them.
- **Widgets inside a Qt layout** have no saved position. They get a place computed from the
  layout's box (split evenly along a box layout, by row and column in a grid, with its margins
  and spacing), with a warning that the placement is approximate. Stacking order follows the
  `.ui`'s `<zorder>`.
- **Stylesheet backgrounds** of the window, its central widget, a page and a plain container
  are carried as backgrounds; every other stylesheet rule warns that it is dropped.
- **Macros.** `$(NAME)` and `$(NAME=default)` become screen macros. In a label's displayed text, a
  plain `$(NAME)` shows as written when the screen is opened without `NAME`, as in caQtDM (warned). A
  macro's own constant (`$(NAME=value)`) shows as caQtDM shows it: the value `NAME` is opened with,
  else the constant, which ends at its next `=`; constants nested in one another, and one macro
  written with a different constant at each place, resolve the same way, innermost first
  (`macrotest.ui`: `$(TEST5=This) $(TEST5=is) ...` shows `This is ...`). A `caFrame`'s `macro`
  property is applied to everything inside it at conversion time; inside a frame with macros, a macro
  the frame does not define (and that has no default) stays as text with a warning. A regex macro
  (`$(X{"regex":...})`) is applied at conversion time when its value is known there; otherwise it
  becomes a screen macro derived from `X`, so the viewer applies the regex to the value the caller
  passes, and shows the default (or the text as written) without one. A regex a browser may read
  differently stays as written, with a warning ([ND-30]); one with no replacement value is the plain
  macro `X` (warned). The built-ins with a browser meaning, `$(CAQTDM_INTERNAL_UIFILENAME)`,
  `UIPATH`, `UIFULLFILE`, `STARTTIME` and `STARTDATE`, are screen macros the viewer fills in (the
  display file's name, folder and full path, the start time and date). The other built-in
  `$(CAQTDM_INTERNAL_...)` macros (process id, versions, DPI, desktop size, address lists, host name,
  ...) stay as written, each warned with what caQtDM fills in: they have no meaning in a browser.
- **Channels.** A bare name, `ca://` or `epics3://` is a Channel Access channel; `pva://` and
  `epics4://` are PV Access (see [Known differences](#known-differences-from-caqtdm)). A record
  field (`PV.FIELD`) is kept. A `{"caqtdm_monitor": ...}` suffix only sets caQtDM's display rate
  and is removed silently; any other `{...}` suffix is an EPICS channel filter, which is removed
  with a warning. Channels of other caQtDM plugins (`modbus`, `bsread`, `opcua`, `archive...`,
  `environment`), and any other scheme, are kept as written, with a warning; nothing serves them.
- **Read-only.** When a writer cannot be carried exactly, it keeps its widget type but is
  disabled (`enabled: false`), loses its actions, and warns with the reason (`...; made
  read-only`). The node also shows its reason on hover, even while disabled
  (`hoverLabel`, `hoverLabelAlways`): a short `Read-only: <why>`. See [Write guards](#write-guards).
- **Hover.** Hovering a caQtDM widget that has a channel shows its channel names, as caQtDM
  does (`hoverShowsChannels`); for a `caCalc` they are its variable and operands. A `toolTip`
  becomes the widget's hover text (`hoverText`), on every class, and on a plain PyDM `.ui` too;
  macros in it are filled in for the classes caQtDM fills them in for, and kept as written for the
  rest. A `caqtdmPopupUI` naming a `popup.ui` file becomes a hover display (`hoverDisplay`): that
  screen, with its macros, shown after the `caqtdmPopupUI_Delay` while the pointer is over the
  widget; a screen that is itself a popup gets none. A read-only node or a placeholder shows its
  reason on hover as well.
- **Fonts.** caQtDM text widgets fit their font to the widget box at run time. The converter writes a
  font size estimated from the box (see [Known differences](#known-differences-from-caqtdm)). A
  readout, a `caTextEntry` or a `caChoice` whose `fontScaleMode` is `WidthAndHeight` (the default)
  also asks the viewer to fit the text it shows to the box (`fitText`; the limits are under [ND-71]).
  A widget whose `fontScaleMode` is `None` keeps its Designer font. The converter writes no fitted
  size below 8 px; the viewer shrinks a value it fits (`fitText`) to 6 px at the least. Static text
  that the viewer would cut at the box at 8 px is warned as cut. A readout that would need less than
  8 px for its sample value warns too: a longer value may be cut. Plain Qt text (`QLabel`,
  `QTextEdit`, `QTextBrowser`, `QLineEdit`) is never shrunk: it keeps its Designer font, or Qt's one
  default of 13 px, and is warned only where the viewer, drawing it at that size, cuts the text at
  its box.
- **The canvas.** Every caQtDM screen, an included one too, states the light colour mode
  (`metadata.colorMode: light`): the viewer draws it on Qt's light window colour in both of its
  themes, so caQtDM's black class defaults stay readable. A stylesheet background still wins.
- **Colours.** `Static` colours are carried. Alarm colour modes become rules on the channel's
  severity with caQtDM's alarm colours, INVALID white (a readout only in `Alarm_Static`). `Default`
  mode takes fallback colours (see [Known differences](#known-differences-from-caqtdm)). A
  `caMeter`'s dial face, the darker surround around it, and its scale and value colours are carried,
  Static or alarm. A colour mode on a target with no colour to recolour warns, and so does an alarm
  mode on a name with a prefix such as `sim://`, which caQtDM has no plugin for. A channel of another
  caQtDM plugin keeps its alarm rule, but gives no severity here ([ND-73]). Alarm colours by `User`
  limits check the value against the `.ui`'s limits, and against the class's own default for one the
  `.ui` omits (-50/50 for a `caSlider`, 0..100 for a `caThermo`, else 0), as in caQtDM. A soft
  channel is always no alarm, as in caQtDM: its alarm colour is the fixed green.
- **caQtDM's run-time defaults.** A tank or dial on channel limits takes the channel's display
  limits when they differ, else `caThermo`'s `.ui` range or 0..1000 (`caLinearGauge`,
  `caCircularGauge`, `caMeter`). Plot curves without `color_N` take caQtDM's default colour for their
  index. A `caChoice`'s start font is fitted for two buttons and the viewer shrinks it to the button.
  A `caSlider` draws a scale only where `scalePosition` puts one, and its value only with a scale and
  `scaleValueEnabled`. A single-line readout of a string array shows its first string, a
  `caMultiLineString` every string. A Menu-stacked `caRelatedDisplay` draws its icon before the label,
  a `caDoubleTabWidget` titles each row tab with its own `itemsVertical` item, and a `QTextEdit` or
  `QTextBrowser` keeps Qt's 4 px document margin.
- **Visibility.** Only `caFrame`, `caInclude`, `caGraphics`, `caImage`, `caPolyLine`,
  `caLabel` and `caLabelVertical` have a visibility setting in caQtDM. `IfNotZero` and `IfZero`
  on channel A, and `Calc`, become a visibility rule. A condition that cannot be carried
  (`IfZero`/`IfNotZero` with channels B to D set, a calc form in [Calc forms](#calc-forms) that is
  kept out, a soft channel that was not carried) leaves the widget visible, with a warning, and the writers it
  would have hidden are made read-only. A `caFrame` in `Background` mode toggles only its
  background, as in caQtDM, or warns when the frame has none.
- **Signal/slot connections** (`<connection>` in the `.ui`). These are carried, without a warning: a
  widget's signal into a `caReplaceMacro`'s `setMacroname`, `setMacrovalue` or `setIndex` (see
  [Navigation and commands](#navigation-and-commands)); a button's signal into a
  `wmSignalPropagator`'s `closewindow`, `reloadwindow`, `printwindow`, `showmaximized` or
  `showfullscreen`, and the propagator's relay of it to its own window; a converted channel widget's
  `valueChanged` into an operand-less `caCalc`'s `setValue` (see [Soft channels](#soft-channels));
  and the [page switches](#page-switches). Every other connection is not carried and warns, naming
  sender, signal and slot. The warning is on its receiving widget, with three exceptions: a receiver
  that is drawn as no widget (the window itself, as for `clicked()` into `MainWindow.close()`) warns
  on the sender, or on the screen when the sender is not drawn either; a page switch from one of the
  senders listed there warns on the sender, and a `wmSignalPropagator`'s relay of its window
  geometry, or of a command with no browser meaning, warns on that propagator.
- **Image files** a screen shows (`caImage`, a `QLabel` pixmap) are copied beside the written
  `.screen.json`, at the same relative path, by `convert_file`, `convert_folder` and the CLI.
  An image missing beside the source, or one outside the screen's folder, warns on its widget
  and is not copied.

## Widget by widget

"Warns" lists what produces a warning; everything else in "dropped" goes silently. Colour modes,
visibility and the write guards above apply on top of each row.

### Readouts and text

| caQtDM class | Becomes | Dropped | Warns |
|---|---|---|---|
| `caLineEdit` | `pv-label`; `precision` 0 shows no decimals; drawn in a fixed-width face, as caQtDM's readouts are, unless the `.ui` names a proportional face; in `Static` a colour the `.ui` omits is caQtDM's grey background / black text; every `formatType` prints as caQtDM prints it: decimal, exponential, engineering and compact with printf's exponent, truncated, utruncated, enumeric, hexadecimal (lower-case digits) and octal as caQtDM's printf format, the sexagesimal formats as caQtDM's own `%.0f`; a `formatString` with one conversion (`%.2f`, `%E`, `0x%04x`) is the value's format, text around the conversion included; a frame (`framePresent` with a line width) is an outset outline in `frameColor`; without a channel it shows its `text`; a string array shows its first string (`arrayText` first) | | a `.ui` font naming a proportional face (Utopia): drawn in the screen's sans face; a `formatString` with no single conversion: the default format; text cut at the box |
| `caLineDraw` | `pv-label`, as `caLineEdit`, but transparent in `Static` when the `.ui` sets no background; centred when no alignment is set; `direction` Up or Down turns the text | | as `caLineEdit` |
| `caMultiLineString` | `pv-label`, with its text at the top of the box and each string of an array on its own line; a `.ui` box frame (`frameShape`) is not drawn, as caQtDM's border stylesheet replaces it | as `caLineEdit` | as `caLineEdit` |
| `caLabel` | `text-label` (centred when no alignment is set; black text when the `.ui` names no colour, except in `Default` colour mode); Qt rich text becomes `runs`, each with the bold, italic, underline, colour and font size (points at 96 DPI) its tags and inline styles set, and `text` holds their plain text with its line breaks; a border (`borderWidth`, `borderColor`) is an outline, except in `Default` colour mode, where caQtDM draws none; its `.ui` box frame (`frameShape`) is drawn only in `Default` colour mode: in every other mode caQtDM's border stylesheet replaces it | | rich text: each style a run cannot carry, by name (paragraph spacing, paragraph alignment other than the label's, strikethrough, a font family, a background colour, lists, tables, links, ...); it is drawn without it |
| `caLabelVertical` | `text-label` with the text turned (`direction`, default Down) and centred along the box when no alignment is set; black text, its border and rich text as for `caLabel` | | rich text: as `caLabel` |
| `QTextEdit`, `QTextBrowser`, `QLineEdit` | `text-label` showing the widget's `html`, `plainText` or `text` as plain text; a `QTextBrowser` `source` file is read from the screen's folder; `QTextEdit`/`QTextBrowser` text sits at the top of the box, 4 px inside it (`padding`, Qt's document margin) | | `QLineEdit`: it is static; a `source` file not found; text the viewer cuts at the box; `QTextEdit`/`QTextBrowser`: a line frame (HLine, VLine); a box frame is drawn as the resting outline (the default StyledPanel as Qt's Fusion style draws it: 1 px `#b8b8b8`) |

The readouts carry `precisionMode` User (precision capped at 17), the CANOPY formats (decimal,
exponential, engineering, compact, hexadecimal, string), and `unitsEnabled` as "show units". A
negative precision becomes the exponential format, as caQtDM prints it.

### Inputs and controls

| caQtDM class | Becomes | Dropped | Warns |
|---|---|---|---|
| `caTextEntry` | `pv-text-input`, always a line edit; as a `caLineEdit`, the font is fitted for the monospace face (and shrunk to the value, `fitText`, in `WidthAndHeight`) and in `Static` a colour the `.ui` omits is grey background / black text; on a control-system channel, `User` limits that differ become `minValue`/`maxValue` (an omitted one is 0, as in caQtDM; equal limits check nothing) and `Channel` limits (the default) become `limitsFromPV: true`; on a soft channel, which caQtDM writes unchecked, neither; the hexadecimal and octal formats state `entryBase` `hex` / `octal` with the matching `format`, so typed text is read in base 16 / 8 as in caQtDM; on a channel it writes on Return only and puts the channel's value back when the entry loses the focus, as in caQtDM (`writeOnEnter: true`) | its own Qt `enabled` (caQtDM re-enables the entry itself) | a `.ui` font naming a proportional face, as for `caLineEdit`; a `formatType` with no equivalent (`truncated`, `enumeric`): the default format |
| `caNumeric` | `pv-spinbox` drawn as caQtDM's digit wheel, an up and a down button per digit (`digitStepping: per-digit`), writing each step (`writeOn: step`). With `fixedFormat` it states `integerDigits`/`decimalDigits` (default 2/1); otherwise the digits are sized from the channel when it connects, and with `precisionMode` User only `decimalDigits` is stated; `maxChannelPrecision` where the `.ui` sets it. Channel limits from the channel, with caQtDM's ±100000 stated as the fallback for equal channel limits; User limits as stated, a limit the `.ui` omits being caQtDM's -100000 or 100000, cut to what fixed digits can show | | read-only when no user limit fits fixed digits, or with `autoDigitShift` (see [Write guards](#write-guards)); a `.ui` line frame (`frameShape` HLine or VLine): not drawn (a box frame is drawn as the resting outline: StyledPanel as Qt's Fusion style draws it, 1 px `#b8b8b8` whatever the shadow and line width; Box, Panel and WinPanel (always 2 px) Plain solid in the window text colour, Sunken two-toned dark above and light below, Raised solid in the palette's dark shade, since no outline draws it lit above) |
| `caWaterfallPlot` | `waterfall-plot` of `channel`, one row per array, newest at the top, keeping `NumberOfTraces` rows; `units` Monitor adds a row per update, Millisecond, Second or Minute adds the latest array once per `period` (at least 100 ms, as caQtDM); `countNumOrChannel` is the number of elements drawn, or the channel giving it when it is not a number; `IntensityMin`/`IntensityMax`, each taken from the channel's display limits when its `IntensityScalingMin`/`IntensityScalingMax` is Channel; `ColorMap` (`spectrum_hot` as `hot`, and so on; `spectrum_custom` with `customColorMap` and `discreteCustomColorMap`, the wavelength map with two or fewer colours, as caQtDM); `Title`, `TitleX`, `TitleY`, `grid`, `XaxisEnabled`, `YaxisEnabled`. A property at caQtDM's default is not written into the node | | per period: caQtDM's demo curve, drawn until the first array arrives (nothing is drawn before then); a negative `countNumOrChannel`: the whole array is drawn; a negative `NumberOfTraces`: caQtDM's 200 rows are kept |
| `caApplyNumeric` | as `caNumeric`, but the steps change only the shown value and the apply button writes it (`writeOn: apply`), with no confirmation of its own, as in caQtDM | `applyButtonActive` (the red mark on unapplied changes) | as `caNumeric`; read-only when its apply button is hidden (`buttonVisible` false), as caQtDM then writes only through a connection to `applyValue`, which is not carried (ND-26), and then drawn without the button (no `writeOn`) |
| `caSpinbox` | as `caNumeric`, but with one up/down pair that steps the selected digit (`digitStepping: selected-digit`) | | as `caNumeric` |
| `caSlider` | `pv-slider` with `minSource`/`maxSource` per side from `lowLimitMode`/`highLimitMode` (`limitsMode` is the fallback): `channel` for Channel, `stated` for User; `min`/`max` always state its own range, the `.ui` limits, else caQtDM's -50..50, which a `channel` side falls back to when the channel's limits are equal, as in caQtDM; on a soft channel both sides are `stated`; vertical when `direction` is not set (caQtDM's default Up); `incrementValue` becomes `increment` (1 when the `.ui` omits it), the step of the arrow keys, the trough and the wheel; `scalePosition` LeadingScale / TrailingScale draws the scale (`scalePosition` leading / trailing), and with `scaleValueEnabled` the value beside the handle (`showValue`) in `scaleValueColor` (black by default), formatted by `formatType`, `precisionMode` and `precision` (truncated: no decimals, rounded where caQtDM cuts the fraction off ([ND-88])) | | an `incrementValue` of 0 or less: read-only; `direction` Down or Left (the slider runs up or right) |
| `caMenu` | `pv-enum-combobox`, in caQtDM's default colours when the `.ui` sets none; a `channelMask` becomes `offeredStatesChannel`, resolved like the channel (soft name, macros, `pva://`); `labelDisplay` adds a fixed first item, the channel name before its first `:` (`labelItem`) | | |
| `caChoice` | `pv-radio-group` drawn as buttons, stacked vertically for `Row` (the default), last state first for `RowInverse` (`itemsReversed`), and side by side for `Column`; font fitted to one button, and in `WidthAndHeight` each label fitted to its button (`fitText`), never below 11 px ([ND-71]); outside `Default`, `bordercolor` (caQtDM's dark blue when the `.ui` omits it) is each button's border (`buttonBorderColor`); `startBit`/`endBit` become `firstState`/`lastState`, as caQtDM's setters leave them when applied in `.ui` order from 0..15 (a range of no state becomes 0..0, one of more than 16 states 0..15); caQtDM's default colours when the `.ui` sets none; in `Static` the buttons are flat, with no gradient ([ND-93]) | | `RowColumn` (no wrap), stacked vertically |
| `caMessageButton` | `pv-button` labelled with `label`, else its Designer `text`, writing `pressMessage` on press and `releaseMessage` on release. Each message is stated as written, after a `caFrame`'s macros are applied, and the viewer reads it at the write by the channel's type: a string channel gets the text itself, an enum channel the state with that label or number, a numeric channel a number ([ND-5]), and other text writes nothing. An empty or blank `pressMessage` states `writesOnPress: false`: the press writes nothing and the release writes `releaseMessage`, or nothing when that is empty too. A non-zero `disableChannel` disables it; caQtDM's default colours when the `.ui` sets none; outside `Default`, caQtDM's 3 px raised border in `background.darker(150)` (an outset outline) | | both messages empty without a channel: the button writes nothing |
| `caToggleButton` | `pv-checkbox` (a check box with its text and text colour, on the box caQtDM paints: palette Base, white by default, or the `background` its own style sheet sets outside `Default`; disconnected, it turns white on white outside `Default` and stays as it is in `Default`, `disconnectedStyle`) whose `onValue`/`offValue` are `trueValue`/`falseValue` (default 1/0), trimmed: a plain integer is stated as a number, other text as text; a click steps the box as caQtDM's three-state box does and writes by the channel's type: a string channel gets the text itself, an enum channel the state with that label or number, a numeric channel a whole number ([ND-49]); an alarm mode colours the text | | a value that is blank or reads as a number without being a plain integer: read-only (see [Write guards](#write-guards)) |
| `caByteController` | a `group` of one `pv-button` toggle per bit, each writing its bit; colours, direction and the Alarm mode carried (INVALID white; a `loc://` channel has no severity, so its set bits are NO_ALARM green, as in caQtDM) | | a `startBit` above the `endBit`: the reversed bit order is not carried; none for the cell that writes bit 31: it states `signedWord`, so it writes the word as the negative 32-bit value caQtDM writes; a cell that would write a bit above 31 (see [Write guards](#write-guards)) is not drawn, warned once |

No converted input asks for confirmation of its own; caQtDM has none. A deployment that confirms every
write still confirms these.

### Indicators

| caQtDM class | Becomes | Dropped | Warns |
|---|---|---|---|
| `caLed` | `pv-multi-state-led` with `trueValue`/`falseValue` as two states and `undefinedColor` as the fallback, no text, drawn `ledWidth` x `ledHeight` (default 18) centred; `rectangular` is a square LED, `borderColor` its outline; `gradientEnabled` (default true) shades it (`gradient`), with `linearGradient` as a linear shade (`gradientStyle` linear) | | `trueValue`/`falseValue` that are not numbers: the colour follows a rule on the channel instead |
| `caByte` | `pv-byte-led` showing bits `startBit`..`endBit` (`endBit` default 31), each applied in `.ui` order and clamped as caQtDM clamps it (fewer than one bit, so a start bit above the end bit: bit 0 alone; more than 32: bits 0..31), each cell in a 1 px black outline (`cellStyle` outlined), vertical unless `direction` is Left or Right, on/off colours from `foreground`/`background`; `direction` Left or Up draws the end bit first (big endian) | | |
| `caBitnames` | `pv-byte-led` of one vertical column of square cells over `channelValue`, each cell named by a state label of `channelEnum` (`labelsChannel`); bits `startBit`..`endBit` (default 0..15), each applied in `.ui` order and clamped as caQtDM clamps it (fewer than one bit: bit 0 alone; more than sixteen: bits 0..15); on/off colours from `foreground`/`background`, else caQtDM's blue and grey; each cell a sunken panel (`cellStyle` sunken) with its text placed by `alignment` (`labelAlignment`, default left) | | |
| `caThermo` | `pv-tank` with channel or user limits, in caQtDM's default colours (black bar, grey pipe; a darkRed bar in Default mode); `direction` Up, Down, Left or Right sets the way it fills; `type` Marker draws a band at the value and PipeFromCenter fills from the middle; an alarm mode fills in the severity colour; `scalePosition` NoScale hides the scale (a scale `look` keeps it), BottomScale/RightScale draws it on the far side; `formatType` and `precision` format the scale labels, whose size is fitted to the room beside the pipe as caQtDM fits it; `scaleValueEnabled` writes the value on the bar (`showValue`; off when unset, as in caQtDM); `decayOption` draws a peak line that falls back at `decayTime` (default 1 s, `peakDecayTime`) on a vertical Pipe, the only form caQtDM draws it on | `decayOption` on a horizontal, Marker or PipeFromCenter caThermo, where caQtDM draws no peak line | a `decayTime` of 0 or less with `decayOption` on a vertical Pipe: caQtDM divides by it, so no peak line is drawn |
| `caLinearGauge` | `pv-tank` with a black scale; `fillMode` ALL, FROM_MIN, FROM_ZERO or FROM_REF; `colorMode` COLORBAR (bands), GRADIENT (a blend) or SINGLECOLOR (the value's zone) in caQtDM's zone colours, at the channel's alarm limits, the `.ui`'s own (`alarmLimits` User_Alarms) or none; the bar in a 1 px black outline (`barOutlineColor`); `numMajorTicks` (default 6) and `numMinorTicks` (default 5) as `scaleDivisions` (majors less one) and `scaleMinorDivisions`, each at least 1; the reference marker at `reference` (default 3) unless `referenceEnabled` is false (`showReferenceMarker`); `valueFormat` (default `%.1f`) as written as the `gaugeFormat`, caQtDM's `eng` templates and text with no conversion included; `scaleEnabled` false hides the scale | `externalScale`, which only `caCircularGauge` reads | a `valueFormat` with more than one conversion or one that is not a double's (`%d`, `%s`), whose output caQtDM leaves undefined, or an empty one: the default format |
| `caCircularGauge` | `pv-meter`, with user limits when they are set; on channel limits (the default) the channel's display limits, or 0..1000 when they are equal (`limitsFromPV`); its zones, ticks (`numMajorTicks` default 11), reference marker, `valueFormat` and `scaleEnabled` as for `caLinearGauge`; the scale, labels and value black on a face in the window colour filling the whole dial (`faceFill` circle); the labels at 5.4 pt of a 100-unit dial; `externalScale` puts the ticks and labels outside a smaller ring (`scalePlacement` outside, inside when false), the labels then at 5.5 pt | | as `caLinearGauge` |
| `caMeter` | `pv-meter`, as `caCircularGauge` but with no tick count, reference marker or `valueFormat` of its own; the face fills the whole dial circle (`faceFill` circle); caQtDM's colours: the dial face is `baseColor.darker(150)` when Static, the alarm colour in an alarm mode, with the darker surround caQtDM draws around it; the scale is a fixed `scaleColor` (`scaleDefaultColor` false), or the light shade of the face (or of the alarm colour); the value takes caQtDM's own shade of `baseColor`; the needle is red on a light grey knob; `formatType`, `precisionMode` and `precision` format the scale and value; the scale labels are a 25th of the width in points, and on a small dial the ring is kept at a third of the radius at least ([ND-98]) | | |
| `caClock` | `analog-clock` on `channel`; `timeType` ReceiveTime shows the time each update of the channel arrives (`timeSource: receive`), InternalTime (the default) the browser clock; `updateRate` Fast redraws every 200 ms (`fastUpdate`); `baseColor` (caQtDM's grey where the `.ui` omits it), and `scaleColor` when `scaleDefaultColor` is false; `colorMode` Alarm draws it in the alarm colours (`alarmSensitive`) | | |
| `caTable` | `pv-table` with one row per `;`-separated entry of `channels`, each resolved as every channel is (macros, soft variables as `loc://`, schemes), and the entry as caQtDM shows it in the name column (`names`); `precisionMode` User states `precision` (default 0), Channel takes it from each channel; `colorMode` Alarm colours the value and units cells (`alarmSensitive`); `limitsMode` User colours a row by `minValue`/`maxValue` (caTable's 0 and 1 where the `.ui` omits them); `columnSizes` sets the three column widths | | a `scriptCommand`: a double-click runs nothing |
| `caWaveTable` | `waveform-table` on `channel`, one cell per array element; `numberOfRows`/`numberOfColumns` always stated (caQtDM's 1 where the `.ui` omits them; 0 or less adapts to the array), `columnSize` as `columnWidth` (default 80); `alignment`, `formatType` (`hexadecimal` as `hex`), `precisionMode` User with `precision`, `colorMode` Alarm (`alarmSensitive`); `horizontalString`/`verticalString` as the column/row labels, read as caQtDM reads them (`;`-separated, or one string for every section, `%1` the section number). A cell is edited on a double-click and writes its element (`editable`), unless a [write guard](#write-guards) blocks it | `editTriggers` (read for the guard only) | `formatType` `user_defined_format` (shown in decimal; ND-23); a single header string on a table that adapts its count (numbered instead; ND-24); a `horizontalOffset`/`verticalOffset` other than 1 (sections are numbered from 1; ND-25) |

### Graphics and containers

| caQtDM class | Becomes | Dropped | Warns |
|---|---|---|---|
| `caGraphics` | by `form`: `rectangle`, `ellipse`, `arc`, `polygon` (Triangle), `line` (Line), `line` with arrow heads (Arrow), with a black pen and fill by default. `linestyle` Dash is drawn dotted, BigDash dashed; `tiltAngle` turns the shape, except an arc, whose tilt caQtDM ignores | | an arrow mode the line cannot draw |
| `caPolyLine` | `polygon` (Polygon) or open `line` (Polyline), black by default | | no points: hidden; an `xyPairs` item that is not a pair is skipped |
| `caImage` | `image-view`; on a GIF of several frames, an `imageCalc` over channels A-D is a formula channel that picks the frame (see [Known differences](#known-differences-from-caqtdm)); without a calc the frames cycle every `delayMilliseconds` (default 500), and 0 shows the first frame only; `tiltAngle` turns the image | | an `imageCalc` the formula cannot carry: the first frame shows; a file name that is not a plain path is dropped |
| `caFrame` | `frame` with its shape (`box`, `panel`, `styled-panel`, `win-panel`, `horizontal-line`, `vertical-line`; no shape or a 0 px panel or box is `no-frame`), shadow, `lineWidth`, `midLineWidth` and edge colour, so the viewer draws the raised and sunken shades as Qt does; its fill (`backgroundMode` Filled) is the frame's background, on a line frame too; its `macro` applies to everything inside | | |
| `QTabWidget`, `QToolBox` | `tabs` with the page titles, showing the `currentIndex` page. `QTabBar::tab` and `QTabBar::tab:selected` stylesheet backgrounds set the tab colours | | `QToolBox`: drawn as tabs ([ND-95]), with a white edge where Qt draws no frame; tabs at the bottom or right |
| `QStackedWidget` | `tabs` without a tab bar, showing only the `currentIndex` page | | |
| `caDoubleTabWidget` | `tabs`. Pages named `Page_<row>_<col>` that fill a grid are shown in row order (`pageGrid`); with both `itemsHorizontal` and `itemsVertical` set, the two bars are drawn (`pageGrid.rowBar`), the pages below the column bar and right of the row bar. The column tabs show `itemsHorizontal` and the row tabs `itemsVertical` (`pageGrid.rowTitles`); the selected column tab is underlined ([ND-94]) | | pages that do not fill a grid: one tab bar, each tab named from both items (`Gun / Main`) |

### Navigation and commands

| caQtDM class | Becomes | Dropped | Warns |
|---|---|---|---|
| `caInclude` | `group` holding one `embedded-display` per instance (see below), with a `frame` behind them for a Box or Panel frame (none when the include has no `filename`: caQtDM draws no frame then; with its shape, shadow, line width and `frameColor`, as for `caFrame`). With `autoFillBackground` that frame's background is the colour Qt paints (the nearest palette `Window`, else the background behind it), so the include is opaque | | an included file that cannot be read (a macro in its name, not beside the screen): the instance size is derived from the saved size; a macro list read from a file (`%(read ...)`): one instance without those macros; a position naming a channel: placed at 0; an `.adl` or `.edl` file: that sub-screen is not converted; no `filename`: no instance; a `.prc` file: names the screen built from it, which is not resized to its contents, as in caQtDM |
| `caRelatedDisplay` | `labels`, `files` and `args` the `.ui` does not set are caQtDM's `1;2`, and the shortest list sets the entry count. One entry: `related-display-button` with one `open_display` action, captioned `labels[0]` (Menu stacking: `label`); several in Row (the default), Column or RowColumn stacking: a `group` of one such button per entry in caQtDM's grid; several in Menu stacking: a `regular-button` whose entries open as a menu; `stackingMode` Hidden: a transparent button opening the first entry; an empty `files`: an inert `related-display-button`, drawn with its icon. In Menu stacking the button draws caQtDM's icon before the label unless the label starts with `-` (`showIcon`), the font fitted beside it. Colours from the `.ui`, else caQtDM's default | `displayPosition` | no `files` set (caQtDM's buttons `1` and `2`); an `.adl` or `.edl` file; a file name that is not a plain path (its entry is dropped) |
| `caShellCommand` | `shell-command-button` with the first command; colours as `caRelatedDisplay`; list defaults as `caRelatedDisplay`; in Menu stacking (the default) the face is `label` alone, with the shell icon before it unless it starts with `-`, the font fitted beside the icon | the other commands | always: the web runtime runs no commands; the commands not carried, by name; the commands the `.ui` lists that caQtDM itself never offers (a shorter `labels` or `args`, an `args` set to an empty string being one entry, or Hidden stacking), by name and why |
| `caReplaceMacro` (`replaceMacro` in the `.ui`) | `macro-chooser` for `macroKey`: `displayMode` List (the default), Channel or Value is a fixed list (`macroValues` split on `;`, its leading blank entry kept), the states of `enumChannel`, or a typed value; `reloadOnChange` reloads the screen with the chosen value; `defineInexistentMacro` adds the macro when the screen lacks it. A connection into `setMacroname`, `setMacrovalue` or `setIndex` binds the chooser's name, value or index to the sender's channel; a sender without one (a value input, or a plain `QLineEdit`, which becomes a text input committed on Enter) writes a local channel declared in `localChannels`. A bound channel acts only on a change after its first value. Guarded as a writer whose action is a reload | | a second sender into one slot, a read-only `QLineEdit`, any other sender without a channel: that connection is not carried |
| `wmSignalPropagator` | the grey `wmSignals` label caQtDM draws (black on light grey, centred); a button's `clicked`, `pressed` or `released` into `closewindow`, `reloadwindow`, `printwindow`, `showmaximized` or `showfullscreen` becomes `close_display`, `reload_display`, `print_display` or `maximize_display` (full screen for `showfullscreen`) on that button; a button that reloads is guarded as a writer | | minimize and show-normal (no browser meaning); `resizeMainWindow`, `propagateToParent`, `wmFactorX`/`wmFactorY` (window geometry); a menu action's signal (the menu bar is not drawn); a command from a sender that is not a button, such as a `caCalc` that reloads the window or shows it full screen (on the parent when the propagator lies outside the window) |
| `caScriptButton` | `shell-command-button` running `scriptCommand` with its parameter, labelled `label` or caQtDM's `Action`; colours as `caRelatedDisplay` | | always: the web runtime runs no commands; the "display output" checkbox beside the button is not drawn ([ND-96]) |
| `caMimeDisplay` | `regular-button` labelled `label`, with one action per entry of `labels`/`files`/`args` (each caQtDM's `1;2` where the `.ui` omits it; the shortest list sets the count): `open_webpage` for an http(s) file, `open_file` otherwise. Two or more entries open as a menu (`actionsAsMenu`); one entry runs on a click. Colours from the `.ui`, else black on caQtDM's grey. The `icon` before the label (none when the label starts with `-` or `stackingMode` is not Menu) is `mime-icon.png`, an original drawing of `mime.png`'s size that ships with the converter and is written beside the output screen (caQtDM's own `mime.png` is not copied) | | each `open_file` entry, once: caQtDM hands the file to the desktop, the viewer does not open it; a `stackingMode` other than Menu: drawn as the menu; a file name that is not a plain path or a URL that is not one (its entry is dropped) |

A `caInclude` macro list is split on `;`, one instance per non-empty item (a trailing `;` adds
none), and at least `numberOfItems` instances. A missing item takes the enclosing `caFrame`'s
macros, or repeats the previous instance's. `stacking` places the instances: `Row` (the default)
stacks them downwards, `Column` side by side, `RowColumn` fills columns of `maximumLines`,
`ColumnRow` rows of `maximumColumns`, `Positions` puts each at its `[x,y]`. With
`adjustSizeToContents` (the default) the included file is read: each instance has its size and
the include grows or shrinks to hold them, as in caQtDM. Without it, the saved size is divided
over the cells. A sub-screen name (in a `caInclude` or a `caRelatedDisplay`) loses its
extension and points at the converted screen: `motor.ui` becomes `motor.screen.json`. A `.prc`
file keeps its name: `test.prc` points at `test.prc.screen.json`, which the converter builds
from the `.prc` beside the converted screen. That screen carries `comment` and `formRead`
lines with their colours, spans and formats; every other `.prc` widget type, option and
directive warns on it and leaves its cell empty. The readouts take the alarm colour on their
background, with white text at MAJOR as in caQtDM, and the panel colour is the screen background. The prc font is monospaced; only its
size is carried (warned). A `.prc` include is not resized, as in caQtDM.
`removeParent` true opens the screen in the same window, otherwise in a new one.

### Plots

| caQtDM class | Becomes | Dropped | Warns |
|---|---|---|---|
| `caStripPlot` | `strip-chart` over `period` (in seconds), up to seven traces with their colours and `Style` (FillUnder fills under the trace); canvas `background` (default black), `scaleColor` for the axis text, `foreground` for the band around the canvas, behind the scales and titles, and `gridColor` for the dashed grid (default gray); `TitleX` titles the time axis; the grid and the legend are on unless the `.ui` turns them off, as in caQtDM, and the legend does not underline the Y axis owner ([ND-97]). Each trace has its own value axis, only the first shown; each end of it is taken from the channel's display limit (`YaxisScalingMin_N`/`YaxisScalingMax_N` Channel, also when the `.ui` is silent) or is the stated `YaxisLimitsMin_N`/`YaxisLimitsMax_N` (User; 0..100 when silent), and the viewer shows 0..10 when the two ends come out equal, as caQtDM does. The time axis is labelled as `XaxisType` says: clock time (TimeScale, the default), clock time cut into exactly `numberOfXticks` steps (TimeScaleFix), or seconds, milliseconds or minutes before now as `units` says (ValueScale); `numberOfXticks` is 6 when the `.ui` is silent; `XaxisEnabled` false hides the time axis, its labels and its title | | `XaxisSyncGroup` other than 0: the strip chart has no field for it, so its Y axis width is not matched to the other strip plots of its group; more than seven channels: the rest are dropped; a `period` that is not positive: 60 seconds |
| `caCartesianPlot` | `xy-plot`, also when every curve names only Y (a curve without an X channel plots against its index); up to six curves, one legend entry `X / Y` per curve; each curve's `Style` (Lines, ThinLines, Sticks, HorSticks, Steps, Dots, FatDots, FillUnder, NoCurve) and `symbol` as caQtDM draws them, with the pen width and symbol size caQtDM gives them at the `.ui` height and `symbolResizeFactor` (Rect is drawn as a circle, as caQtDM draws it); the X title and User X limits, the legend (off unless the `.ui` turns it on), the grid (on unless turned off) and the colours: `background` the canvas, `scaleColor` the axes and a FillUnder curve's outline, `foreground` the band around the canvas, `gridColor` the grid, caQtDM's defaults when the `.ui` is silent; a `time` X axis labelled with the local date and time, and a `time` Y axis drawn linear, as caQtDM draws it; the X axis cut into `numberOfXticks` equal steps (5 when the `.ui` is silent); Channel-scaled axis limits (see below); the trigger, erase and count channels, the point count, `plotMode` and `XaxisSyncGroup` (see Acquisition below) | | a `countNumOrChannel` that is one macro reference and nothing else; a negative `XaxisSyncGroup`; a `.ui` line frame (`frameShape` HLine or VLine): not drawn (a box frame is drawn as the resting outline: StyledPanel as Qt's Fusion style draws it, 1 px `#b8b8b8` whatever the shadow and line width; Box, Panel and WinPanel (always 2 px) Plain solid in the window text colour, Sunken two-toned dark above and light below, Raised solid in the palette's dark shade, since no outline draws it lit above) |

Acquisition. A non-blank `triggerChannel` redraws the curves only when it updates; a non-blank `eraseChannel` clears
them when its value is not 0, or is 0 with `eraseMode` ifzero (`eraseMode` without an erase channel does nothing, as in
caQtDM). `countNumOrChannel` is read as caQtDM reads the text as written: a whole number of 1 or more caps each curve
to that many points, 0 or less is no cap, and any other text is a channel whose value is the cap. Text that is one macro
reference and nothing else (`$(N)`) is a channel to that test but a number once caQtDM expands it, which the converted
plot cannot hold: it is warned and every curve plots all its points. `plotMode` (PlotNPointsAndStop or PlotLastNPoints)
says what a curve of two scalar channels does once it holds that many points: stop, or drop its oldest point. caQtDM
never sets a default for it, so beside a count a silent `plotMode` is PlotNPointsAndStop, the first value and the one
Qt Designer shows. `XaxisSyncGroup` 1 or more gives the plots of one window (the screen and the screens it includes)
that share the number one Y axis width, the widest; 0 is no group, and a negative group, which caQtDM groups too, is
warned.

`XaxisLimits`/`YaxisLimits` apply as the axis scaling says. Auto autoscales. User shows the two numbers. Channel
shows the two numbers (`0;1` when the `.ui` is silent) until curve 1 (`channels_1`) first connects, then that curve's
channel's display limits, or autoscales for good when they are equal. Two channel names in place of the numbers
move one end of the axis each, from their values. Only `channels_1` rescales an axis: when it holds no channel for
the axis, the axis keeps the numbers it states, and two numbers beside a `channels_1` written `;Y` (for X) or `X;`
(for Y) autoscale, as caQtDM sets them up.

### Images

| caQtDM class | Becomes | Dropped | Warns |
|---|---|---|---|
| `caCamera` | `live-image` on `channelData`, sized by `channelWidth`/`channelHeight`; `colorMode` as `encoding` (`RGB1_CA` as `rgb1`, `BayerRG_8` as `bayer-rg8`, `YUV421` as `yuv421`), `packMode` as `packing`, `ColorMap` as `colorMap` (`color_to_mono` as `grey`, `mono_to_jet` as `jet`), `customColorMap` (`;`-separated) with `discreteCustomColorMap`; `automaticLevels` false is fixed levels, and `minLevel`/`maxLevel` are the levels, or level channels when the text is not a whole number; `Zoom` Yes scales the image to the box, `simpleZoomedView` drops the zoom and the pointer readout; `ROI_readChannels` (the first four of four or more) with `ROI_readType`/`ROI_readmarkerType`. A drag writes the region dragged to `ROI_writeChannels` as caQtDM sets them up, see [Write guards](#write-guards) | | `showComboBoxes` (the colour map, zoom, colour mode and packing can't be changed on the screen; the compressed encodings Zlib and JPG are not available); `colorModeOverwriteChannel`, `packingModeOverwriteChannel`; `channelXaverage`, `channelYaverage` |
| `caScan2D` | `live-image` in scan mode: as `caCamera` (its colour maps `grey`, `spectrum_wavelength` as `wavelength` and so on; `wavelength` when the `.ui` names none, as caQtDM does), with `channelYCPT` as the row each update fills and `channelYNEWDATA` clearing the image for a new scan; `ROI_readChannels` needs exactly four entries. A drag writes nothing | `channelXCPT`, `channelXNEWDATA` | `channelSAVEDATA_PATH`, `channelSAVEDATA_SUBDIR`, `channelSAVEDATA_FILENAME`; with all three and `channelYCPT`, that the scan is not reloaded from its MDA file when a scan ends |

### Soft channels

| caQtDM class | Becomes | Dropped | Warns |
|---|---|---|---|
| `caCalc` | with operand channels: a formula channel computing `calc` (see [Calc forms](#calc-forms)), starting at `initialValue` (default 0) and named after the caQtDM variable when it holds no macro; one that reads its own variable (a counter such as `A>=360?A=0:A+5`) computes from its own last answer (`{prev}`), seeded by `initialValue` and computed again every 400 ms ([ND-91]; caQtDM: 400 to 500 ms), also while its tab page is not shown ([ND-90]), caQtDM's soft refresh (2000/N ms when the variable carries `.{"caqtdm_monitor":{"maxdisplayrate":N}}`), and a `caCalc` reading a counter binds its formula; one that is exactly its own value (`A` over its own variable) is a local channel holding `initialValue`, which a widget may write; without: a local channel (`loc://`) starting at `initialValue`, declared in the screen's `localChannels`, so it holds whether or not the `caCalc` or its page is shown; one that a converted channel widget's `valueChanged` drives through `setValue` follows that widget's channel, as a read-only formula channel (its writers are made read-only). The widget itself is a `pv-label` showing the value at precision 2 unless the `.ui` sets one, its text fitted to the box (`fitText`) when `fontScaleMode` is WidthAndHeight, the default (black on light grey and centred, unless the `.ui` sets colours or alignment), or an invisible zero-size node when it has no area. With operand channels but a value that cannot be carried (a calc with no counterpart, one holding a macro, which caQtDM does not expand at run time ([ND-36]): a macro in the expression (`A=0?$(index):0`) or a channel name with a macro in the calc field (`$(DEVICE):caCalc_Calc`), one that reads its own result through another `caCalc`, one that reads the value of another `caCalc` not converted, a vector `caCalc` with operands but no `channels` entry, one that receives a connection that is not carried). The soft variable and each operand are matched without a `.{...}` JSON suffix, as caQtDM names the channel: the not-converted placeholder, so no number is shown; but a `%QRect` calc whose operands are all soft channels of the screen shows the text `QRect=ok`, as caQtDM does ([ND-31]). A vector `caCalc` whose `channels` list names a channel shows its variable's name as text, as caQtDM does; its array is carried to each soft `caWaveTable` that reads it, as the table's `elementChannels`, and to each `caCartesianPlot` curve that reads it as X or Y, as the curve's `xElementChannels` or `yElementChannels` (one entry per `;`-separated item, empty items kept as `null`; `channel`..`channelD` are ignored, as in caQtDM), and its own channel is not declared | | a second `caCalc` with the same name (the first wins); a value not carried: why, on the placeholder and on every widget that reads it, which also names the `caCalc` on hover (`No value: ...`; an input on the channel writes nothing until another widget writes the channel, so it cannot write the value in itself, and says so on hover); any reader of a vector `caCalc` other than a soft `caWaveTable` or a `caCartesianPlot` curve (a readout, for example): it shows no value ([ND-76]), and says so on hover (`No value: caQtDM composes ...`); a vector `caCalc` with no `channels` entry, or one that receives a connection that is not carried, without operands: a local channel; an `eventSignal` other than Never with an `emitSignal` connection that is not carried (the value and its readers are carried) |

Other widgets read a soft channel by its bare name. A `ca://` prefix keeps the control-system
channel of that name. A `genSoftPV`'s channel is declared as `loc://<variable>` with its `value`,
and every `internal://<variable>` reader takes it; an `internal://` name no `genSoftPV` defines, a
field of one (`.HIHI`), and a generator that changes its value or holds an array warn and keep
what they can (a local channel with no value, or its initial value).

### Calc forms

A calc (`caCalc`, a visibility `Calc`, a `caImage` `imageCalc`) is carried when the shared
formula grammar can express it: the EPICS operators that both sides evaluate alike and the functions both the Formula Engine and
the viewer have (`abs`, `acos`, `asin`, `atan`, `ceil`, `cos`, `exp`, `floor`, `log`, `log10`,
`max`, `min`, `sin`, `sqrt`, `tan`). For the pinned caQtDM corpus (`bf3df34`) that is:

- **Carried.** The `SIN`/`COS` calcs (for example `TST-CAQTDM-MAIN` `cacalc_14`..`24`, `tests.ui`
  `cacalc_17`, `cacalc_22`..`26`, `archiveTest`, `includetest`, `Include_Test_Raw`, `macrotest2`),
  whose readers show the value; and the three `%P` Python bodies the corpus holds, lowered to
  formulas over `a`..`d`: `return (a*b)` (`tests.ui` `cacalc_5`, `cacalc_29`) as `a * b`;
  `return (2 * a / b)` with its `except` (`tests.ui` `cacalc_7`) as `2 * a / b`; the distance
  `pow(pow(int(c-a),2) + pow(int(d-b),2), 0.5)` (`camera.ui`, `softImage.ui`, `tests.ui`
  `cacalc_16`), with `int()` as truncation toward zero.
- **Carried: calcs over their own result.** The counters (`tests.ui` `angleVar`, `angleVariation`,
  the ten `caCartesianPlot:curve` counters, `mycalc`, `testtest`; `TST-CAQTDM-MAIN` `angleVar`, `ANG`,
  `testInc`, `testVAR`; `modbus` `trigger1`) read their own last answer, start at `initialValue` and
  are computed again every 400 ms ([ND-91]) (`mycalc`, at `maxdisplayrate` 1, every 2 s); the calcs that read
  them (`calcVarX`, `calcVariationX`, `CA1`..`CA4`, ...) show a value.
- **Carried: `%/regex/` string matches** over one channel's text in a `caCalc` or a visibility calc
  (`tests.ui` `cacalc_2`, `cacalc_6`; the `CameraExpert` visibility calcs `caframe`..`caframe_8`), as
  an exact, case-sensitive comparison of the channel's untrimmed text with each word ([ND-103]); a
  pattern beyond plain words is not carried ([ND-103]); and **the bitwise `&` and `|` between
  comparisons** (`CameraExpert` `caLabel_6` visibility `(A==0)&(B==0)`), as the logical operator,
  which gives the same answer there.
- **A calc holding a macro** that conversion cannot fill in (`tests.ui` `cacalc_51`
  `A=0?$(index):0`, `TST-CAQTDM-MAIN` `cacalc_5`, `object_halo.ui` `caImage_0` imageCalc
  `A<0.9*$(SPAVAL)`): not carried, as a calc is not expanded at run time ([ND-36]).
- **`%QRect`** (`bpminclude_child1`/`2`, `includetest`, `pacman-move`, `tests.ui` `cacalc_38`,
  `cacalc_45`, `wmsignal_toolbox_resize`): not carried, as it sets window geometry ([ND-31]); a
  `caCalc` over soft channels of the screen still shows caQtDM's text `QRect=ok`.
- **Other `%P` bodies**, **functions the grammar lacks** (`SINH`, `NINT`, `ISNAN`, ...) and
  **`ATAN2`** (EPICS evaluates `ATAN2(a, b)` as `atan2(b, a)`): not carried; none is in the corpus
  ([ND-37]).
- **The bitwise `&` and `|` on values that are not comparisons**, **a `%/regex/` over the value
  another `caCalc` computes**, **a calc reading its own result through another `caCalc`** and **calcs
  with empty operands** (`parserEDM` `graphics.ui` `caGraphics_2`, `keep.ui` `caGraphics_11`): not
  carried ([ND-37]).

- **Forms EPICS and the shared grammar read differently**: `%` (modulo), chained comparisons, a sign on a power and a power of a power; **`>?`, `<?` and `:=`**; and
  **the operands `E` to `L`**, except `J` (channel A's severity) in a visibility calc: not carried
  ([ND-37]).

Each calc kept out warns: a `caCalc` or an `imageCalc` with its reason, a visibility calc only that it
is not carried and the widget stays visible. An `imageCalc` kept out shows the image's first frame.

### Plain Qt widgets

| Qt class | Becomes | Warns |
|---|---|---|
| `QPushButton`, `QToolButton` | as on the `.ui` path; with no colour from the `.ui`, Qt's default grey button and black text | |
| `QCheckBox` | `pv-checkbox` with its label and no channel, its box in palette Base (white unless the `.ui` palette sets it) | always: the checked state is not carried (a click steps the box's own mark and writes nothing) |
| `QRadioButton` | `pv-radio-group` with one item, its text, and no channel | always: the checked state and the exclusive group are not carried |
| `QComboBox` | `pv-enum-combobox` offering its `<item>` texts | always: it has no channel, so a choice writes nothing; when `currentIndex` is not the first item: the box shows the first until one is chosen |
| `QFrame` | `frame` with its shape, shadow, line widths and edge colour, as for `caFrame`; a stylesheet fill is the frame's background | |
| `QListWidget` | `text-label` listing the items, one per line, left-aligned and at the top | always: selection and scrolling are not carried |

## Placeholders

These classes have no CANOPY counterpart. Each becomes an `unknown-widget` placeholder at its
position that names the class (`originalClass`) and keeps its properties (`originalProps`), with
the warning `No registry entry for <class>; rendering placeholder`. The converted screen draws a
labelled box in its place, with none of its content, and writes nothing for it; on hover it says why
(`Not converted: <why>`).

| caQtDM class | What it is in caQtDM |
|---|---|
| `caAlarmTree` | alarm tree |
| `caAlarmLog` | alarm log |
| `caHMIConfig` | HMI configuration |
| `wmSignalRescale` | relays window-control signals |
| `genSoftPV` | soft channel (`internal://` names); its channel is declared (see [Soft channels](#soft-channels)) |

## Write guards

A write caQtDM restricts is never made freer. Each guard below names the difference it makes by its
id on [Differences from caQtDM][nd-page], the CANOPY page that describes every named difference, or
says why it has none: **by design** where caQtDM writes nothing there either, and **want of an IR
field** where the Screen IR has no place for what caQtDM does (see [Warning census](#warning-census)).
A writer is made read-only when:

- a parent's hide condition is not carried, so the writer would stay usable where caQtDM hides
  it (a `caFrame` in `Background` mode hides nothing, so it does not count) ([ND-69]);
- a parent's hide condition is carried for display only: it reads a `caCalc` with an `eventSignal`
  that is not carried, or rests on a calc that mixes `&&` with `||` without parentheses. The parent hides as in caQtDM, and the writers in it stay read-only. A
  `caInclude` there is shown and hidden the same way, with its writers read-only ([ND-69]);
- it, or a parent, receives a signal/slot connection to a slot that can hide or disable it:
  `hideObject`, `hide`, `close`, `setHidden`, `setVisible`, `setEnabled` or `setDisabled`. Any
  other slot leaves the writer usable in caQtDM and does not count: a `setValue` or `applyValue`
  that pushes a value in, a page switch (`setCurrentIndex`), an `animation(QRect)` move ([ND-33],
  [ND-69]);
- it sits on a `QStackedWidget` page other than the current one, in a stack that no carried [page
  switch](#page-switches) drives (by design: the converted stack shows only its current page and
  draws no tab bar, so nobody can see a writer on another one). The current page is `currentIndex`,
  or the page a `caCalc` selects once at open. In a stack that a page switch drives, caQtDM can show
  the other pages too, so their writers stay writable, unless the switch rests on a calc that mixes
  `&&` with `||` without parentheses;
- it writes a computed soft channel ([ND-60]);
- it writes a channel of a caQtDM plugin CANOPY has no counterpart for ([ND-73]), or an
  `environment://` channel (by design: caQtDM writes nothing to it either);
- it writes a channel whose name still holds a macro: one its `caFrame` does not define (by design:
  caQtDM leaves it as text too), or a built-in or regex macro that is not carried, which caQtDM fills
  in before it writes ([ND-30]);
- its own Qt `enabled`, or a parent's (the window's included), is false (`caTextEntry`: a parent's
  only; by design: caQtDM disables it too);
- it is a `caMessageButton` whose `disableChannel` is a soft channel that was not carried, or is
  carried for display only ([ND-84]);
- a widget painted above it covers its whole rectangle, and that widget's hiding is not carried (a
  hide condition, or a hiding connection such as `hideObject`): caQtDM keeps the overlay on top, so
  no click reaches the writer until it hides. A `caInclude` counts with its whole rectangle, the
  saved one and the one its file gives it: caQtDM lets no click through its empty parts. A writer
  only partly covered stays writable ([ND-69]);
- it is a fixed-format `caNumeric`, `caApplyNumeric` or `caSpinbox` whose user limits lie wholly
  outside what its digits can show (one that is not fixed-format is resized to fit, so it stays
  writable; by design: caQtDM cannot write those limits either);
- it is a `caNumeric`, `caApplyNumeric` or `caSpinbox` with `autoDigitShift` true: caQtDM moves the
  stepped digit with the value, which the digit wheel does not ([ND-85]);
- it is a `caApplyNumeric` whose apply button is hidden (`buttonVisible` false): caQtDM then writes
  only when a connection calls its `applyValue` slot, which is not carried (`inputs.APPLY_HIDDEN_REASON`;
  [ND-26], writes less: tests.ui's ApplyBySignal writes in caQtDM);
- it is a `caToggleButton` whose `trueValue` or `falseValue`, trimmed, is blank or reads as a number
  (`2.5`, `1.0`, `1e0`, `0x1`, `3000000000`) that is not a plain integer, 32-bit and in decimal
  digits: caQtDM writes 0 for it on an integer channel ([ND-49]). Text that only starts with a digit,
  such as the state label `10 Hz`, is no number and keeps the toggle writable;
- it is a `caSlider` whose `incrementValue` is 0 or less, a step the slider cannot state ([ND-86]).

A `caWaveTable` stays readable when its writes are blocked: it is not faded, and its hover and every
refused edit say why (`writesBlockedReason`). Besides the guards above, it is read-only when:

- its channel is a soft variable (`loc://`): caQtDM writes nothing when a soft caWaveTable is edited
  (`tables.SOFT_TABLE_REASON`; [as in caQtDM][as-caqtdm], no id);
- its channel belongs to the modbus or bsread plugin, whose array write does nothing in caQtDM
  (`tables.PLUGIN_TABLE_REASON`; [as in caQtDM][as-caqtdm], no id). This
  reason replaces the general non-EPICS channel reason, so the channel is named once;
- its channel is a `pva://` channel (`tables.PVA_TABLE_REASON`; [ND-21], writes less: CANOPY cannot
  tell which array rule caQtDM's epics4 plugin applies);
- its channel carries an EPICS JSON filter that is not monitor-only (`tables.FILTERED_CHANNEL_REASON`;
  [ND-11]): the array shown is not the array a write would replace;
- its `formatType` is `string` (`tables.STRING_FORMAT_REASON`; [ND-11]): caQtDM writes the text as a
  character code or a decimal number;
- its `editTriggers` are stated without `DoubleClicked`, `NoEditTriggers` included
  (`tables.EDIT_TRIGGERS_REASON`; [ND-20], writes less: caQtDM opens a cell only on a double-click, but
  still writes a paste).

Several reasons are joined in one sentence, the table's own first.

A `caCamera` writes its region of interest (ROI) only as caQtDM sets it up: with `simpleZoomedView`
false (or absent), an `ROI_writeType` of `xy1_xy2`, `xyUpleft_xyLowright` or `xycenter_width_height`,
and an `ROI_writeChannels` list of four or more entries whose first four are not blank. Those four
channels are written, and the guards above check each of them: one that is blocked blocks the whole
region. A camera in simple view, with no write type, with `none`, or with no `ROI_writeChannels`
writes nothing and says nothing, as does an `xy_only` (point) camera whose list does not have exactly
two entries: caQtDM writes nothing there either (by design). An `xy_only` camera with a two-entry list
writes nothing and says why (`images.ROI_POINT_REASON`; [ND-12], writes less: caQtDM writes the point
to those two raw names). A camera with another write type whose
list does not qualify writes nothing and says why (`images.ROI_NOT_WRITTEN_REASON`; [ND-12], writes less:
caQtDM writes the raw names, which reach a channel only when another widget happens to read it), as
does a `caScan2D` with a write list and a write type other than `none`. Like a `caWaveTable`, the
image stays drawn and is not faded.

Not a guard, but warned: a `caByteController` cell that would write a bit outside 0..31 is not drawn
(with `direction` Down or Right a cell writes the bit it shows, so an `endBit` above 31 does it; with
Up or Left the cells write from bit 0 up, so only more than 32 cells do), as caQtDM's word has 32
bits (by design); the warning names those cells once per controller. See [Widget by
widget](#widget-by-widget).

A writer with no channel writes nothing, so nothing around it (a hide condition, a stack page, an
overlay, a disabled parent) makes it read-only. Its own settings still do: its own `enabled` false,
and the numeric, slider and toggle settings above. A `caReplaceMacro` and a button that reloads the
window are guarded without a channel too, since a reload is what they do: by every reason above that
is not about a channel. So is a button that reloads the window and also [switches
pages](#page-switches). Every read-only writer shows its reason on hover. A widget that receives a
`setValue` connection stays writable, and says on hover that caQtDM shows the value its sender sends
(`Not updated by <sender>: ...`; [ND-33]).

A `caInclude` in one of the first three situations, or wholly under such a widget, is hidden with a
warning instead: its writers live in another file and cannot be guarded from here ([ND-69]). One that
Qt disables (its own `enabled`, or a parent's, is false) stays shown and is disabled with everything
in it (`enabled: false`). A reason that comes from a parent warns once, on that parent, naming every
writer it made read-only and every include it hid.

### Page switches

A `caChoice` (`clicked`), a `caMenu` (`activated`), a `caMessageButton` (`pressClicked`,
`releaseClicked`) or a `caCalc` (`emitSignal`, by its `eventSignal`) connected to the
`setCurrentIndex` of a `QTabWidget`, `QStackedWidget` or `QToolBox`, or to the `setRow` or `setCol`
of a `caDoubleTabWidget`, switches the page in the converted screen as well. A choice, menu or button
drives one container, and a container follows one `caCalc`; a further one is not carried and warns.

A choice, menu or button that switches pages is guarded in two parts:

- where caQtDM disables it (its own Qt `enabled` or a parent's is false), or may disable it (a
  `disableChannel` that was not carried), it is read-only: it neither writes nor switches;
- for any other reason above (hidden content, an overlay, its channel) only its writes are blocked
  (`writesBlockedReason`), and it still switches pages while its channel is connected. Its warning says
  `its writes are blocked, and it still switches pages`. A channel CANOPY does not serve, or one with an
  unresolved macro, never connects, so the widget switches nothing either, and its warning says
  `it switches no pages, since its channel never connects`.

With no channel it writes nothing, so only the first part applies. A button that also reloads the
window is read-only for hidden content and an overlay too, with or without a channel, since a block
on its writes would leave the reload.

## Known differences from caQtDM

Every entry names its id on [Differences from caQtDM][nd-page], the CANOPY page that describes each
named difference by what caQtDM does and what CANOPY does; the id links to its entry there. This
list keeps what the converter does about each one.

- **`caTextEntry` limits ([ND-57]).** caQtDM silently refuses a value outside the limits. The
  converted text input refuses it too and shows the reason beside the field.
- **Numeric inputs on string channels ([ND-58]).** A converted `caNumeric`, `caApplyNumeric`,
  `caSpinbox` or `caSlider` writes only to a numeric channel, and nothing to a string or enum
  channel. caQtDM disables the first three on a string or character channel. A `caTextEntry`'s format
  is decimal by default even on string and enum channels, so the format does not decide its type: it
  stays a text input. On a string channel it writes the text as typed. On an enum channel it writes a
  state's label or a state's number, and nothing for other text.
- **Octal and hex entry ([ND-1], [ND-44]).** A `caTextEntry` in octal or hex reads the text by the
  integer rules on every numeric channel: the `O` prefix is read, a signed or partly valid text is
  refused, and a value from 2^31 to 2^32-1 is written as the negative 32-bit word. caQtDM reads the
  whole text the floating-point way on a floating-point or soft channel.
- **Hex and octal display on a double channel ([ND-2]).** The viewer uses a 32-bit word where caQtDM
  uses a 64-bit one.
- **Digit wheels on integer and character channels ([ND-3]).** A `caNumeric`, `caApplyNumeric` or
  `caSpinbox` sends the number and leaves the conversion to the server; caQtDM rounds or truncates it
  itself, and disables the wheel on a single-element character channel, where the converted wheel
  writes.
- **A toggle's integer value on a short channel ([ND-4]).** A `caToggleButton` sends its value as
  stated, where caQtDM truncates it to 16 bits.
- **Message text on a scalar channel ([ND-5]).** A `caMessageButton` writes number text as a number
  and nothing else on a numeric channel, where caQtDM reads the text by the channel's type.
- **The byte controller's word ([ND-6]).** The `caByteController` cell for bit 31 writes the word as
  the signed 32-bit value. Every other cell writes it with the sign it was read with: a word read as
  2^31 or more stays unsigned. caQtDM builds a double or a 32-bit integer by the channel's type.
- **Keyboard writes on byte cells and message buttons ([ND-7]).** **Enter** and **Space** on a
  `caByteController` cell write, and on a `caMessageButton` with a `pressMessage` and no
  `releaseMessage`, as on any other viewer button. A button with a `releaseMessage` writes only from
  the pointer. In caQtDM the keyboard writes nothing on either.
- **A dropped text ([ND-45]).** A text dropped on a converted `caTextEntry` writes nothing; caQtDM
  writes it.
- **A wheel step that ends outside the range ([ND-46]).** The converted digit wheel refuses it;
  caQtDM checks only the bound in the step's direction.
- **Slider steps and writes ([ND-47]).** A converted `caSlider` writes an arrow-key step once, at
  key-up, and a drag once, on release, and reads the mouse wheel signed; caQtDM writes on every key press
  and drag move. Both clamp trough and wheel steps to the channel's control limits; where the channel states
  none, the converted slider writes nothing on such a step.
- **A Down or Left slider ([ND-48]).** It steps the usual way, warned (`inputs.DIRECTION_WARNING`).
- **The slider trough past the end ticks ([ND-89]).** A press there writes nothing; caQtDM steps the
  value by `incrementValue`, as anywhere on the trough.
- **The slider face ([ND-99], [ND-100], [ND-101], [ND-102]).** The handle is 14 px long. A read-only
  slider shows its handle at the value, as in caQtDM, inside the viewer's read-only frame; a slider
  whose channel is lost shows none ([ND-109]). The value text shrinks to fit and is never cut. An
  inner scale label that would overlap another is left out.
- **Toggle values that are not plain integers ([ND-49]).** Such a `caToggleButton` is read-only (see
  [Write guards](#write-guards)); caQtDM writes 0 for such a value on an integer channel, but the
  number `2.5` on a floating-point channel and the text on a string channel; the converter does not
  know the channel's type. With text that is not a number as either value, the converted box writes
  nothing at all to a numeric channel, where caQtDM writes 0 for that text.
- **Waveform-table cell text ([ND-9]).** A `caWaveTable` cell writes nothing for text its array type
  does not admit (a leading blank or `+`, an `O` prefix, a sign in a hex or octal table, an integer
  of 2^31 or more), where caQtDM on an integer or character array writes its numeric start,
  or 0.
- **Soft channels do not cross files ([ND-59]).** In caQtDM a `caCalc`'s soft channel is shared by
  the whole window, including the screens it embeds. The converter reads one file at a time, so a
  reader in an including or included screen that names it bare comes out as an ordinary
  control-system channel of that name. One file cannot tell the difference, so this is not
  warned.
- **A lost calc input ([ND-35]).** caQtDM computes a calc with a disconnected input read as 0. Here a
  lost input leaves the calc with no current result. A `caCalc` and its readers show the disconnected
  cue. A widget with a visibility calc is drawn as an outline only, with nothing inside it
  ([ND-106]), so a writer in it is not drawn and takes no input until the calc answers again. A
  writer whose `enabled` rule reads such a calc is drawn but inert. An `imageCalc` clears its picture
  to white, as caQtDM clears a `caImage` whose channel is lost.
- **A calc reading another `caCalc` ([ND-38]).** A rule or calc that reads another `caCalc`'s value
  composes that `caCalc`'s formula into its own, so it does not see that `caCalc`'s `initialValue`:
  until the inputs deliver it has no answer, where caQtDM starts from the initial value, and the
  writers it guards stay inert.
- **A computed `caCalc` is read-only ([ND-60]).** A `caCalc` with a calc, or one that follows another
  widget's channel (`valueChanged` into `setValue`), is a computed channel here, so the widgets that
  would write its variable are made read-only, where caQtDM lets them write it.
- **The hover of a calc whose variable holds a macro ([ND-61])** shows the formula's generated name:
  a computed channel is named after its caQtDM variable only when that holds no macro.
- **A Python calc that catches its error ([ND-39]).** `tests.ui`'s `2 * a / b` returns NaN in caQtDM
  when `b` is 0; the converted formula gives no answer.
- **Calc forms kept out ([ND-37], [ND-36]).** The forms the corpus does not hold ([ND-37]), calcs
  holding a macro ([ND-36]) and `%QRect`, which sets window geometry ([ND-31]), are not carried, each
  warned (see [Calc forms](#calc-forms)).
- **A visibility calc that matches text ([ND-103]).** A `%/WORD|WORD/` pattern of plain words is an
  exact comparison of the channel's text with each word, case by case and untrimmed. Where caQtDM
  built with Qt 6 shows the widget on a text that only contains a word, or on an enum index outside
  the states, the viewer hides it. A pattern beyond plain words is not carried: the widget stays
  visible, warned, and the writers under it are read-only.
- **An image whose channel is disconnected ([ND-62]).** caQtDM clears a `caImage` or a `caCamera`
  when its channel disconnects, and leaves a `caScan2D`'s picture. Converted, all three clear to
  white, inside the viewer's disconnected cue.
- **The readout face ([ND-63]).** caQtDM draws its readouts and `caTextEntry` in Lucida Sans
  Typewriter. The viewer uses that face where it is installed, and the browser's `monospace`
  elsewhere, so the digits line up as in caQtDM but the glyphs and their width may differ.
- **Scale labels ([ND-64]).** The labels of `caMeter`, `caCircularGauge` and `caThermo` take
  caQtDM's size, but never below 8 px, where caQtDM's own size is too small to read. Where all the
  labels would overlap at that size, the viewer labels every second (third, ...) tick, keeping both
  ends when it can; caQtDM draws them all, overlapping or clipped.
- **Button frames ([ND-43]).** Qt draws a push button's frame raised and per state. A
  `QPushButton`, a `caMessageButton` in `Default` and a `caScriptButton` without colours draw a
  flat 1 px edge in their colour's `darker(200)` instead: it sets the button apart from the canvas
  and from its neighbours, without the raised look. caQtDM's own buttons keep their 2 or 3 px
  raised border (see Push-button frames above), and a `caChoice` outside `Default` its
  `bordercolor` on each button.
- **Mime display entries ([ND-51]).** A `caMimeDisplay` opens only `http` and `https` entries, and
  every `stackingMode` is drawn as the menu; each is warned.
- **Table double-click ([ND-52]).** A converted `caTable` runs no script and copies nothing on a
  double-click.
- **A disconnected clock ([ND-53]).** A `caClock` whose channel is lost shows the viewer's
  disconnected cue over the whole widget, where caQtDM draws its not-connected colours.
- **Widgets that stay placeholders ([ND-54]).** The classes under [Placeholders](#placeholders)
  are drawn as a labelled placeholder box.
- **A lost channel in an Alarm `caTable` ([ND-56]).** The value and units are coloured by
  severity, as in caQtDM, but a lost channel's `NC` is drawn in the table's normal text colour.
  caQtDM paints it white, which cannot be read on the white row.
- **Alarm text shades in an Alarm `caTable` ([ND-87]).** The alarm stays on the value and units
  text, as in caQtDM, but NO_ALARM is drawn in the viewer's green one step darker, MINOR dark
  amber, MAJOR Carbon's red 60 (#da1e28) and INVALID the viewer's INVALID purple, one step
  darker. caQtDM's yellow, red and white cannot be read on the white or alternate row; all four
  shades keep 4.5:1 contrast on both rows.
- **PV Access names ([ND-65]).** `pva://` and `epics4://` channels are written as `pva://NAME`, as
  the Phoebus front-end does; CANOPY's gateway serves them by name.
- **`internal://` names ([ND-66])** belong to caQtDM's `genSoftPV`, which is drawn as a placeholder
  here. Its channel is a local channel (`loc://NAME`) holding the `genSoftPV`'s initial value: a
  generator that changes its value, an array value, a field of it (`.HIHI`) and a name no
  `genSoftPV` on the screen defines are not carried, each warned. They never match a `caCalc`.
- **Replaced macro values ([ND-40]).** A value chosen in a `caReplaceMacro` is held for the open
  screen and dropped when the screen or tab changes. The URL and the tab keep only what the caller
  passed, so a browser refresh drops replaced macro values, and a related display opened with a
  replaced value the URL intake refuses (one containing a space, for example) shows that refusal.
- **The macro chooser ([ND-67]).** The `Value` form edits the fixed `macroKey`, where caQtDM also
  lets the operator pick the key; a typed value is taken on Enter only, where caQtDM also takes it,
  without reloading, when the pointer or the focus leaves the field; and a value set through
  `setMacrovalue` is selected at once (and reloads with `reloadOnChange`), where caQtDM's first
  append only adds the entry. A plain `QLineEdit` not wired to one of its slots stays static text.
- **`UIPATH` and `UIFULLFILE` ([ND-41]).** The viewer fills them in with the screen's place in the
  screen store, where caQtDM gives the file's place on disk.
- **Window commands kept out ([ND-31], [ND-29]).** A `wmSignalPropagator`'s minimize and show-normal
  have no browser meaning; its window geometry (`resizeMainWindow`, `propagateToParent`,
  `wmFactorX`/`wmFactorY`) is not carried ([ND-31]); and a command reached from the menu bar
  (`tests.ui`'s Exit and Print) is lost with the window chrome, which is not drawn ([ND-29]).
  Each warns.
- **Built-in macros with no browser meaning ([ND-30])** (process id, executable path, Qt and caQtDM
  version, DPI, screen count, desktop size, refresh rate, CA and BS address lists, archiver URL, host
  name) stay as written, each warned; so does a regex macro whose pattern a browser may read
  differently.
- **A macro value holding `=` inside a constant ([ND-83]).** caQtDM ends a constant at its first `=`
  after the macros inside it are filled in, so `$(A=$(B))` opened with `B=x=y` and without `A` shows
  `x`. The converter carries that cut where the reference ends the constant (`$(A=$(B))`,
  `$(A=pre$(B))`): the viewer shows `x` too. Where text follows the reference (`$(A=$(B)post)`, which
  caQtDM shows as `x` but as `vpost` for a value `v` without `=`), or the reference has a constant of
  its own (`$(A=$(B=c))`), the viewer shows the whole value: no macro form can drop the text after
  the reference only when the value holds `=`. Not warned: it depends on the value passed at open.
- **Plain Qt text colour ([ND-42]).** A `QLabel` or a `QGroupBox` title with no colour in the `.ui`
  draws in the viewer's text colour of the light palette, which the site's colour scheme sets, where
  Qt draws its palette's black. caQtDM's own labels (`caLabel`, `caLabelVertical`) are black.
- **Tooltips ([ND-32]).** Qt's tooltip show delay is not carried, and neither is caQtDM's "Get Info"
  right-click box.
- **Embedded screens inherit the parent's macros ([ND-68]).** In caQtDM an included file sees only
  the macros of its instance. In CANOPY an `embedded-display` also sees the parent screen's macros,
  so a macro the instance does not set may resolve where caQtDM left it empty.
- **A screen that includes itself ([ND-92]).** caQtDM nests it up to its include limit; the viewer
  shows a cycle notice at the first level.
- **Read-only caWaveTables that caQtDM lets write ([ND-11], [ND-20], [ND-21]).** A table on a
  JSON-filtered channel or in `string` format ([ND-11]), one whose `editTriggers` lack
  `DoubleClicked` ([ND-20]; caQtDM still writes a paste) and one on a `pva://` channel ([ND-21])
  write nothing after conversion; see [Write guards](#write-guards).
- **Images ([ND-12], [ND-16]).** A `caCamera` whose ROI list caQtDM does not cut to four channels,
  and every `caScan2D` drag, write nothing ([ND-12]; see [Write guards](#write-guards)). Not carried,
  and warned ([ND-16]): caCamera's combo boxes (with them the compressed encodings), its colour-mode
  and packing override channels and its X/Y average channels; caScan2D's save-data channels and the
  MDA file reload they drive. A camera that does not write draws no selection box or write marker,
  where caQtDM draws them for every write type but `none`.
- **A region drag on a confirm-every-write deployment ([ND-55]).** A `caCamera` ROI drag writes once,
  on release, after one confirmation, where caQtDM writes as the drag moves.
- **Waterfall demo curve ([ND-16]).** A `caWaterfallPlot` updating per period draws a moving demo
  curve until its first array arrives; the converted plot draws nothing until then, and the
  converter warns.
- **Hidden includes and read-only writers ([ND-69]).** Where a hide condition or a connection is not
  carried, the writers behind or under it are read-only and a `caInclude` there is hidden (see [Write
  guards](#write-guards)), where caQtDM would show and enable them while the condition allowed it.
- **`Default` colour mode ([ND-70]).** caQtDM takes these colours from the application stylesheet.
  The converter reads none and paints the palette of the widget or an ancestor, else Qt's default
  palette: background `#ffffff` (palette Base; `#efefef` for `caChoice`), foreground `#000000`. A
  widget without a `colorMode` property has its class's default: `Default` for `caLineEdit`,
  `caLineDraw`, `caMultiLineString`, `caTextEntry`, `caToggleButton`, `caMenu` and `caChoice`,
  `Static` for every other class. Alarm modes use caQtDM's colours (a local channel is always no
  alarm): no alarm `#00cd00`, minor `#ffff00`, major `#ff0000`, invalid `#ffffff`. A readout or
  `caTextEntry` turns white for invalid in `Alarm_Static` only; in its other alarm modes it keeps its
  saved colour. With no severity to go by (a lost channel) the rule gives the saved colour (or the
  fallback), and `#888888` where there is none.
- **Font size ([ND-71]).** caQtDM refits the font whenever the widget is drawn. The converter writes
  one size, in pixels, estimated from the saved box: by height, `(height - 2) / (lines x 1.2)`; by
  width, `(width - 4)` over the width of the widest line in em, the sum of its characters' advances
  (0.6 for each in the fixed-width face of the readouts and `caTextEntry`). A push button's label is
  measured inside the button's border. `WidthAndHeight` (the default) takes the smaller; a readout,
  whose text is not known ahead, is fitted to a sample value of its precision and format. Sizes round
  down and are never below 8 px. It is an estimate: text can come out somewhat smaller or larger than
  in caQtDM. Where the node states `fitText` (a readout, `caCalc`, `caTextEntry` or `caChoice` in
  `WidthAndHeight`), the viewer fits the text it shows itself. A one-line readout or `caCalc` value
  starts at the estimate, or at the size its box height allows when that is larger, and shrinks to
  the box width, to 6 px at the least (8 px for a text with no channel). A text entry starts at the
  estimate and shrinks to 8 px at the least. A choice's label takes the largest size that fits its
  own button, 11 px at the least. A readout or label still too wide is cut with an ellipsis. A
  `caChoice`'s label uses the button's full height and keeps caQtDM's room at the sides (4 px from
  the button's edge, or in `Default` the 3 px border and 3 px padding, cachoice.cpp:231-232), where
  caQtDM also leaves that room above and below. This is kept on purpose: caQtDM's fit leaves the
  labels of a small choice too small to read.
- **Sub-screens found through `CAQTDM_DISPLAY_PATH` or a URL ([ND-72]).** caQtDM searches the
  current folder, then each folder on `CAQTDM_DISPLAY_PATH`, and can download a screen by URL. The
  converter keeps the screen's name only; CANOPY finds it when the converted sub-screen is
  uploaded beside the screen that opens it.
- **Channels of caQtDM plugins CANOPY has no counterpart for ([ND-73]).** caQtDM reads and writes
  `modbus://`, `demo://`, `bsread://`, `opcua://` and its other plugins' channels, and only reads
  `archive...://` and `environment://` ones: a write there does nothing. The converter keeps such an
  address as written and nothing serves it, so a reader shows no value and a writer is read-only.

[nd-page]: https://slaclab.github.io/canopy-screen-runtime/named-differences/
[as-caqtdm]: https://slaclab.github.io/canopy-screen-runtime/named-differences/#writes-nothing-as-in-caqtdm
[ND-1]: https://slaclab.github.io/canopy-screen-runtime/named-differences/#nd-1
[ND-2]: https://slaclab.github.io/canopy-screen-runtime/named-differences/#nd-2
[ND-3]: https://slaclab.github.io/canopy-screen-runtime/named-differences/#nd-3
[ND-4]: https://slaclab.github.io/canopy-screen-runtime/named-differences/#nd-4
[ND-5]: https://slaclab.github.io/canopy-screen-runtime/named-differences/#nd-5
[ND-6]: https://slaclab.github.io/canopy-screen-runtime/named-differences/#nd-6
[ND-7]: https://slaclab.github.io/canopy-screen-runtime/named-differences/#nd-7
[ND-9]: https://slaclab.github.io/canopy-screen-runtime/named-differences/#nd-9
[ND-11]: https://slaclab.github.io/canopy-screen-runtime/named-differences/#nd-11
[ND-12]: https://slaclab.github.io/canopy-screen-runtime/named-differences/#nd-12
[ND-16]: https://slaclab.github.io/canopy-screen-runtime/named-differences/#nd-16
[ND-20]: https://slaclab.github.io/canopy-screen-runtime/named-differences/#nd-20
[ND-21]: https://slaclab.github.io/canopy-screen-runtime/named-differences/#nd-21
[ND-26]: https://slaclab.github.io/canopy-screen-runtime/named-differences/#nd-26
[ND-29]: https://slaclab.github.io/canopy-screen-runtime/named-differences/#nd-29
[ND-30]: https://slaclab.github.io/canopy-screen-runtime/named-differences/#nd-30
[ND-31]: https://slaclab.github.io/canopy-screen-runtime/named-differences/#nd-31
[ND-32]: https://slaclab.github.io/canopy-screen-runtime/named-differences/#nd-32
[ND-33]: https://slaclab.github.io/canopy-screen-runtime/named-differences/#nd-33
[ND-35]: https://slaclab.github.io/canopy-screen-runtime/named-differences/#nd-35
[ND-36]: https://slaclab.github.io/canopy-screen-runtime/named-differences/#nd-36
[ND-37]: https://slaclab.github.io/canopy-screen-runtime/named-differences/#nd-37
[ND-38]: https://slaclab.github.io/canopy-screen-runtime/named-differences/#nd-38
[ND-39]: https://slaclab.github.io/canopy-screen-runtime/named-differences/#nd-39
[ND-40]: https://slaclab.github.io/canopy-screen-runtime/named-differences/#nd-40
[ND-41]: https://slaclab.github.io/canopy-screen-runtime/named-differences/#nd-41
[ND-42]: https://slaclab.github.io/canopy-screen-runtime/named-differences/#nd-42
[ND-43]: https://slaclab.github.io/canopy-screen-runtime/named-differences/#nd-43
[ND-44]: https://slaclab.github.io/canopy-screen-runtime/named-differences/#nd-44
[ND-45]: https://slaclab.github.io/canopy-screen-runtime/named-differences/#nd-45
[ND-46]: https://slaclab.github.io/canopy-screen-runtime/named-differences/#nd-46
[ND-47]: https://slaclab.github.io/canopy-screen-runtime/named-differences/#nd-47
[ND-48]: https://slaclab.github.io/canopy-screen-runtime/named-differences/#nd-48
[ND-49]: https://slaclab.github.io/canopy-screen-runtime/named-differences/#nd-49
[ND-51]: https://slaclab.github.io/canopy-screen-runtime/named-differences/#nd-51
[ND-52]: https://slaclab.github.io/canopy-screen-runtime/named-differences/#nd-52
[ND-53]: https://slaclab.github.io/canopy-screen-runtime/named-differences/#nd-53
[ND-54]: https://slaclab.github.io/canopy-screen-runtime/named-differences/#nd-54
[ND-55]: https://slaclab.github.io/canopy-screen-runtime/named-differences/#nd-55
[ND-56]: https://slaclab.github.io/canopy-screen-runtime/named-differences/#nd-56
[ND-57]: https://slaclab.github.io/canopy-screen-runtime/named-differences/#nd-57
[ND-58]: https://slaclab.github.io/canopy-screen-runtime/named-differences/#nd-58
[ND-59]: https://slaclab.github.io/canopy-screen-runtime/named-differences/#nd-59
[ND-60]: https://slaclab.github.io/canopy-screen-runtime/named-differences/#nd-60
[ND-61]: https://slaclab.github.io/canopy-screen-runtime/named-differences/#nd-61
[ND-62]: https://slaclab.github.io/canopy-screen-runtime/named-differences/#nd-62
[ND-63]: https://slaclab.github.io/canopy-screen-runtime/named-differences/#nd-63
[ND-64]: https://slaclab.github.io/canopy-screen-runtime/named-differences/#nd-64
[ND-65]: https://slaclab.github.io/canopy-screen-runtime/named-differences/#nd-65
[ND-66]: https://slaclab.github.io/canopy-screen-runtime/named-differences/#nd-66
[ND-67]: https://slaclab.github.io/canopy-screen-runtime/named-differences/#nd-67
[ND-68]: https://slaclab.github.io/canopy-screen-runtime/named-differences/#nd-68
[ND-69]: https://slaclab.github.io/canopy-screen-runtime/named-differences/#nd-69
[ND-70]: https://slaclab.github.io/canopy-screen-runtime/named-differences/#nd-70
[ND-71]: https://slaclab.github.io/canopy-screen-runtime/named-differences/#nd-71
[ND-72]: https://slaclab.github.io/canopy-screen-runtime/named-differences/#nd-72
[ND-73]: https://slaclab.github.io/canopy-screen-runtime/named-differences/#nd-73
[ND-76]: https://slaclab.github.io/canopy-screen-runtime/named-differences/#nd-76
[ND-83]: https://slaclab.github.io/canopy-screen-runtime/named-differences/#nd-83
[ND-84]: https://slaclab.github.io/canopy-screen-runtime/named-differences/#nd-84
[ND-85]: https://slaclab.github.io/canopy-screen-runtime/named-differences/#nd-85
[ND-86]: https://slaclab.github.io/canopy-screen-runtime/named-differences/#nd-86
[ND-87]: https://slaclab.github.io/canopy-screen-runtime/named-differences/#nd-87
[ND-88]: https://slaclab.github.io/canopy-screen-runtime/named-differences/#nd-88
[ND-89]: https://slaclab.github.io/canopy-screen-runtime/named-differences/#nd-89
[ND-90]: https://slaclab.github.io/canopy-screen-runtime/named-differences/#nd-90
[ND-91]: https://slaclab.github.io/canopy-screen-runtime/named-differences/#nd-91
[ND-92]: https://slaclab.github.io/canopy-screen-runtime/named-differences/#nd-92
[ND-93]: https://slaclab.github.io/canopy-screen-runtime/named-differences/#nd-93
[ND-94]: https://slaclab.github.io/canopy-screen-runtime/named-differences/#nd-94
[ND-95]: https://slaclab.github.io/canopy-screen-runtime/named-differences/#nd-95
[ND-96]: https://slaclab.github.io/canopy-screen-runtime/named-differences/#nd-96
[ND-97]: https://slaclab.github.io/canopy-screen-runtime/named-differences/#nd-97
[ND-98]: https://slaclab.github.io/canopy-screen-runtime/named-differences/#nd-98
[ND-99]: https://slaclab.github.io/canopy-screen-runtime/named-differences/#nd-99
[ND-100]: https://slaclab.github.io/canopy-screen-runtime/named-differences/#nd-100
[ND-101]: https://slaclab.github.io/canopy-screen-runtime/named-differences/#nd-101
[ND-102]: https://slaclab.github.io/canopy-screen-runtime/named-differences/#nd-102
[ND-103]: https://slaclab.github.io/canopy-screen-runtime/named-differences/#nd-103
[ND-106]: https://slaclab.github.io/canopy-screen-runtime/named-differences/#nd-106
[ND-109]: https://slaclab.github.io/canopy-screen-runtime/named-differences/#nd-109

## Warning census

Every warning, read-only reason and hover text the converter can give a caQtDM screen is listed here by the
constant that holds it, with what it means for the converted screen. A constant whose text says several different
things is listed once per variant, `constant (variant)`. Each line gives one classification:

- **want-of-IR-field**: the Screen IR has no place for what caQtDM draws or does, so it is lost;
- **by design**: caQtDM does the same, the `.ui` input is malformed, or the difference is the browser's (layout and
  fit, no shell), not the IR's;
- **ND-n**: a named difference, described under that id on the named-differences page.

In the pinned caQtDM corpus no warning on a status widget (a readout, gauge, LED, plot, frame or other widget that
shows a state) is a want of an IR field: the corpus gate fails when one is (see [Tests](#tests)). `tests/caqtdm/census.py` holds this
list as data, and `tests/caqtdm/test_census.py` fails when a constant has no line here, or a line no constant.

- `calc.REGEX_REASON`: **ND-103**. A `%/regex/` beyond plain words is a calc form kept out.
- `calc.MACRO_REASON`: **ND-36**. A calc holding a macro.
- `calc.QRECT_REASON`: **ND-31**. The geometry a `%QRect` calc sets is not applied.
- `calc.PYTHON_REASON`: **ND-37**. A `%P` Python body the converter does not lower is a calc form kept out.
- `calc.ATAN2_REASON`: **ND-37**. `ATAN2` is a calc form kept out.
- `channels.UNSUPPORTED_PLUGIN_WARNING`: **ND-73**. A channel on a caQtDM plugin CANOPY has no counterpart for (bsread, opcua, archive and any other but the two below), or a prefix caQtDM has no plugin for (http): caQtDM connects to the first; the address is kept as written, no CANOPY plugin serves it, so the converted widget shows no value.
- `channels.UNSUPPORTED_PLUGIN_WARNING (modbus)`: **ND-73**. A `modbus://` channel.
- `channels.UNSUPPORTED_PLUGIN_WARNING (demo)`: **ND-73**. A `demo://` channel.
- `channels.CHANNEL_FILTER_WARNING`: **want-of-IR-field**. A CANOPY address cannot carry an EPICS channel filter suffix.
- `colors.NO_TARGET_WARNING`: **by design**. The target has no colour for the colour mode to change.
- `colors.NO_CHANNEL_WARNING`: **by design**. A colour mode on a widget with no channel colours nothing.
- `colors.NO_SEVERITY_WARNING`: **by design**. A name with a prefix such as `sim://` or `formula://`: caQtDM has no plugin for it, so it has no severity there either.
- `colors.USER_LIMITS_WARNING`: **by design**. A user limit the `.ui` states is not a number.
- `colors.STYLESHEET_WARNING`: **want-of-IR-field**. StyleSheet rules the Screen IR has no prop for.
- `colors.STYLESHEET_WARNING (caLineEdit)`: **by design**. A caLineEdit's own styleSheet: caQtDM clears it and sets its own whenever its colours change (`calineedit.cpp:275`), so the rules never show.
- `colors.STYLESHEET_WARNING (other classes)`: **want-of-IR-field**. Rules whose selectors all name other classes: they style the widgets inside (a caFrame's QPushButton rules), not the widget the sheet sits on, so they do not count against it.
- `colors.STYLESHEET_NODE_WARNING`: **want-of-IR-field**. A styleSheet key the target node cannot show.
- `colors.GRADIENT_WARNING`: **want-of-IR-field**. A styleSheet gradient: the Screen IR has no gradient fill, so its mean colour.
- `colors.PALETTE_WARNING`: **want-of-IR-field**. A palette role the target has no prop for.
- `guards.READ_ONLY_WARNING`: **by design**. The frame of a read-only writer; classified by the reason it names.
- `guards.READ_ONLY_WARNING (hide condition)`: **ND-69**. It, or a parent, has a hide condition not carried, or carried for display only.
- `guards.READ_ONLY_WARNING (connection)`: **ND-69**. It, or a parent, receives a hiding connection (ND-33).
- `guards.READ_ONLY_WARNING (overlay)`: **ND-69**. A widget caQtDM keeps on top covers it (ND-33, ND-37).
- `guards.READ_ONLY_WARNING (stack page)`: **by design**. It sits on a page, other than the current one, of a QStackedWidget no carried page switch drives.
- `guards.READ_ONLY_WARNING (built-in or regex macro)`: **ND-30**. Its channel holds a built-in or regex macro that is not carried: caQtDM fills it in and writes the channel.
- `guards.READ_ONLY_WARNING (unresolved macro)`: **by design**. Its channel holds a macro its caFrame does not define, which caQtDM leaves as text too.
- `guards.READ_ONLY_WARNING (computed soft channel)`: **ND-60**. It writes the variable of a caCalc computed from a calc or following a channel.
- `guards.READ_ONLY_WARNING (non-EPICS modbus)`: **ND-73**. It writes a `modbus://` channel.
- `guards.READ_ONLY_WARNING (non-EPICS demo)`: **ND-73**. It writes a `demo://` channel.
- `guards.READ_ONLY_WARNING (non-EPICS environment)`: **by design**. It writes an `environment://` channel, which caQtDM writes nothing to (`environment_plugin.cpp:172-183`).
- `guards.READ_ONLY_WARNING (non-EPICS plugin)`: **ND-73**. It writes a channel of another plugin CANOPY has no counterpart for (bsread, opcua, archive), or with a prefix caQtDM has no plugin for (http): the converted writer is read-only, where caQtDM writes the channel (not with an archive plugin or an unknown prefix); no corpus writer.
- `guards.READ_ONLY_WARNING (enabled false)`: **by design**. Its Qt `enabled`, or a parent's, is false.
- `guards.READ_ONLY_WARNING (soft disableChannel)`: **ND-84**. Its `disableChannel` is a soft channel not carried, or carried for display only.
- `guards.INCLUDE_HIDDEN_WARNING`: **by design**. The frame of a hidden include; classified by its reason.
- `guards.CONNECTION_WARNING`: **ND-33**. A Qt connection not carried.
- `guards.CONTAINER_READ_ONLY_WARNING`: **by design**. The frame of a parent's guard; classified by its reason.
- `guards.WRITES_BLOCKED_WARNING`: **by design**. The frame of a page switch's blocked writes; classified by reason.
- `guards.WRITES_BLOCKED_NEVER_CONNECTS_WARNING`: **by design**. The same frame when its channel never connects, so it switches no pages either; classified by reason.
- `guards.CONTAINER_BLOCKED_WARNING`: **by design**. The frame of a parent's blocked senders; classified by reason.
- `guards.CONTAINER_BLOCKED_NEVER_CONNECTS_WARNING`: **by design**. The same frame for the senders whose channels never connect; classified by reason.
- `guards.WRITES_BLOCKED_REASON`: **by design**. The hover frame of a blocked writer; its reasons are classified.
- `guards.CONTAINER_HIDDEN_WARNING`: **by design**. The frame of a parent's hidden includes; classified by reason.
- `guards.VALUE_CONNECTION_LABEL`: **ND-33**. A `setValue` connection not carried.
- `hover.POPUP_NO_CHANNEL_WARNING`: **by design**. caQtDM shows no hover display on such a widget either.
- `hover.POPUP_IN_POPUP_WARNING`: **by design**. caQtDM shows no hover display on a popup screen either.
- `hover.POPUP_FILE_WARNING`: **by design**. caQtDM opens a hover display only from a `popup.ui` file.
- `hover.POPUP_REFUSED_WARNING`: **by design**. The hover display file is not a file path.
- `ir_adapter.LAYOUT_WARNING`: **by design**. A widget in a Qt layout with no rect: layout, not an IR field.
- `ir_adapter.LAYOUT_APPROX_WARNING`: **by design**. A Qt layout's geometry approximated: layout.
- `ir_adapter.STYLESHEET_WARNING`: **want-of-IR-field**. The same text as `colors.STYLESHEET_WARNING`, re-exported.
- `ir_adapter.TOOLBOX_WARNING`: **ND-95**. A QToolBox is drawn as a tab bar; the tabs node has no page-button stack.
- `ir_adapter.TAB_POSITION_WARNING`: **want-of-IR-field**. The tabs node has no place for that tab position.
- `ir_adapter.CLIPPED_WARNING`: **by design**. Qt clips a widget wholly outside its parent; not drawn, as in Qt.
- `ir_adapter.OVERHANG_WARNING`: **by design**. Qt clips the part outside the parent; so does the viewer.
- `ir_adapter.MENU_WARNING`: **ND-29**. Window chrome: the menu bar.
- `ir_adapter.STATUSBAR_WARNING`: **ND-29**. Window chrome: the status bar.
- `ir_adapter.COMBO_ITEMS_WARNING`: **by design**. A plain QComboBox has no channel in caQtDM either.
- `ir_adapter.COMBO_CURRENT_WARNING`: **want-of-IR-field**. Pv-enum-combobox has no current-item prop.
- `ir_adapter.TOOLBOX_FRAME_WARNING`: **ND-95**. A QToolBox is drawn with the tab container's 1 px edge; the tabs node has no frame prop.
- `ir_adapter.VALIGN_WARNING`: **want-of-IR-field**. The target has no vertical alignment.
- `ir_adapter.TEXT_FRAME_WARNING`: **want-of-IR-field**. A line frame shape (HLine, VLine) has no outline to draw it. The only case that warns: a box frame is the node's outline, and on a node with its own outline (a caQtDM stylesheet border, which Qt draws instead of the frame, `qstylesheetstyle.cpp:4481-4491`) it is not drawn in caQtDM either.
- `ir_adapter.UNRESOLVED_MACRO_WARNING`: **by design**. A macro the caFrame does not define stays text, as caQtDM.
- `ir_adapter.PAGE_INDEX_WARNING`: **by design**. caQtDM ignores that index, so the connection switches nothing.
- `ir_adapter.PAGE_GRID_WARNING`: **ND-33**. A page connection with no full Page_<row>_<col> grid.
- `ir_adapter.PAGE_NEVER_WARNING`: **by design**. The caCalc's eventSignal never emits, in caQtDM either.
- `ir_adapter.PAGE_SECOND_CALC_WARNING`: **ND-33**. A second page connection on one container.
- `ir_adapter.PAGE_SECOND_TARGET_WARNING`: **ND-33**. A second container switched by one sender.
- `ir_adapter.PAGE_SENDER_WARNING`: **ND-33**. A page connection from a sender not converted to a page switch.
- `ir_adapter.PAGE_TARGET_WARNING`: **ND-33**. A page connection to a receiver that is not a multi-page container.
- `ir_adapter.PAGE_DROPPED_WARNING`: **by design**. The page switch of a container that is not drawn.
- `ir_adapter.PAGE_NOT_COMPUTED_WARNING`: **ND-37**. A tab container whose page an uncarried calc chooses from its computed values opens on its .ui page.
- `ir_adapter.PAGE_OPEN_ONLY_WARNING`: **ND-37**. An uncarried onAnyChange calc opens its tab container where caQtDM does and never switches it afterwards.
- `ir_adapter.INTERNAL_NOT_CARRIED_WARNING`: **ND-66**. An `internal://` channel is a local channel.
- `ir_adapter.INTERNAL_UNDEFINED_REASON`: **ND-66**. An `internal://` name no genSoftPV defines.
- `ir_adapter.INTERNAL_FIELD_REASON`: **ND-66**. An `internal://` field.
- `macros.INTERNAL_WARNING`: **ND-30**. A built-in macro with no browser meaning.
- `macros.REGEX_RUNTIME_WARNING`: **ND-30**. A regex macro whose pattern a browser may read differently stays as written.
- `macros.REGEX_PLAIN_WARNING`: **by design**. A regex macro with no replacement value is the plain macro.
- `macros.LITERAL_MACRO_WARNING`: **by design**. A text macro the caller does not pass shows as written, as caQtDM.
- `softpv.DUPLICATE_WARNING`: **by design**. A second caCalc of one name: caQtDM keeps the first, and so does this.
- `softpv.UNCARRIED_CALC_WARNING`: **ND-37**. A calc form outside the shared grammar.
- `softpv.EMPTY_CALC_WARNING`: **by design**. Operand channels with no calc compute nothing, in caQtDM either.
- `softpv.MISSING_OPERAND_WARNING`: **ND-37**. A calc reading an operand that is not set, which caQtDM reads as 0.
- `softpv.VECTOR_WARNING`: **by design**. A vector caCalc naming no channel: caQtDM monitors nothing.
- `softpv.VECTOR_READER_WARNING`: **ND-76**. A reader other than a soft caWaveTable or a caCartesianPlot curve of a vector caCalc.
- `softpv.VECTOR_READER_LABEL`: **ND-76**. The hover of that reader.
- `softpv.EVENT_SIGNAL_WARNING`: **ND-33**. An emitSignal connection of a caCalc is not carried.
- `softpv.CYCLE_WARNING`: **ND-37**. A calc reading its own result through another caCalc is a calc form kept out.
- `softpv.CONNECTION_WARNING`: **ND-33**. A connection to a caCalc not carried.
- `softpv.UPSTREAM_WARNING`: **ND-37**. A calc reading a caCalc that is not converted.
- `softpv.NOT_COMPUTED_REASON`: **ND-37**. A caCalc that is not converted.
- `softpv.NOT_COMPUTED_READER_WARNING`: **ND-37**. A reader of a caCalc that is not converted.
- `softpv.NOT_COMPUTED_WRITER_WARNING`: **ND-37**. A writer of a caCalc that is not converted.
- `softpv.NOT_COMPUTED_LABEL`: **ND-37**. The hover of that reader.
- `softpv.NOT_COMPUTED_WRITER_LABEL`: **ND-37**. The hover of that writer.
- `softpv.VISIBILITY_WARNING`: **by design**. Visibility on a not-converted placeholder, which always shows.
- `softpv.GENERATOR_MODE_REASON`: **ND-66**. A generating genSoftPV.
- `softpv.GENERATOR_ARRAY_REASON`: **ND-66**. An array genSoftPV.
- `visibility.CALC_NOT_CARRIED_WARNING`: **ND-37**. A visibilityCalc form kept out.
- `visibility.MULTI_CHANNEL_WARNING`: **want-of-IR-field**. Visibility following whichever of channels B to D updated last.
- `visibility.SOFT_NOT_CARRIED_WARNING`: **ND-37**. Visibility on a soft channel whose caCalc is not carried.
- `visibility.BACKGROUND_NO_TARGET_WARNING`: **by design**. The target has no background colour to toggle.
- `buttons.NO_WRITE_WARNING`: **by design**. Both messages empty: caQtDM writes nothing either.
- `buttons.TOGGLE_NUMBER_LIKE_REASON`: **ND-49**. A toggle value that is not integer text.
- `buttons.TOGGLE_NUMBER_LIKE_LABEL`: **ND-49**. Its hover.
- `graphics.ARROW_WARNING`: **want-of-IR-field**. The line or polygon form has no arrow.
- `graphics.NO_POINTS_WARNING`: **by design**. A caPolyLine with no points: caQtDM draws nothing either.
- `graphics.POINTS_WARNING`: **by design**. A malformed `xyPairs` item.
- `graphics.IMAGE_CALC_UNCARRIED_WARNING`: **ND-37**. An imageCalc form kept out, or one reading a soft channel that is not carried.
- `graphics.IMAGE_CALC_GAP_WARNING`: **ND-37**. An imageCalc holding a `%/regex/`.
- `graphics.IMAGE_CALC_GAP_WARNING (macro)`: **ND-36**. An imageCalc holding a macro.
- `graphics.DOUBLE_TAB_WARNING`: **want-of-IR-field**. A caDoubleTabWidget whose pages fill no dense grid (0 hits).
- `images.ROI_NOT_WRITTEN_REASON`: **ND-12**. An ROI list caQtDM writes by raw names.
- `images.ROI_POINT_REASON`: **ND-12**. A point ROI caQtDM writes by raw names.
- `images.COMBO_BOXES_WARNING`: **want-of-IR-field**. The live-image node has no combo boxes.
- `images.OVERRIDE_CHANNEL_WARNING`: **want-of-IR-field**. An image override channel.
- `images.AVERAGE_CHANNEL_WARNING`: **want-of-IR-field**. An image average channel.
- `images.SAVE_DATA_WARNING`: **want-of-IR-field**. A caScan2D save-data channel.
- `images.MDA_RELOAD_WARNING`: **want-of-IR-field**. A caScan2D MDA reload.
- `include.FILE_WARNING`: **by design**. An include file that is not a file path.
- `include.NO_FILE_WARNING`: **by design**. A caInclude with no file shows nothing, in caQtDM either.
- `include.PRC_NOTE`: **by design**. A `.prc` include, converted beside the screen and not resized, as caQtDM.
- `include.READ_FILE_WARNING`: **want-of-IR-field**. A macro list read from a file at run time.
- `include.CHANNEL_POSITION_WARNING`: **want-of-IR-field**. An instance position named by channels.
- `include.DERIVED_SIZE_WARNING`: **by design**. The included file is not read: one file at a time.
- `include.DERIVED_POSITION_SIZE_WARNING`: **by design**. The included file is not read: one file at a time.
- `include.UNCONVERTED_SUBSCREEN_WARNING`: **by design**. A sub-screen of another kind is converted on its own.
- `include.PRC_UNSUPPORTED_WARNING`: **want-of-IR-field**. A `.prc` item that is not converted.
- `include.PRC_OPTION_WARNING`: **want-of-IR-field**. A `.prc` option not carried.
- `include.PRC_DIRECTIVE_WARNING`: **want-of-IR-field**. A `.prc` directive not carried.
- `include.PRC_FONT_WARNING`: **want-of-IR-field**. A `.prc` monospaced font family.
- `indicators.BIT_RANGE_WARNING`: **by design**. Bits outside caQtDM's 32-bit word.
- `indicators.BIT_ORDER_WARNING`: **want-of-IR-field**. A caByteController's reversed bit order.
- `indicators.UNCARRIED_WARNING (valueFormat)`: **by design**. An empty gauge valueFormat: caQtDM's setNum.
- `indicators.UNCARRIED_WARNING (valueFormat undefined)`: **by design**. A gauge valueFormat with no defined output in caQtDM (more than one conversion, or not a double's).
- `indicators.UNCARRIED_WARNING (decayTime)`: **by design**. A caThermo decayTime at or below 0: caQtDM divides by it.
- `indicators.LED_RULE_WARNING`: **by design**. LED values that are not numbers: the colour follows a rule.
- `inputs.FORMAT_WARNING`: **want-of-IR-field**. A text entry formatType with no equivalent.
- `inputs.NUMERIC_DIGITS_LABEL`: **by design**. User limits outside what the digits show: caQtDM cannot write them.
- `inputs.AUTO_DIGIT_SHIFT_REASON`: **ND-85**. The digit wheel does not move the stepped digit.
- `inputs.AUTO_DIGIT_SHIFT_LABEL`: **ND-85**. Its hover.
- `inputs.APPLY_HIDDEN_REASON`: **ND-26**. A hidden apply button: caQtDM writes through applyValue.
- `inputs.APPLY_HIDDEN_LABEL`: **ND-26**. Its hover.
- `inputs.SLIDER_STEP_REASON`: **ND-86**. A slider step at or below 0, which the slider cannot state.
- `inputs.SLIDER_STEP_LABEL`: **ND-86**. Its hover.
- `inputs.DIRECTION_WARNING`: **ND-48**. An inverted slider.
- `inputs.STACKING_WARNING`: **want-of-IR-field**. A caChoice stackingMode with no equivalent.
- `inputs.QT_INPUT_WARNING`: **by design**. A plain Qt input has no channel in caQtDM either.
- `inputs.CHOICE_LABEL`: **by design**. Not a warning: the text caQtDM's caChoice shows with no channel.
- `misc_displays.MIME_FILE_WARNING`: **ND-51**. A caMimeDisplay entry that is not http(s).
- `misc_displays.MIME_STACKING_WARNING`: **ND-51**. A non-Menu stackingMode drawn as the menu.
- `gates.FILE_REFERENCE_WARNING`: **by design**. A file reference that is not a file path.
- `gates.WEB_URL_WARNING`: **by design**. A URL that is not http, https or relative.
- `navigation.COMMAND_WARNING`: **by design**. The browser runs no shell commands.
- `navigation.EXTRA_COMMANDS_WARNING`: **want-of-IR-field**. The shell-command button carries one command.
- `navigation.SHORT_LIST_WARNING`: **by design**. Commands caQtDM does not offer either.
- `navigation.NO_COMMAND_WARNING`: **by design**. No command to carry.
- `navigation.NO_FILE_WARNING`: **by design**. A caRelatedDisplay with no file.
- `navigation.DEFAULT_FILES_WARNING`: **by design**. caQtDM's default entries '1' and '2' are kept.
- `navigation.SCRIPT_CHECKBOX_WARNING`: **ND-96**. The shell-command button has no 'display output' box.
- `navigation.SCRIPT_DEFAULT_LABEL`: **by design**. Not a warning: caQtDM's default caScriptButton label.
- `navigation.UNCONVERTED_SUBSCREEN_WARNING`: **by design**. A sub-screen of another kind is converted on its own.
- `plots.STRIP_CHANNELS_WARNING`: **want-of-IR-field**. More strip-chart channels than the target takes (0 hits).
- `plots.PERIOD_WARNING`: **by design**. A period that is not a positive time span.
- `plots.CHANNEL_ENTRIES_WARNING`: **by design**. A channels entry with more than two parts.
- `plots.X_ONLY_WARNING`: **want-of-IR-field**. An X-only curve against its index (0 hits).
- `plots.LIMITS_WARNING`: **by design**. Axis limits that are not two numbers.
- `plots.COUNT_MACRO_WARNING`: **ND-79**. A count that is one macro reference.
- `plots.ALIGN_GROUP_WARNING`: **ND-80**. A negative XaxisSyncGroup.
- `plots.STRIP_SYNC_GROUP_WARNING`: **ND-81**. A caStripPlot XaxisSyncGroup.
- `plots.WATERFALL_DEMO_WARNING`: **ND-16**. The waterfall demo curve.
- `plots.WATERFALL_COUNT_WARNING`: **by design**. A negative count: the array's length is drawn.
- `plots.WATERFALL_ROWS_WARNING`: **by design**. A negative NumberOfTraces: caQtDM's 200 rows are kept.
- `tables.SOFT_TABLE_REASON`: **by design**. A soft caWaveTable writes nothing, as in caQtDM.
- `tables.PLUGIN_TABLE_REASON`: **by design**. A plugin whose array write does nothing in caQtDM.
- `tables.PVA_TABLE_REASON`: **ND-21**. A `pva://` table.
- `tables.FILTERED_CHANNEL_REASON`: **ND-11**. A JSON-filtered table.
- `tables.STRING_FORMAT_REASON`: **ND-11**. A string-format table.
- `tables.EDIT_TRIGGERS_REASON`: **ND-20**. EditTriggers without DoubleClicked.
- `tables.USER_FORMAT_WARNING`: **ND-23**. User_defined_format shown in decimal.
- `tables.LABELS_ADAPT_WARNING`: **ND-24**. A single header string on an adapting table.
- `tables.OFFSET_WARNING`: **ND-25**. An offset other than 1.
- `tables.SCRIPT_COMMAND_WARNING`: **ND-52**. A caTable double-click runs no script.
- `text.FORMAT_WARNING`: **want-of-IR-field**. A readout formatType with no equivalent.
- `text.RICH_TEXT_WARNING`: **want-of-IR-field**. Rich text on a plain QLabel or QTextEdit (a caLabel's is carried as runs).
- `text.RUNS_STYLE_WARNING`: **ND-75**. A rich-text style a text-label run cannot carry.
- `text.LINE_EDIT_WARNING`: **ND-67**. A plain QLineEdit not wired to the macro chooser is static text.
- `text.CLIPPED_WARNING`: **by design**. Fit: drawn at the readable floor and cut at the box.
- `text.READOUT_FLOOR_WARNING`: **by design**. Fit: the size a readout's value shrinks to at the least.
- `text.READOUT_HEIGHT_FLOOR_WARNING`: **by design**. Fit: the font floor of a readout fitted to its height only.
- `text.QT_CLIPPED_WARNING`: **by design**. Fit: plain Qt text that does not fit, as in Qt.
- `text.HEIGHT_CLIPPED_WARNING`: **by design**. Fit: clipped as in caQtDM.
- `text.FONT_FAMILY_WARNING`: **want-of-IR-field**. The target names no font family.
- `text.FORMAT_STRING_WARNING`: **by design**. A formatString caQtDM cannot use either.
- `text.SOURCE_WARNING`: **by design**. A QTextBrowser source the converter cannot read.
- `window.NO_BROWSER_MEANING_WARNING`: **ND-31**. A window command with no browser meaning.
- `window.GEOMETRY_WARNING`: **ND-31**. A window geometry command.
- `window.CHROME_WARNING`: **ND-29**. A menu action: window chrome.

## Tests

`tests/caqtdm/` holds one test module per family and one small fixture per construct under
`tests/caqtdm/fixtures/`, each `.ui` with its golden `.screen.json` (`regenerate()` in
`tests/caqtdm/test_ir_adapter.py` rewrites them). `test_coverage.py` keeps every in-scope class in at
least one golden.

The corpus sweep converts every `.ui` file of a caQtDM checkout and checks that each converts,
validates, and that no in-scope class comes out as a placeholder, except a
`caCalc` whose value is not carried; it prints a per-class table of
instances, placeholders, warnings and dropped properties. It also fails when a widget
raises a warning, or shows a hover label, for something the converter carries (image frames and
rotation, gauge bands and fills, meter colours, the strip-chart band, readout formats, outlines, frame
looks; tooltips and hover displays, regex and hosted built-in macros, calc initial values, local and
`internal://` channels, the calc forms of [Calc forms](#calc-forms), `caReplaceMacro` and
`wmSignalPropagator`; the writers' value forms, and the classes `caTable`, `caClock`, `caBitnames`
and `caMimeDisplay`; each warning is listed with its text in `test_corpus.py`) or drops one of those
properties. A writer that is read-only (`enabled: false` on its node, or on a `caByteController` bit
cell) for a reason that is not one of the [write guards](#write-guards) fails it, so a writer made
read-only for a new reason fails the gate. A connection warning that names a carried connection fails it too, and every soft-channel
and macro warning still raised is listed there with why it stays. The one exemption is an `imageCalc` of
a form that is not carried, which falls back to the first frame. `fixtures/status-fidelity.ui` holds the
status capabilities and is checked the same way without a checkout, as are `fixtures/writers-write-modes.ui`
(one writer of each write mode) and `fixtures/tables-clock-bitnames.ui` (`caTable`, `caClock`, `caBitnames`,
`caMimeDisplay`); `fixtures/gauges-formats.ui` holds gauges with caQtDM's `eng` and literal formats on
positive and negative values. It is deselected by default. Run it
against a checkout at the pinned commit, kept outside this repo:

```bash
git clone https://github.com/caqtdm/caqtdm ../caqtdm
git -C ../caqtdm checkout bf3df34d02be08ba5c61a938ba1448c1d49803c3
CAQTDM_REPO=../caqtdm pytest -m caqtdm_corpus -s --no-cov
```

A missing `CAQTDM_REPO` or a checkout at another commit fails the run; it is never skipped.
