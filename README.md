# Linkage Pathways for QGIS (Grouped Core Areas)

![QGIS](https://img.shields.io/badge/QGIS-3.28%2B%20%7C%203.44%20LTR-589632?logo=qgis&logoColor=white)
![Python](https://img.shields.io/badge/Python-3.10%2B%20(QGIS%20Bundled)-3776AB?logo=python&logoColor=white)
![License](https://img.shields.io/badge/License-GPL--3.0-blue.svg)
![Dependencies](https://img.shields.io/badge/External%20Dependencies-None-brightgreen)

A native, memory-optimized **QGIS Processing Toolbox** implementation of the **Linkage Pathways** algorithm (originally *Linkage Mapper*, McRae & Kavanagh — [linkagemapper.org](https://linkagemapper.org/)).

This script maps functional wildlife habitat corridors (*Normalized Least-Cost Corridors*, **NLCC**) and optimal movement routes (*Least-Cost Paths*, **LCP**) across a landscape resistance surface. Compared to standard implementations, it adds **strict prefix-based group isolation** (`1_xx`, `2_xx`, `3_xx`, …), an **optional study area mask**, **windowed GDAL streaming** for nationwide high-resolution rasters, and **automatic QML symbology**.

---

## Table of Contents

- [1. Overview & Key Features](#1-overview--key-features)
- [2. Repository Structure](#2-repository-structure)
- [3. Requirements & Installation](#3-requirements--installation)
- [4. Methodology & Algorithm Architecture](#4-methodology--algorithm-architecture)
  - [4.1 Processing Pipeline](#41-processing-pipeline)
  - [4.2 Group Isolation Logic (`1_xx` vs. `2_xx`)](#42-group-isolation-logic-1_xx-vs-2_xx)
  - [4.3 Mathematical Formulation (CWD, LCD & NLCC)](#43-mathematical-formulation-cwd-lcd--nlcc)
  - [4.4 Windowed GDAL Streaming & RAM Guard](#44-windowed-gdal-streaming--ram-guard)
- [5. Parameters Reference](#5-parameters-reference)
- [6. Outputs & Attribute Schema](#6-outputs--attribute-schema)
- [7. Usage Guide](#7-usage-guide)
  - [7.1 Graphical Interface (QGIS Processing Toolbox)](#71-graphical-interface-qgis-processing-toolbox)
  - [7.2 Programmatic & Headless Execution (PyQGIS)](#72-programmatic--headless-execution-pyqgis)
- [8. Identifying Pinch Points (Bottlenecks)](#8-identifying-pinch-points-bottlenecks)
- [9. Performance & Troubleshooting](#9-performance--troubleshooting)
- [10. References & License](#10-references--license)

---

## 1. Overview & Key Features

Landscape fragmentation caused by urban development and transport infrastructure restricts wildlife dispersal and genetic exchange. Cost-weighted corridor modeling evaluates how easily organisms can move between habitat core areas across a heterogeneous resistance surface.

- **Strict Group Isolation (`1_xx`, `2_xx`, `3_xx`, …):** Core areas are automatically grouped by the prefix preceding the first underscore (`_`). Corridors are computed **exclusively within identical groups** (e.g., `1_01 ↔ 1_02`), never across distinct groups (e.g., `1_01 ✕ 2_01`).
- **Study Area Restriction:** An optional polygon mask clips core areas and constrains raster extraction via GDAL cutlines prior to graph construction.
- **Windowed GDAL Streaming & Dynamic RAM Guard:** Reads raster metadata first, computes per-group bounding windows, streams only required sub-windows via `gdal.Warp` into memory, and merges results tile-by-tile into a compressed `GeoTIFF` (`LZW`, `TILED=YES`, `BIGTIFF=IF_SAFER`). Detects available system RAM (Windows & Linux) and automatically adjusts resolution in Auto mode (`0`) if needed.
- **Zero External Dependencies:** Relies solely on libraries bundled with standard QGIS 3 installations (`numpy`, `scipy`, `osgeo.gdal/ogr/osr`). No ArcGIS license or third-party `pip` packages required.
- **Robust Preprocessing:** Automatically repairs invalid input geometries (`native:fixgeometries`), supports both **Polygon** and **Point** core layers, and safely bridges `0` or `NoData` cells located directly beneath core areas.
- **Automatic QML Symbology:** Writes a sidecar `.qml` style file stretched from `0` to the **98th percentile** of valid corridor cells and applies a continuous pseudocolor renderer directly upon loading into QGIS.

<p align="center">
  <img src="docs/images/fig1_concept_group_isolation.png" alt="Figure 1: Concept overview showing study area masking and strict group isolation between Group 1 (1_xx) and Group 2 (2_xx)" width="850">
</p>

> **Figure 1 (Placeholder — `docs/images/fig1_concept_group_isolation.png`):** *Conceptual overview of the algorithm: input resistance surface, optional study area mask, strict group isolation (`1_xx` vs. `2_xx` with prohibited cross-group connections), and resulting QGIS output layers (LCP, NLCC, and Link Sticks).*

---

## 2. Repository Structure

```text
.
├── README.md                                  # Main GitHub documentation
├── LICENSE                                    # GNU GPL v3.0 license
├── scripts/
│   └── linkage_pathways_grouped.py            # QGIS Processing Toolbox script
└── docs/
    └── images/                                # Documentation figures (replace placeholders)
        ├── fig1_concept_group_isolation.png   # Overview: study area & group isolation
        ├── fig2_cwd_to_nlcc_methodology.png   # Resistance -> CWD -> NLCC -> QML diagram
        ├── fig3_qgis_toolbox_dialog.png       # Screenshot: QGIS parameter dialog
        ├── fig4_qgis_sample_output.png        # Screenshot: styled map output in QGIS
        └── fig5_pinch_points.png              # Diffuse corridor vs. critical pinch point
```

---

## 3. Requirements & Installation

### Requirements

| Component | Requirement |
| :--- | :--- |
| **QGIS** | QGIS 3.28+ (tested on **QGIS 3.44.8 LTR**, Python 3.12, GDAL 3.12) |
| **Python Libraries** | `numpy`, `scipy`, `osgeo` (`gdal`, `ogr`, `osr`) — pre-installed with QGIS |
| **Recommended CRS** | Projected coordinate reference system in **meters** (e.g., EPSG:31287, EPSG:25833, EPSG:3035) |

### Installation

#### Option A: Via QGIS Processing Toolbox (Recommended)
1. Download `scripts/linkage_pathways_grouped.py` from this repository.
2. Open QGIS and open the **Processing Toolbox** (`Ctrl + Alt + T`).
3. Click the **Python icon** in the toolbox toolbar → **Add Script to Toolbox…** and select `linkage_pathways_grouped.py`.
4. The tool immediately appears under:
   **Scripts → Konnektivitätsanalyse → Linkage Pathways (Gruppierte Kerngebiete 1_xx / 2_xx)**

#### Option B: Manual Copy to User Profile
Copy `linkage_pathways_grouped.py` into your QGIS user profile's Processing scripts folder and restart QGIS:

- **Windows:** `%APPDATA%\QGIS\QGIS3\profiles\default\processing\scripts\`
- **Linux:** `~/.local/share/QGIS/QGIS3/profiles/default/processing/scripts/`
- **macOS:** `~/Library/Application Support/QGIS/QGIS3/profiles/default/processing/scripts/`

---

## 4. Methodology & Algorithm Architecture

### 4.1 Processing Pipeline

```mermaid
flowchart TD
    A[Core Areas + Resistance Raster + Optional Study Area] --> B[1. Geometry Repair, Reprojection & Clip]
    B --> C[2. Prefix Grouping 1_xx / 2_xx & Per-Group Window Planning]
    C --> D[3. Windowed GDAL Warp Streaming & In-Memory Core Rasterization]
    D --> E[4. 8-Neighbor Sparse Graph & Zero-Copy Multi-Source Dijkstra]
    E --> F[5. LCP Traceback, NLCC Calculation & Tile Merge to GeoTIFF]
    F --> G[Outputs: Styled NLCC Raster + .qml, LCP Lines, Link Sticks]
```

### 4.2 Group Isolation Logic (`1_xx` vs. `2_xx`)

Values in the designated **Core Area Field** are split at the first underscore (`_`). Each unique prefix defines an isolated sub-network:

| Core Area ID | Extracted Group | Eligible Connections | Excluded Connections |
| :--- | :---: | :--- | :--- |
| `1_01`, `1_02`, `1_03` | `1` | `1_01 ↔ 1_02`, `1_01 ↔ 1_03`, `1_02 ↔ 1_03` | `2_xx`, `3_xx` |
| `2_01`, `2_02` | `2` | `2_01 ↔ 2_02` | `1_xx`, `3_xx` |
| `3_01` | `3` | *(skipped — requires ≥ 2 cores)* | `1_xx`, `2_xx` |

> [!NOTE]
> Identifiers without an underscore are treated as their own group key. Groups with fewer than two valid core areas inside the study area are logged and skipped without interrupting the remaining groups.

### 4.3 Mathematical Formulation (CWD, LCD & NLCC)

Within each group's search window, valid raster cells ($R > 0$) are connected in an undirected **8-neighbor graph**. The edge cost between two adjacent cells $i$ and $j$ is defined as:

$$c(i, j) = \frac{R_i + R_j}{2} \cdot d_{ij}$$

where $d_{ij} = 1.0$ for orthogonal neighbors and $d_{ij} = \sqrt{2} \approx 1.4142$ for diagonal neighbors, subsequently scaled by the mean cell size in map units.

For each candidate pair $(A, B)$ within the same group:

1. **Cost-Weighted Distance ($\text{CWD}_A$, $\text{CWD}_B$):** Accumulated movement cost from every cell of core $A$ (and core $B$) to every valid cell in the search window, computed via zero-copy multi-source Dijkstra (`scipy.sparse.csgraph.dijkstra(..., min_only=True)`).
2. **Least-Cost Distance ($\text{LCD}_{AB}$):** Minimum accumulated cost from core $A$ to any cell belonging to core $B$.
3. **Least-Cost Path ($\text{LCP}_{AB}$):** Reconstructed by backtracking through the predecessor array from the lowest-cost entry cell of $B$ back to $A$.
4. **Normalized Least-Cost Corridor ($\text{NLCC}_{AB}$):**

$$\text{NLCC}_{AB}(x) = \text{CWD}_A(x) + \text{CWD}_B(x) - \text{LCD}_{AB}$$

- Cells directly on the optimal route receive $\text{NLCC} = 0$.
- Positive values represent the exact **additional detour cost** incurred by traversing cell $x$ instead of the optimal path.
- All individual pair corridors across all active groups are mosaicked cell-by-cell using the minimum value:

$$\text{NLCC}_{\text{mosaic}}(x) = \min_{(A, B)} \text{NLCC}_{AB}(x)$$

<p align="center">
  <img src="docs/images/fig2_cwd_to_nlcc_methodology.png" alt="Figure 2: Step-by-step calculation from resistance raster to CWD, NLCC formula, and automatic QML symbology" width="850">
</p>

> **Figure 2 (Placeholder — `docs/images/fig2_cwd_to_nlcc_methodology.png`):** *Step-by-step raster calculation from landscape resistance ($R$) through Cost-Weighted Distance ($\text{CWD}$) and the normalization formula ($\text{NLCC} = \text{CWD}_A + \text{CWD}_B - \text{LCD}_{AB}$) to the automatically styled QGIS corridor raster.*

### 4.4 Windowed GDAL Streaming & RAM Guard

Standard raster graph implementations fail on nationwide high-resolution datasets (e.g., 1 m–10 m grids with billions of pixels) by loading the entire raster into RAM at once. This script avoids memory exhaustion through four mechanisms:

1. **Metadata-Only Planning:** Reads only raster extent, resolution, and CRS at startup—never loads full-extent pixel arrays into memory.
2. **Per-Group Bounding Windows:** Clips processing strictly to the bounding box of each group's core areas plus the configured `SEARCH_BUFFER`, streaming only the needed window via `gdal.Warp` (`format="MEM"`).
3. **Direct `float64` CSR Graph:** Builds the sparse graph directly in `float64` so `scipy.sparse.csgraph.dijkstra` executes in place without duplicating the edge weight array.
4. **Dynamic RAM Estimation:** Queries free physical RAM via OS APIs (`GlobalMemoryStatusEx` on Windows, `/proc/meminfo` on Linux) before loading pixels (~200 bytes peak per valid pixel). If `TARGET_CELL_SIZE = 0` and a group window exceeds safe memory limits, the script automatically calculates and applies a safe resolution using average resampling.

---

## 5. Parameters Reference

### Inputs & Spatial Scope

| Parameter | Internal ID | Type | Default | Description |
| :--- | :--- | :--- | :--- | :--- |
| **Core Area Feature Class** | `CORE_LAYER` | Vector (Polygon / Point) | *Required* | Habitat core areas to connect. Automatically repaired (`native:fixgeometries`) and reprojected to the resistance raster CRS. |
| **Core Area Field Name** | `CORE_FIELD` | Field (Any) | *Required* | Attribute containing underscore-prefixed group IDs (e.g., `1_01`, `1_02`, `2_01`). |
| **Resistance Raster** | `RESISTANCE_RASTER` | Raster | *Required* | Movement cost surface (`> 0` passable; `NoData` or `< 0` impassable barriers). Cells `= 0` or `NoData` underneath a core area are internally set to `1e-6` so paths depart cleanly. |
| **Study Area (Untersuchungsgebiet)** | `STUDY_AREA` | Vector (Polygon) | *Optional* | Clips core areas and masks the resistance raster via GDAL cutline. |

### Performance & Memory Controls

| Parameter | Internal ID | Type | Default | Description |
| :--- | :--- | :--- | :--- | :--- |
| **Target Cell Size** | `TARGET_CELL_SIZE` | Double | `0.0` | Working resolution in map units. `0` preserves native resolution unless the RAM guard triggers automatic downsampling. |
| **Search Buffer per Group** | `SEARCH_BUFFER` | Double | `0.0` | Spatial padding around each group's core extent in map units. `0` = automatic (`max(1.25 × MaxEuclDist, 0.35 × GroupDiagonal, 2500)`). `-1` = full study area/raster extent. |

### Linkage Pathways Options

| Parameter | Internal ID | Type | Default | Description |
| :--- | :--- | :--- | :--- | :--- |
| **Network Adjacency Method** | `ADJACENCY_METHOD` | Enum | `0` | `0`: **All-Pairs** per group (recommended for 2–15 cores/group).<br>`1`: **Delaunay Triangulation** per group (Linkage Mapper default for large networks; falls back to All-Pairs for `< 3` or collinear cores). |
| **Maximum Euclidean Distance** | `MAX_EUCL_DIST` | Double | `0.0` | Excludes core pairs exceeding this edge-to-edge Euclidean distance (`0` = unlimited). |
| **Maximum Cost-Weighted Distance** | `MAX_CWD_DIST` | Double | `0.0` | Excludes corridors whose `LCD` exceeds this cost threshold (`0` = unlimited). |
| **Drop Intersecting Corridors** | `DROP_INTERSECTING` | Boolean | `True` | Discards direct corridors whose LCP passes through another core area of the **same group**. |
| **Truncate Corridors (CWD Cutoff)** | `CWD_CUTOFF_WIDTH` | Double | `200000.0` | Masks NLCC cells above this detour cost as `NoData` (`0` = no cutoff). |
| **Mask Core Areas in NLCC** | `MASK_CORES_IN_NLCC` | Boolean | `True` | Masks pixels overlapping core areas as `NoData` in the output NLCC raster. |
| **QML Color Palette** | `COLOR_PALETTE` | Enum | `0` | `0`: **Magma Inverted** (Yellow → Orange → Purple)<br>`1`: **Viridis Inverted** (Yellow → Green → Indigo)<br>`2`: **Classic Red-Yellow-Blue** (Linkage Mapper style) |

<p align="center">
  <img src="docs/images/fig3_qgis_toolbox_dialog.png" alt="Figure 3: QGIS Processing Toolbox dialog showing all input parameters" width="750">
</p>

> **Figure 3 (Placeholder — `docs/images/fig3_qgis_toolbox_dialog.png`):** *Screenshot of the QGIS Processing Toolbox parameter dialog with recommended default settings (`TARGET_CELL_SIZE = 0`, `SEARCH_BUFFER = 0`).*

---

## 6. Outputs & Attribute Schema

### Generated Layers

1. **Normalized Least-Cost Corridors (`OUTPUT_NLCC`):**
   - LZW-compressed, tiled `Float32` GeoTIFF (`NoData = -9999.0`), cropped to the union of all active group windows.
   - Automatically saves a sidecar `<output_name>.qml` file stretched from `0` to the **98th percentile** of valid corridor values (85% opacity).
2. **Least-Cost Paths (`OUTPUT_LCP`):**
   - `LineString` vector layer containing the optimal path for every valid core pair.
3. **Link Sticks (`OUTPUT_STICKS`, *optional*):**
   - `LineString` vector layer containing straight centroid-to-centroid connector lines for schematic network overviews.

### Vector Attribute Table (`OUTPUT_LCP` & `OUTPUT_STICKS`)

| Field | Type | Description |
| :--- | :--- | :--- |
| `link_id` | Integer | Unique sequential corridor identifier |
| `group_id` | String | Extracted group prefix (e.g., `1`, `2`, `3`) |
| `from_core` | String | Origin core area ID (e.g., `1_01`) |
| `to_core` | String | Destination core area ID (e.g., `1_02`) |
| `eucl_dist` | Double | Edge-to-edge Euclidean distance between cores (centroid fallback if touching) |
| `cwd_dist` | Double | Least-Cost Distance ($\text{LCD}$) in cost-weighted map units |
| `lcp_length` | Double | Geometric length of the Least-Cost Path in map units |
| `cwd_eucl_r` | Double | Ratio $\text{CWD} / \text{Euclidean Distance}$ (corridor quality metric; lower = better permeability) |
| `cwd_lcp_r` | Double | Ratio $\text{CWD} / \text{LCP Length}$ (mean resistance encountered per map unit along the path) |

<p align="center">
  <img src="docs/images/fig4_qgis_sample_output.png" alt="Figure 4: Sample QGIS map canvas displaying automatically styled NLCC corridors, LCP lines, and grouped core areas" width="850">
</p>

> **Figure 4 (Placeholder — `docs/images/fig4_qgis_sample_output.png`):** *Example QGIS map output displaying automatically styled NLCC corridors (Magma Inverted palette), overlaid Least-Cost Paths (`OUTPUT_LCP`), and labeled core area polygons.*

---

## 7. Usage Guide

### 7.1 Graphical Interface (QGIS Processing Toolbox)

1. Load your **Core Areas** (polygon or point layer), **Resistance Raster**, and optional **Study Area** polygon into QGIS.
2. Verify that your Core Area attribute field follows the `<group>_<id>` convention (e.g., `1_01`, `1_02`, `2_01`, `2_02`).
3. Open **Processing Toolbox → Scripts → Konnektivitätsanalyse → Linkage Pathways (Gruppierte Kerngebiete 1_xx / 2_xx)**.
4. Select your input layers and keep **`TARGET_CELL_SIZE = 0`** and **`SEARCH_BUFFER = 0`** for an initial run.
5. Specify output paths (or leave as temporary layers) and click **Run**.

### 7.2 Programmatic & Headless Execution (PyQGIS)

The algorithm can be executed from the QGIS Python Console, batch scripts, or `qgis_process`:

```python
import processing

result = processing.run(
    "script:linkage_pathways_grouped",
    {
        "CORE_LAYER": "/path/to/core_areas.gpkg",
        "CORE_FIELD": "core_id",               # e.g. '1_01', '1_02', '2_01'
        "RESISTANCE_RASTER": "/path/to/resistance_10m.tif",
        "STUDY_AREA": "/path/to/study_area.gpkg",
        "TARGET_CELL_SIZE": 0.0,               # 0 = native / auto RAM guard
        "SEARCH_BUFFER": 0.0,                  # 0 = automatic per-group buffer
        "ADJACENCY_METHOD": 0,                 # 0 = All-Pairs, 1 = Delaunay
        "MAX_EUCL_DIST": 0.0,
        "MAX_CWD_DIST": 0.0,
        "DROP_INTERSECTING": True,
        "CWD_CUTOFF_WIDTH": 200000.0,
        "MASK_CORES_IN_NLCC": True,
        "COLOR_PALETTE": 0,                    # 0 = Magma Inverted
        "OUTPUT_NLCC": "/path/to/output/nlcc_corridors.tif",
        "OUTPUT_LCP": "/path/to/output/lcp_paths.gpkg",
        "OUTPUT_STICKS": "/path/to/output/link_sticks.gpkg",
    },
)
```

---

## 8. Identifying Pinch Points (Bottlenecks)

An NLCC raster quantifies relative detour cost, not the physical width of a passage. A **pinch point** (bottleneck) occurs where surrounding barriers—such as settlements, highways, or rivers—compress all viable movement into a narrow strip. Losing such a chokepoint severs connectivity completely.

Two complementary workflows can be applied directly to the outputs of this tool:

1. **Circuit Theory Analysis (Gold Standard — *Pinchpoint Mapper* workflow):**
   - Mask the original resistance raster to the truncated NLCC corridor extent.
   - Run [Circuitscape.jl](https://docs.circuitscape.org/) in **Pairwise** mode separately for each group (`1_xx`, `2_xx`, …).
   - High cumulative current density inside low-NLCC zones pinpoints irreplaceable bottlenecks.
2. **Fast Geometric Width Assessment in QGIS (Native Tools Only):**
   - Polygonize the NLCC raster below a defined threshold (e.g., `NLCC <= 50000`).
   - Generate perpendicular transects along `OUTPUT_LCP` using `native:transect` (e.g., every 100 m).
   - Clip transects to the corridor polygon and evaluate `$length`—local minima highlight structural pinch points.

| NLCC Value | Corridor Width / Current Density | Conservation Priority |
| :--- | :--- | :--- |
| **Low (near 0)** | **Very narrow / High current** | **Critical Pinch Point** — highest priority for land protection, wildlife overpasses, or barrier mitigation |
| **Low (near 0)** | **Wide / Low current** | **Diffuse Corridor** — multiple redundant routes available; resilient to localized disturbance |
| **Medium–High** | **Narrow / Moderate current** | **Secondary Bottleneck** — suitable for stepping-stone habitat restoration |

<p align="center">
  <img src="docs/images/fig5_pinch_points.png" alt="Figure 5: Comparison between a diffuse corridor and a critical pinch point with conservation prioritization" width="850">
</p>

> **Figure 5 (Placeholder — `docs/images/fig5_pinch_points.png`):** *Comparison between a wide, resilient diffuse corridor and a critical pinch point constrained by urban areas and highways, along with identification methods and conservation prioritization.*

---

## 9. Performance & Troubleshooting

### Memory Sizing Guideline

Peak memory consumption per active group window is approximately **~200 bytes per valid pixel** (driven by `float64` edge weights inside `scipy.sparse.csgraph.dijkstra`):

| Valid Pixels in Group Window | Approx. Peak RAM | Typical Runtime (per Core) |
| :---: | :---: | :---: |
| 1,000,000 | ~0.2 GiB | < 1 s |
| 5,000,000 | ~1.0 GiB | ~2–4 s |
| 15,000,000 | ~2.8 GiB | ~8–15 s |
| 40,000,000 | ~7.5 GiB | ~25–45 s |

> [!TIP]
> For regional analyses on 1 m–2 m resistance rasters, either leave `TARGET_CELL_SIZE = 0` (to engage the automatic RAM guard) or explicitly set `TARGET_CELL_SIZE` to `10`–`25` meters.

### Common Issues

| Symptom | Cause | Resolution |
| :--- | :--- | :--- |
| *"No group contains at least 2 core areas"* | Selected `CORE_FIELD` lacks shared prefixes, or `< 2` cores of the same group fall inside `STUDY_AREA`. | Verify the attribute values (`1_01`, `1_02`, …) and check the group breakdown printed in the QGIS Processing Log. |
| *MemoryError* on very large group windows | Manual `TARGET_CELL_SIZE` is too fine for the group's spatial span. | Set `TARGET_CELL_SIZE = 0` (Auto), increase cell size (e.g., `20` or `25`), or reduce `SEARCH_BUFFER`. |
| *Empty NLCC raster / 0 corridors generated* | `MAX_EUCL_DIST` or `MAX_CWD_DIST` is too restrictive, or cores are completely encircled by `NoData`. | Set distance limits to `0` (unlimited) and check the resistance raster for continuous `NoData` barriers separating the cores. |
| *Invalid geometry errors* | Self-intersections in study area or core polygons. | Handled automatically via `native:fixgeometries` at Step 1. |

---

## 10. References & License

### References

- McRae, B. H., & Kavanagh, D. M. (2011). *Linkage Mapper Connectivity Analysis Software*. The Nature Conservancy, Seattle, WA. [https://linkagemapper.org/](https://linkagemapper.org/)
- McRae, B. H. (2012). *Pinchpoint Mapper Connectivity Analysis Software*. The Nature Conservancy, Seattle, WA.

### License

This project is licensed under the **GNU General Public License v3.0 (GPL-3.0)**, matching QGIS plugin and Processing script licensing requirements. See the [`LICENSE`](LICENSE) file for full terms.
```
