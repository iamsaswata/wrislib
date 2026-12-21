from __future__ import annotations

import re
from dataclasses import dataclass


@dataclass(frozen=True)
class DatasetSpec:
    name: str
    code: str | None
    admin_path: str | None
    basin_path: str | None
    default_agency: str | None
    supports_station_code: bool


DATASETS: dict[str, DatasetSpec] = {
    "groundwater": DatasetSpec(
        name="groundwater",
        code="GWATERLVL",
        admin_path="/Dataset/Ground Water Level",
        basin_path=None,
        default_agency="CGWB",
        supports_station_code=True,
    ),
    "reservoir": DatasetSpec(
        name="reservoir",
        code=None,
        admin_path=None,
        basin_path=None,
        default_agency="CWC",
        supports_station_code=False,
    ),
    "reservoir_operations": DatasetSpec(
        name="reservoir_operations",
        code=None,
        admin_path=None,
        basin_path=None,
        default_agency="CWC",
        supports_station_code=False,
    ),
    "river_level": DatasetSpec(
        name="river_level",
        code="WATERLVL",
        admin_path="/Dataset/River Water Level",
        basin_path="/Dataset/Basin/River WaterLevel",
        default_agency="CWC",
        supports_station_code=True,
    ),
    "river_discharge": DatasetSpec(
        name="river_discharge",
        code="DISCHARG",
        admin_path="/Dataset/River Water Discharge",
        basin_path="/Dataset/Basin/River Water Discharge",
        default_agency="CWC",
        supports_station_code=True,
    ),
    "swq": DatasetSpec(
        name="swq",
        code=None,
        admin_path=None,
        basin_path=None,
        default_agency=None,
        supports_station_code=True,
    ),
    "gwq": DatasetSpec(
        name="gwq",
        code=None,
        admin_path=None,
        basin_path=None,
        default_agency=None,
        supports_station_code=True,
    ),
    "rainfall": DatasetSpec(
        name="rainfall",
        code="RAINF",
        admin_path="/Dataset/RainFall",
        basin_path="/Dataset/Basin/RainFall",
        default_agency=None,
        supports_station_code=True,
    ),
    "soil_moisture": DatasetSpec(
        name="soil_moisture",
        code=None,
        admin_path="/Dataset/Soil Moisture",
        basin_path="/Dataset/Basin/Soil Moisture",
        default_agency=None,
        supports_station_code=False,
    ),
    "evapotranspiration": DatasetSpec(
        name="evapotranspiration",
        code=None,
        admin_path="/Dataset/Evapo Transpiration",
        basin_path="/Dataset/Basin/Evapo Transpiration",
        default_agency=None,
        supports_station_code=False,
    ),
    "snowfall": DatasetSpec(
        name="snowfall",
        code="SNOWFALL",
        admin_path="/Dataset/SnowFall",
        basin_path="/Dataset/Basin/SnowFall",
        default_agency=None,
        supports_station_code=True,
    ),
    "suspended_sediment": DatasetSpec(
        name="suspended_sediment",
        code="SEDIM",
        admin_path="/Dataset/Suspended Sediment ",
        basin_path="/Dataset/Basin/Suspended Sediment ",
        default_agency=None,
        supports_station_code=True,
    ),
    "temperature": DatasetSpec(
        name="temperature",
        code="MT_TEMP",
        admin_path="/Dataset/Temperature",
        basin_path="/Dataset/Basin/Temperature",
        default_agency=None,
        supports_station_code=True,
    ),
    "relative_humidity": DatasetSpec(
        name="relative_humidity",
        code="HUMID",
        admin_path="/Dataset/Relative Humidity",
        basin_path="/Dataset/Basin/Relative Humidity",
        default_agency=None,
        supports_station_code=True,
    ),
    "atmospheric_pressure": DatasetSpec(
        name="atmospheric_pressure",
        code="PRESS",
        admin_path="/Dataset/Atmospheric Pressure",
        basin_path="/Dataset/Basin/Atmospheric Pressure",
        default_agency=None,
        supports_station_code=True,
    ),
    "solar_radiation": DatasetSpec(
        name="solar_radiation",
        code="SOLAR_RD",
        admin_path="/Dataset/Solar Radiation",
        basin_path="/Dataset/Basin/Solar Radiation",
        default_agency=None,
        supports_station_code=True,
    ),
    "wind_direction": DatasetSpec(
        name="wind_direction",
        code="WIND",
        admin_path="/Dataset/Wind Direction",
        basin_path="/Dataset/Basin/Wind Direction",
        default_agency=None,
        supports_station_code=True,
    ),
}

ALIASES: dict[str, str] = {
    "gw": "groundwater",
    "ground_water": "groundwater",
    "ground water": "groundwater",
    "ground water level": "groundwater",
    "ground_water_level": "groundwater",
    "gwaterlvl": "groundwater",
    "res": "reservoir",
    "reservoirs": "reservoir",
    "reservoir operations": "reservoir_operations",
    "operations": "reservoir_operations",
    "ffs": "reservoir_operations",
    "wl": "river_level",
    "water_level": "river_level",
    "water level": "river_level",
    "river water level": "river_level",
    "river_water_level": "river_level",
    "river waterlevel": "river_level",
    "waterlvl": "river_level",
    "discharge": "river_discharge",
    "flow": "river_discharge",
    "river water discharge": "river_discharge",
    "river_water_discharge": "river_discharge",
    "discharg": "river_discharge",
    "surface_water_quality": "swq",
    "surface water quality": "swq",
    "water_quality": "swq",
    "water quality": "swq",
    "wq": "swq",
    "groundwater_quality": "gwq",
    "groundwater quality": "gwq",
    "ground_water_quality": "gwq",
    "ground water quality": "gwq",
    "rain": "rainfall",
    "precip": "rainfall",
    "precipitation": "rainfall",
    "rainf": "rainfall",
    "sm": "soil_moisture",
    "soil moisture": "soil_moisture",
    "et": "evapotranspiration",
    "evapo transpiration": "evapotranspiration",
    "evapo_transpiration": "evapotranspiration",
    "snow": "snowfall",
    "sediment": "suspended_sediment",
    "suspended sediment": "suspended_sediment",
    "sedim": "suspended_sediment",
    "temp": "temperature",
    "mt_temp": "temperature",
    "rh": "relative_humidity",
    "humidity": "relative_humidity",
    "relative humidity": "relative_humidity",
    "humid": "relative_humidity",
    "pressure": "atmospheric_pressure",
    "atmospheric pressure": "atmospheric_pressure",
    "press": "atmospheric_pressure",
    "solar": "solar_radiation",
    "radiation": "solar_radiation",
    "solar radiation": "solar_radiation",
    "solar_rd": "solar_radiation",
    "wind": "wind_direction",
    "wind direction": "wind_direction",
}

_NORM_SPACE_RE = re.compile(r"[\s\-]+")


def _normalize_dataset_key(name: str) -> str:
    return _NORM_SPACE_RE.sub(" ", name.strip().lower())


def get_dataset(name: str) -> DatasetSpec:
    if not isinstance(name, str) or not name.strip():
        raise ValueError("Dataset name must be a non-empty string")
    spaced = _normalize_dataset_key(name)
    underscored = spaced.replace(" ", "_")
    for candidate in (underscored, spaced):
        if candidate in DATASETS:
            return DATASETS[candidate]
        if candidate in ALIASES:
            return DATASETS[ALIASES[candidate]]
    available = ", ".join(list_datasets())
    raise ValueError(f"Unknown WRIS dataset {name!r}. Available datasets: {available}")


def list_datasets() -> list[str]:
    return list(DATASETS.keys())
