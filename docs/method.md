# Method

How 24.9 million building footprints and about 200,000 points of service became an urban, peri-urban or rural class for every H3 cell in Kenya.

The code is the authority: `settlement/classify.py` holds the rules in order, `settlement/config.py` holds every number. This page explains them.

---

## 1. Why H3, why resolution 7

Stahili's members drop Location pins that the app snaps to an [H3](https://h3geo.org) cell at resolution 7 (mean area 5.16 km², ~2.4 km between neighbouring cell centres). Classifying the cells themselves means any pin, past or future, joins to a class with no geometry work. Hexagons also have six neighbours at the same distance, so clustering and "rings around a town" mean the same thing in every direction.

The grid is every resolution-7 cell that touches Kenya's land boundary (geoBoundaries ADM0): **109,538 cells**. Border and coastal cells keep the share of their area inside Kenya (`kenya_share`) so densities are per km² of Kenyan land.

## 2. What is measured per cell

| Measure | Source | How |
|---|---|---|
| Buildings | Overture buildings | Footprints whose bounding-box centre is in the cell. Footprints under 10 m² (tracing artefacts, latrines) or over 20,000 m² (warehouses, greenhouse blocks) are not counted as buildings; their roof area still counts. |
| Share of land under roofs | Overture buildings | Sum of footprint areas (on the ellipsoid) / land area. |
| Population | WorldPop 2025, constrained, 100 m | Each pixel goes to the cell holding its centre. |
| Points of service | Overture places (confidence ≥ 0.5), OpenStreetMap, public health facilities | Counted per category: health, education, finance, retail, transport and fuel, civic. Mappings in `settlement/features.py`. |
| Distance to services | the counts above | Breadth-first search over the grid from every cell holding a category; rings × 2.44 km. |
| GHSL class | GHS-SMOD 2025 | The 1 km pixel at the cell centre. Benchmark only. |

The four **core services** are health, education, finance and retail: the things that make a place function as a centre for the people around it.

## 3. Calibration: population thresholds become building thresholds

The UN Degree of Urbanisation (Dijkstra et al. 2021; endorsed by the UN Statistical Commission in 2020) tests population: a *dense* cell has at least 1,500 people/km², a *moderate* one at least 300; an *urban centre* is a cluster of dense cells with at least 50,000 people, a *town* or urban cluster at least 5,000.

This method tests buildings instead, so that it runs on what satellites see. To keep the UN's meaning, `settlement/calibrate.py` asks, for each population test, *which building test reproduces it best on Kenya's own cells?* It tries two measures (buildings per km², and share of land under roofs) and, for each, the threshold with the highest F1 score against the population test. The better measure wins:

- **dense:** share of land under roofs ≥ 4.9% (F1 0.76; buildings per km² managed 0.70). Dense urban fabric is about built-up cover: big and multi-storey buildings, not just many of them.
- **moderate:** buildings per km² ≥ 185 (F1 0.87). Moderate settlement is about how many homes there are.

Size tests become building counts through the people per building observed in dense cells (4.2) and moderate cells (1.8): an urban centre holds ≥ 11,002 buildings, a town ≥ 2,825. Full table: [calibration.md](calibration.md).

People per building is below household size because footprints count every roofed structure: kitchens, stores and animal sheds in rural homesteads.

## 4. The rules

In order; each step only looks at cells the earlier ones left.

