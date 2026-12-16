# Wildlife Ecological Resistance Model (QGIS Processing Tool)

![QGIS](https://img.shields.io/badge/QGIS-3.x%20%7C%204.x-589632?logo=qgis&logoColor=white)
![Python](https://img.shields.io/badge/Python-PyQGIS%20%7C%20GDAL%20%7C%20NumPy-3776AB?logo=python&logoColor=white)
![Category](https://img.shields.io/badge/Toolbox-Landscape%20%26%20Wildlife%20Ecology-2b5b84)

A performance-optimized Python processing algorithm for the **QGIS Processing Toolbox** designed to compute spatially explicit wildlife ecological resistance surfaces. The tool combines four thematic vector input datasets (**Forests/Woodlands**, **Settlements**, **Roads**, and **Other Land Cover**), models distance-dependent positive and negative **spatial effects**, and integrates all layers using a **dynamic arithmetic mean**.

---

## Table of Contents

- [Key Features](#key-features)
- [Overall Workflow](#overall-workflow)
- [Requirements & Installation](#requirements--installation)
- [Usage](#usage)
- [Methodology & Calculation Rules](#methodology--calculation-rules)
  - [Individual Layers & Spatial Effect Functions](#individual-layers--spatial-effect-functions)
  - [Overlay Algorithm & Dynamic Mean Calculation](#overlay-algorithm--dynamic-mean-calculation)
- [Parameter Documentation & Reproducibility (.txt)](#parameter-documentation--reproducibility-txt)
- [Performance Architecture](#performance-architecture)
- [Outputs & QML Color Ramp](#outputs--qml-color-ramp)
- [Repository Structure](#repository-structure)

---

## Key Features

- **4 Separate Vector Input Datasets** (Polygon) plus a custom **Study Area** and user-defined **Raster Resolution** in meters.
- **Interactive Attribute Assignment (Step 2):** Automatically extracts all `distinct` road categories (e.g., `EDGECAT`) and land cover classes upon execution.
- **Differentiated Road Modeling:** Select road categories with spatial effects and assign individual influence distances and resistance values; unselected categories receive no spatial effect and a customizable default resistance (`0.80`).
- **Small Patch Rules:** Dedicated handling for small woodlands (`< 0.5 ha`: `25 m` buffer, fixed value `0.05`) and small settlements (`≤ 0.5 ha`: no spatial effect, fixed value `1.00`).
- **Edge-Effect Buffering:** Automatically expands the working raster by the maximum effect distance (`±pad_px`) so landscape features located just outside the study area boundary still propagate their spatial effects accurately inside.
- **High Processing Speed:** Direct C++ rasterization (`OGR → GDAL`) and SciPy-free connected-components analysis (NumPy-RLE) capable of handling datasets with hundreds of thousands of polygons.
- **Full Reproducibility:** Exports and re-imports all settings, layer sources, and class assignments via a human-readable `.txt` configuration file, and automatically generates a **QML color ramp** (`0.01` green to `1.00` red).

---

## Overall Workflow

<!-- PLACEHOLDER FIGURE 1: Place the "Wildlife Ecological Resistance Model – QGIS Tool & Overall Workflow" graphic here -->
![Overall Workflow of the Wildlife Ecological Resistance Model QGIS Tool](docs/fig1_overall_workflow.jpg)
*Figure 1: Input datasets, interactive assignment (Step 2), six-step processing pipeline, and outputs of the QGIS tool.*

---

## Requirements & Installation

### Requirements
- **QGIS 3.x** (tested up to 3.44) or **QGIS 4.x** (PyQt5 and PyQt6 compatible)
- Standard Python libraries bundled with QGIS: `osgeo` (GDAL/OGR), `numpy`, `qgis.core`, `processing`
- *SciPy is not required* (automatically used if available; otherwise the built-in NumPy-RLE engine runs natively)
- **Coordinate Reference System (CRS):** The study area must use a **projected CRS with meter units** (e.g., `EPSG:31287`, `EPSG:31256`, `EPSG:25832`). Input layers with differing CRSs are reprojected automatically.

### Installation in QGIS
1. Download `wildoekologisches_widerstandsmodell.py`.
2. Open the **Processing Toolbox** in QGIS (`Ctrl + Alt + T`).
3. Click the **Python icon** (*Scripts*) in the toolbox toolbar → **Add Script to Toolbox...** and select the `.py` file.
4. The tool will appear under **Scripts → Landschafts- & Wildtierökologie → Wildökologisches Widerstandsmodell (4 Eingangsdatensätze)**.

---

## Usage

### Interactive Workflow (2 Steps)
1. **Step 1 (Main Dialog):**
   - Select the four input datasets (*Forests/Woodlands*, *Settlements*, *Roads*, *Other Land Cover*), the *Study Area*, and the desired *Output Raster Resolution [m]*.
   - Specify the *Road Category Field* (optional) and the *Land Cover Class Field* for other land cover.
   - Configure area thresholds (ha), spatial effect distances (m), and output destinations, then click **Run**.
2. **Step 2 (Assignment Dialog):**
   - The tool scans and lists all `distinct` values from the road category and land cover fields along with polygon counts.
   - **Road Categories:** Check categories that should exert a spatial effect and define their **Influence Distance [m]** and **Resistance Value** (`0.0–1.0` or `NULL`). Unchecked categories automatically receive no spatial effect and the default resistance (`0.80`, individually editable).
   - **Other Land Cover:** Assign a resistance value (`0.0–1.0` or `NULL`) to each land cover class.
   - Optionally save the complete configuration via **"Parameter in Textdatei speichern..."** and click **OK** to start processing.

### Restarting from a Saved Parameter File
1. Open the tool and select a previously saved `.txt` file under **`0. Optional: Gespeicherte Parameter-Textdatei (.txt) beim Neustart einlesen`**.
2. Choose the output raster path and click **Run** directly — all dataset sources, thresholds, distances, and class assignments are loaded automatically and pre-populated in Step 2 for review.

### Batch / Headless Execution
For automated runs (e.g., Graphical Modeler or `qgis_process`), pass road and land cover mappings directly via the advanced parameters `ROAD_MAPPING_JSON` and `LC_MAPPING_JSON`:

```json
// ROAD_MAPPING_JSON
{"A": {"dist": 100, "res": 1.0}, "B": {"dist": 50, "res": 1.0}, "FW": {"dist": 0, "res": 0.8}}

// LC_MAPPING_JSON
{"CROPLAND": 0.4, "GRASSLAND": 0.1, "ALPINE_PASTURE": 0.1, "SPECIAL_CROPS": 0.5}
```

---

## Methodology & Calculation Rules

### Individual Layers & Spatial Effect Functions

Each of the four input datasets is converted into a thematic intermediate raster layer. Contiguous forest and settlement polygons are aggregated into patches prior to area-based classification.

| Individual Layer | Category / Size Class | Interior Value | Spatial Effect in Buffer Zone ($0 < d \le D_{\max}$) | Background |
| :--- | :--- | :---: | :--- | :---: |
| **1. Forests / Woodlands** | Small woodlands ($< 0.5\text{ ha}$) | `0.05` | Fixed value `0.05` within `25 m` buffer | `0.0` (inactive) |
| | Forests ($\ge 0.5\text{ ha}$), 3 groups by area (default: `< 5 ha`, `5–25 ha`, `≥ 25 ha`) | `0.01` | **Positive**, linear increase from `0.01` (forest edge) to `1.00` at $D_{\max}$ (default: `50 / 150 / 300 m`) | `0.0` (inactive) |
| **2. Settlements** | Small settlements ($\le 0.5\text{ ha}$) | `1.00` | No spatial effect | `0.0` (inactive) |
| | Settlements ($> 0.5\text{ ha}$), 3 categories by area (default: `< 2 ha`, `2–25 ha`, `≥ 25 ha`) | `1.00` | **Negative**, linear decrease from `1.00` (boundary) to `0.01` at $D_{\max}$ (default: `100 / 300 / 600 m`) | `0.0` (inactive) |
| **3. Roads** | Selected categories | $R_{\text{road}}$ (default `1.00`) | **Negative**, linear decrease from $R_{\text{road}}$ to `0.01` at $D_{\max}$ | `0.0` (inactive) |
| | Unselected categories | $R_{\text{road}}$ (default `0.80`) | No spatial effect | `0.0` (inactive) |
| **4. Other Land Cover** | Distinct LC classes | `0.00–1.00` or `NULL` | No spatial effect | `0.0` (inactive) |

For Euclidean distance $d$ from the outer boundary within the spatial effect zone ($0 < d \le D_{\max}$), resistance values follow linear transition functions:

$$R_{\text{forest}}(d) = 0.01 + \frac{d}{D_{\max}} \cdot (1.00 - 0.01)$$

$$R_{\text{disturbance}}(d) = R_{\text{start}} - \frac{d}{D_{\max}} \cdot (R_{\text{start}} - 0.01)$$

where $R_{\text{start}} = 1.00$ for settlements and $R_{\text{start}} = \max(0.01,\; R_{\text{road}})$ for selected road categories. Where buffers overlap within the same layer, forests take the minimum resistance ($\min$), whereas settlements and roads take the maximum disturbance resistance ($\max$).

<!-- PLACEHOLDER FIGURE 2: Place the "Spatial Effect Functions & Resistance Profiles" graphic here -->
![Spatial Effect Functions and Resistance Profiles](docs/fig2_spatial_effect_functions.jpg)
*Figure 2: Linear spatial effect functions and resistance profiles for forests/woodlands, settlements, and road categories.*

---

### Overlay Algorithm & Dynamic Mean Calculation

To prevent inactive background pixels (`0.0`) from artificially lowering resistance values, the overlay algorithm computes the **dynamic arithmetic mean** for every cell $(x, y)$ outside interior forest, settlement, and road polygons using only the active layers $A(x,y)$ with count $n(x,y) = \vert{}A(x,y)\vert{} \in \{0, 1, 2, 3, 4\}$:

$$R_{\text{matrix}}(x,y) = \begin{cases} \dfrac{1}{n(x,y)} \displaystyle\sum_{i \in A(x,y)} R_i(x,y) & \text{if } n(x,y) > 0 \\ 0.50 & \text{if } n(x,y) = 0 \end{cases}$$

<!-- PLACEHOLDER FIGURE 3: Place the "Overlay Logic & Dynamic Mean Calculation" graphic here -->
![Overlay Logic and Dynamic Mean Calculation](docs/fig3_overlay_logic.jpg)
*Figure 3: Pixel-level overlay of the four thematic layers, dynamic mean calculation across 3 active layers, special rules, and QML color ramp.*

Following the additive combination, deterministic interior values and masks are applied in the following priority order:

1. **Explicit `NULL` classes** (from Other Land Cover) → `NoData`
2. **Forest areas ($\ge 0.5\text{ ha}$)** → `0.01`
3. **Road areas** → category-specific resistance $R_{\text{road}}$ (default `1.00` for selected / `0.80` for unselected)
4. **Settlements** (all size classes) → `1.00` (or configured small-settlement default)
5. **Outside the study area** → `NoData` (`-9999.0`)

---

## Parameter Documentation & Reproducibility (.txt)

All parameters are documented in a plain-text configuration file (exported as UTF-8; fault-tolerant import supporting UTF-8, UTF-8-BOM, and Windows-ANSI/cp1252).

<details>
<summary><strong>View example of a generated parameter file</strong></summary>

```ini
# ==============================================================================
# WILDÖKOLOGISCHES WIDERSTANDSMODELL - PARAMETER-DOKUMENTATION
# ==============================================================================

[DATENSAETZE]
INPUT_FOREST = C:/Data/forest.gpkg|layername=forest
INPUT_FOREST_NAME = forest
INPUT_SETTLEMENT = C:/Data/settlements.gpkg|layername=settlements
INPUT_SETTLEMENT_NAME = settlements
INPUT_ROADS = C:/Data/roads.gpkg|layername=roads
INPUT_ROADS_NAME = roads
ROAD_FIELD = EDGECAT
INPUT_OTHER_LC = C:/Data/landcover.gpkg|layername=landcover
INPUT_OTHER_LC_NAME = landcover
LC_FIELD = LC_CLASS
STUDY_AREA = C:/Data/study_area.gpkg|layername=study_area
STUDY_AREA_NAME = study_area

[RASTER_UND_AUSGABE]
RESOLUTION = 25.0
USE_RASTER_PATCHING = True
APPLY_REPAIR_GEOMS = False
APPLY_QML_STYLE = True

[WALD_GEHOELZE]
SMALL_FOREST_MAX_HA = 0.5
SMALL_FOREST_BUF_DIST = 25.0
SMALL_FOREST_VAL = 0.05
FOREST_T1 = 5.0
FOREST_T2 = 25.0
FOREST_DIST_1 = 50.0
FOREST_DIST_2 = 150.0
FOREST_DIST_3 = 300.0

[SIEDLUNGSKOERPER]
SMALL_SETTLE_MAX_HA = 0.5
SMALL_SETTLE_VAL = 1.0
SETTLE_T1 = 2.0
SETTLE_T2 = 25.0
SETTLE_DIST_1 = 100.0
SETTLE_DIST_2 = 300.0
SETTLE_DIST_3 = 600.0

[STRASSEN]
ROAD_DIST = 100.0
ROAD_SELECTED_VAL = 1.0
ROAD_UNSELECTED_VAL = 0.8

[STRASSEN_KATEGORIEN_ZUWEISUNG]
# Format: Category = Influence Distance [m] | Resistance Value
A = 100.0 | 1.0
B = 50.0 | 1.0
L = 25.0 | 0.9
FW = 0.0 | 0.8
GW = 0.0 | 0.8

[SONSTIGE_LANDBEDECKUNG]
DEFAULT_OTHER_LC_VAL = 0.5

[LC_KLASSEN_ZUWEISUNG]
CROPLAND = 0.4
ALPINE_PASTURE = 0.1
GRASSLAND = 0.1
SPECIAL_CROPS = 0.5
```

</details>

---

## Performance Architecture

| Optimization | Description |
| :--- | :--- |
| **Direct C++ Rasterization (`OGR → GDAL`)** | OGR file sources (`.gpkg`, `.shp`) matching the target CRS are rasterized directly via `gdal.RasterizeLayer` without a Python feature loop when geometry repair is disabled. |
| **SciPy-Free Patch Labeling (`NumPy-RLE`)** | Replaces costly vector dissolves with an 8-connectivity connected-components algorithm using Run-Length Encoding and Union-Find (classic vector dissolve + `Repair geometries (Structure)` remains available as an option). |
| **Cropped Proximity Computation** | `gdal.ComputeProximity` executes only on the tight bounding box of active pixels plus buffer (`MAXDIST`). Identical road distance/resistance pairs are grouped automatically. |
| **Low Memory Footprint** | Masks, overlap counters, and interior flags each use `1 byte/pixel` (`uint8`); intermediate layers are accumulated immediately and freed from RAM. |
| **Multi-Threaded GeoTIFF Export** | Written with `COMPRESS=LZW`, `PREDICTOR=3`, `TILED=YES`, `NUM_THREADS=ALL_CPUS`, and `BIGTIFF=IF_SAFER`. |

> **Resolution Note for Small Woodlands:** If the small-woodland buffer (`25 m`) is smaller than the chosen raster cell size (e.g., `30 m`), fast raster mode assigns `0.05` to the small-woodland pixels themselves. For sub-pixel geometric buffering, choose a finer resolution (e.g., `10 m`) or switch to vector dissolve mode.

---

## Outputs & QML Color Ramp

- **Primary Output:** Combined resistance surface as a 32-bit float GeoTIFF (`NoData = -9999.0`).
- **Optional Individual Layers:** Separate GeoTIFFs for *Forests/Woodlands*, *Settlements*, *Roads*, and *Other Land Cover* for quality assurance.
- **Automatic QML Styling:** When enabled, a matching `.qml` style file is created alongside every output `.tif` and applied automatically upon loading in QGIS:

| Resistance Value | Color (Hex) | Interpretation |
| :---: | :---: | :--- |
| **`0.01`** | `#1a9641` (Dark Green) | Very low resistance (Forests / Woodlands) |
| **`0.05`** | `#38a852` (Green) | Small woodland / `25 m` buffer |
| **`0.25`** | `#a6d96a` (Light Green) | Low resistance |
| **`0.50`** | `#ffffbf` (Yellow) | Moderate resistance / Default value |
| **`0.75`** | `#fdae61` (Orange) | High resistance |
| **`1.00`** | `#d7191c` (Red) | Maximum resistance (Settlements / Major Roads) |

---

## Repository Structure

```text
.
├── README.md
├── wildoekologisches_widerstandsmodell.py
└── docs/
    ├── fig1_overall_workflow.jpg
    ├── fig2_spatial_effect_functions.jpg
    └── fig3_overlay_logic.jpg
```
