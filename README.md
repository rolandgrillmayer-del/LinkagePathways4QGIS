# Wildökologisches Widerstandsmodell (QGIS Processing Tool)

![QGIS](https://img.shields.io/badge/QGIS-3.x%20%7C%204.x-589632?logo=qgis&logoColor=white)
![Python](https://img.shields.io/badge/Python-PyQGIS%20%7C%20GDAL%20%7C%20NumPy-3776AB?logo=python&logoColor=white)
![Status](https://img.shields.io/badge/Toolbox-Landschafts--%20%26%20Wildtier%C3%B6kologie-2b5b84)

Ein performanceoptimiertes Python-Werkzeug für die **QGIS Processing Toolbox** zur Berechnung räumlich expliziter wildökologischer Widerstandsraster (*Resistance Surfaces*). Das Modell kombiniert vier thematische Vektor-Eingangsdatensätze (**Waldgebiete/Gehölze**, **Siedlungskörper**, **Straßen**, **Sonstige Landbedeckung**), berücksichtigt positive und negative **distanzabhängige Raumwirkungen** und verknüpft die Einzellayer über ein **dynamisches arithmetisches Mittel**.

---

## Inhaltsverzeichnis

- [Funktionsumfang](#funktionsumfang)
- [Gesamt-Workflow](#gesamt-workflow)
- [Voraussetzungen & Installation](#voraussetzungen--installation)
- [Verwendung](#verwendung)
- [Methodik & Berechnungsregeln](#methodik--berechnungsregeln)
  - [Einzellayer & Raumwirkungsfunktionen](#einzellayer--raumwirkungsfunktionen)
  - [Overlay-Algorithmus & dynamische Mittelwertbildung](#overlay-algorithmus--dynamische-mittelwertbildung)
- [Parameter-Dokumentation & Reproduzierbarkeit (.txt)](#parameter-dokumentation--reproduzierbarkeit-txt)
- [Performance-Architektur](#performance-architektur)
- [Ausgaben & QML-Farbskala](#ausgaben--qml-farbskala)
- [Repository-Struktur](#repository-struktur)

---

## Funktionsumfang

- **4 getrennte Vektor-Eingangsdatensätze** (Polygon) + frei definierbares **Untersuchungsgebiet** und **Rasterauflösung** in Metern.
- **Interaktive Attribut-Zuweisung (Schritt 2):** Automatisches `distinct`-Auslesen aller eindeutigen Straßenkategorien (z. B. `EDGECAT`) und Landbedeckungsklassen (z. B. `FNAR_BEZEICHNUNG`) beim Start.
- **Differenzierte Straßenbewertung:** Freie Auswahl der Straßenkategorien mit Raumwirkung inkl. individueller Beeinflussungsdistanz und eigenem Widerstandswert; nicht selektierte Kategorien erhalten keine Raumwirkung und einen anpassbaren Standard-Widerstand (`0.80`).
- **Kleinstflächen-Regeln:** Sonderbehandlung für Kleinstwälder (`< 0,5 ha`: `25 m` Puffer, fixer Wert `0.05`) und Kleinstsiedlungen (`≤ 0,5 ha`: keine Raumwirkung, fixer Wert `1.00`).
- **Randeffekt-Pufferung:** Automatische Erweiterung des Arbeitsrasters um die maximale Wirkungsdistanz (`±pad_px`), sodass außerhalb der Gebietsgrenze liegende Strukturen korrekt in das Untersuchungsgebiet hineinwirken.
- **Hohe Rechengeschwindigkeit:** Direkte C++-Rasterung (`OGR → GDAL`) und SciPy-freie Connected-Components-Analyse (NumPy-RLE) für Datensätze mit mehreren Hunderttausend Polygonen.
- **Vollständige Reproduzierbarkeit:** Export und Re-Import aller Einstellungen, Datenquellen und Wertzuweisungen als `.txt`-Konfigurationsdatei sowie automatische Erstellung einer **QML-Farbskala** (`0.01` Grün bis `1.00` Rot).

---

## Gesamt-Workflow

<!-- PLATZHALTER ABBILDUNG 1: Hier die Grafik "Wildökologisches Widerstandsmodell – QGIS-Tool & Gesamt-Workflow" ablegen -->
![Gesamt-Workflow des QGIS-Tools Wildökologisches Widerstandsmodell](docs/abb1_gesamt_workflow.jpg)
*Abbildung 1: Eingangsdatensätze, interaktive Zuweisung (Schritt 2), sechsstufige Verarbeitungspipeline und Ausgaben des QGIS-Werkzeugs.*

---

## Voraussetzungen & Installation

### Voraussetzungen
- **QGIS 3.x** (getestet bis 3.44) oder **QGIS 4.x** (PyQt5- und PyQt6-kompatibel)
- Standardmäßig in QGIS enthaltene Python-Bibliotheken: `osgeo` (GDAL/OGR), `numpy`, `qgis.core`, `processing`
- *SciPy ist nicht erforderlich* (wird genutzt, falls vorhanden; ansonsten greift automatisch die integrierte NumPy-RLE-Engine)
- **Koordinatensystem:** Das Untersuchungsgebiet muss in einem **projizierten Koordinatensystem mit Einheit Meter** vorliegen (z. B. `EPSG:31287`, `EPSG:31256`, `EPSG:25832`). Eingangsdatensätze mit abweichendem KBS werden automatisch transformiert.

### Installation in QGIS
1. Datei `wildoekologisches_widerstandsmodell.py` herunterladen.
2. In QGIS das Bedienfeld **Verarbeitungswerkzeuge** (`Strg + Alt + T`) öffnen.
3. In der Werkzeugleiste auf das **Python-Symbol** (*Skripte*) klicken → **Skript zu Werkzeugkiste hinzufügen...** wählen und die `.py`-Datei selektieren.
4. Das Werkzeug steht anschließend unter **Skripte → Landschafts- & Wildtierökologie → Wildökologisches Widerstandsmodell (4 Eingangsdatensätze)** zur Verfügung.

---

## Verwendung

### Interaktiver Ablauf (2 Schritte)
1. **Schritt 1 (Hauptdialog):**
   - Die vier Eingangsdatensätze (*Waldgebiete/Gehölze*, *Siedlungskörper*, *Straßen*, *Sonstige Landbedeckung*) sowie das *Untersuchungsgebiet* und die *Rasterauflösung [m]* auswählen.
   - Das *Straßenkategorie-Feld* (optional) und das *Klassenfeld* der sonstigen Landbedeckung bestimmen.
   - Schwellenwerte (ha), Raumwirkungsdistanzen (m) sowie gewünschte Ausgabepfade definieren und auf **Starten** klicken.
2. **Schritt 2 (Zuweisungsfenster):**
   - Das Werkzeug liest alle eindeutigen (`distinct`) Werte aus der Straßen- und Landbedeckungsspalte inkl. Polygonanzahl aus.
   - **Straßenkategorien:** Kategorien mit Raumwirkung anhaken und jeweils **Beeinflussungsdistanz [m]** sowie **Widerstandswert** (`0.0–1.0` oder `NULL`) festlegen. Nicht angehakte Kategorien erhalten automatisch keine Raumwirkung und den Standard-Widerstand (`0.80`, individuell überschreibbar).
   - **Sonstige Landbedeckung:** Jeder LC-Klasse einen Widerstandswert (`0.0–1.0` oder `NULL`) zuweisen.
   - Optional über **„Parameter in Textdatei speichern...“** die gesamte Konfiguration sichern und mit **OK** die Berechnung starten.

### Neustart mit gespeicherter Parameterdatei
1. Werkzeug öffnen und unter **`0. Optional: Gespeicherte Parameter-Textdatei (.txt) beim Neustart einlesen`** eine zuvor gespeicherte `.txt`-Datei wählen.
2. Ausgabedatei festlegen und direkt auf **Starten** klicken – sämtliche Datenquellen, Schwellenwerte, Distanzen und Klassenzuweisungen werden automatisch geladen und im Schritt-2-Fenster zur Kontrolle vorbelegt.

### Batch- / Headless-Ausführung
Für automatisierte Läufe (z. B. Modellierer oder `qgis_process`) können Zuweisungen über die erweiterten Parameter `ROAD_MAPPING_JSON` und `LC_MAPPING_JSON` übergeben werden:

```json
// ROAD_MAPPING_JSON
{"A": {"dist": 100, "res": 1.0}, "B": {"dist": 50, "res": 1.0}, "FW": {"dist": 0, "res": 0.8}}

// LC_MAPPING_JSON
{"ACKERLAND": 0.4, "GRÜNLAND": 0.1, "ALMEN": 0.1, "SPEZIALKULTUREN": 0.5}
```

---

## Methodik & Berechnungsregeln

### Einzellayer & Raumwirkungsfunktionen

Jeder der vier Eingangsdatensätze wird auf Basis seiner Geometrie und Attributik in einen thematischen Einzellayer überführt. Zusammenhängende Wald- und Siedlungskomplexe werden vor der Größenklassifikation zu Patches aggregiert.

| Einzellayer | Kategorie / Größengruppe | Innenwert | Raumwirkung im Pufferbereich ($0 < d \le D_{\max}$) | Hintergrund |
| :--- | :--- | :---: | :--- | :---: |
| **1. Waldgebiete / Gehölze** | Kleinstwälder ($< 0{,}5\text{ ha}$) | `0.05` | Fixer Wert `0.05` innerhalb `25 m` Puffer | `0.0` (inaktiv) |
| | Waldflächen ($\ge 0{,}5\text{ ha}$), 3 Gruppen (Standard: `< 5 ha`, `5–25 ha`, `≥ 25 ha`) | `0.01` | **Positiv**, linear ansteigend von `0.01` (Waldgrenze) bis `1.00` bei $D_{\max}$ (Standard: `50 / 150 / 300 m`) | `0.0` (inaktiv) |
| **2. Siedlungskörper** | Kleinstsiedlungen ($\le 0{,}5\text{ ha}$) | `1.00` | Keine Raumwirkung | `0.0` (inaktiv) |
| | Siedlungen ($> 0{,}5\text{ ha}$), 3 Kategorien (Standard: `< 2 ha`, `2–25 ha`, `≥ 25 ha`) | `1.00` | **Negativ**, linear abnehmend von `1.00` (Grenze) bis `0.01` bei $D_{\max}$ (Standard: `100 / 300 / 600 m`) | `0.0` (inaktiv) |
| **3. Straßen** | Selektierte Kategorien | $R_{\text{Straße}}$ (Standard `1.00`) | **Negativ**, linear abnehmend von $R_{\text{Straße}}$ bis `0.01` bei $D_{\max}$ | `0.0` (inaktiv) |
| | Nicht selektierte Kategorien | $R_{\text{Straße}}$ (Standard `0.80`) | Keine Raumwirkung | `0.0` (inaktiv) |
| **4. Sonstige Landbedeckung** | Eindeutige (`distinct`) LC-Klassen | `0.00–1.00` oder `NULL` | Keine Raumwirkung | `0.0` (inaktiv) |

Für die distanzabhängigen Raumwirkungen gelten bei euklidischem Abstand $d$ zur Außengrenze:

$$R_{\text{Wald}}(d) = 0{,}01 + \frac{d}{D_{\max}} \cdot (1{,}00 - 0{,}01)$$

$$R_{\text{Störung}}(d) = R_{\text{Start}} - \frac{d}{D_{\max}} \cdot (R_{\text{Start}} - 0{,}01)$$

mit $R_{\text{Start}} = 1{,}00$ für Siedlungen und $R_{\text{Start}} = \max(0{,}01;\; R_{\text{Straße}})$ für selektierte Straßenkategorien. Bei Überlappungen innerhalb desselben Layers setzt sich beim Wald der niedrigere Widerstand ($\min$) und bei Siedlungen sowie Straßen der höhere Störungswiderstand ($\max$) durch.

<!-- PLATZHALTER ABBILDUNG 2: Hier die Grafik "Raumwirkungsfunktionen & Widerstandsprofile der Einzellayer" ablegen -->
![Raumwirkungsfunktionen und Widerstandsprofile der Einzellayer](docs/abb2_raumwirkungsfunktionen.jpg)
*Abbildung 2: Lineare Raumwirkungsfunktionen und Widerstandsprofile für Waldgebiete, Siedlungskörper und Straßenkategorien.*

---

### Overlay-Algorithmus & dynamische Mittelwertbildung

Um zu verhindern, dass inaktive Hintergrundflächen (`0.0`) den Gesamtwiderstand künstlich absenken, wird für jede Rasterzelle $(x, y)$ außerhalb der geschlossenen Wald-, Siedlungs- und Straßenflächen das **dynamische arithmetische Mittel** nur über die tatsächlich aktiven Layer $A(x,y)$ mit der Anzahl $n(x,y) = \vert{}A(x,y)\vert{} \in \{0,1,2,3,4\}$ berechnet:

$$R_{\text{Matrix}}(x,y) = \begin{cases} \dfrac{1}{n(x,y)} \displaystyle\sum_{i \in A(x,y)} R_i(x,y) & \text{für } n(x,y) > 0 \\ 0{,}50 & \text{für } n(x,y) = 0 \end{cases}$$

<!-- PLATZHALTER ABBILDUNG 3: Hier die Grafik "Überlagerungslogik & Dynamische Mittelwertbildung" ablegen -->
![Überlagerungslogik und dynamische Mittelwertbildung](docs/abb3_overlay_logik.jpg)
*Abbildung 3: Pixelweise Überlagerung der vier Einzellayer, Berechnung des dynamischen Mittelwerts bei 3 aktiven Layern sowie Sonderregeln und QML-Farbskala.*

Nach der additiven Verknüpfung werden die verbindlichen Innenwerte und Masken in folgender Priorität auf das Gesamtraster angewendet:

1. **Explizite `NULL`-Klassen** (aus Sonstiger Landbedeckung) → `NoData`
2. **Waldflächen ($\ge 0{,}5\text{ ha}$)** → `0.01`
3. **Straßenflächen** → kategorieeigener Widerstandswert $R_{\text{Straße}}$ (Standard `1.00` selektiert / `0.80` nicht selektiert)
4. **Siedlungskörper** (alle Größenklassen) → `1.00` (bzw. definierter Kleinstsiedlungs-Standardwert)
5. **Außerhalb des Untersuchungsgebiets** → `NoData` (`-9999.0`)

---

## Parameter-Dokumentation & Reproduzierbarkeit (.txt)

Alle Einstellungen werden in einer menschenlesbaren Textdatei gespeichert (UTF-8-Export; beim Import fehlertolerant gegenüber UTF-8, UTF-8-BOM und Windows-ANSI/cp1252).

<details>
<summary><strong>Beispiel einer generierten Parameter-Textdatei anzeigen</strong></summary>

```ini
# ==============================================================================
# WILDÖKOLOGISCHES WIDERSTANDSMODELL - PARAMETER-DOKUMENTATION
# ==============================================================================

[DATENSAETZE]
INPUT_FOREST = C:/Daten/wald.gpkg|layername=wald
INPUT_FOREST_NAME = wald
INPUT_SETTLEMENT = C:/Daten/siedlung.gpkg|layername=siedlung
INPUT_SETTLEMENT_NAME = siedlung
INPUT_ROADS = C:/Daten/strassen.gpkg|layername=strassen
INPUT_ROADS_NAME = strassen
ROAD_FIELD = EDGECAT
INPUT_OTHER_LC = C:/Daten/invekos.gpkg|layername=fnar
INPUT_OTHER_LC_NAME = fnar
LC_FIELD = FNAR_BEZEICHNUNG
STUDY_AREA = C:/Daten/untersuchungsgebiet.gpkg|layername=gebiet
STUDY_AREA_NAME = gebiet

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
# Format: Kategorie = Beeinflussungsdistanz [m] | Widerstandswert
A = 100.0 | 1.0
B = 50.0 | 1.0
L = 25.0 | 0.9
FW = 0.0 | 0.8
GW = 0.0 | 0.8

[SONSTIGE_LANDBEDECKUNG]
DEFAULT_OTHER_LC_VAL = 0.5

[LC_KLASSEN_ZUWEISUNG]
ACKERLAND = 0.4
ALMEN = 0.1
GRÜNLAND = 0.1
SPEZIALKULTUREN = 0.5
```

</details>

---

## Performance-Architektur

| Optimierung | Beschreibung |
| :--- | :--- |
| **Direkte C++-Rasterung (`OGR → GDAL`)** | OGR-Dateiquellen (`.gpkg`, `.shp`) im Ziel-KBS werden bei deaktiviertem Repair direkt über `gdal.RasterizeLayer` ohne Python-Feature-Schleife gerastert. |
| **SciPy-freie Patch-Bildung (`NumPy-RLE`)** | Ersetzt rechenintensives Vektor-Dissolve durch eine 8er-Nachbarschafts-Connected-Components-Analyse auf Basis von Run-Length-Encoding und Union-Find (optional weiterhin klassisches Vektor-Dissolve + `Repair geometries (Structure)` zuschaltbar). |
| **Zugeschnittene Proximity-Berechnung** | `gdal.ComputeProximity` läuft nur auf der minimalen Bounding-Box aktiver Pixel zzgl. Puffer (`MAXDIST`). Identische Straßen-Distanz-/Widerstands-Paare werden gruppiert. |
| **Kompakte RAM-Nutzung** | Masken, Überlagerungszähler und Innenbereich-Flags belegen jeweils `1 Byte/Pixel` (`uint8`); Zwischenlayer werden direkt in den Summen-Akkumulator überführt und freigegeben. |
| **Multi-Thread-GeoTIFF** | Ausgabe mit `COMPRESS=LZW`, `PREDICTOR=3`, `TILED=YES`, `NUM_THREADS=ALL_CPUS` und `BIGTIFF=IF_SAFER`. |

> **Hinweis zur Auflösung bei Kleinstwäldern:** Ist der Kleinstwald-Buffer (`25 m`) kleiner als die gewählte Rasterauflösung (z. B. `30 m`), erhalten im schnellen Raster-Modus die Kleinstwald-Pixel selbst den Wert `0.05`. Für eine exakte geometrische Pufferung unterhalb der Zellgröße entweder eine feinere Auflösung (z. B. `10 m`) wählen oder den Vektor-Modus aktivieren.

---

## Ausgaben & QML-Farbskala

- **Pflichtausgabe:** Gesamtergebnis des Widerstandsmodells als 32-Bit-Float GeoTIFF (`NoData = -9999.0`).
- **Optionale Einzellayer:** Separate GeoTIFFs für *Waldgebiete/Gehölze*, *Siedlungskörper*, *Straßen* und *Sonstige Landbedeckung* zur Qualitätskontrolle.
- **Automatischer QML-Stil:** Neben jedem ausgegebenen `.tif` wird bei aktivierter Option eine gleichnamige `.qml`-Datei erzeugt und beim Laden in QGIS direkt angewendet:

| Widerstandswert | Farbe (Hex) | Interpretation |
| :---: | :---: | :--- |
| **`0.01`** | `#1a9641` (Dunkelgrün) | Sehr geringer Widerstand (Wald / Gehölze) |
| **`0.05`** | `#38a852` (Grün) | Kleinstwald / `25 m`-Puffer |
| **`0.25`** | `#a6d96a` (Hellgrün) | Geringer Widerstand |
| **`0.50`** | `#ffffbf` (Gelb) | Mittlerer Widerstand / Standardwert |
| **`0.75`** | `#fdae61` (Orange) | Hoher Widerstand |
| **`1.00`** | `#d7191c` (Rot) | Maximaler Widerstand (Siedlung / Hauptstraße) |

---

## Repository-Struktur

```text
.
├── README.md
├── wildoekologisches_widerstandsmodell.py
└── docs/
    ├── abb1_gesamt_workflow.jpg
    ├── abb2_raumwirkungsfunktionen.jpg
    └── abb3_overlay_logik.jpg
```
