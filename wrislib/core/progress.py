from __future__ import annotations

import sys
from types import TracebackType
from typing import TextIO


class ProgressBar:
    def __init__(
        self,
        total: int,
        label: str = "",
        enabled: bool = True,
        stream: TextIO | None = None,
        width: int = 24,
    ) -> None:
        self.total: int = max(0, int(total))
        self.label: str = label
        self.enabled: bool = bool(enabled)
        self._stream: TextIO = stream if stream is not None else sys.stderr
        self._width: int = max(4, int(width))
        self._is_tty: bool = self._detect_tty()
        self._closed: bool = False
        self._rendered: bool = False
        self._last_width: int = 0
        self._last_plain_line: str = ""
        self.completed: int = 0
        self.rows: int = 0

    def _detect_tty(self) -> bool:
        isatty = getattr(self._stream, "isatty", None)
        if callable(isatty):
            try:
                return bool(isatty())
            except Exception:
                return False
        return False

    def _format_line(self, completed: int, detail: str, rows: int) -> str:
        clamped = min(completed, self.total) if self.total > 0 else completed
        if self.total > 0:
            ratio = min(1.0, max(0.0, clamped / self.total))
            pct = int(ratio * 100)
            filled = int(self._width * ratio)
            bar = "#" * filled + "-" * (self._width - filled)
            counter = f"{clamped}/{self.total} ({pct:3d}%)"
        else:
            bar = "#" * self._width
            counter = f"{completed}"
        prefix = f"{self.label}: " if self.label else ""
        parts = [f"{prefix}[{bar}] {counter}"]
        if rows > 0:
            parts.append(f"{rows:,} rows")
        if detail:
            parts.append(detail)
        return " | ".join(parts)

    def update(self, completed: int, detail: str = "", rows: int = 0) -> None:
        if not self.enabled or self._closed:
            return
        self.completed = max(0, int(completed))
        self.rows = max(0, int(rows))
        line = self._format_line(self.completed, detail, self.rows)
        if self._is_tty:
            padding = max(0, self._last_width - len(line))
            self._stream.write(f"\r{line}{' ' * padding}")
            self._stream.flush()
            self._last_width = len(line)
            self._rendered = True
        else:
            if line != self._last_plain_line:
                self._stream.write(f"{line}\n")
                self._stream.flush()
                self._last_plain_line = line
                self._rendered = True

    def close(self) -> None:
        if self._closed:
            return
        if self.enabled and self._is_tty and self._rendered:
            self._stream.write("\n")
            self._stream.flush()
        self._closed = True

    def __enter__(self) -> ProgressBar:
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        self.close()
