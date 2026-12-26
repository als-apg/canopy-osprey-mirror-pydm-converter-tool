# PyDM Converter

PyDM Converter is an PyDM-based tool developed at SLAC National Accelerator Laboratory. PyDM Converter is an open-source project.

For more information and a how to guide on PyDM Converter see [the project's website](https://slaclab.github.io/pydm-converter-tool/)
<p align="center">
  <a href="https://github.com/slaclab/pydm-converter-tool/issues/new?labels=bug&projects=&template=bug-report.yml&title=%5BBUG%5D+-+">Report bug</a>
  ·
  <a href="https://github.com/slaclab/pydm-converter-tool/issues/new?labels=enhancement&projects=&template=feature-request.yml&title=%5BFEATURE%5D+-+">Request feature</a>

</p>

## Phoebus .bob, caQtDM and color schemes (`--target react`)

The `--target react` path (the Canopy Screen IR pipeline) accepts Phoebus Display Builder `.bob` files beside EDM
`.edl` and Qt Designer `.ui`; `convert_to_ir`/`convert_file`/`convert_folder` dispatch on the `.bob` suffix and
`convert_bytes(data, kind="bob")` takes uploads. Anything the IR cannot express becomes a warning on its node
(unlowered scripts keep their source in `meta.comment`); only malformed XML raises (`BobParseError`). See
[`pydmconverter/bob/README.md`](pydmconverter/bob/README.md) for the module layout and the tier vocabulary.

caQtDM screens are `.ui` files too, and take the same command: a `.ui` file that holds at least one caQtDM
widget class (`caLineEdit`, `caLed`, `caInclude`, ...), or whose top widget is a `QMainWindow` and that holds no
PyDM widget, is converted by the caQtDM front-end, and any other `.ui` file takes the Qt Designer/PyDM path as
before (`convert_bytes(data, kind="ui")` decides the same way). The output
says which ran in `metadata.source.type` (`caqtdm-converter` or `ui-converter`). The `--color-def` and `--scheme`
options below do not apply to caQtDM screens. See [`pydmconverter/caqtdm/README.md`](pydmconverter/caqtdm/README.md)
for what each caQtDM widget becomes and where a converted screen behaves differently from caQtDM.

```bash
pydmconverter motors.ui motors.screen.json --target react
```

An opt-in sweep converts every `.ui` file of a caQtDM checkout and prints, per widget class, how many converted,
how many became placeholders and what warned. It is deselected by default; it needs the checkout at the pinned
commit, kept outside this repo, and fails (never skips) without it:

```bash
git clone https://github.com/caqtdm/caqtdm ../caqtdm
git -C ../caqtdm checkout bf3df34d02be08ba5c61a938ba1448c1d49803c3
CAQTDM_REPO=../caqtdm pytest -m caqtdm_corpus -s --no-cov
```

- `--color-def PATH`: a Phoebus `color.def` whose named colors overlay the built-in palette (`.bob` inputs only).
- `--scheme PATH`: a `canopy-color-scheme/1` facility scheme layered on the vendored `canopy-default`. Named colors
  the scheme imports (`import.phoebus` for `.bob`, `import.edm` for `.edl`) become `{"$role", "fallback"}` color
  roles when the role's light value equals the color written today, so output only changes where a viewer can
  re-theme it. Text and the color under it are then paired: both roles or both literal wherever mixing them would
  hide the text in a dark theme (a `pair:` note names each change). A screen carrying a role is stamped `schemaVersion: "1.1"`; role-free output is unchanged. Scheme
  errors are printed and the exit status is non-zero.
- `pydmconverter-scheme check | survey | from-colordef`: validate a scheme (`check` is moving to Canopy, which owns
  the scheme contract; it still works here for now), count the named colors a `.bob` tree uses and what each
  becomes under a scheme, and seed a scheme from a `color.def`.

## Checking `.bob` conversions against Phoebus (opt-in tests)

`tests/phoebus_oracle/` converts the small panels under `panels/` (one concern each:
macro precedence, escapes, local PVs, ...) and compares, widget by widget, what Phoebus
6.0 resolves each `main.bob` to with what the viewer runtime resolves the conversion to:
PV names, texts, visibility, enabled state, size (and position outside a group), and
font size where the converted type has one.
Known, accepted differences are listed, each with its reason, in
`tests/phoebus_oracle/allowlist.py`. `test_contract.py` checks with the viewer's own code
that a screen file built from macros loads or opens nothing when the caller hands values
that would make it a host, a scheme or a climb out of the screens.

The tests are deselected by default. One-time setup, with a JDK 21 or newer in `JAVA_HOME` (Phoebus 6 needs it) and
Maven on `PATH`:

```bash
tests/phoebus_oracle/setup.sh ~/.cache/phoebus-oracle   # fetches the Phoebus jars, links the JDK
```

Then, with a checkout of `canopy-screen-runtime` and Node 22.18 or newer on `PATH`:

```bash
PHOEBUS_ORACLE_HOME=~/.cache/phoebus-oracle CANOPY_RUNTIME_DIR=../canopy-screen-runtime \
  pytest -m phoebus_oracle --no-cov
```

A missing setup fails the run with what is missing; it is never skipped. A new panel is
a folder with a `main.bob` (and an optional `macros.json`, the macros the display is
opened with); every widget to compare carries a `<tooltip>` that names it.

## Contributing to PyDM Converter

Thank you for your interest in contributing to **PyDM Converter**! Your contributions help make the project better for everyone. Below are the guidelines to ensure a smooth and efficient collaboration.

### How to Contribute

1. **Fork and Clone the Repository**
   - Fork the [PyDM Converter repository](https://github.com/slaclab/pydm-converter-tool) on GitHub.
   - Clone your fork to your local machine:
     ```bash
     git clone https://github.com/your-username/pydm-converter-tool.git
     cd pydm-converter-tool
     ```

2. **Set Up Your Development Environment**
   - Install the necessary dependencies:
     ```bash
     pip install -r requirements.txt
     ```

3. **Implement Your Changes**
   - **Code Style:** Follow the [PEP8](https://peps.python.org/pep-0008/) style guide for Python code.
   - **Documentation:** Add docstrings to all new methods and classes using the [NumPy style guide](https://numpydoc.readthedocs.io/en/latest/format.html).
   - **Unit Tests:** Write unit tests for your changes using [Pytest](https://docs.pytest.org/).

4. **Run Tests Locally**
   - Ensure all tests pass before submitting:
     ```bash
     pytest
     ```

5. **Create a Pull Request (PR)**
   - When you feel like your feature is ready to be merged into the pydm converter make a PR and request feedback from the Maintainers.
   - Provide a descriptive title and detailed description of your changes.

### Pull Request Requirements

To ensure your PR is reviewed efficiently, please adhere to the following:

- **Unit Tests:**
  - Include tests for all new functionality.
  - Ensure tests cover different scenarios and edge cases.

- **Documentation:**
  - All new methods and classes must have comprehensive docstrings.
  - Follow the [NumPy style guide](https://numpydoc.readthedocs.io/en/latest/format.html) for consistency.

- **Code Quality:**
  - Adhere to the [PEP8](https://peps.python.org/pep-0008/) style guide.
  - Ensure your code is clean, well-organized, and free of unnecessary complexity.

### Additional Guidelines
- **Communication:**
  - For significant changes, consider opening an issue to discuss your approach before starting.

### Resources

- [NumPy Docstring Guide](https://numpydoc.readthedocs.io/en/latest/format.html)
- [PEP8 Style Guide](https://peps.python.org/pep-0008/)
- [Pytest Documentation](https://docs.pytest.org/)

### Notes on Contributing to the Documentation

1. **Set Up Your Development Environment**
   - Ensure you are working on your development environment.

2. **Navigate to the Project Directory**
   - Go to the top-level `pydm-converter-tool` project directory, which contains the `mkdocs.yml` file.

3. **Make and Test Your Changes Locally**
   - Edit the documentation files as needed.
   - Test your changes locally using MkDocs before submitting a pull request.

---

#### Detailed Steps

1. **Set Up Your Development Environment**
   - Make sure you have all the necessary tools installed (e.g., Python, MkDocs).

2. **Navigate to the Project Directory**
   ```bash
   cd path/to/pydm-converter-tool

3. **Install Dependencies**
   ```bash
    pip install -r requirements.txt

4. **Serve the Documentation Locally**
   ```bash
    mkdocs serve

-  Open your browser and go to http://localhost:8000 to preview your changes.

5. **Submit Your Changes**

- After verifying your changes, commit and push them to your forked repository.
-  Create a pull request to submit your updates.

---

If you have any questions or need further assistance, feel free to open an [issue](https://github.com/slaclab/pydm-converter-tool/issues) or reach out to the maintainers.
