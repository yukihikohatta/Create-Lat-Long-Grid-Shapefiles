"""Build DegreeGrid.exe with PyInstaller.

Usage (any Python 3.8+ with tkinter and PyInstaller installed; not ArcGIS Pro's Python):
    py -3.12 build_exe.py
The finished exe is copied to the DegreeGrid folder; build files go to %TEMP%.
"""
import os
import shutil
import struct
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ICON = os.path.join(HERE, "degree_grid.ico")


def make_icon(path, size=32):
    """Write a small grid icon as a 32-bit ICO (no imaging libraries needed)."""
    bg, line, frame = (246, 174, 47, 255), (255, 255, 255, 255), (150, 80, 20, 255)  # BGRA
    rows = []
    for y in range(size):
        row = b""
        for x in range(size):
            if x in (0, size - 1) or y in (0, size - 1):
                px = frame
            elif x % 8 == 0 or y % 8 == 0:
                px = line
            else:
                px = bg
            row += bytes(px)
        rows.append(row)
    pixels = b"".join(reversed(rows))  # bottom-up
    mask = b"\x00" * (size * 4)  # 1-bit AND mask, rows padded to 4 bytes
    dib = struct.pack("<IiiHHIIiiII", 40, size, size * 2, 1, 32, 0, len(pixels) + len(mask), 0, 0, 0, 0)
    image = dib + pixels + mask
    with open(path, "wb") as f:
        f.write(struct.pack("<HHH", 0, 1, 1))
        f.write(struct.pack("<BBBBHHII", size, size, 0, 0, 1, 32, len(image), 22))
        f.write(image)


def main():
    make_icon(ICON)
    work = tempfile.mkdtemp(prefix="degree_grid_build_")
    try:
        subprocess.check_call([
            sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean", "--onefile", "--windowed",
            "--name", "DegreeGrid", "--icon", ICON,
            "--add-data", ICON + os.pathsep + ".",
            "--distpath", os.path.join(work, "dist"), "--workpath", os.path.join(work, "build"),
            "--specpath", work,
            os.path.join(HERE, "degree_grid_app.py"),
        ])
        target = os.path.join(os.path.dirname(HERE), "DegreeGrid.exe")
        shutil.copy2(os.path.join(work, "dist", "DegreeGrid.exe"), target)
        print("Built", target)
    finally:
        shutil.rmtree(work, ignore_errors=True)


if __name__ == "__main__":
    main()
