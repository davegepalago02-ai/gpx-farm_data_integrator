# -*- coding: utf-8 -*-
"""
GPX Farm Data Integrator  –  v1.4
Author  : Dave Gepalago
Updated : Claude (Anthropic)

Compatibility: QGIS 3.0 → 4.x  (Qt5 and Qt6)

Changes vs original:
  - QgsField uses QMetaType.Type.QString (required QGIS 3.38+/4.x)
    with QVariant.String fallback for older QGIS 3.x
  - QgsWkbTypes.LineGeometry / PolygonGeometry replaced with
    compat helpers (moved to Qgis.GeometryType in 4.x)
  - QgsProcessing.TypeVectorPolygon kept (still present in 4.x via alias)
  - QgsProcessingParameterFile.Folder kept (still present in 4.x)
  - Fixed: polygon ring not closed  → added close-ring logic
  - Fixed: wrong return key on early exit  (self.OUTPUT didn't exist)
  - Fixed: duplicate CSV-not-found block
  - Fixed: sublayer string parsing for both old (":") and new ("!!::!!") separators
  - Added: makeValid() auto-repair
  - Added: csv_matched field, skip-unmatched toggle, per-file log, summary
  - Added: flexible CSV header detection — matches FARMID / Farm ID / farm id /
           FARM_ID etc. and GEOREF ID / Georef Id / georef_id etc.
           case-insensitive, ignores spaces, underscores, hyphens
"""

__author__    = 'Dave Gepalago'
__date__      = '2026-04-14'
__copyright__ = '(C) 2026 by Dave Gepalago'
__revision__  = '$Format:%H$'

import os
import glob
import csv

from qgis.PyQt.QtCore import QCoreApplication
from qgis.PyQt.QtGui  import QIcon

from qgis.core import (
    QgsProcessing,
    QgsFeature,
    QgsGeometry,
    QgsField,
    QgsFields,
    QgsWkbTypes,
    QgsCoordinateReferenceSystem,
    QgsVectorLayer,
    QgsFeatureSink,
    QgsProcessingAlgorithm,
    QgsProcessingParameterFile,
    QgsProcessingParameterFeatureSink,
    QgsProcessingParameterBoolean,
    QgsProcessingException,
)

# ── 1. QgsField string type  (QVariant → QMetaType in QGIS 3.38 / 4.x) ──────
def _get_string_type():
    # QGIS 4.x / Qt6 path
    try:
        from PyQt6.QtCore import QMetaType
        return QMetaType.Type.QString
    except Exception:
        pass
    # QGIS 3.38–3.44 with Qt5
    try:
        from qgis.PyQt.QtCore import QMetaType
        return QMetaType.Type.QString
    except AttributeError:
        pass
    try:
        from qgis.PyQt.QtCore import QMetaType
        return QMetaType.QString
    except Exception:
        pass
    # QGIS < 3.38 fallback
    from qgis.PyQt.QtCore import QVariant
    return QVariant.String

_STRING_TYPE = _get_string_type()

def _str_field(name):
    """Create a string QgsField that works on any QGIS 3/4 version."""
    return QgsField(name, _STRING_TYPE)

# ── 2. Geometry type enum compat  (QgsWkbTypes → Qgis in 4.x) ───────────────
# QgsWkbTypes.LineGeometry / PolygonGeometry still exist as aliases in 4.x
# but we guard anyway.
try:
    _LINE_GEOM    = QgsWkbTypes.LineGeometry
    _POLYGON_GEOM = QgsWkbTypes.PolygonGeometry
    _UNKNOWN_GEOM = QgsWkbTypes.UnknownGeometry
    _POLYGON_WKB  = QgsWkbTypes.Polygon
except AttributeError:
    from qgis.core import Qgis
    _LINE_GEOM    = Qgis.GeometryType.Line
    _POLYGON_GEOM = Qgis.GeometryType.Polygon
    _UNKNOWN_GEOM = Qgis.GeometryType.Unknown
    _POLYGON_WKB  = Qgis.WkbType.Polygon

