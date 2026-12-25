"""Markers that tie caQtDM tests to what they claim (read by ``test_coverage.py``).

- ``requirement(n, ...)``: the test asserts the outcome of requirement ``n`` below;
- ``writes(cls, ...)``: the test asserts what a writing class writes (value or range);
- ``guards(cls, ...)``: the test asserts a writing class is made read-only where requirement 8 says.

What the front end must do:

1. A ``.ui`` file with any caQtDM widget goes to the caQtDM front end; every other one converts as before.
2. Each in-scope widget becomes its counterpart on the same channel, at the same place and size, with its
   text, colours, limits, precision, format and units.
3. Visibility modes and calcs are carried; a calc that cannot be leaves the widget visible and warns, and a
   Background ``caFrame`` hides only its background.
4. Alarm colour modes recolour the part caQtDM recolours, by severity.
5. A ``caCalc`` with a variable becomes a channel its readers read, and one with an area shows its value.
6. A ``caInclude`` is one embedded screen per instance, with its macros and stacking; a position named by a
   channel goes to the origin and warns.
7. Related displays, message and toggle buttons, and shell and script commands are carried; a command warns.
8. A write the source restricts is never made freer: the writer is read-only and warns, and a widget the
   source hides counts as restricted.
9. ``$(NAME)`` and ``$(NAME=default)`` are carried wherever caQtDM substitutes them, and a ``caFrame``'s
   macros reach its children.
10. File names pass the same checks as the Phoebus front end's.
11. Only malformed XML raises.
"""

from __future__ import annotations


def pytest_configure(config):
    config.addinivalue_line(
        "markers", "requirement(*numbers): requirement(s) the test claims, numbered in tests/caqtdm/conftest.py"
    )
    config.addinivalue_line("markers", "writes(*classes): writing class(es) whose written value the test asserts")
    config.addinivalue_line("markers", "guards(*classes): writing class(es) the test shows made read-only")
