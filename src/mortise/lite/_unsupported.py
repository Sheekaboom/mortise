"""Refusing what the Lite kernel can't build, by name and line (LK-003)."""
from __future__ import annotations

import os
import sys

_PKG_DIR = os.path.dirname(os.path.abspath(__file__))


def caller_location() -> tuple[str | None, int | None]:
    """The file and line of the deepest frame outside the Lite kernel (the design's own code)."""
    f = sys._getframe(1)
    while f is not None:
        path = os.path.abspath(f.f_code.co_filename)
        if not path.startswith(_PKG_DIR) and "importlib" not in path and not path.startswith("<frozen"):
            return f.f_code.co_filename, f.f_lineno
        f = f.f_back
    return None, None


class LiteUnsupported(NotImplementedError):
    """A CadQuery call (or argument) the Lite kernel doesn't build.

    Attributes: `call` (e.g. "fillet" or "extrude(taper=)"), `filename` and `line` of the design code
    that made it. The workbench shows it as the `lite-unsupported` diagnostic (WB-013).
    """

    def __init__(self, call: str, detail: str | None = None):
        self.call = call
        self.filename, self.line = caller_location()
        where = f" (line {self.line})" if self.line else ""
        why = f": {detail}" if detail else ""
        super().__init__(f"`{call}` needs the full OpenCascade kernel{why}: Build with Full{where}")


def refuse_args(method: str, given: dict, allowed_defaults: dict) -> None:
    """Raise LiteUnsupported if any argument differs from the value the Lite kernel supports."""
    for name, default in allowed_defaults.items():
        if name in given and given[name] != default:
            raise LiteUnsupported(f"{method}({name}=)", f"only {name}={default!r} is supported in Lite")
