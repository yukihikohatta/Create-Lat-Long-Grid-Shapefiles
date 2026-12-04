# Degree Grid for ArcGIS Pro

## Add the button

Keep DegreeGrid.pyt in this folder permanently; the ribbon button references its location.

1. In ArcGIS Pro, open the Catalog pane. Right-click **Toolboxes > Add Toolbox** and select **DegreeGrid.pyt**.
2. Expand **Degree Grid** and open **Create Degree Grid** to run it immediately.
3. For a ribbon button, open **Project > Options > Customize the Ribbon**. Choose **All Geoprocessing Tools**, search for **Create Degree Grid**, select a custom group on your preferred tab (use **New Group**), and click **Add**, then **OK**.
4. Alternatively, add it through **Project > Options > Quick Access Toolbar > All Geoprocessing Tools**.

This is a Python toolbox tool exposed as a standard Pro geoprocessing button; no SDK installation or compiled add-in is required.

## Use

Activate a **2D map view**, zoom to the area you want, and click the button.

- **Output:** browse to an existing folder and supply `Grid.shp`, or browse inside an existing geodatabase and supply a feature class name such as `DegreeGrid`. Existing outputs are never overwritten.
- **Longitude spacing / Latitude spacing:** defaults are **1 / 1 degrees**. Enter **2 / 2**, **5 / 5**, etc. for larger cells, or choose different spacing for each axis. Values from 0.01 through 180 are accepted.
- **Geometry:** **Polygons** creates one feature per cell. **Lines** creates meridians and parallels without duplicated shared cell edges.
- **Clip to visible map extent:** checked by default; trims to the current camera extent, so edge cells may be smaller. Uncheck to keep complete degree cells covering the extent. For lines, unchecked includes the outside grid boundaries.

Click **Run**. Pro normally adds the output to the map through its standard geoprocessing output setting; if disabled, add the output with **Add Data**.

The current extent is read when execution starts. Outputs use **WGS 84 (EPSG:4326)** and align with Greenwich and the equator; the map displays them in its own coordinate system. Degree sizes are angular, so their ground dimensions vary by latitude. `GRID_ID` identifies each feature. Shapefile companion files must remain together.

The extent means the camera's rectangular envelope, not layer clipping or the exact rotated screen footprint. Projected extent edges are densified before conversion to WGS 84. The first available ArcGIS geographic transformation is used and reported. Layout views and 3D scenes are unsupported. Use extents narrower than 180 degrees that do not cross the antimeridian; zoom in if the tool rejects the extent. Requests exceeding 250,000 estimated features are rejected.

## Standalone app (DegreeGrid.exe)

`DegreeGrid.exe` is a standalone Windows app with the same grid rules. It does not need ArcGIS Pro or Python. Download it from this repository's **Releases** page. It is unsigned, so Windows SmartScreen may warn the first time you run it.

![Degree Grid app](app/screenshot.png)

- **Output shapefile:** a new `.shp` in an existing folder. It writes `.shp`, `.shx`, `.dbf`, `.prj` (WGS 84) and `.cpg`. Existing files are never overwritten. Geodatabase output is not available; to get one, run the ArcGIS Pro tool or import the shapefile.
- **Extent:** the app can't see an ArcGIS map, so enter West/South/East/North in decimal degrees. Use **Whole world**, or **From shapefile…** to copy the bounds of a shapefile stored in longitude/latitude. Extents can span up to the full 360°, but West must be less than East (no antimeridian crossing).
- **Spacing, Geometry, Clip:** these work like the toolbox parameters above. The same 250,000-feature limit applies. The preview shows the grid (red dashes mark the extent) and an estimated feature count.

Clipping uses the lon/lat rectangle you entered. The Pro tool instead clips to a projected map view's curved outline.

Source code is in `app/`: `grid_core.py` has the grid and shapefile logic, and `degree_grid_app.py` is the tkinter window. To rebuild, run `py -3.12 app\build_exe.py` with PyInstaller installed in that Python (not ArcGIS Pro's Python). The result is copied to `DegreeGrid.exe`.

## Verification

Run `verify_grid.py` with ArcGIS Pro's Python environment. Verified locally with Pro **3.7.3**, Basic license: toolbox import, shapefile and file-geodatabase creation, both geometry types, clipped and complete cells, 1-degree and 2-degree spacing, output coordinate system, and existing-output protection. Interactive ribbon installation and live-map execution have not been tested.

Esri documentation: [Add geoprocessing tools to the ribbon](https://pro.arcgis.com/en/pro-app/3.5/help/analysis/geoprocessing/basics/customize-arcgis-pro-with-geoprocessing-tools.htm), [MapView](https://pro.arcgis.com/en/pro-app/3.5/arcpy/mapping/mapview-class.htm), [Extent projection](https://pro.arcgis.com/en/pro-app/3.3/arcpy/classes/extent.htm).
