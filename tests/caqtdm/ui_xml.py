"""``.ui`` property markup for the tests that build a screen in code."""

from __future__ import annotations


def geom(x: int, y: int, w: int, h: int) -> str:
    return (
        f'<property name="geometry"><rect><x>{x}</x><y>{y}</y><width>{w}</width><height>{h}</height></rect></property>'
    )


def string(name: str, value: str) -> str:
    """A string property; ``value`` is XML text, so a caller escapes ``&`` and ``<`` itself."""
    return f'<property name="{name}"><string>{value}</string></property>'


def enum(name: str, value: str) -> str:
    return f'<property name="{name}"><enum>{value}</enum></property>'


def boolean(name: str, value: bool) -> str:
    return f'<property name="{name}"><bool>{"true" if value else "false"}</bool></property>'


def number(name: str, value: int) -> str:
    return f'<property name="{name}"><number>{value}</number></property>'


def double(name: str, value: float) -> str:
    return f'<property name="{name}"><double>{value}</double></property>'


def color(name: str, r: int, g: int, b: int) -> str:
    return f'<property name="{name}"><color><red>{r}</red><green>{g}</green><blue>{b}</blue></color></property>'


def connection(sender: str, signal: str, receiver: str, slot: str) -> str:
    return (
        f"<connection><sender>{sender}</sender><signal>{signal}</signal>"
        f"<receiver>{receiver}</receiver><slot>{slot}</slot></connection>"
    )
