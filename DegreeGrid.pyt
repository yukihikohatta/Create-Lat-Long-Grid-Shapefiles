"""ArcGIS Pro degree grid tool. No third-party dependencies."""
import math
import os
import arcpy


class Toolbox:
    def __init__(self):
        self.label = "Degree Grid"
        self.alias = "degreegrid"
        self.tools = [CreateDegreeGrid]


class CreateDegreeGrid:
    def __init__(self):
        self.label = "Create Degree Grid"
        self.description = "Create longitude/latitude lines or cells over the current 2D map extent."
        self.canRunInBackground = False

    def getParameterInfo(self):
        specs = [
            ("Output feature class (.shp or geodatabase feature class)", "output", "DEFeatureClass", "Output"),
            ("Longitude spacing (degrees)", "longitude_spacing", "GPDouble", "Input"),
            ("Latitude spacing (degrees)", "latitude_spacing", "GPDouble", "Input"),
            ("Geometry", "geometry", "GPString", "Input"),
            ("Clip to visible map extent (partial cells at edges)", "clip", "GPBoolean", "Input"),
        ]
        p = [arcpy.Parameter(displayName=a, name=b, datatype=c,
                             parameterType="Required", direction=d) for a, b, c, d in specs]
        p[1].value = p[2].value = 1
        for item in p[1:3]:
            item.filter.type = "Range"
            item.filter.list = [0.01, 180]
        p[3].filter.type = "ValueList"
        p[3].filter.list = ["Polygons", "Lines"]
        p[3].value = "Polygons"
        p[4].value = True
        return p

    def isLicensed(self):
        return True

    def execute(self, parameters, messages):
        project = arcpy.mp.ArcGISProject("CURRENT")
        view = project.activeView
        active_map = project.activeMap
        # MapView is returned by activeView but is not exported as arcpy.mp.MapView.
        # Layout/Report objects do not expose a view camera.
        if (view is None or not hasattr(view, "camera") or
                active_map is None or active_map.mapType != "MAP"):
            raise ValueError("Activate a 2D map view before running this tool (not a layout or scene).")
        extent = view.camera.getExtent()
        sr = active_map.spatialReference
        if not sr or sr.name == "Unknown":
            raise ValueError("The map needs a defined coordinate system.")
        # Densify the display rectangle before projecting to retain curved edges.
        coords = [(extent.XMin, extent.YMin), (extent.XMax, extent.YMin),
                  (extent.XMax, extent.YMax), (extent.XMin, extent.YMax),
                  (extent.XMin, extent.YMin)]
        boundary = arcpy.Polygon(arcpy.Array([arcpy.Point(*xy) for xy in coords]), sr)
        boundary = boundary.densify("DISTANCE", max(extent.width, extent.height) / 256, 0)
        wgs = arcpy.SpatialReference(4326)
        transforms = arcpy.ListTransformations(sr, wgs, extent)
        transform = transforms[0] if transforms else None
        if transform:
            messages.addMessage("Geographic transformation: " + transform)
        boundary = boundary.projectAs(wgs, transform) if transform else boundary.projectAs(wgs)
        count = create_grid(parameters[0].valueAsText, boundary,
                            float(parameters[1].value), float(parameters[2].value),
                            parameters[3].valueAsText, bool(parameters[4].value))
        messages.addMessage("Created {:,} {} in WGS 84.".format(count, parameters[3].valueAsText.lower()))


def create_grid(output, boundary, dx=1, dy=1, geometry="Polygons", clip=True):
    """Create grid aligned to Greenwich/equator; boundary must be WGS 84."""
    if not (math.isfinite(dx) and math.isfinite(dy) and 0.01 <= dx <= 180 and 0.01 <= dy <= 180):
        raise ValueError("Spacing must be between 0.01 and 180 degrees.")
    if geometry not in ("Polygons", "Lines"):
        raise ValueError("Choose Lines or Polygons.")
    if arcpy.Exists(output):
        raise ValueError("Output already exists. Choose a new name; existing data is never overwritten.")
    parent, name = os.path.split(output)
    if not arcpy.Exists(parent):
        raise ValueError("Choose an existing folder or geodatabase.")
    desc = arcpy.Describe(parent)
    if getattr(desc, "workspaceType", None) == "FileSystem":
        if not name.lower().endswith(".shp"):
            raise ValueError("Folder outputs must end with .shp.")
    elif name.lower().endswith(".shp"):
        raise ValueError("Do not use .shp for a geodatabase feature class.")
    e = boundary.extent
    if not all(math.isfinite(v) for v in (e.XMin, e.XMax, e.YMin, e.YMax)) or e.width <= 0 or e.height <= 0:
        raise ValueError("The map extent could not be converted to longitude/latitude.")
    if e.width > 180 or e.XMin < -180.000001 or e.XMax > 180.000001:
        raise ValueError("Use a map extent narrower than 180 degrees that does not cross the antimeridian.")
    xmin, xmax = max(-180, e.XMin), min(180, e.XMax)
    ymin, ymax = max(-90, e.YMin), min(90, e.YMax)
    ix0, ix1 = math.floor(xmin / dx + 1e-10), math.ceil(xmax / dx - 1e-10)
    iy0, iy1 = math.floor(ymin / dy + 1e-10), math.ceil(ymax / dy - 1e-10)
    estimate = (ix1 - ix0) * (iy1 - iy0) if geometry == "Polygons" else ix1 - ix0 + iy1 - iy0 + 2
    if estimate > 250000:
        raise ValueError("More than 250,000 features requested. Increase spacing or zoom in.")
    sr = arcpy.SpatialReference(4326)
    polygon = geometry == "Polygons"
    count = 0
    created = False
    try:
        with arcpy.EnvManager(outputCoordinateSystem=sr, extent=None, overwriteOutput=False):
            arcpy.management.CreateFeatureclass(parent, name, "POLYGON" if polygon else "POLYLINE", spatial_reference=sr)
            created = True
            arcpy.management.AddField(output, "GRID_ID", "LONG")
            with arcpy.da.InsertCursor(output, ["SHAPE@", "GRID_ID"]) as cursor:
                def insert(points):
                    nonlocal count
                    if arcpy.env.isCancelled:
                        raise RuntimeError("Grid creation canceled.")
                    shape = (arcpy.Polygon if polygon else arcpy.Polyline)(arcpy.Array([arcpy.Point(*p) for p in points]), sr)
                    if clip:
                        shape = shape.intersect(boundary, 4 if polygon else 2)
                    if shape.pointCount and (shape.area > 0 if polygon else shape.length > 0):
                        count += 1
                        cursor.insertRow([shape, count])
                if polygon:
                    for i in range(ix0, ix1):
                        for j in range(iy0, iy1):
                            x0, x1 = max(-180, i*dx), min(180, (i+1)*dx)
                            y0, y1 = max(-90, j*dy), min(90, (j+1)*dy)
                            insert([(x0,y0), (x1,y0), (x1,y1), (x0,y1), (x0,y0)])
                else:
                    for i in range(ix0, ix1+1):
                        x = max(-180, min(180, i*dx))
                        insert([(x, max(-90, iy0*dy)), (x, min(90, iy1*dy))])
                    for j in range(iy0, iy1+1):
                        y = max(-90, min(90, j*dy))
                        insert([(max(-180, ix0*dx), y), (min(180, ix1*dx), y)])
    except Exception:
        if created and arcpy.Exists(output):
            arcpy.management.Delete(output)
        raise
    return count
