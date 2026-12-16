 -*- coding: utf-8 -*-
"""
Linkage Pathways (Grouped Core Areas, Study Area Mask & Auto-QML Symbology)
Fensterbasierte, speicheroptimierte Nachbildung des Linkage-Mapper-Algorithmus
(McRae & Kavanagh) für die QGIS Processing Toolbox – geeignet für sehr große Raster.
"""

import gc
import math
import os
from collections import defaultdict

import numpy as np
from osgeo import gdal, ogr, osr
from scipy.sparse import csr_matrix
from scipy.sparse.csgraph import dijkstra
from scipy.spatial import Delaunay

import processing
from qgis.PyQt.QtCore import QCoreApplication, QVariant
from qgis.PyQt.QtGui import QColor
from qgis.core import (
    QgsColorRampShader,
    QgsFeature,
    QgsFeatureSink,
    QgsField,
    QgsFields,
    QgsGeometry,
    QgsPointXY,
    QgsProcessing,
    QgsProcessingAlgorithm,
    QgsProcessingException,
    QgsProcessingLayerPostProcessorInterface,
    QgsProcessingParameterBoolean,
    QgsProcessingParameterEnum,
    QgsProcessingParameterFeatureSink,
    QgsProcessingParameterFeatureSource,
    QgsProcessingParameterField,
    QgsProcessingParameterNumber,
    QgsProcessingParameterRasterDestination,
    QgsProcessingParameterRasterLayer,
    QgsProcessingUtils,
    QgsRasterShader,
    QgsSingleBandPseudoColorRenderer,
    QgsVectorLayer,
    QgsWkbTypes,
)


COLOR_PALETTES = {
    0: {
        "name": "Magma Invertiert (Gelb -> Orange -> Rot -> Violett, Standard)",
        "stops": [
            (0.00, "#fcfdbf", "0 (Optimaler Korridor / LCP)"),
            (0.15, "#feb078", "Sehr geringer Umweg"),
            (0.35, "#f1605d", "Geringer Umweg"),
            (0.60, "#b73779", "Mittlerer Umweg"),
            (0.85, "#51127c", "Hoher Umweg"),
            (1.00, "#1d1147", "Korridor-Rand (Cutoff)"),
        ],
    },
    1: {
        "name": "Viridis Invertiert (Gelb -> Grün -> Türkis -> Dunkelblau)",
        "stops": [
            (0.00, "#fde725", "0 (Optimaler Korridor / LCP)"),
            (0.20, "#7ad151", "Sehr geringer Umweg"),
            (0.45, "#22a884", "Geringer Umweg"),
            (0.70, "#2a788e", "Mittlerer Umweg"),
            (0.90, "#414487", "Hoher Umweg"),
            (1.00, "#440154", "Korridor-Rand (Cutoff)"),
        ],
    },
    2: {
        "name": "Klassisch Rot-Gelb-Blau (Linkage Mapper Stil)",
        "stops": [
            (0.00, "#a50026", "0 (Optimaler Korridor / LCP)"),
            (0.15, "#f46d43", "Sehr geringer Umweg"),
            (0.35, "#fee090", "Geringer Umweg"),
            (0.60, "#abd9e9", "Mittlerer Umweg"),
            (0.85, "#4575b4", "Hoher Umweg"),
            (1.00, "#313695", "Korridor-Rand (Cutoff)"),
        ],
    },
}


class NlccStylePostProcessor(QgsProcessingLayerPostProcessorInterface):
    """Wendet nach Abschluss des Werkzeugs die QML-Farbgebung direkt auf den QGIS-Layer an."""

    def __init__(self, min_val, max_val, palette_idx, qml_path):
        super().__init__()
        self.min_val = float(min_val)
        self.max_val = float(max_val)
        self.palette_idx = int(palette_idx)
        self.qml_path = qml_path

    def postProcessLayer(self, layer, context, feedback):
        if layer is None or not layer.isValid():
            return

        palette = COLOR_PALETTES.get(self.palette_idx, COLOR_PALETTES[0])
        stops = palette["stops"]
        span = max(self.max_val - self.min_val, 1e-6)

        ramp_items = []
        for frac, hex_color, desc in stops:
            val = self.min_val + frac * span
            label = f"{val:,.0f} ({desc})" if frac in (0.0, 1.0) else f"{val:,.0f}"
            ramp_items.append(
                QgsColorRampShader.ColorRampItem(val, QColor(hex_color), label)
            )

        color_shader = QgsColorRampShader(self.min_val, self.max_val)
        color_shader.setColorRampType(QgsColorRampShader.Interpolated)
        color_shader.setClassificationMode(QgsColorRampShader.Continuous)
        color_shader.setClip(False)
        color_shader.setColorRampItemList(ramp_items)

        raster_shader = QgsRasterShader()
        raster_shader.setRasterShaderFunction(color_shader)

        renderer = QgsSingleBandPseudoColorRenderer(layer.dataProvider(), 1, raster_shader)
        renderer.setClassificationMin(self.min_val)
        renderer.setClassificationMax(self.max_val)

        layer.setRenderer(renderer)
        layer.setOpacity(0.85)
        layer.triggerRepaint()

        if self.qml_path:
            layer.saveNamedStyle(self.qml_path)


