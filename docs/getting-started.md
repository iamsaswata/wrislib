# Getting Started

<p class="page-lead">
Download groundwater levels for Nagpur district, Maharashtra, and save them as a CSV file. This example uses readings from the Central Ground Water Board (CGWB) for 2010 to 2024.
</p>

<span id="install-wrislib"></span>

## Installation

You will need Python 3.10 or later. Run this command in a terminal.

```bash
python -m pip install wrislib
```

If you use Jupyter, you can run `%pip install wrislib` in a notebook cell instead.

<span id="download-the-observations"></span>

## Download

If you are outside India, see [Connection help](#connection-help) first. You may need an Indian IP address to download data from India-WRIS.

Run the following code in a notebook, a Python script or an interactive Python session.

```python
import wrislib as wris

gw = wris.groundwater(
    district="Nagpur",
    agency="CGWB",
    start=2010,
    end=2024,
)

path = wris.export(gw, "nagpur_cgwb_2010_2024.csv")
print("Saved to", path.resolve())
```

The last line prints the location of `nagpur_cgwb_2010_2024.csv`. Open the file in Excel or another spreadsheet.

<span id="check-the-coverage"></span>

## Coverage

The Nagpur file we downloaded on 11 December 2026 contained **25,079 readings from 108 wells**. The records span 2010 to 2024, though no single well appears in all 15 years.

| Years | Measurement method |
| --- | --- |
| 2010–2022 | Manual |
| 2023 | Manual and automatic |
| 2024 | Automatic |

!!! note "Manual and automatic readings"
    In 2023, automatic water level recorders at **11 wells** supplied **98% of the readings**. If you average all the readings together, the other 82 wells get just 2% of the weight.

[Check coverage by well](datasets/groundwater.md#how-many-years-does-each-well-cover) or [check for missing years](datasets/groundwater.md#what-if-a-year-has-no-readings).

<span id="read-the-csv"></span>

## CSV columns

Each row represents one reading. To see how the water level changed in a well, filter the spreadsheet by `station_code` and sort by `datetime`.

| Column | Meaning |
| --- | --- |
| `station_code` | The code that identifies the well. |
| `datetime` | Date and time of the reading in Indian Standard Time. |
| `depth_m` | Depth to water in metres below ground. A larger number means the water level is lower. |
| `mode` | `Manual` for a reading taken by hand or `Telemetric` for a reading transmitted automatically. |
| `qc_flag` | A code indicating why a reading needs review. A blank means none of the checks flagged it. |

For example, if `depth_m` at the same well increases from 4 to 6 metres, the water level has fallen by 2 metres.

Nine readings in our file were flagged `EXCEEDS_WELL_DEPTH`. One reported water 8.75 m below ground in a well listed as only 7 m deep. [Review flagged readings](datasets/groundwater.md#quality-flags) before using them in an analysis.

## Connection help

If the download times out or you see `GeoBlockError`, check your internet connection. If you are outside India, follow the [proxy setup instructions](user-guide/caching-config.md#proxy-access) and try the download again. You may still be able to look up district names because wrislib stores them locally.
