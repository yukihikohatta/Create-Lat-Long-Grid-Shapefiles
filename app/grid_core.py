"""Degree grid generation and shapefile writing with no third-party dependencies.

Mirrors the grid rules of DegreeGrid.pyt (Greenwich/equator alignment, WGS 84,
GRID_ID field, 250,000 feature limit, never overwrite) but takes the extent as
longitude/latitude bounds instead of reading an ArcGIS Pro map view.
"""
import math
import os
import struct
from datetime import date

MAX_FEATURES = 250000
SHAPEFILE_PARTS = (".shp", ".shx", ".dbf", ".prj", ".cpg")
WGS84_PRJ = ('GEOGCS["GCS_WGS_1984",DATUM["D_WGS_1984",SPHEROID["WGS_1984",6378137.0,298.257223563]],'
             'PRIMEM["Greenwich",0.0],UNIT["Degree",0.0174532925199433]]')


def _clean(v):
    """Remove float noise such as 0.30000000000000004."""
    v = round(v, 10)
    return 0.0 if v == 0 else v


def validate(west, south, east, north, dx, dy, geometry):
    for name, v in (("West", west), ("South", south), ("East", east), ("North", north),
                    ("Longitude spacing", dx), ("Latitude spacing", dy)):
        if not math.isfinite(v):
            raise ValueError(name + " must be a number.")
    if not (0.01 <= dx <= 180 and 0.01 <= dy <= 180):
        raise ValueError("Spacing must be between 0.01 and 180 degrees.")
    if geometry not in ("Polygons", "Lines"):
        raise ValueError("Choose Lines or Polygons.")
    if not (-180 <= west <= 180 and -180 <= east <= 180):
        raise ValueError("Longitudes must be between -180 and 180.")
    if not (-90 <= south <= 90 and -90 <= north <= 90):
        raise ValueError("Latitudes must be between -90 and 90.")
    if west >= east:
        raise ValueError("West must be less than East (extents crossing the antimeridian are not supported).")
    if south >= north:
        raise ValueError("South must be less than North.")


def grid_indices(west, south, east, north, dx, dy):
    ix0, ix1 = math.floor(west / dx + 1e-10), math.ceil(east / dx - 1e-10)
    iy0, iy1 = math.floor(south / dy + 1e-10), math.ceil(north / dy - 1e-10)
    return ix0, ix1, iy0, iy1


def estimate_count(west, south, east, north, dx, dy, geometry):
    ix0, ix1, iy0, iy1 = grid_indices(west, south, east, north, dx, dy)
    if geometry == "Polygons":
        return (ix1 - ix0) * (iy1 - iy0)
    return ix1 - ix0 + iy1 - iy0 + 2


def generate(west, south, east, north, dx=1.0, dy=1.0, geometry="Polygons", clip=True):
    """Yield features as lists of (lon, lat) points.

    Polygons are closed clockwise rings (shapefile outer-ring order);
    lines are two-point segments.
    """
    validate(west, south, east, north, dx, dy, geometry)
    ix0, ix1, iy0, iy1 = grid_indices(west, south, east, north, dx, dy)
    if clip:
        bx0, bx1, by0, by1 = west, east, south, north
    else:
        bx0, bx1, by0, by1 = -180.0, 180.0, -90.0, 90.0

    if geometry == "Polygons":
        for i in range(ix0, ix1):
            x0 = max(bx0, -180.0, _clean(i * dx))
            x1 = min(bx1, 180.0, _clean((i + 1) * dx))
            if x1 <= x0:
                continue
            for j in range(iy0, iy1):
                y0 = max(by0, -90.0, _clean(j * dy))
                y1 = min(by1, 90.0, _clean((j + 1) * dy))
                if y1 <= y0:
                    continue
                yield [(x0, y0), (x0, y1), (x1, y1), (x1, y0), (x0, y0)]
    else:
        lo_y = max(by0, -90.0, _clean(iy0 * dy))
        hi_y = min(by1, 90.0, _clean(iy1 * dy))
        lo_x = max(bx0, -180.0, _clean(ix0 * dx))
        hi_x = min(bx1, 180.0, _clean(ix1 * dx))
        for i in range(ix0, ix1 + 1):
            x = max(-180.0, min(180.0, _clean(i * dx)))
            if bx0 <= x <= bx1 and hi_y > lo_y:
                yield [(x, lo_y), (x, hi_y)]
        for j in range(iy0, iy1 + 1):
            y = max(-90.0, min(90.0, _clean(j * dy)))
            if by0 <= y <= by1 and hi_x > lo_x:
                yield [(lo_x, y), (hi_x, y)]


def shapefile_paths(output):
    base, ext = os.path.splitext(output)
    if ext.lower() != ".shp":
        raise ValueError("The output must be a .shp file.")
    return {part: base + part for part in SHAPEFILE_PARTS}


def check_output(output):
    if not output:
        raise ValueError("Choose an output shapefile.")
    paths = shapefile_paths(output)
    parent = os.path.dirname(os.path.abspath(output))
    if not os.path.isdir(parent):
        raise ValueError("Choose an existing folder.")
    existing = [p for p in paths.values() if os.path.exists(p)]
    if existing:
        raise ValueError("Output already exists ({}). Choose a new name; existing data is never overwritten."
                         .format(os.path.basename(existing[0])))
    return paths