class LinkagePathwaysGroupedAlgorithm(QgsProcessingAlgorithm):
    CORE_LAYER = "CORE_LAYER"
    CORE_FIELD = "CORE_FIELD"
    RESISTANCE_RASTER = "RESISTANCE_RASTER"
    STUDY_AREA = "STUDY_AREA"
    TARGET_CELL_SIZE = "TARGET_CELL_SIZE"
    SEARCH_BUFFER = "SEARCH_BUFFER"
    ADJACENCY_METHOD = "ADJACENCY_METHOD"
    MAX_EUCL_DIST = "MAX_EUCL_DIST"
    MAX_CWD_DIST = "MAX_CWD_DIST"
    DROP_INTERSECTING = "DROP_INTERSECTING"
    CWD_CUTOFF_WIDTH = "CWD_CUTOFF_WIDTH"
    MASK_CORES_IN_NLCC = "MASK_CORES_IN_NLCC"
    COLOR_PALETTE = "COLOR_PALETTE"
    OUTPUT_NLCC = "OUTPUT_NLCC"
    OUTPUT_LCP = "OUTPUT_LCP"
    OUTPUT_STICKS = "OUTPUT_STICKS"

    ADJACENCY_OPTIONS = [
        "Alle Paare innerhalb der Gruppe (All-Pairs)",
        "Delaunay-Triangulation innerhalb der Gruppe (Linkage Mapper Standard)",
    ]

    def __init__(self):
        super().__init__()
        self._post_processors = []

    def tr(self, string):
        return QCoreApplication.translate("Processing", string)

    def createInstance(self):
        return LinkagePathwaysGroupedAlgorithm()

    def name(self):
        return "linkage_pathways_grouped"

    def displayName(self):
        return self.tr("Linkage Pathways (Gruppierte Kerngebiete 1_xx / 2_xx)")

    def group(self):
        return self.tr("Konnektivitätsanalyse")

    def groupId(self):
        return "connectivity_analysis"

    def shortHelpString(self):
        return self.tr(
            "Berechnet Habitat-Korridore (Normalized Least-Cost Corridors, NLCC) und "
            "Least-Cost Paths (LCP) nach dem Linkage-Pathways-Algorithmus (Linkage Mapper).\n\n"
            "Besonderheiten:\n"
            "- Korridore werden ausschließlich innerhalb derselben Kennungs-Gruppe berechnet "
            "(z. B. 1_01 mit 1_02, 2_01 mit 2_02), niemals zwischen 1_xx und 2_xx.\n"
            "- Fensterbasiertes GDAL-Streaming: Liest auch bei landesweiten Rastern nur die "
            "tatsächlich benötigten Gruppen-Ausschnitte.\n"
            "- Repariert ungültige Eingabegeometrien automatisch und färbt das NLCC-Raster per QML ein."
        )

    def initAlgorithm(self, config=None):
        self.addParameter(
            QgsProcessingParameterFeatureSource(
                self.CORE_LAYER,
                self.tr("Core Area Feature Class (Kerngebiete: Polygone oder Punkte)"),
                [QgsProcessing.TypeVectorPolygon, QgsProcessing.TypeVectorPoint],
            )
        )

        self.addParameter(
            QgsProcessingParameterField(
                self.CORE_FIELD,
                self.tr("Core Area Field Name (ID-Feld mit Präfix z. B. 1_01, 2_01)"),
                parentLayerParameterName=self.CORE_LAYER,
                type=QgsProcessingParameterField.Any,
            )
        )

        self.addParameter(
            QgsProcessingParameterRasterLayer(
                self.RESISTANCE_RASTER,
                self.tr("Resistance Raster (Widerstandskarte)"),
            )
        )

        self.addParameter(
            QgsProcessingParameterFeatureSource(
                self.STUDY_AREA,
                self.tr("Untersuchungsgebiet (Optional – begrenzt Raster und Kerngebiete)"),
                [QgsProcessing.TypeVectorPolygon],
                optional=True,
            )
        )

        self.addParameter(
            QgsProcessingParameterNumber(
                self.TARGET_CELL_SIZE,
                self.tr("Ziel-Zellgröße in Karteneinheiten (0 = Originalauflösung / Auto-RAM-Schutz)"),
                type=QgsProcessingParameterNumber.Double,
                defaultValue=0.0,
                minValue=0.0,
            )
        )

        self.addParameter(
            QgsProcessingParameterNumber(
                self.SEARCH_BUFFER,
                self.tr("Suchraum-Puffer je Gruppe in Karteneinheiten (0 = Auto, -1 = Untersuchungsgebiet)"),
                type=QgsProcessingParameterNumber.Double,
                defaultValue=0.0,
                minValue=-1.0,
            )
        )

        self.addParameter(
            QgsProcessingParameterEnum(
                self.ADJACENCY_METHOD,
                self.tr("Network Adjacency Method (Verbindungsmethode je Gruppe)"),
                options=self.ADJACENCY_OPTIONS,
                defaultValue=0,
            )
        )

        self.addParameter(
            QgsProcessingParameterNumber(
                self.MAX_EUCL_DIST,
                self.tr("Maximale Euklidische Distanz zwischen Kerngebieten (0 = unbegrenzt)"),
                type=QgsProcessingParameterNumber.Double,
                defaultValue=0.0,
                minValue=0.0,
            )
        )

        self.addParameter(
            QgsProcessingParameterNumber(
                self.MAX_CWD_DIST,
                self.tr("Maximale Cost-Weighted Distanz für Korridore (0 = unbegrenzt)"),
                type=QgsProcessingParameterNumber.Double,
                defaultValue=0.0,
                minValue=0.0,
            )
        )

        self.addParameter(
            QgsProcessingParameterBoolean(
                self.DROP_INTERSECTING,
                self.tr("Korridore verwerfen, die andere Kerngebiete derselben Gruppe schneiden"),
                defaultValue=True,
            )
        )

        self.addParameter(
            QgsProcessingParameterNumber(
                self.CWD_CUTOFF_WIDTH,
                self.tr("Korridor-Breite begrenzen / Truncate CWD Cutoff (0 = kein Zuschnitt)"),
                type=QgsProcessingParameterNumber.Double,
                defaultValue=200000.0,
                minValue=0.0,
            )
        )

        self.addParameter(
            QgsProcessingParameterBoolean(
                self.MASK_CORES_IN_NLCC,
                self.tr("Kerngebiete im Ausgabe-Korridor-Raster als NoData ausmaskieren"),
                defaultValue=True,
            )
        )

        self.addParameter(
            QgsProcessingParameterEnum(
                self.COLOR_PALETTE,
                self.tr("QML-Farbpalette für NLCC-Korridore"),
                options=[COLOR_PALETTES[k]["name"] for k in sorted(COLOR_PALETTES.keys())],
                defaultValue=0,
            )
        )

        self.addParameter(
            QgsProcessingParameterRasterDestination(
                self.OUTPUT_NLCC,
                self.tr("Normalized Least-Cost Corridors (NLCC Raster)"),
            )
        )

        self.addParameter(
            QgsProcessingParameterFeatureSink(
                self.OUTPUT_LCP,
                self.tr("Least-Cost Paths (LCP Linien)"),
                QgsProcessing.TypeVectorLine,
            )
        )

        self.addParameter(
            QgsProcessingParameterFeatureSink(
                self.OUTPUT_STICKS,
                self.tr("Link Sticks (Direktverbindungen der Kerngebiete)"),
                QgsProcessing.TypeVectorLine,
                optional=True,
            )
        )

    @staticmethod
    def _resolve_vector_layer(layer_or_id, context):
        if isinstance(layer_or_id, str):
            return QgsProcessingUtils.mapLayerFromString(layer_or_id, context)
        return layer_or_id

    @staticmethod
    def _get_available_ram_gb():
        """Ermittelt den aktuell verfügbaren freien Arbeitsspeicher in GiB."""
        try:
            if os.name == "nt":
                import ctypes

                class MEMORYSTATUSEX(ctypes.Structure):
                    _fields_ = [
                        ("dwLength", ctypes.c_ulong),
                        ("dwMemoryLoad", ctypes.c_ulong),
                        ("ullTotalPhys", ctypes.c_ulonglong),
                        ("ullAvailPhys", ctypes.c_ulonglong),
                        ("ullTotalPageFile", ctypes.c_ulonglong),
                        ("ullAvailPageFile", ctypes.c_ulonglong),
                        ("ullTotalVirtual", ctypes.c_ulonglong),
                        ("ullAvailVirtual", ctypes.c_ulonglong),
                        ("ullAvailExtendedVirtual", ctypes.c_ulonglong),
                    ]

                stat = MEMORYSTATUSEX()
                stat.dwLength = ctypes.sizeof(MEMORYSTATUSEX)
                if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(stat)):
                    return stat.ullAvailPhys / (1024.0 ** 3)
            elif os.path.exists("/proc/meminfo"):
                with open("/proc/meminfo", "r", encoding="utf-8") as f:
                    for line in f:
                        if line.startswith("MemAvailable:"):
                            kb = float(line.split()[1])
                            return kb / (1024.0 ** 2)
        except Exception:
            pass
        return 16.0

    @staticmethod
    def _extract_group_prefix(raw_value):
        if raw_value is None:
            return None
        text = str(raw_value).strip()
        if not text or text.upper() == "NULL":
            return None
        if "_" in text:
            return text.split("_", 1)[0].strip()
        return text

    @staticmethod
    def _rasterize_cores_in_window(core_records, sub_xmin, sub_ymin, sub_xmax, sub_ymax, sub_cols, sub_rows, sub_gt, proj_wkt):
        """Rasterisiert nur jene Kerngebiete, die das aktuelle Gruppen-Suchfenster berühren."""
        mem_ogr_driver = ogr.GetDriverByName("Memory")
        mem_ogr_ds = mem_ogr_driver.CreateDataSource("mem_cores_win")

        srs = osr.SpatialReference()
        if proj_wkt:
            srs.ImportFromWkt(proj_wkt)

        ogr_layer = mem_ogr_ds.CreateLayer("cores", srs=srs, geom_type=ogr.wkbUnknown)
        ogr_layer.CreateField(ogr.FieldDefn("internal_id", ogr.OFTInteger))
        layer_defn = ogr_layer.GetLayerDefn()

        for cid, rec in core_records.items():
            bb = rec["geom"].boundingBox()
            if bb.xMaximum() < sub_xmin or bb.xMinimum() > sub_xmax or bb.yMaximum() < sub_ymin or bb.yMinimum() > sub_ymax:
                continue
            wkb_bytes = bytes(rec["geom"].asWkb())
            ogr_geom = ogr.CreateGeometryFromWkb(wkb_bytes)
            if ogr_geom is None:
                continue
            ogr_feat = ogr.Feature(layer_defn)
            ogr_feat.SetField("internal_id", int(cid))
            ogr_feat.SetGeometry(ogr_geom)
            ogr_layer.CreateFeature(ogr_feat)

        mem_gdal_driver = gdal.GetDriverByName("MEM")
        core_ds = mem_gdal_driver.Create("", sub_cols, sub_rows, 1, gdal.GDT_Int32)
        core_ds.SetGeoTransform(sub_gt)
        if proj_wkt:
            core_ds.SetProjection(proj_wkt)

        band = core_ds.GetRasterBand(1)
        band.Fill(0)

        gdal.RasterizeLayer(
            core_ds,
            [1],
            ogr_layer,
            options=["ATTRIBUTE=internal_id", "ALL_TOUCHED=TRUE"],
        )

        core_grid = band.ReadAsArray().astype(np.int32)
        core_ds = None
        mem_ogr_ds = None
        return core_grid

    @staticmethod
    def _write_sidecar_qml(qml_path, min_val, max_val, palette_idx):
        palette = COLOR_PALETTES.get(palette_idx, COLOR_PALETTES[0])
        stops = palette["stops"]
        span = max(max_val - min_val, 1e-6)

        items_xml = []
        for frac, hex_color, desc in stops:
            val = min_val + frac * span
            label = f"{val:,.0f} ({desc})" if frac in (0.0, 1.0) else f"{val:,.0f}"
            items_xml.append(
                f'          <item alpha="255" value="{val:.6f}" label="{label}" color="{hex_color}"/>'
            )

        qml_content = f"""<!DOCTYPE qgis PUBLIC 'http://mrcc.com/qgis.dtd' 'SYSTEM'>
<qgis styleCategories="Symbology" version="3.34.0">
  <pipe>
    <rasterrenderer opacity="0.85" alphaBand="-1" classificationMax="{max_val:.6f}" classificationMin="{min_val:.6f}" type="singlebandpseudocolor" band="1" nodataColor="">
      <rasterTransparency/>
      <minMaxOrigin>
        <limits>None</limits>
        <extent>WholeRaster</extent>
        <statAccuracy>Exact</statAccuracy>
      </minMaxOrigin>
      <rastershader>
        <colorrampshader minimumValue="{min_val:.6f}" maximumValue="{max_val:.6f}" classificationMode="1" clip="0" colorRampType="INTERPOLATED">
{chr(10).join(items_xml)}
        </colorrampshader>
      </rastershader>
    </rasterrenderer>
  </pipe>
</qgis>
"""
        try:
            with open(qml_path, "w", encoding="utf-8") as f:
                f.write(qml_content)
        except OSError:
            pass

    def _build_resistance_graph(self, res_array, feedback):
        """
        Baut einen 8-Nachbarschafts-Graphen direkt in float64 auf, damit SciPy
        dijkstra() die Kantenmatrix ohne interne Kopie im Arbeitsspeicher nutzen kann.
        """
        rows, cols = res_array.shape
        valid_mask = np.isfinite(res_array) & (res_array > 0)

        num_valid = int(np.count_nonzero(valid_mask))
        if num_valid == 0:
            raise QgsProcessingException(
                "Das Widerstands-Raster enthält keine gültigen Zellen (> 0) im Suchbereich."
            )

        est_gb = (num_valid * 200.0) / (1024.0 ** 3)
        avail_gb = self._get_available_ram_gb()
        feedback.pushInfo(
            f"    Gültige Pixel im Suchfenster: {num_valid:,} "
            f"(geschätzter Spitzen-RAM: ~{est_gb:.2f} GiB, freier RAM: ~{avail_gb:.1f} GiB)"
        )

        if est_gb > avail_gb * 0.90:
            raise QgsProcessingException(
                f"Das Gruppen-Suchfenster umfasst {num_valid:,} gültige Pixel (~{est_gb:.1f} GiB RAM benötigt, "
                f"nur ~{avail_gb:.1f} GiB frei). Bitte setzen Sie 'Ziel-Zellgröße' auf 0 (Automatik) "
                f"oder erhöhen Sie den Wert (z. B. auf 20 oder 25)."
            )

        node_ids = np.full((rows, cols), -1, dtype=np.int32)
        node_ids[valid_mask] = np.arange(num_valid, dtype=np.int32)

        offsets = [
            (0, 1, 1.0),
            (1, 0, 1.0),
            (1, 1, math.sqrt(2.0)),
            (1, -1, math.sqrt(2.0)),
        ]

        total_directed_edges = 0
        for dr, dc, _ in offsets:
            r_src_end = rows - dr
            if dc >= 0:
                c_src_start, c_src_end = 0, cols - dc
                c_dst_start, c_dst_end = dc, cols
            else:
                c_src_start, c_src_end = -dc, cols
                c_dst_start, c_dst_end = 0, cols + dc

            src_nodes = node_ids[0:r_src_end, c_src_start:c_src_end]
            dst_nodes = node_ids[dr:rows, c_dst_start:c_dst_end]
            pair_count = int(np.count_nonzero((src_nodes >= 0) & (dst_nodes >= 0)))
            total_directed_edges += 2 * pair_count

        if total_directed_edges == 0:
            raise QgsProcessingException(
                "Es konnten keine verbundenen Rasterzellen im Widerstands-Graph erzeugt werden."
            )

        all_rows = np.empty(total_directed_edges, dtype=np.int32)
        all_cols = np.empty(total_directed_edges, dtype=np.int32)
        all_weights = np.empty(total_directed_edges, dtype=np.float64)

        cursor = 0
        for dr, dc, dist_factor in offsets:
            r_src_end = rows - dr
            if dc >= 0:
                c_src_start, c_src_end = 0, cols - dc
                c_dst_start, c_dst_end = dc, cols
            else:
                c_src_start, c_src_end = -dc, cols
                c_dst_start, c_dst_end = 0, cols + dc

            src_nodes = node_ids[0:r_src_end, c_src_start:c_src_end]
            dst_nodes = node_ids[dr:rows, c_dst_start:c_dst_end]
            both_valid = (src_nodes >= 0) & (dst_nodes >= 0)
            cnt = int(np.count_nonzero(both_valid))
            if cnt == 0:
                continue

            src_res = res_array[0:r_src_end, c_src_start:c_src_end][both_valid].astype(np.float64)
            dst_res = res_array[dr:rows, c_dst_start:c_dst_end][both_valid].astype(np.float64)
            edge_cost = 0.5 * (src_res + dst_res) * dist_factor

            u = src_nodes[both_valid]
            v = dst_nodes[both_valid]

            all_rows[cursor : cursor + cnt] = u
            all_cols[cursor : cursor + cnt] = v
            all_weights[cursor : cursor + cnt] = edge_cost
            cursor += cnt

            all_rows[cursor : cursor + cnt] = v
            all_cols[cursor : cursor + cnt] = u
            all_weights[cursor : cursor + cnt] = edge_cost
            cursor += cnt

            del src_res, dst_res, edge_cost, u, v, both_valid

        graph = csr_matrix((all_weights, (all_rows, all_cols)), shape=(num_valid, num_valid))
        del all_rows, all_cols, all_weights
        gc.collect()
        return graph, node_ids, valid_mask

    @staticmethod
    def _multi_source_dijkstra_zero_copy(graph, sources):
        """
        Berechnet Multi-Source-Dijkstra direkt auf dem vorhandenen float64-CSR-Graphen
        ohne Kopie der Kantenmatrix (min_only=True).
        """
        if sources.size == 1:
            dist_1d, preds = dijkstra(
                csgraph=graph,
                directed=True,
                indices=int(sources[0]),
                return_predecessors=True,
            )
            return dist_1d, preds

        res = dijkstra(
            csgraph=graph,
            directed=True,
            indices=sources,
            return_predecessors=True,
            min_only=True,
        )
        return res[0], res[1]

    @staticmethod
    def _candidate_pairs_for_group(core_indices, core_geoms, adjacency_method):
        n = len(core_indices)
        if n < 2:
            return []

        if adjacency_method == 0 or n < 3:
            pairs = []
            for i in range(n):
                for j in range(i + 1, n):
                    pairs.append((core_indices[i], core_indices[j]))
            return pairs

        centroids = []
        for idx in core_indices:
            pt = core_geoms[idx].centroid().asPoint()
            centroids.append([pt.x(), pt.y()])
        pts = np.array(centroids, dtype=np.float64)

        try:
            tri = Delaunay(pts)
            pair_set = set()
            for simplex in tri.simplices:
                for a, b in ((0, 1), (1, 2), (0, 2)):
                    u = core_indices[simplex[a]]
                    v = core_indices[simplex[b]]
                    if u != v:
                        pair_set.add((min(u, v), max(u, v)))
            return sorted(pair_set)
        except Exception:
            pairs = []
            for i in range(n):
                for j in range(i + 1, n):
                    pairs.append((core_indices[i], core_indices[j]))
            return pairs

    def processAlgorithm(self, parameters, context, feedback):
        res_layer = self.parameterAsRasterLayer(parameters, self.RESISTANCE_RASTER, context)
        if res_layer is None:
            raise QgsProcessingException("Ungültiges Widerstands-Raster.")

        target_crs = res_layer.crs()
        core_field = self.parameterAsString(parameters, self.CORE_FIELD, context)
        target_cell_size = self.parameterAsDouble(parameters, self.TARGET_CELL_SIZE, context)
        search_buffer = self.parameterAsDouble(parameters, self.SEARCH_BUFFER, context)
        adjacency_method = self.parameterAsEnum(parameters, self.ADJACENCY_METHOD, context)
        max_eucl_dist = self.parameterAsDouble(parameters, self.MAX_EUCL_DIST, context)
        max_cwd_dist = self.parameterAsDouble(parameters, self.MAX_CWD_DIST, context)
        drop_intersecting = self.parameterAsBoolean(parameters, self.DROP_INTERSECTING, context)
        cwd_cutoff = self.parameterAsDouble(parameters, self.CWD_CUTOFF_WIDTH, context)
        mask_cores_in_nlcc = self.parameterAsBoolean(parameters, self.MASK_CORES_IN_NLCC, context)
        palette_idx = self.parameterAsEnum(parameters, self.COLOR_PALETTE, context)
        output_nlcc_path = self.parameterAsOutputLayer(parameters, self.OUTPUT_NLCC, context)

        # Schritt 1: Kerngebiete laden, Geometrien reparieren & in Raster-CRS reprojizieren
        feedback.pushInfo("1/5: Prüfe und repariere Kerngebiete und Untersuchungsgebiet...")
        core_source = self.parameterAsSource(parameters, self.CORE_LAYER, context)
        if core_source is None:
            raise QgsProcessingException("Kerngebiete-Layer konnte nicht geladen werden.")

        total_input_cores = core_source.featureCount()
        feedback.pushInfo(f"  Eingabe-Kerngebiete gesamt: {total_input_cores}")

        core_fixed_res = processing.run(
            "native:fixgeometries",
            {
                "INPUT": parameters[self.CORE_LAYER],
                "OUTPUT": "memory:",
            },
            context=context,
            feedback=feedback,
            is_child_algorithm=True,
        )["OUTPUT"]
        core_fixed = self._resolve_vector_layer(core_fixed_res, context)
        if core_fixed is None:
            raise QgsProcessingException("Kerngebiete-Geometrien konnten nicht repariert werden.")

        if core_fixed.crs() != target_crs:
            core_reproj_res = processing.run(
                "native:reprojectlayer",
                {
                    "INPUT": core_fixed,
                    "TARGET_CRS": target_crs,
                    "OUTPUT": "memory:",
                },
                context=context,
                feedback=feedback,
                is_child_algorithm=True,
            )["OUTPUT"]
            core_reproj = self._resolve_vector_layer(core_reproj_res, context)
        else:
            core_reproj = core_fixed

        # Optionales Untersuchungsgebiet reparieren & für Cutline speichern
        study_area_source = self.parameterAsSource(parameters, self.STUDY_AREA, context)
        study_mask_path = None
        study_bbox = None

        if study_area_source is not None:
            study_fixed_res = processing.run(
                "native:fixgeometries",
                {
                    "INPUT": parameters[self.STUDY_AREA],
                    "OUTPUT": "memory:",
                },
                context=context,
                feedback=feedback,
                is_child_algorithm=True,
            )["OUTPUT"]
            study_fixed = self._resolve_vector_layer(study_fixed_res, context)
            if study_fixed is None:
                raise QgsProcessingException(
                    "Geometrie des Untersuchungsgebiets konnte nicht repariert werden."
                )

            if study_fixed.crs() != target_crs:
                study_mask_path = processing.run(
                    "native:reprojectlayer",
                    {
                        "INPUT": study_fixed,
                        "TARGET_CRS": target_crs,
                        "OUTPUT": QgsProcessing.TEMPORARY_OUTPUT,
                    },
                    context=context,
                    feedback=feedback,
                    is_child_algorithm=True,
                )["OUTPUT"]
            else:
                study_mask_path = processing.run(
                    "native:savefeatures",
                    {
                        "INPUT": study_fixed,
                        "OUTPUT": QgsProcessing.TEMPORARY_OUTPUT,
                    },
                    context=context,
                    feedback=feedback,
                    is_child_algorithm=True,
                )["OUTPUT"]

            study_tmp_layer = QgsVectorLayer(study_mask_path, "study_mask", "ogr")
            if study_tmp_layer.isValid() and study_tmp_layer.featureCount() > 0:
                study_bbox = study_tmp_layer.extent()
            del study_tmp_layer

            core_clipped_res = processing.run(
                "native:clip",
                {
                    "INPUT": core_reproj,
                    "OVERLAY": study_mask_path,
                    "OUTPUT": "memory:",
                },
                context=context,
                feedback=feedback,
                is_child_algorithm=True,
            )["OUTPUT"]
            core_clipped = self._resolve_vector_layer(core_clipped_res, context)
        else:
            core_clipped = core_reproj

        if core_clipped is None:
            raise QgsProcessingException("Fehler beim Vorbereiten der Kerngebiete.")

        core_records = {}
        groups = defaultdict(list)
        next_id = 1

        for feat in core_clipped.getFeatures():
            geom = feat.geometry()
            if geom is None or geom.isEmpty():
                continue
            if not geom.isGeosValid():
                geom = geom.makeValid()
                if geom is None or geom.isEmpty():
                    continue

            raw_label = feat[core_field]
            group_prefix = self._extract_group_prefix(raw_label)
            if group_prefix is None:
                continue

            label_str = str(raw_label).strip()
            core_records[next_id] = {
                "id": next_id,
                "label": label_str,
                "group": group_prefix,
                "geom": QgsGeometry(geom),
            }
            groups[group_prefix].append(next_id)
            next_id += 1

        if not core_records:
            raise QgsProcessingException(
                f"Keine gültigen Kerngebiete im Untersuchungsgebiet gefunden "
                f"(Eingabe-Features: {total_input_cores}, geprüftes Feld: '{core_field}')."
            )

        group_summary_lines = []
        for grp, ids in sorted(groups.items(), key=lambda x: x[0]):
            labels_preview = ", ".join(core_records[i]["label"] for i in ids[:6])
            if len(ids) > 6:
                labels_preview += f", ... (+{len(ids) - 6})"
            line = f"Gruppe '{grp}': {len(ids)} Kerngebiet(e) [{labels_preview}]"
            group_summary_lines.append(line)
            feedback.pushInfo(f"  -> {line}")

        active_groups = [
            (grp, cids)
            for grp, cids in sorted(groups.items(), key=lambda x: x[0])
            if len(cids) >= 2
        ]
        if not active_groups:
            raise QgsProcessingException(
                "Keine Gruppe enthält mindestens 2 Kerngebiete im Untersuchungsgebiet.\n"
                "Gefundene Gruppen:\n- " + "\n- ".join(group_summary_lines)
            )

        # Schritt 2: Raster-Metadaten lesen (OHNE Pixel in den RAM zu laden!) & Suchfenster planen
        feedback.pushInfo("2/5: Analysiere Raster-Metadaten und plane Gruppen-Suchfenster...")
        src_ds = gdal.Open(res_layer.source(), gdal.GA_ReadOnly)
        if src_ds is None:
            raise QgsProcessingException(
                f"Widerstands-Raster konnte nicht mit GDAL geöffnet werden: {res_layer.source()}"
            )

        src_gt = src_ds.GetGeoTransform()
        src_proj_wkt = src_ds.GetProjection()
        src_cols = src_ds.RasterXSize
        src_rows = src_ds.RasterYSize
        src_dx = abs(src_gt[1])
        src_dy = abs(src_gt[5])

        src_xmin = src_gt[0]
        src_ymax = src_gt[3]
        src_xmax = src_xmin + src_cols * src_dx
        src_ymin = src_ymax - src_rows * src_dy

        feedback.pushInfo(
            f"  Quell-Raster: {src_cols} x {src_rows} Pixel "
            f"(Original-Zellgröße: {src_dx:.2f} x {src_dy:.2f})"
        )

        # Erlaubten Gesamtrahmen bestimmen (Schnittmenge aus Raster und optionalem Untersuchungsgebiet)
        limit_xmin, limit_ymin, limit_xmax, limit_ymax = src_xmin, src_ymin, src_xmax, src_ymax
        if study_bbox is not None:
            limit_xmin = max(limit_xmin, study_bbox.xMinimum())
            limit_ymin = max(limit_ymin, study_bbox.yMinimum())
            limit_xmax = min(limit_xmax, study_bbox.xMaximum())
            limit_ymax = min(limit_ymax, study_bbox.yMaximum())

        if limit_xmax <= limit_xmin or limit_ymax <= limit_ymin:
            src_ds = None
            raise QgsProcessingException(
                "Untersuchungsgebiet und Widerstands-Raster überlappen sich nicht."
            )

        # Suchfenster (in Karteneinheiten) je aktiver Gruppe berechnen
        group_windows_map = {}
        for grp, grp_cids in active_groups:
            g_xmin = min(core_records[cid]["geom"].boundingBox().xMinimum() for cid in grp_cids)
            g_ymin = min(core_records[cid]["geom"].boundingBox().yMinimum() for cid in grp_cids)
            g_xmax = max(core_records[cid]["geom"].boundingBox().xMaximum() for cid in grp_cids)
            g_ymax = max(core_records[cid]["geom"].boundingBox().yMaximum() for cid in grp_cids)

            if search_buffer < 0:
                wx0, wy0, wx1, wy1 = limit_xmin, limit_ymin, limit_xmax, limit_ymax
            else:
                if search_buffer > 0:
                    buf_m = search_buffer
                else:
                    grp_diag = math.hypot(g_xmax - g_xmin, g_ymax - g_ymin)
                    buf_m = max(max_eucl_dist * 1.25, grp_diag * 0.35, 2500.0)

                wx0 = max(limit_xmin, g_xmin - buf_m)
                wy0 = max(limit_ymin, g_ymin - buf_m)
                wx1 = min(limit_xmax, g_xmax + buf_m)
                wy1 = min(limit_ymax, g_ymax + buf_m)

            if wx1 > wx0 and wy1 > wy0:
                group_windows_map[grp] = (wx0, wy0, wx1, wy1)

        if not group_windows_map:
            src_ds = None
            raise QgsProcessingException(
                "Keine aktive Gruppe liegt innerhalb der Ausdehnung des Widerstands-Rasters."
            )

        # Ziel-Zellgröße festlegen & RAM-Sicherheit VOR dem Lesen der Pixel prüfen
        out_dx = target_cell_size if target_cell_size > 0 else src_dx
        out_dy = target_cell_size if target_cell_size > 0 else src_dy

        avail_gb = self._get_available_ram_gb()
        # Konservativer Spitzenbedarf inkl. SciPy-CSR-Aufbau (~200 Byte/Pixel)
        max_safe_pixels = max(1_000_000, int((avail_gb * 0.55 * (1024.0 ** 3)) / 200.0))

        max_grp_pixels = 0
        largest_grp_name = ""
        for grp, (wx0, wy0, wx1, wy1) in group_windows_map.items():
            px = math.ceil((wx1 - wx0) / out_dx) * math.ceil((wy1 - wy0) / out_dy)
            if px > max_grp_pixels:
                max_grp_pixels = px
                largest_grp_name = grp

        if max_grp_pixels > max_safe_pixels:
            scale_needed = math.sqrt(max_grp_pixels / float(max_safe_pixels))
            if target_cell_size <= 0:
                new_cell = math.ceil(out_dx * scale_needed)
                feedback.pushInfo(
                    f"  Auto-RAM-Schutz: Gruppe '{largest_grp_name}' hätte {max_grp_pixels:,} Pixel "
                    f"(freier RAM: ~{avail_gb:.1f} GiB). Passe Arbeits-Zellgröße auf {new_cell:.2f} an."
                )
                out_dx = float(new_cell)
                out_dy = float(new_cell)
            else:
                rec_cell = math.ceil(out_dx * scale_needed)
                est_gb = (max_grp_pixels * 200.0) / (1024.0 ** 3)
                src_ds = None
                raise QgsProcessingException(
                    f"Gruppe '{largest_grp_name}' umfasst bei Zellgröße {out_dx:.2f} ca. {max_grp_pixels:,} Pixel "
                    f"(~{est_gb:.1f} GiB Spitzen-RAM benötigt, verfügbar: ~{avail_gb:.1f} GiB).\n"
                    f"Bitte setzen Sie 'Ziel-Zellgröße' auf 0 (Automatik) oder mindestens {rec_cell} "
                    f"bzw. verkleinern Sie den 'Suchraum-Puffer'."
                )

        # Gesamtausdehnung des Ausgabe-NLCC-Rasters (nur Union aller aktiven Gruppenfenster!)
        glob_xmin = min(w[0] for w in group_windows_map.values())
        glob_ymin = min(w[1] for w in group_windows_map.values())
        glob_xmax = max(w[2] for w in group_windows_map.values())
        glob_ymax = max(w[3] for w in group_windows_map.values())

        out_cols = max(1, int(math.ceil((glob_xmax - glob_xmin) / out_dx)))
        out_rows = max(1, int(math.ceil((glob_ymax - glob_ymin) / out_dy)))
        out_gt = (glob_xmin, out_dx, 0.0, glob_ymax, 0.0, -out_dy)
        mean_cell_size = 0.5 * (out_dx + out_dy)
        is_downsampling = (out_dx > src_dx * 1.01) or (out_dy > src_dy * 1.01)

        feedback.pushInfo(
            f"  Arbeits-/Ausgabe-Raster (auf aktive Gruppen zugeschnitten): "
            f"{out_cols} x {out_rows} Pixel (Zellgröße: {out_dx:.2f} x {out_dy:.2f})"
        )

        # Ziel-GeoTIFF direkt auf der Festplatte initialisieren (kein Voll-Array im RAM!)
        out_nodata = np.float32(-9999.0)
        driver = gdal.GetDriverByName("GTiff")
        out_ds = driver.Create(
            output_nlcc_path,
            out_cols,
            out_rows,
            1,
            gdal.GDT_Float32,
            options=["COMPRESS=LZW", "TILED=YES", "BIGTIFF=IF_SAFER"],
        )
        if out_ds is None:
            src_ds = None
            raise QgsProcessingException(
                f"Ausgabe-Raster konnte nicht angelegt werden: {output_nlcc_path}"
            )
        out_ds.SetGeoTransform(out_gt)
        if src_proj_wkt:
            out_ds.SetProjection(src_proj_wkt)
        out_band = out_ds.GetRasterBand(1)
        out_band.SetNoDataValue(float(out_nodata))
        out_band.Fill(float(out_nodata))

        # Vektor-Sinks vorbereiten
        lcp_fields = QgsFields()
        lcp_fields.append(QgsField("link_id", QVariant.Int))
        lcp_fields.append(QgsField("group_id", QVariant.String))
        lcp_fields.append(QgsField("from_core", QVariant.String))
        lcp_fields.append(QgsField("to_core", QVariant.String))
        lcp_fields.append(QgsField("eucl_dist", QVariant.Double))
        lcp_fields.append(QgsField("cwd_dist", QVariant.Double))
        lcp_fields.append(QgsField("lcp_length", QVariant.Double))
        lcp_fields.append(QgsField("cwd_eucl_r", QVariant.Double))
        lcp_fields.append(QgsField("cwd_lcp_r", QVariant.Double))

        (lcp_sink, lcp_dest_id) = self.parameterAsSink(
            parameters,
            self.OUTPUT_LCP,
            context,
            lcp_fields,
            QgsWkbTypes.LineString,
            target_crs,
        )

        (sticks_sink, sticks_dest_id) = self.parameterAsSink(
            parameters,
            self.OUTPUT_STICKS,
            context,
            lcp_fields,
            QgsWkbTypes.LineString,
            target_crs,
        )

        # Schritt 3 & 4: Gruppenweise Fenster laden, Graph berechnen & direkt in out_ds schreiben
        feedback.pushInfo("3/5 & 4/5: Berechne CWD, LCP und NLCC fensterweise je Gruppe...")
        total_groups = len(active_groups)
        link_counter = 1
        core_geoms = {cid: rec["geom"] for cid, rec in core_records.items()}

        qml_samples = []
        global_nlcc_min = np.inf
        global_nlcc_max = -np.inf

        for grp_idx, (grp, grp_cids) in enumerate(active_groups):
            if feedback.isCanceled():
                break
            if grp not in group_windows_map:
                continue

            wx0, wy0, wx1, wy1 = group_windows_map[grp]

            # Pixel-Indizes im globalen Ausgabegitter bestimmen
            c0 = max(0, int(math.floor((wx0 - glob_xmin) / out_dx)))
            c1 = min(out_cols, int(math.ceil((wx1 - glob_xmin) / out_dx)))
            r0 = max(0, int(math.floor((glob_ymax - wy1) / out_dy)))
            r1 = min(out_rows, int(math.ceil((glob_ymax - wy0) / out_dy)))

            sub_cols = c1 - c0
            sub_rows = r1 - r0
            if sub_cols <= 0 or sub_rows <= 0:
                continue

            sub_xmin = glob_xmin + c0 * out_dx
            sub_xmax = glob_xmin + c1 * out_dx
            sub_ymax = glob_ymax - r0 * out_dy
            sub_ymin = glob_ymax - r1 * out_dy
            sub_gt = (sub_xmin, out_dx, 0.0, sub_ymax, 0.0, -out_dy)

            feedback.pushInfo(
                f"  Gruppe '{grp}' ({grp_idx + 1}/{total_groups}): "
                f"{len(grp_cids)} Kerngebiete, Suchfenster {sub_cols} x {sub_rows} Pixel..."
            )

            # Nur dieses Gruppen-Suchfenster per GDAL Warp in den RAM streamen
            warp_kwargs = {
                "format": "MEM",
                "outputBounds": (sub_xmin, sub_ymin, sub_xmax, sub_ymax),
                "width": sub_cols,
                "height": sub_rows,
                "resampleAlg": gdal.GRA_Average if is_downsampling else gdal.GRA_NearestNeighbour,
                "dstNodata": -9999.0,
                "outputType": gdal.GDT_Float32,
                "multithread": True,
            }
            if study_mask_path is not None:
                warp_kwargs["cutlineDSName"] = study_mask_path
                warp_kwargs["cropToCutline"] = False
                if src_proj_wkt:
                    warp_kwargs["cutlineSRS"] = src_proj_wkt

            sub_ds = gdal.Warp("", src_ds, options=gdal.WarpOptions(**warp_kwargs))
            if sub_ds is None:
                feedback.reportError(
                    f"Warnung: Suchfenster für Gruppe '{grp}' konnte nicht gelesen werden."
                )
                continue

            sub_res = sub_ds.GetRasterBand(1).ReadAsArray().astype(np.float32)
            sub_ds = None

            sub_res[np.isclose(sub_res, -9999.0)] = np.nan
            sub_res[sub_res < 0] = np.nan
            sub_res[sub_res == 0] = np.float32(1e-6)

            sub_core_grid = self._rasterize_cores_in_window(
                core_records,
                sub_xmin,
                sub_ymin,
                sub_xmax,
                sub_ymax,
                sub_cols,
                sub_rows,
                sub_gt,
                src_proj_wkt,
            )

            core_in_nan = (sub_core_grid > 0) & (~np.isfinite(sub_res))
            if np.any(core_in_nan):
                sub_res[core_in_nan] = np.float32(1e-6)
            del core_in_nan

            graph, node_ids, valid_mask = self._build_resistance_graph(sub_res, feedback)
            del sub_res
            valid_rows, valid_cols = np.where(valid_mask)

            core_nodes = {}
            for cid in grp_cids:
                mask_c = (sub_core_grid == cid) & valid_mask
                nodes = node_ids[mask_c]
                if nodes.size > 0:
                    core_nodes[cid] = nodes

            valid_grp_cids = [cid for cid in grp_cids if cid in core_nodes]
            if len(valid_grp_cids) < 2:
                del graph, node_ids, valid_mask, valid_rows, valid_cols, sub_core_grid
                gc.collect()
                continue

            pairs = self._candidate_pairs_for_group(valid_grp_cids, core_geoms, adjacency_method)
            filtered_pairs = []
            pair_eucl_dists = {}
            for u, v in pairs:
                eucl = core_geoms[u].distance(core_geoms[v])
                if eucl <= 0:
                    eucl = core_geoms[u].centroid().distance(core_geoms[v].centroid())
                if max_eucl_dist > 0 and eucl > max_eucl_dist:
                    continue
                filtered_pairs.append((u, v))
                pair_eucl_dists[(u, v)] = eucl

            if not filtered_pairs:
                del graph, node_ids, valid_mask, valid_rows, valid_cols, sub_core_grid
                gc.collect()
                continue

            needed_cids = sorted({cid for pair in filtered_pairs for cid in pair})
            grp_set = set(valid_grp_cids)

            cwd_grids = {}
            predecessors_map = {}

            for c_idx, cid in enumerate(needed_cids):
                if feedback.isCanceled():
                    break
                feedback.pushInfo(
                    f"    Berechne CWD für '{core_records[cid]['label']}' ({c_idx + 1}/{len(needed_cids)})..."
                )
                sources = core_nodes[cid]
                best_dist, best_preds = self._multi_source_dijkstra_zero_copy(graph, sources)

                cwd_2d = np.full((sub_rows, sub_cols), np.inf, dtype=np.float32)
                cwd_2d[valid_mask] = (best_dist * mean_cell_size).astype(np.float32)
                del best_dist
                cwd_grids[cid] = cwd_2d
                predecessors_map[cid] = (best_preds, set(sources.tolist()))

            # Graph wird nach den Dijkstra-Läufen nicht mehr benötigt -> RAM sofort freigeben
            del graph, node_ids
            gc.collect()

            sub_nlcc = np.full((sub_rows, sub_cols), np.inf, dtype=np.float32)

            for u, v in filtered_pairs:
                if feedback.isCanceled():
                    break

                preds_u, sources_u_set = predecessors_map[u]
                cwd_u = cwd_grids[u]
                cwd_v = cwd_grids[v]

                target_nodes_v = core_nodes[v]
                cwd_u_valid = cwd_u[valid_mask]
                target_costs = cwd_u_valid[target_nodes_v]
                best_idx_in_v = int(np.argmin(target_costs))
                lcd = float(target_costs[best_idx_in_v])

                if not np.isfinite(lcd):
                    continue
                if max_cwd_dist > 0 and lcd > max_cwd_dist:
                    continue

                curr_node = int(target_nodes_v[best_idx_in_v])
                path_nodes = [curr_node]
                intersects_other_group_core = False
                safety_counter = 0
                max_steps = valid_rows.size + 5

                while curr_node not in sources_u_set and safety_counter < max_steps:
                    prev_node = int(preds_u[curr_node])
                    if prev_node < 0 or prev_node == curr_node:
                        break
                    curr_node = prev_node
                    path_nodes.append(curr_node)

                    r_chk = valid_rows[curr_node]
                    c_chk = valid_cols[curr_node]
                    cid_at_cell = int(sub_core_grid[r_chk, c_chk])
                    if (
                        cid_at_cell > 0
                        and cid_at_cell != u
                        and cid_at_cell != v
                        and cid_at_cell in grp_set
                    ):
                        intersects_other_group_core = True
                    safety_counter += 1

                if drop_intersecting and intersects_other_group_core:
                    continue

                path_nodes.reverse()
                lcp_points = []
                for n_idx in path_nodes:
                    r_glob = r0 + int(valid_rows[n_idx])
                    c_glob = c0 + int(valid_cols[n_idx])
                    x = out_gt[0] + (c_glob + 0.5) * out_gt[1]
                    y = out_gt[3] + (r_glob + 0.5) * out_gt[5]
                    lcp_points.append(QgsPointXY(x, y))

                if len(lcp_points) >= 2:
                    lcp_geom = QgsGeometry.fromPolylineXY(lcp_points)
                    lcp_len = lcp_geom.length()
                    eucl_d = pair_eucl_dists[(u, v)]
                    cwd_eucl_ratio = lcd / eucl_d if eucl_d > 0 else 0.0
                    cwd_lcp_ratio = lcd / lcp_len if lcp_len > 0 else 0.0

                    attrs = [
                        link_counter,
                        grp,
                        core_records[u]["label"],
                        core_records[v]["label"],
                        round(eucl_d, 3),
                        round(lcd, 3),
                        round(lcp_len, 3),
                        round(cwd_eucl_ratio, 4),
                        round(cwd_lcp_ratio, 4),
                    ]

                    if lcp_sink is not None:
                        f_lcp = QgsFeature(lcp_fields)
                        f_lcp.setGeometry(lcp_geom)
                        f_lcp.setAttributes(attrs)
                        lcp_sink.addFeature(f_lcp, QgsFeatureSink.FastInsert)

                    if sticks_sink is not None:
                        pt_u = core_geoms[u].centroid().asPoint()
                        pt_v = core_geoms[v].centroid().asPoint()
                        stick_geom = QgsGeometry.fromPolylineXY([pt_u, pt_v])
                        f_stick = QgsFeature(lcp_fields)
                        f_stick.setGeometry(stick_geom)
                        f_stick.setAttributes(attrs)
                        sticks_sink.addFeature(f_stick, QgsFeatureSink.FastInsert)

                    link_counter += 1

                nlcc_pair = (cwd_u + cwd_v) - np.float32(lcd)
                nlcc_pair[nlcc_pair < 0] = np.float32(0.0)
                np.minimum(sub_nlcc, nlcc_pair, out=sub_nlcc)
                del nlcc_pair

            del cwd_grids, predecessors_map, valid_mask, valid_rows, valid_cols

            if cwd_cutoff > 0:
                sub_nlcc[sub_nlcc > cwd_cutoff] = np.inf
            if mask_cores_in_nlcc:
                sub_nlcc[sub_core_grid > 0] = np.inf
            del sub_core_grid

            # Stichprobe für QML-Farbskala erfassen & Fenster direkt auf Platte mergen
            finite_vals = sub_nlcc[np.isfinite(sub_nlcc)]
            if finite_vals.size > 0:
                global_nlcc_min = min(global_nlcc_min, float(np.min(finite_vals)))
                global_nlcc_max = max(global_nlcc_max, float(np.max(finite_vals)))
                step = max(1, finite_vals.size // 100_000)
                qml_samples.append(finite_vals[::step].copy())

                existing = out_band.ReadAsArray(c0, r0, sub_cols, sub_rows).astype(np.float32)
                existing[np.isclose(existing, out_nodata)] = np.inf
                np.minimum(existing, sub_nlcc, out=existing)
                existing[~np.isfinite(existing)] = out_nodata
                out_band.WriteArray(existing, c0, r0)
                del existing

            del finite_vals, sub_nlcc
            gc.collect()
            feedback.setProgress(int(10 + 85 * ((grp_idx + 1) / max(1, total_groups))))

        # Schritt 5: GeoTIFF schließen & QML-Farbstil erzeugen
        feedback.pushInfo("5/5: Finalisiere NLCC-Raster und erzeuge QML-Farbgebung...")
        out_band.FlushCache()
        out_ds = None
        src_ds = None

        if qml_samples:
            all_samples = np.concatenate(qml_samples)
            style_min = float(global_nlcc_min)
            style_max = float(np.percentile(all_samples, 98))
            if style_max <= style_min:
                style_max = float(global_nlcc_max)
            if style_max <= style_min:
                style_max = style_min + 1.0
            del all_samples
        else:
            style_min, style_max = 0.0, 1.0

        qml_path = os.path.splitext(output_nlcc_path)[0] + ".qml"
        self._write_sidecar_qml(qml_path, style_min, style_max, palette_idx)

        if context.willLoadLayerOnCompletion(output_nlcc_path):
            post_proc = NlccStylePostProcessor(style_min, style_max, palette_idx, qml_path)
            self._post_processors.append(post_proc)
            context.layerToLoadOnCompletionDetails(output_nlcc_path).setPostProcessor(post_proc)

        feedback.setProgress(100)
        feedback.pushInfo(
            f"Abgeschlossen: {link_counter - 1} Korridore berechnet. QML-Stil gespeichert unter: {qml_path}"
        )

        results = {
            self.OUTPUT_NLCC: output_nlcc_path,
            self.OUTPUT_LCP: lcp_dest_id,
        }
        if sticks_dest_id is not None:
            results[self.OUTPUT_STICKS] = sticks_dest_id
        return results