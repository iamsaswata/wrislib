from __future__ import annotations


class WrisError(Exception):
    pass


class GeoBlockError(WrisError):
    pass


class ApiError(WrisError):
    def __init__(self, message: str, status_code: int | None = None) -> None:
        self.status_code: int | None = status_code
        self.message: str = message
        formatted = f"HTTP {status_code}: {message}" if status_code is not None else message
        super().__init__(formatted)


class DataNotAvailableError(WrisError):
    pass


class LocationError(WrisError, ValueError):
    pass


class LocationNotFoundError(LocationError):
    pass


class AmbiguousLocationError(LocationError):
    pass