1. **Density.** Each cell is dense, moderate or low by the calibrated tests.
2. **Urban cells.** A dense cell is an urban cell only if it holds **at least three of the four core services itself**. This is the step that departs from the UN method, on purpose: in Kenya's highlands, farmland reaches urban densities (Kisii, Vihiga and Kakamega exceed 1,000 people/km² in places). From space it looks like a town; on the ground it has a school and a dispensary, not a market, a bank and a pharmacy.
3. **Urban centres.** Neighbouring urban cells form clusters; a cluster with ≥ 11,002 buildings is an urban centre. A cell with four of its six neighbours in one centre joins it, so parks, airports and estates nobody has mapped services in do not punch holes in a city. → **urban / urban_centre**
4. **Towns.** Any other urban cell is a town when the contiguous settlement around it (its cluster of moderate-or-denser cells) holds ≥ 2,825 buildings. A small town's dense core often fills one cell; the people it serves live in the cells around it. → **urban / urban_town**
5. **Urban fringe.** Around urban cells, within 1 ring of a town, 3 rings of an urban centre of 250,000+ people, or 5 rings of a metropolis of 1,000,000+, a cell with at least half the moderate density (93 buildings/km²) and three core services within 5 km is the fringe. → **peri-urban / peri_urban_fringe**
6. **Settlements.** Remaining dense cells, and *trading centres* (moderate cells in a town-sized moderate cluster holding three core services, one of them commercial), are peri-urban when three core services are within 5 km. → **peri-urban / peri_urban_settlement**
7. **Rural.** Remaining moderate or dense cells are villages; cells with ≥ 2 buildings/km² are dispersed rural; the rest is uninhabited (rangeland, forest, parks, water). → **rural / rural_village, rural_dispersed, uninhabited**

```mermaid
flowchart TD
  A[Cell] --> B{Dense?}
  B -- yes --> C{3+ core services in cell?}
  C -- yes --> D{Cluster >= urban-centre size?}
  D -- yes --> U1[Urban centre]
  D -- no --> E{Settlement around it >= town size?}
  E -- yes --> U2[Town]
  C -- no --> F
  E -- no --> F
  B -- no --> F{Near an urban cell, built up, serviced?}
  F -- yes --> P1[Peri-urban fringe]
  F -- no --> G{Dense, or a trading centre, with services nearby?}
  G -- yes --> P2[Peri-urban settlement]
  G -- no --> H{Moderate density?}
  H -- yes --> R1[Rural village]
  H -- no --> R2[Dispersed rural / uninhabited]
```

## 5. The urbanity score

For anyone who wants a gradient instead of three boxes, `urbanity_score` (0–100) is the mean percentile rank of five measures across all cells: buildings per km², share of land under roofs, people per km², points of service in the cell, and core services within 5 km. It is descriptive and is not used by the rules.

## 6. Validation and sensitivity

- [validation.md](validation.md): agreement with GHSL, the 2019 census comparison, and 41 named places.
- [sensitivity.md](sensitivity.md): the population split, named-place score and GHSL agreement when each judgement call moves.

Main findings:

- The footprints reproduce the UN method: with the service tests turned off, the method agrees with GHSL on 79% of people.
- The service tests are the method's main departure. They move about 18 million people GHSL calls "towns and semi-dense areas" into rural, nearly all in densely settled farmland.
- Density thresholds are not sensitive (±20% moves urban by ~1 point). The width of the peri-urban fringe is the main judgement call: one ring narrower or wider moves peri-urban between 10% and 20%.

## 7. Reusing it elsewhere

Nothing is Kenya-specific except the boundary files, the Kenya envelope in `config.py`, the Geofabrik extract and the named places in `validate.py`. For another country: change those, rerun, and read the calibration; the thresholds are re-derived from that country's own buildings and people.

## References

- Dijkstra, L. et al. (2021). Applying the Degree of Urbanisation to the globe: A new harmonised definition reveals a different picture of global urbanisation. *Journal of Urban Economics* 125.
- European Commission, FAO, ILO, OECD, UN-Habitat, World Bank (2021). *Applying the Degree of Urbanisation: A methodological manual to define cities, towns and rural areas for international comparisons.*
- Maina, J. et al. (2019). A spatial database of health facilities managed by the public health sector in sub-Saharan Africa. *Scientific Data* 6, 134.
- Kenya National Bureau of Statistics (2019). *Kenya Population and Housing Census, Volume II: Distribution of Population by Administrative Units.*
- Sirko, W. et al. (2021). Continental-scale building detection from high resolution satellite imagery (Google Open Buildings). arXiv:2107.12283.
