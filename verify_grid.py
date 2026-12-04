"""Integration checks using installed ArcGIS Pro ArcPy; outputs use a temporary folder."""
import importlib.machinery
import os
import tempfile
from types import SimpleNamespace
from unittest.mock import patch
import arcpy

tool = importlib.machinery.SourceFileLoader("degree_grid", os.path.join(os.path.dirname(__file__), "DegreeGrid.pyt")).load_module()
with tempfile.TemporaryDirectory(prefix="degree_grid_") as folder:
    gdb = arcpy.management.CreateFileGDB(folder, "checks.gdb").getOutput(0)
    sr = arcpy.SpatialReference(4326)
    boundary = arcpy.Extent(-104.5, 39.25, -102.25, 41.5, spatial_reference=sr).polygon
    for geometry in ("Polygons", "Lines"):
        for clip in (True, False):
            for workspace, suffix in ((folder, ".shp"), (gdb, "")):
                output = os.path.join(workspace, geometry + str(clip) + suffix)
                count = tool.create_grid(output, boundary, geometry=geometry, clip=clip)
                assert count == (9 if geometry == "Polygons" else 4 if clip else 8), (geometry, clip, count)
                assert arcpy.Describe(output).spatialReference.factoryCode == 4326
                if clip:
                    for (shape,) in arcpy.da.SearchCursor(output, ["SHAPE@"]):
                        assert shape.difference(boundary).pointCount == 0
                try:
                    tool.create_grid(output, boundary)
                    raise AssertionError("Existing output was accepted")
                except ValueError:
                    pass
    output = os.path.join(gdb, "two_degree")
    assert tool.create_grid(output, boundary, 2, 2, clip=False) == 4
    for (shape,) in arcpy.da.SearchCursor(output, ["SHAPE@"]):
        assert abs(shape.extent.width - 2) < 1e-8
        assert abs(shape.extent.height - 2) < 1e-8
    toolbox = arcpy.ImportToolbox(os.path.join(os.path.dirname(__file__), "DegreeGrid.pyt"))
    assert len(tool.CreateDegreeGrid().getParameterInfo()) == 5
    # Exercise execute with a simulated active view and real ArcPy geometry/output.
    extent = boundary.extent
    project = SimpleNamespace(activeView=SimpleNamespace(camera=SimpleNamespace(getExtent=lambda: extent)),
                              activeMap=SimpleNamespace(mapType="MAP", spatialReference=sr))
    parameters = tool.CreateDegreeGrid().getParameterInfo()
    parameters[0].value = os.path.join(gdb, "execute_check")
    with patch.object(arcpy.mp, "ArcGISProject", return_value=project):
        tool.CreateDegreeGrid().execute(parameters, SimpleNamespace(addMessage=print))
    assert int(arcpy.management.GetCount(parameters[0].valueAsText)[0]) == 9
    for view, map_type in ((None, "MAP"), (SimpleNamespace(), "MAP"), (project.activeView, "SCENE")):
        invalid = SimpleNamespace(activeView=view, activeMap=SimpleNamespace(mapType=map_type))
        with patch.object(arcpy.mp, "ArcGISProject", return_value=invalid):
            try:
                tool.CreateDegreeGrid().execute(parameters, SimpleNamespace(addMessage=print))
                raise AssertionError("Unsupported active view was accepted")
            except ValueError as error:
                assert "2D map" in str(error)
    print("PASS: toolbox import, spacing, both geometries, clipping, shapefile/geodatabase, WGS84, overwrite protection")
    arcpy.management.ClearWorkspaceCache()