# ── 3. QgsProcessing source type compat ──────────────────────────────────────
try:
    _TYPE_VECTOR_POLYGON = QgsProcessing.TypeVectorPolygon
except AttributeError:
    from qgis.core import Qgis
    _TYPE_VECTOR_POLYGON = Qgis.ProcessingSourceType.VectorPolygon


class GPXAutomationAlgorithm(QgsProcessingAlgorithm):

    OUTPUT_PPI       = 'OUTPUT_PPI'
    OUTPUT_DA        = 'OUTPUT_DA'
    INPUT_PPI_FOLDER = 'INPUT_PPI_FOLDER'
    INPUT_DA_FOLDER  = 'INPUT_DA_FOLDER'
    INPUT_CSV        = 'INPUT_CSV'
    SKIP_UNMATCHED   = 'SKIP_UNMATCHED'

    # ── initAlgorithm ────────────────────────────────────────────────────────

    def initAlgorithm(self, config):

        self.addParameter(QgsProcessingParameterFile(
            self.INPUT_PPI_FOLDER,
            self.tr('Select PPI GPX Folder'),
            behavior=QgsProcessingParameterFile.Folder,
            optional=True,
        ))

        self.addParameter(QgsProcessingParameterFile(
            self.INPUT_DA_FOLDER,
            self.tr('Select DA GPX Folder'),
            behavior=QgsProcessingParameterFile.Folder,
            optional=True,
        ))

        self.addParameter(QgsProcessingParameterFile(
            self.INPUT_CSV,
            self.tr('Select CSV Data File'),
            extension='csv',
        ))

        self.addParameter(QgsProcessingParameterBoolean(
            self.SKIP_UNMATCHED,
            self.tr('Skip GPX files with no CSV match (uncheck to still save geometry)'),
            defaultValue=True,
            optional=True,
        ))

        self.addParameter(QgsProcessingParameterFeatureSink(
            self.OUTPUT_PPI,
            self.tr('joined_PPI_polygons'),
            _TYPE_VECTOR_POLYGON,
        ))

        self.addParameter(QgsProcessingParameterFeatureSink(
            self.OUTPUT_DA,
            self.tr('joined_DA_polygons'),
            _TYPE_VECTOR_POLYGON,
        ))

    # ── Helpers ──────────────────────────────────────────────────────────────

    def _load_csv(self, path, feedback):
        """Load CSV, trying common encodings. Returns (field_list, row_list)."""
        for enc in ('utf-8-sig', 'utf-8', 'cp1252', 'latin-1'):
            try:
                with open(path, 'r', encoding=enc) as fh:
                    reader = csv.DictReader(fh)
                    fields = list(reader.fieldnames or [])
                    rows   = list(reader)
                feedback.pushInfo(
                    f"CSV loaded (encoding={enc}): {len(rows)} rows, "
                    f"columns: {fields}"
                )
                return fields, rows
            except (UnicodeDecodeError, LookupError):
                continue
        raise QgsProcessingException(
            "Cannot read the CSV file. "
            "Try re-saving it in Excel as 'CSV UTF-8 (comma delimited)'."
        )

    @staticmethod
    def _normalize(text):
        """Lowercase and strip spaces, underscores, hyphens — used for fuzzy header matching."""
        import re
        return re.sub(r'[\s_\-]+', '', text).lower()

    @classmethod
    def _find_header(cls, fieldnames, *candidates):
        """
        Find the first CSV column whose normalized name matches any candidate.

        Candidates are the 'canonical' forms you expect, e.g. 'farmid', 'georefid'.
        Matching is case-insensitive and ignores spaces / underscores / hyphens, so:
          'FARMID', 'Farm ID', 'farm id', 'FARM_ID', 'Farm-ID'  → all match 'farmid'
          'GEOREF ID', 'Georef Id', 'georef_id', 'GeorefID'     → all match 'georefid'

        Returns the original column name (as it appears in the CSV) or None.
        """
        norm_candidates = {cls._normalize(c) for c in candidates}
        for col in (fieldnames or []):
            if cls._normalize(col) in norm_candidates:
                return col
        return None

    @staticmethod
    def _ppi_id_from_stem(stem):
        """
        Extract the PARTID token from a PPI filename stem.
        Pattern: <any>_<any>_<any>_PARTID[_<extra>...]
        Fallback: last non-empty underscore token, then the whole stem.
        """
        parts = [p.strip() for p in stem.split('_')]
        if len(parts) >= 4 and parts[3]:
            return parts[3]
        for p in reversed(parts):
            if p:
                return p
        return stem

    @staticmethod
    def _sublayer_name(sl_string):
        """
        Parse a QGIS sublayer descriptor string into just the layer name.
        Old format: "index:name:featureCount:geomType"
        New format: "index!!::!!name!!::!!featureCount!!::!!geomType!!::!!..."
        """
        sep = '!!::!!' if '!!::!!' in sl_string else ':'
        parts = sl_string.split(sep)
        return parts[1].strip() if len(parts) >= 2 else ''

    def _find_line_layer(self, gpx_path, label, feedback):
        """
        Load the best available line layer from a GPX file.
        Tries named layers first, then scans sublayers.
        Returns a QgsVectorLayer or None.
        """
        # Pass 1 – well-known GPX layer names that hold track geometry
        for lname in ('tracks', 'routes'):
            lyr = QgsVectorLayer(f"{gpx_path}|layername={lname}", label, "ogr")
            if lyr.isValid() and lyr.featureCount() > 0:
                gt = lyr.geometryType()
                if gt in (_LINE_GEOM, _UNKNOWN_GEOM):
                    feedback.pushInfo(f"  OK layer='{lname}' ({lyr.featureCount()} features)")
                    return lyr

        # Pass 2 – scan sublayers for any line geometry
        base = QgsVectorLayer(gpx_path, label, "ogr")
        if base.isValid():
            for sl in base.dataProvider().subLayers():
                name = self._sublayer_name(sl)
                if not name:
                    continue
                lyr = QgsVectorLayer(f"{gpx_path}|layername={name}", label, "ogr")
                if lyr.isValid() and lyr.featureCount() > 0:
                    if lyr.geometryType() == _LINE_GEOM:
                        feedback.pushInfo(f"  OK sublayer='{name}' (line scan)")
                        return lyr

        # Pass 3 – absolute fallback: first sublayer with features at all
        base = QgsVectorLayer(gpx_path, label, "ogr")
        if base.isValid():
            for sl in base.dataProvider().subLayers():
                name = self._sublayer_name(sl)
                if not name:
                    continue
                lyr = QgsVectorLayer(f"{gpx_path}|layername={name}", label, "ogr")
                if lyr.isValid() and lyr.featureCount() > 0:
                    feedback.pushInfo(f"  OK sublayer='{name}' (fallback)")
                    return lyr

        feedback.pushWarning(f"  SKIP – no usable layer found in {label}")
        return None

    @staticmethod
    def _to_polygon(geom):
        """
        Convert a line or multiline geometry into a closed polygon.
        Returns a QgsGeometry or None if conversion fails.
        """
        if geom is None or geom.isNull():
            return None

        pts = []
        if geom.isMultipart():
            for part in geom.asMultiPolyline():
                pts.extend(part)
        else:
            pts = geom.asPolyline()

        if not pts:
            return None

        # Ensure the ring is closed
        if pts[0] != pts[-1]:
            pts.append(pts[0])

        # Need at least 3 unique vertices + closing point = 4
        if len(pts) < 4:
            return None

        poly = QgsGeometry.fromPolygonXY([pts])
        if poly.isNull() or poly.isEmpty():
            return None

        # Auto-fix minor self-intersections etc.
        if not poly.isGeosValid():
            poly = poly.makeValid()

        return poly if not poly.isNull() and not poly.isEmpty() else None

    # ── processAlgorithm ─────────────────────────────────────────────────────

    def processAlgorithm(self, parameters, context, feedback):

        ppi_folder     = self.parameterAsFile(parameters, self.INPUT_PPI_FOLDER, context)
        da_folder      = self.parameterAsFile(parameters, self.INPUT_DA_FOLDER,  context)
        csv_path       = self.parameterAsFile(parameters, self.INPUT_CSV,        context)
        skip_unmatched = self.parameterAsBool(parameters, self.SKIP_UNMATCHED,   context)

        # ── Validate ─────────────────────────────────────────────────────────
        if not csv_path or not os.path.exists(csv_path):
            raise QgsProcessingException(
                "CSV file not found. Please browse to a valid .csv file."
            )

        has_ppi = bool(ppi_folder and os.path.isdir(ppi_folder))
        has_da  = bool(da_folder  and os.path.isdir(da_folder))
        if not has_ppi and not has_da:
            raise QgsProcessingException(
                "No valid GPX folder selected. "
                "Please select at least one PPI or DA folder."
            )

        # ── Load CSV ─────────────────────────────────────────────────────────
        csv_fields, rows = self._load_csv(csv_path, feedback)

        # Flexible header detection — case-insensitive, ignores spaces/underscores/hyphens.
        # Accepts any reasonable spelling of "Farm ID" and "Georef ID".
        farmid_col   = self._find_header(csv_fields,
                           'farmid', 'farm id', 'farm_id', 'farm-id',
                           'farmerid', 'farmer id')
        georefid_col = self._find_header(csv_fields,
                           'georefid', 'georef id', 'georef_id', 'georef-id',
                           'georeferenceid', 'georef')

        if farmid_col:
            feedback.pushInfo(f"PPI key column detected: '{farmid_col}'")
        else:
            feedback.pushWarning(
                "Could not find a FARMID column in the CSV. "
                "Expected a column named something like: FARMID, Farm ID, farm_id. "
                "PPI matching will be skipped."
            )

        if georefid_col:
            feedback.pushInfo(f"DA key column detected:  '{georefid_col}'")
        else:
            feedback.pushWarning(
                "Could not find a GEOREF ID column in the CSV. "
                "Expected a column named something like: GEOREF ID, georef_id, GeorefID. "
                "DA matching will be skipped."
            )

        ppi_lookup, da_lookup = {}, {}
        for row in rows:
            if farmid_col:
                farm_id = row.get(farmid_col, '').strip()
                if farm_id:
                    ppi_lookup[farm_id] = row
            if georefid_col:
                georef_id = row.get(georefid_col, '').strip()
                if georef_id:
                    da_lookup[georef_id] = row

        feedback.pushInfo(
            f"Lookups ready — PPI ({farmid_col or 'not found'}): {len(ppi_lookup)} | "
            f"DA ({georefid_col or 'not found'}): {len(da_lookup)}"
        )

        # ── Build output field schema ─────────────────────────────────────────
        out_fields = QgsFields()
        for fname in ('file_name', 'source_type', 'parsed_id', 'csv_matched'):
            out_fields.append(_str_field(fname))
        for fname in csv_fields:
            out_fields.append(_str_field(fname))

        crs = QgsCoordinateReferenceSystem('EPSG:4326')

        (ppi_sink, ppi_id) = self.parameterAsSink(
            parameters, self.OUTPUT_PPI, context,
            out_fields, _POLYGON_WKB, crs,
        )
        (da_sink, da_id) = self.parameterAsSink(
            parameters, self.OUTPUT_DA, context,
            out_fields, _POLYGON_WKB, crs,
        )
        if ppi_sink is None or da_sink is None:
            raise QgsProcessingException(
                "Could not create output layers. "
                "Check your output path settings."
            )

        # ── Gather GPX files ─────────────────────────────────────────────────
        tasks = []
        if has_ppi:
            files = sorted(glob.glob(os.path.join(ppi_folder, '*.gpx')))
            tasks += [(f, 'PPI') for f in files]
            feedback.pushInfo(f"PPI folder: {len(files)} GPX file(s)")
        if has_da:
            files = sorted(glob.glob(os.path.join(da_folder, '*.gpx')))
            tasks += [(f, 'DA') for f in files]
            feedback.pushInfo(f"DA folder:  {len(files)} GPX file(s)")

        if not tasks:
            feedback.pushWarning("No .gpx files found in the selected folder(s).")
            return {self.OUTPUT_PPI: ppi_id, self.OUTPUT_DA: da_id}

        step = 100.0 / len(tasks)

        # ── Process each GPX ─────────────────────────────────────────────────
        n_written = n_no_match = n_no_geom = 0

        for i, (gpx_path, src) in enumerate(tasks):
            if feedback.isCanceled():
                break

            fname = os.path.basename(gpx_path)
            stem  = os.path.splitext(fname)[0]
            feedback.pushInfo(f"\n[{src}] {fname}")

            # ID extraction
            if src == 'PPI':
                pid      = self._ppi_id_from_stem(stem)
                csv_row  = ppi_lookup.get(pid)
            else:
                pid      = stem.strip()
                csv_row  = da_lookup.get(pid)

            if csv_row:
                feedback.pushInfo(f"  CSV match for '{pid}'")
            else:
                feedback.pushWarning(f"  No CSV match for ID '{pid}'")
                if skip_unmatched:
                    n_no_match += 1
                    feedback.setProgress(int(i * step))
                    continue

            # Load GPX
            layer = self._find_line_layer(gpx_path, fname, feedback)
            if layer is None:
                n_no_geom += 1
                feedback.setProgress(int(i * step))
                continue

            sink  = ppi_sink if src == 'PPI' else da_sink
            count = 0

            for feat in layer.getFeatures():
                poly = self._to_polygon(feat.geometry())
                if poly is None:
                    feedback.pushWarning("  Skipped one feature — could not convert to polygon")
                    continue

                out_feat = QgsFeature(out_fields)
                out_feat.setGeometry(poly)
                out_feat.setAttribute('file_name',   fname)
                out_feat.setAttribute('source_type', src)
                out_feat.setAttribute('parsed_id',   pid)
                out_feat.setAttribute('csv_matched', 'yes' if csv_row else 'no')
                for fn in csv_fields:
                    out_feat.setAttribute(fn, csv_row.get(fn, '') if csv_row else '')

                sink.addFeature(out_feat, QgsFeatureSink.FastInsert)
                count += 1

            feedback.pushInfo(f"  {count} polygon(s) written")
            n_written += count
            feedback.setProgress(int(i * step))

        # ── Summary ──────────────────────────────────────────────────────────
        feedback.pushInfo('')
        feedback.pushInfo('=' * 45)
        feedback.pushInfo(f'  Polygons written      : {n_written}')
        feedback.pushInfo(f'  Skipped (no CSV match): {n_no_match}')
        feedback.pushInfo(f'  Skipped (no geometry) : {n_no_geom}')
        feedback.pushInfo('=' * 45)

        return {self.OUTPUT_PPI: ppi_id, self.OUTPUT_DA: da_id}

    # ── Metadata ─────────────────────────────────────────────────────────────

    def icon(self):
        return QIcon(os.path.join(os.path.dirname(__file__), 'icon.png'))

    def name(self):
        return 'gpx_farm_data_integrator'

    def displayName(self):
        return self.tr('GPX Farm Data Integrator')

    def group(self):
        return self.tr('Link GPX and Farm Data')

    def groupId(self):
        return 'link_gpx_and_farm_data'

    def shortHelpString(self):
        return self.tr(
            'Converts GPX tracks to farm polygons and joins CSV attributes.\n\n'
            'PPI filename pattern:\n'
            '  anything_anything_anything_PARTID[_extra].gpx\n'
            '  → matched against FARMID column in CSV\n\n'
            'DA filename pattern:\n'
            '  GEOREF_ID.gpx\n'
            '  → matched against "GEOREF ID" column in CSV\n\n'
            'Check the Processing Log for per-file results.\n'
            'Compatible with QGIS 3.0 – 4.x.'
        )

    def tr(self, string):
        return QCoreApplication.translate('Processing', string)

    def createInstance(self):
        return GPXAutomationAlgorithm()
