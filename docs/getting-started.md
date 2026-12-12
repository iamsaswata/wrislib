# Getting Started

<p class="page-lead">
Save Central Ground Water Board (CGWB) well observations for Nagpur district, Maharashtra, from 2010 through 2024 as a CSV file you can open in a spreadsheet.
</p>

## Install wrislib

Use Python 3.10 or later. In a terminal, run this command once.

```bash
python -m pip install wrislib
```

In a Jupyter notebook, you can instead run `%pip install wrislib` in a cell.

## Download the observations

You need an internet connection and an Indian IP address to download observations from India-WRIS. If you are outside India, see [Connection help](#connection-help) first.

Run this block in a notebook cell, an interactive Python session or a Python script.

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

The line beginning with **Saved to** shows the full path to **nagpur_cgwb_2010_2024.csv**. Open that file in Excel or another spreadsheet.

## Check the coverage

On **11 December 2026**, this request returned **25,079 rows** across **108 station codes**. All 15 years had readings. Individual wells may still have gaps, and future downloads can differ. You can [check how many years each well covers](datasets/groundwater.md#how-many-years-does-each-well-cover).

| Years | Readings in this download |
| --- | --- |
| 2010–2022 | Manual only |
| 2023 | Manual and automatic |
| 2024 | Automatic only |

A warning about mixed readings means the file includes two measurement schedules. Manual readings are typically quarterly. Automatic sensors can record every six hours. Averaging all rows would give those sensors much more weight. For a trend, compare the same wells, seasons and measurement method across years.

If a year is missing, [check the years around the gap](datasets/groundwater.md#what-if-a-year-has-no-readings).

## Read the CSV

Each row describes one well at one observation time. The file includes both manual and automatic readings where available. It covers CGWB wells only.

| Column | What to look for |
| --- | --- |
| `station_code` | Filter to one well before comparing dates. |
| `datetime` | Observation date and time in Indian Standard Time. |
| `depth_m` | Metres below ground. A change from 4 to 6 metres at the same well means the water table fell by 2 metres. |
| `mode` | `Manual` means a field reading. `Telemetric` means an automatic sensor reading. |
| `qc_flag` | A code marks a reading for review. A blank means no rule flagged it. |

Nine rows had the flag `EXCEEDS_WELL_DEPTH`. The reported depth to water exceeded the recorded well depth. Keep the original CSV and [review flagged readings](datasets/groundwater.md#quality-flags) before deciding whether to use them.

## Connection help

If you see `GeoBlockError` or the download times out, check your connection. Outside India, follow the [Indian proxy setup](user-guide/caching-config.md#proxy-access) and run the Python block again. A district lookup can work even when the observation service is unreachable.
