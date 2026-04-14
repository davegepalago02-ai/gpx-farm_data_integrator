# GPX Farm Data Integrator 🚜📊

![QGIS Plugin](https://img.shields.io/badge/QGIS-3.0%2B-green.svg)
![Python](https://img.shields.io/badge/Python-3.x-blue.svg)

**GPX Farm Data Integrator** is a powerful QGIS Processing Tool designed for the PCIC to automate the integration of field-collected GPX data with administrative CSV databases. It streamlines the workflow by batch-processing GPX files, converting tracks into closed polygons, and appending rich attribute data based on intelligent ID matching.

---

## ✨ Key Features

- **🚀 Automated Batch Import**: Process entire folders of PPI and DA GPX files in one click.
- **📐 Geometry Transformation**: Robust conversion of GPX tracks/routes into clean, valid polygons.
- **🔍 Smart ID Matching**: 
  - **PPI**: Automatically extracts IDs from filenames (e.g., `..._PARTID_...`) and matches with `FARMID` in the CSV.
  - **DA**: Uses the filename directly to match with `GEOREF ID` in the CSV.
- **🛠 Robust Parsing**: Intelligent scanning of GPX layers (tracks, routes, and nested sublayers) to ensure no data is missed, even with varied collection devices.
- **📊 Seamless Join**: Merges technical field data with farmer information from your master CSV file.

---

## 🛠 Installation

1. **GitHub Clone**:
   ```bash
   cd %USERPROFILE%\AppData\Roaming\QGIS\QGIS3\profiles\default\python\plugins
   git clone https://github.com/davegepalago02-ai/gpx-farm_data_integrator data_joiner
   ```
2. **Reload QGIS**: Restart QGIS or use the **Plugin Reloader** to activate.
3. **Open Processing Toolbox**: Find the tool under `Link GPX and Farm Data` > `GPX Farm Data Integrator`.

---

## 📖 Usage Guide

### 1. Prepare your Folders
Organize your GPX data into separate folders (e.g., one for PPI data and one for DA data).

### 2. Prepare your CSV
Ensure your master CSV contains the following columns for matching:
- `FARMID` (for matching PPI files)
- `GEOREF ID` (for matching DA files)

### 3. Run the Integrator
- **Select PPI GPX Folder**: (Optional) Folder containing PPI-style GPX files.
- **Select DA GPX Folder**: (Optional) Folder containing DA-style GPX files.
- **Select CSV Data File**: Your master database.
- **Run**: The tool will generate two polygon layers: `joined_PPI_polygons` and `joined_DA_polygons`.

---

## 📝 Metadata

- **Author**: Dave Gepalago
- **Email**: davegepalago@gmail.com
- **Minimum QGIS Version**: 3.0
- **Category**: Analysis / Agriculture

## ⚖️ License

This program is free software; you can redistribute it and/or modify it under the terms of the GNU General Public License as published by the Free Software Foundation.
