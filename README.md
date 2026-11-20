# Kenya settlement classification on H3

**Every H3 resolution-7 cell in Kenya (109,538 cells, ~5 km² each) classed as urban, peri-urban or rural, from open building footprints and access to services. Open data in, open data out, every threshold in one file.**

![Settlement type of every H3 cell](maps/kenya_settlement_h3r7.png)

| Class | Cells | People (WorldPop 2025) | Share of people |
|---|---:|---:|---:|
| Urban | 445 | 14.0 M | 24.6% |
| Peri-urban | 1,586 | 8.7 M | 15.2% |
| Rural | 107,507 | 34.3 M | 60.3% |

Built by [Stahili](https://stahili.com) to classify the H3 cells its members drop Location pins in, and published so anyone can check, reuse or improve it.

---

## Start here

| I want to… | Open |
|---|---|
| Join the class onto my own H3 data | [`data/output/kenya_h3r7_settlement_lookup.csv.gz`](data/output/kenya_h3r7_settlement_lookup.csv.gz) (h3, class, detail, score), or run `python -m scripts.breakdown my_points.csv` |
| Get every measure per cell (buildings, people, services, distances) | [`data/output/kenya_h3r7_settlement.parquet`](data/output/kenya_h3r7_settlement.parquet) or `.csv.gz`; columns in [`data/output/README.md`](data/output/README.md) |
| See the list of urban centres and towns | [`data/output/urban_areas.csv`](data/output/urban_areas.csv) |
| See shares by county | [`data/output/county_summary.csv`](data/output/county_summary.csv) |
| Ship the classification inside an app | [`data/output/kenya_h3r7_nonrural.json`](data/output/kenya_h3r7_nonrural.json): the 2,031 urban and peri-urban cells; any other Kenyan cell is rural |
| Explore the map | [`maps/kenya_settlement_h3r7.html`](maps/kenya_settlement_h3r7.html): download it and open it in a browser (GitHub will not render it) |
| Understand exactly how it is built | [`docs/method.md`](docs/method.md) |
| Check whether to trust it | [`docs/validation.md`](docs/validation.md) and [`docs/sensitivity.md`](docs/sensitivity.md) |
| Change a threshold and rebuild | [`settlement/config.py`](settlement/config.py), then `python -m scripts.run_all` |

## The method in one paragraph

It follows the shape of the UN's **Degree of Urbanisation** (a density test per cell, a contiguity test over clusters, a size test per cluster) but measures density with **building footprints** traced from satellite imagery instead of a population model, so it runs on what can be seen from space. The UN's population thresholds (1,500 and 300 people/km²; 50,000 and 5,000 people) are translated into building thresholds on Kenya's own cells. Then **access to services** does what density cannot: a dense cell is urban only if it holds health, education, finance or retail services (three of the four), so a town is told apart from densely settled farmland such as Kisii or Vihiga. Built-up, serviced cells around towns and cities form the **peri-urban** fringe; trading centres and small dense places with services nearby are peri-urban settlements; everything else is rural.

## How well it works

- **Named places:** 41 of 41 places with a well-known character land in an accepted class (city centres, satellite towns, small towns, farmland, rangeland); see [validation](docs/validation.md#3-named-places).
- **Against GHSL** (the EU's satellite-based Degree of Urbanisation): 91% of inhabited cells agree. A buildings-only version of this method agrees with GHSL on 79% of people, which shows the footprints reproduce the UN method; the services tests are where this method deliberately differs. GHSL calls 49% of Kenyans "towns and semi-dense areas", much of it densely settled farmland that this method calls rural.
- **Against the census:** KNBS counted 31.2% of people in urban areas in 2019. This method puts 24.6% in urban cells and 39.7% in urban or peri-urban cells in 2025.
- **Stable:** moving any density threshold by ±20% moves the urban share by about one point. How wide to draw the peri-urban fringe is the main judgement call (10–20% peri-urban); see [sensitivity](docs/sensitivity.md).

## Sources

All open. Versions are pinned in [`settlement/config.py`](settlement/config.py).

| Layer | Source | Licence | Used for |
|---|---|---|---|
| Building footprints | [Overture Maps](https://overturemaps.org) buildings, release 2026-11-18.0 (merging Google Open Buildings, Microsoft Global ML Building Footprints and OpenStreetMap) | ODbL | density, the main signal |
| Places | Overture Maps places, same release | CDLA-Permissive-2.0 / Apache-2.0 | points of service |
| Points of service | [OpenStreetMap](https://www.openstreetmap.org) via the [Geofabrik](https://download.geofabrik.de/africa/kenya.html) Kenya extract | ODbL | points of service |
| Public health facilities | Maina et al. (2019), *A spatial database of health facilities managed by the public health sector in sub-Saharan Africa*, via [HDX](https://data.humdata.org/dataset/health-facilities-in-sub-saharan-africa) | CC BY 4.0 | health access in rural areas |
| Population | [WorldPop](https://www.worldpop.org) 2025, constrained, 100 m (R2025A) | CC BY 4.0 | calibration and reporting only |
| Benchmark | [GHSL](https://human-settlement.emergency.copernicus.eu) GHS-SMOD 2025 (R2023A), 1 km | CC BY 4.0 | validation only |
| Boundaries | [geoBoundaries](https://www.geoboundaries.org) Kenya ADM0 and ADM1 | public domain | the grid and county labels |

## Run it

Python 3.11, about 1.5 GB of downloads, about 15 minutes the first time and 2 minutes after that.

```bash
python -m venv .venv
.venv/Scripts/activate            # or: source .venv/bin/activate
pip install -r requirements.txt
python -m scripts.run_all         # downloads, extracts, measures, classifies, validates, maps
python -m pytest -q               # the rules on a synthetic grid, no downloads needed
```

Building footprints and places are read straight from Overture's GeoParquet on S3 with DuckDB, using Overture's STAC index to open only the files that touch Kenya; nothing global is downloaded.

## Limits

- **Resolution 7 is coarse.** A cell is ~2.4 km across. A small town whose core straddles two cells can read as less dense than it is; the town test looks at the settlement around the core to compensate. For neighbourhood-scale work, rerun at resolution 8 (`H3_RES` in config) and recalibrate.
- **Services are only as good as the maps.** OpenStreetMap and Overture places are uneven across Kenya; public health facilities fill the biggest rural gap. A place with services that nobody has mapped can be under-classed. Finance (bank, ATM, agent) is the thinnest layer.
- **Access is straight-line on the grid,** not travel time. It ignores roads, rivers and terrain.
- **Footprints are a 2023–2025 snapshot** from machine learning on imagery, with some misses under tree cover and some false positives on bare rock.
- **WorldPop is not independent of the footprints** (it spreads census counts over mapped buildings), so population is used only to calibrate units and to report shares.

## Licence

Code: MIT ([LICENSE](LICENSE)). Data outputs in `data/output/` and `maps/`: [ODbL 1.0](https://opendatacommons.org/licenses/odbl/1-0/), because they are derived from OpenStreetMap and Overture buildings. Please credit "Stahili settlement classification; contains data from Overture Maps Foundation, © OpenStreetMap contributors, WorldPop, GHSL and Maina et al. (2019)".