def _header(shape_type, length_bytes, bbox):
    return (struct.pack(">7i", 9994, 0, 0, 0, 0, 0, length_bytes // 2)
            + struct.pack("<2i", 1000, shape_type)
            + struct.pack("<8d", bbox[0], bbox[1], bbox[2], bbox[3], 0, 0, 0, 0))


def create_grid(output, west, south, east, north, dx=1.0, dy=1.0, geometry="Polygons", clip=True,
                progress=None, cancelled=None):
    """Write the grid to a new shapefile and return the feature count."""
    validate(west, south, east, north, dx, dy, geometry)
    paths = check_output(output)
    estimate = estimate_count(west, south, east, north, dx, dy, geometry)
    if estimate > MAX_FEATURES:
        raise ValueError("More than {:,} features requested ({:,}). Increase spacing or reduce the extent."
                         .format(MAX_FEATURES, estimate))

    shape_type = 5 if geometry == "Polygons" else 3
    created = []
    try:
        shp = open(paths[".shp"], "xb"); created.append(paths[".shp"])
        shx = open(paths[".shx"], "xb"); created.append(paths[".shx"])
        dbf = open(paths[".dbf"], "xb"); created.append(paths[".dbf"])
        with shp, shx, dbf:
            blank = _header(shape_type, 100, (0, 0, 0, 0))
            shp.write(blank)
            shx.write(blank)
            # DBF header: one numeric field GRID_ID (10,0); record count patched at the end.
            today = date.today()
            dbf.write(struct.pack("<4BIHH20x", 3, today.year - 1900, today.month, today.day, 0, 65, 11))
            dbf.write(struct.pack("<11sc4xBB14x", b"GRID_ID", b"N", 10, 0))
            dbf.write(b"\r")

            count = 0
            offset = 100
            fx0 = fy0 = math.inf
            fx1 = fy1 = -math.inf
            for points in generate(west, south, east, north, dx, dy, geometry, clip):
                if cancelled and count % 2000 == 0 and cancelled():
                    raise RuntimeError("Grid creation canceled.")
                count += 1
                xs = [p[0] for p in points]
                ys = [p[1] for p in points]
                box = (min(xs), min(ys), max(xs), max(ys))
                fx0, fy0 = min(fx0, box[0]), min(fy0, box[1])
                fx1, fy1 = max(fx1, box[2]), max(fy1, box[3])
                content = (struct.pack("<i4d2ii", shape_type, *box, 1, len(points), 0)
                           + b"".join(struct.pack("<2d", x, y) for x, y in points))
                shp.write(struct.pack(">2i", count, len(content) // 2) + content)
                shx.write(struct.pack(">2i", offset // 2, len(content) // 2))
                offset += 8 + len(content)
                dbf.write(b" " + str(count).rjust(10).encode("ascii"))
                if progress and count % 2000 == 0:
                    progress(count, estimate)

            if count == 0:
                raise ValueError("The extent contains no grid features. Enlarge the extent or reduce spacing.")
            dbf.write(b"\x1a")
            bbox = (fx0, fy0, fx1, fy1)
            shp.seek(0)
            shp.write(_header(shape_type, offset, bbox))
            shx.seek(0)
            shx.write(_header(shape_type, 100 + 8 * count, bbox))
            dbf.seek(4)
            dbf.write(struct.pack("<I", count))

        for part, text in ((".prj", WGS84_PRJ), (".cpg", "UTF-8")):
            with open(paths[part], "x", encoding="ascii") as f:
                created.append(paths[part])
                f.write(text)
    except BaseException:
        for p in created:
            try:
                os.remove(p)
            except OSError:
                pass
        raise
    if progress:
        progress(count, estimate)
    return count


def read_shapefile_extent(path):
    """Return (west, south, east, north) from a shapefile header if it is in geographic coordinates."""
    base, ext = os.path.splitext(path)
    if ext.lower() != ".shp":
        raise ValueError("Choose a .shp file.")
    with open(path, "rb") as f:
        header = f.read(100)
    if len(header) < 100 or struct.unpack(">i", header[:4])[0] != 9994:
        raise ValueError("This is not a valid shapefile.")
    xmin, ymin, xmax, ymax = struct.unpack("<4d", header[36:68])
    prj = base + ".prj"
    if os.path.exists(prj):
        with open(prj, encoding="utf-8", errors="replace") as f:
            wkt = f.read().strip().upper()
        if not wkt.startswith("GEOGCS"):
            raise ValueError("This shapefile uses a projected coordinate system. "
                             "Use one in geographic coordinates (longitude/latitude), or enter the extent manually.")
    if not (-180.000001 <= xmin <= xmax <= 180.000001 and -90.000001 <= ymin <= ymax <= 90.000001):
        raise ValueError("The shapefile's extent is not in longitude/latitude degrees.")
    return max(-180.0, xmin), max(-90.0, ymin), min(180.0, xmax), min(90.0, ymax)
