from __future__ import annotations

from ..config import DEFAULT_DATA_RELEASE_BASE_URL

SWQ_DATASET_NAME: str = "swq"
SWQ_DATASET_ALIASES: frozenset[str] = frozenset(
    {
        "swq",
        "surface_water_quality",
        "surface water quality",
        "water_quality",
        "water quality",
        "wq",
    }
)

SWQ_STORE_DIR_NAME: str = "swq"
SWQ_DATA_FILE_NAME: str = "swq_data.parquet"
SWQ_CATALOG_FILE_NAME: str = "swq_catalog.parquet"
SWQ_PARAMETERS_FILE_NAME: str = "swq_parameters.parquet"

DEFAULT_SWQ_DATA_URL: str = f"{DEFAULT_DATA_RELEASE_BASE_URL}/{SWQ_DATA_FILE_NAME}"
DEFAULT_SWQ_CATALOG_URL: str = f"{DEFAULT_DATA_RELEASE_BASE_URL}/{SWQ_CATALOG_FILE_NAME}"
DEFAULT_SWQ_PARAMETERS_URL: str = (
    f"{DEFAULT_DATA_RELEASE_BASE_URL}/{SWQ_PARAMETERS_FILE_NAME}"
)

SWQ_METADATA_COLUMNS: tuple[str, ...] = (
    "station_code",
    "station_name",
    "state",
    "district",
    "basin",
    "sub_basin",
    "agency",
    "latitude",
    "longitude",
    "datetime",
    "sample_collection_id",
    "objectid",
)
SWQ_METADATA_COLUMN_SET: frozenset[str] = frozenset(SWQ_METADATA_COLUMNS)
SWQ_FLOAT_METADATA_COLUMNS: frozenset[str] = frozenset({"latitude", "longitude"})
SWQ_INT_METADATA_COLUMNS: frozenset[str] = frozenset({"sample_collection_id", "objectid"})

SWQ_CATALOG_REQUIRED_COLUMNS: tuple[str, ...] = (
    "station_code",
    "station_name",
    "state",
    "district",
    "basin",
    "sub_basin",
    "agency",
    "latitude",
    "longitude",
)
SWQ_CATALOG_OPTIONAL_COLUMNS: tuple[str, ...] = (
    "n_samples",
    "n_rows",
    "date_min",
    "date_max",
    "n_parameters",
    "parameters",
    "measured_parameters",
)

SWQ_PARAMETER_REQUIRED_COLUMNS: tuple[str, ...] = (
    "parameter",
    "wris_label",
    "reported_unit",
    "n_rows",
    "n_stations",
    "date_min",
    "date_max",
    "note",
)
SWQ_PARAMETER_COLUMNS: tuple[str, ...] = (
    "parameter",
    "wris_label",
    "reported_unit",
    "category",
    "n_rows",
    "n_stations",
    "date_min",
    "date_max",
    "note",
)

SWQ_LOCATION_LEVELS: tuple[str, ...] = (
    "state",
    "district",
    "basin",
    "sub_basin",
)

SWQ_ALL_PARAMETERS: tuple[str, ...] = (
    "_24d",
    "_401",
    "ag",
    "al",
    "aldrin",
    "alk_phen",
    "alk_tot",
    "_as",
    "b",
    "barium",
    "bhc",
    "bod3_27",
    "ca",
    "carbon_14",
    "cd",
    "chlf_a",
    "cl",
    "cn",
    "co3",
    "cocci",
    "cod",
    "colour_cod",
    "cr",
    "cu",
    "ddt",
    "dieldrin",
    "_do",
    "d_o",
    "d_o_",
    "do_sat_",
    "ec_fld",
    "ec_gen",
    "endos",
    "f",
    "fcol_mpn",
    "fe",
    "har_ca",
    "har_total",
    "hco3",
    "hg",
    "k",
    "mg",
    "mn",
    "na",
    "na_",
    "nh3_n",
    "ni",
    "no2_n",
    "no2_no3",
    "no3_n",
    "odour_code",
    "o_po4_p",
    "org_n",
    "oxygen_18",
    "pah",
    "pb",
    "pcb",
    "ph",
    "phenols",
    "ph_fld",
    "ph_gen",
    "p_tot",
    "radon",
    "rsc",
    "sar",
    "se",
    "secchi",
    "sio2",
    "sio3",
    "so4",
    "ss",
    "strontium",
    "tcol_mpn",
    "tds",
    "temp",
    "test",
    "toc",
    "tritium",
    "ts",
    "turb",
    "uranium",
    "zn",
    "no2__n",
    "caco3",
    "mgcaco3",
    "bod",
    "har_mg",
    "chlorine",
    "f_r_cl2",
    "n_amonia",
    "no3",
    "po4",
    "resis_01",
    "salinity",
    "sulphide",
    "rn",
    "rs_cl",
)
SWQ_ALL_PARAMETER_SET: frozenset[str] = frozenset(SWQ_ALL_PARAMETERS)

__all__ = [
    "DEFAULT_SWQ_CATALOG_URL",
    "DEFAULT_SWQ_DATA_URL",
    "DEFAULT_SWQ_PARAMETERS_URL",
    "SWQ_ALL_PARAMETERS",
    "SWQ_ALL_PARAMETER_SET",
    "SWQ_CATALOG_FILE_NAME",
    "SWQ_CATALOG_OPTIONAL_COLUMNS",
    "SWQ_CATALOG_REQUIRED_COLUMNS",
    "SWQ_DATA_FILE_NAME",
    "SWQ_DATASET_ALIASES",
    "SWQ_DATASET_NAME",
    "SWQ_FLOAT_METADATA_COLUMNS",
    "SWQ_INT_METADATA_COLUMNS",
    "SWQ_LOCATION_LEVELS",
    "SWQ_METADATA_COLUMNS",
    "SWQ_METADATA_COLUMN_SET",
    "SWQ_PARAMETERS_FILE_NAME",
    "SWQ_PARAMETER_COLUMNS",
    "SWQ_PARAMETER_REQUIRED_COLUMNS",
    "SWQ_STORE_DIR_NAME",
]
