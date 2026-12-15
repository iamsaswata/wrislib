from __future__ import annotations

from collections.abc import Iterable, Iterator, Sequence
from contextlib import contextmanager
from contextvars import ContextVar, Token
from itertools import groupby
from threading import Timer
from types import TracebackType
from typing import TYPE_CHECKING, Any

import requests

from ..exceptions import ApiError, DataNotAvailableError, GeoBlockError
from .progress import ProgressBar

if TYPE_CHECKING:
    import pandas as pd

_active: ContextVar[GroundwaterProgress | None] = ContextVar("groundwater_progress", default=None)
WAIT_SECONDS: float = 8


def notice(message: str) -> None:
    progress = _active.get()
    if progress:
        progress.status(message)


@contextmanager
def waiting() -> Iterator[None]:
    progress = _active.get()
    if not progress:
        yield
        return
    timer = Timer(WAIT_SECONDS, progress.status, ("Still waiting for India-WRIS",))
    timer.daemon = True
    timer.start()
    try:
        yield
    finally:
        timer.cancel()
        timer.join()


def year_ranges(years: Iterable[int]) -> str:
    spans: list[str] = []
    for _, group in groupby(enumerate(years), lambda item: item[1] - item[0]):
        values = [year for _, year in group]
        spans.append(str(values[0]) if len(values) == 1 else f"{values[0]}-{values[-1]}")
    return ", ".join(spans)


class GroundwaterProgress(ProgressBar):
    def __init__(
        self,
        plan: Sequence[tuple[Any, ...]],
        start: pd.Timestamp,
        end: pd.Timestamp,
        offline: bool,
    ) -> None:
        super().__init__(sum(len(item[-1]) for item in plan), width=14)
        self.period: str = ""
        self.offline: bool = offline
        self.years: range = range(start.year, end.year + 1)
        self.token: Token[GroundwaterProgress | None] | None = None
        if len(plan) == 1:
            state, district, agency, *_ = plan[0]
            context = f"{district}, {state} | {agency}"
        else:
            context = f"{len(plan)} district and agency combinations"
        dates = f"{start.date()} to {end.date()}"
        self.write(f"Groundwater | {context} | {dates} | {'Offline' if offline else 'India-WRIS'}")

    def write(self, message: str) -> None:
        print(message, file=self._stream, flush=True)

    def begin(self, period: int | str, district: str, agency: str) -> None:
        self.period = f"{period} {district}/{agency}"
        if self._is_tty or self.completed == 0:
            self.status("Checking cache" if self.offline else "Starting")

    def status(self, message: str) -> None:
        super().update(self.completed, f"{self.period} | {message}", self.rows)

    def update(self, completed: int, detail: str = "", rows: int = 0) -> None:
        if (
            self._is_tty
            or self.total <= 0
            or completed >= self.total
            or completed * 4 // self.total > self.completed * 4 // self.total
        ):
            super().update(completed, f"Processed {self.period}", rows)
        else:
            self.completed, self.rows = completed, rows

    def __enter__(self) -> GroundwaterProgress:
        self.token = _active.set(self)
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        if self.token is not None:
            _active.reset(self.token)
            self.token = None
        self.close()
        if isinstance(exc, DataNotAvailableError) and self.offline:
            self.write(f"Missing cached data for {self.period}. Run once with offline=False.")
        elif isinstance(exc, GeoBlockError) or isinstance(
            getattr(exc, "__cause__", None), requests.exceptions.ConnectionError
        ):
            self.write(f"Stopped at {self.period} | {self.completed}/{self.total} periods processed.")
        elif isinstance(exc, ApiError):
            self.write(f"India-WRIS request failed for {self.period}. See the error for details.")

    def finish(self, frame: pd.DataFrame) -> None:
        years = frame["datetime"].dt.year
        present = set(years.dropna())
        qc_flags = frame["qc_flag"].fillna("")
        has_reading = frame["depth_m"].notna()
        if "raw_value" in frame.columns:
            raw_values = frame["raw_value"]
            raw_finite = raw_values.notna() & ~raw_values.isin([float("inf"), float("-inf")])
            has_reading = has_reading | (qc_flags.eq("NON_DEPTH_DATATYPE") & raw_finite)
        covered = set(years[has_reading].dropna())
        missing = [year for year in self.years if year not in present]
        blank = [year for year in self.years if year in present and year not in covered]
        stations = frame["station_code"].nunique()
        flags = qc_flags.ne("").sum()
        obs_label = "observation" if len(frame) == 1 else "observations"
        station_label = "station" if stations == 1 else "stations"
        self.write(f"Done | {len(frame):,} {obs_label} | {stations:,} {station_label} | {flags:,} flagged")
        year_label = "year" if len(self.years) == 1 else "years"
        summary = [f"Coverage | {len(covered)}/{len(self.years)} {year_label}"]
        if missing:
            summary.append(f"No readings in {year_ranges(missing)}")
        if blank:
            summary.append(f"Only missing depths in {year_ranges(blank)}")
        self.write(" | ".join(summary))
