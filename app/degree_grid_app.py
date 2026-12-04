"""Desktop GUI for creating longitude/latitude degree grids as WGS 84 shapefiles."""
import math
import os
import queue
import sys
import threading
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

import grid_core

APP_TITLE = "Degree Grid"


def resource(name):
    base = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
    return os.path.join(base, name)


class App(ttk.Frame):
    PREVIEW_W, PREVIEW_H = 420, 260

    def __init__(self, root):
        super().__init__(root, padding=12)
        self.root = root
        self.grid(sticky="nsew")
        root.columnconfigure(0, weight=1)
        root.rowconfigure(0, weight=1)

        self.output = tk.StringVar()
        self.west, self.east = tk.StringVar(value="-180"), tk.StringVar(value="180")
        self.south, self.north = tk.StringVar(value="-90"), tk.StringVar(value="90")
        self.dx, self.dy = tk.StringVar(value="1"), tk.StringVar(value="1")
        self.geometry_kind = tk.StringVar(value="Polygons")
        self.clip = tk.BooleanVar(value=True)
        self.status = tk.StringVar(value="Ready.")
        self.estimate = tk.StringVar()
        self.cancel_flag = threading.Event()
        self.worker = None

        self._build()
        for var in (self.west, self.east, self.south, self.north, self.dx, self.dy,
                    self.geometry_kind, self.clip):
            var.trace_add("write", lambda *_: self.refresh_preview())
        self.refresh_preview()

    # ---------- layout ----------
    def _build(self):
        self.columnconfigure(0, weight=0)
        self.columnconfigure(1, weight=1)

        left = ttk.Frame(self)
        left.grid(row=0, column=0, sticky="nsw", padx=(0, 12))

        out = ttk.LabelFrame(left, text="Output shapefile", padding=8)
        out.grid(row=0, column=0, sticky="ew")
        ttk.Entry(out, textvariable=self.output, width=38).grid(row=0, column=0, sticky="ew")
        ttk.Button(out, text="Browse…", command=self.browse_output).grid(row=0, column=1, padx=(6, 0))

        ext = ttk.LabelFrame(left, text="Extent (decimal degrees, WGS 84)", padding=8)
        ext.grid(row=1, column=0, sticky="ew", pady=(10, 0))
        ttk.Label(ext, text="North").grid(row=0, column=1)
        self._entry(ext, self.north).grid(row=1, column=1, pady=2)
        ttk.Label(ext, text="West").grid(row=2, column=0, sticky="e", padx=(0, 4))
        self._entry(ext, self.west).grid(row=2, column=1, sticky="w", pady=2)
        self._entry(ext, self.east).grid(row=2, column=2, sticky="w", padx=(6, 0), pady=2)
        ttk.Label(ext, text="East").grid(row=2, column=3, sticky="w", padx=(4, 0))
        self._entry(ext, self.south).grid(row=3, column=1, pady=2)
        ttk.Label(ext, text="South").grid(row=4, column=1)
        btns = ttk.Frame(ext)
        btns.grid(row=5, column=0, columnspan=4, pady=(8, 0))
        ttk.Button(btns, text="Whole world", command=self.whole_world).grid(row=0, column=0)
        ttk.Button(btns, text="From shapefile…", command=self.extent_from_shapefile).grid(row=0, column=1, padx=(6, 0))

        opts = ttk.LabelFrame(left, text="Grid", padding=8)
        opts.grid(row=2, column=0, sticky="ew", pady=(10, 0))
        ttk.Label(opts, text="Longitude spacing (°)").grid(row=0, column=0, sticky="w")
        self._entry(opts, self.dx).grid(row=0, column=1, sticky="w", padx=(6, 0), pady=2)
        ttk.Label(opts, text="Latitude spacing (°)").grid(row=1, column=0, sticky="w")
        self._entry(opts, self.dy).grid(row=1, column=1, sticky="w", padx=(6, 0), pady=2)
        ttk.Label(opts, text="Geometry").grid(row=2, column=0, sticky="w", pady=(6, 0))
        geo = ttk.Frame(opts)
        geo.grid(row=2, column=1, sticky="w", padx=(6, 0), pady=(6, 0))
        ttk.Radiobutton(geo, text="Polygons", value="Polygons", variable=self.geometry_kind).grid(row=0, column=0)
        ttk.Radiobutton(geo, text="Lines", value="Lines", variable=self.geometry_kind).grid(row=0, column=1, padx=(8, 0))
        ttk.Checkbutton(opts, text="Clip to extent (partial cells at edges)",
                        variable=self.clip).grid(row=3, column=0, columnspan=2, sticky="w", pady=(6, 0))

        run = ttk.Frame(left)
        run.grid(row=3, column=0, sticky="ew", pady=(12, 0))
        run.columnconfigure(0, weight=1)
        self.progress = ttk.Progressbar(run, mode="determinate")
        self.progress.grid(row=0, column=0, sticky="ew")
        self.run_btn = ttk.Button(run, text="Create grid", command=self.run)
        self.run_btn.grid(row=0, column=1, padx=(8, 0))
        self.cancel_btn = ttk.Button(run, text="Cancel", command=self.cancel_flag.set, state="disabled")
        self.cancel_btn.grid(row=0, column=2, padx=(6, 0))

        right = ttk.LabelFrame(self, text="Preview", padding=8)
        right.grid(row=0, column=1, sticky="nsew")
        right.columnconfigure(0, weight=1)
        right.rowconfigure(0, weight=1)
        self.canvas = tk.Canvas(right, width=self.PREVIEW_W, height=self.PREVIEW_H,
                                background="#f7f9fb", highlightthickness=1, highlightbackground="#c8d0d8")
        self.canvas.grid(row=0, column=0, sticky="nsew")
        self.canvas.bind("<Configure>", lambda e: self.refresh_preview())
        ttk.Label(right, textvariable=self.estimate).grid(row=1, column=0, sticky="w", pady=(6, 0))

        ttk.Separator(self).grid(row=1, column=0, columnspan=2, sticky="ew", pady=(12, 6))
        ttk.Label(self, textvariable=self.status, wraplength=760, foreground="#333").grid(
            row=2, column=0, columnspan=2, sticky="w")

    def _entry(self, parent, var):
        return ttk.Entry(parent, textvariable=var, width=11, justify="right")

    # ---------- inputs ----------
    def values(self):
        names = (("West", self.west), ("South", self.south), ("East", self.east), ("North", self.north),
                 ("Longitude spacing", self.dx), ("Latitude spacing", self.dy))
        out = []
        for name, var in names:
            try:
                out.append(float(var.get().strip()))
            except ValueError:
                raise ValueError(name + " must be a number.")
        return out + [self.geometry_kind.get(), bool(self.clip.get())]

    def browse_output(self):
        path = filedialog.asksaveasfilename(
            title="Save degree grid as", defaultextension=".shp", initialfile="DegreeGrid.shp",
            filetypes=[("Shapefile", "*.shp")], confirmoverwrite=False)
        if path:
            self.output.set(os.path.normpath(path))

    def whole_world(self):
        for var, v in ((self.west, "-180"), (self.east, "180"), (self.south, "-90"), (self.north, "90")):
            var.set(v)

    def extent_from_shapefile(self):
        path = filedialog.askopenfilename(title="Use the extent of a shapefile",
                                          filetypes=[("Shapefile", "*.shp")])
        if not path:
            return
        try:
            w, s, e, n = grid_core.read_shapefile_extent(path)
        except (ValueError, OSError) as err:
            messagebox.showerror(APP_TITLE, str(err))
            return
        for var, v in ((self.west, w), (self.south, s), (self.east, e), (self.north, n)):
            var.set("{:.6f}".format(v).rstrip("0").rstrip("."))
        self.status.set("Extent read from " + os.path.basename(path) + ".")

    # ---------- preview ----------
    def refresh_preview(self):
        c = self.canvas
        c.delete("all")
        W = max(c.winfo_width(), self.PREVIEW_W) if c.winfo_ismapped() else self.PREVIEW_W
        H = max(c.winfo_height(), self.PREVIEW_H) if c.winfo_ismapped() else self.PREVIEW_H
        try:
            w, s, e, n, dx, dy, geometry, clip = self.values()
            grid_core.validate(w, s, e, n, dx, dy, geometry)
        except ValueError as err:
            self.estimate.set("")
            c.create_text(W / 2, H / 2, text=str(err), width=W - 40, fill="#a33", justify="center")
            return
        count = grid_core.estimate_count(w, s, e, n, dx, dy, geometry)
        over = count > grid_core.MAX_FEATURES
        self.estimate.set("About {:,} {}{}".format(
            count, geometry.lower(), " — over the 250,000 limit" if over else ""))

        ix0, ix1, iy0, iy1 = grid_core.grid_indices(w, s, e, n, dx, dy)
        gx0, gx1 = max(-180, ix0 * dx), min(180, ix1 * dx)
        gy0, gy1 = max(-90, iy0 * dy), min(90, iy1 * dy)
        vx0, vx1, vy0, vy1 = (w, e, s, n) if clip else (gx0, gx1, gy0, gy1)
        pad = 24
        scale = min((W - 2 * pad) / (vx1 - vx0), (H - 2 * pad) / (vy1 - vy0))
        ox = (W - (vx1 - vx0) * scale) / 2
        oy = (H - (vy1 - vy0) * scale) / 2
        X = lambda x: ox + (x - vx0) * scale
        Y = lambda y: H - oy - (y - vy0) * scale

        fill = "#dbe9f6" if geometry == "Polygons" else ""
        bx0, bx1, by0, by1 = (w, e, s, n) if clip else (gx0, gx1, gy0, gy1)
        if fill:
            c.create_rectangle(X(bx0), Y(by1), X(bx1), Y(by0), fill=fill, outline="")
        # Thin lines so the preview stays fast for dense grids.
        min_gap = 7  # pixels between drawn lines
        step_x = max(1, math.ceil(min_gap / max(dx * scale, 1e-9)))
        step_y = max(1, math.ceil(min_gap / max(dy * scale, 1e-9)))
        line_color = "#2f6fae"
        for i in range(ix0, ix1 + 1, step_x):
            x = max(-180, min(180, i * dx))
            if bx0 <= x <= bx1:
                c.create_line(X(x), Y(by0), X(x), Y(by1), fill=line_color)
        for j in range(iy0, iy1 + 1, step_y):
            y = max(-90, min(90, j * dy))
            if by0 <= y <= by1:
                c.create_line(X(bx0), Y(y), X(bx1), Y(y), fill=line_color)
        if geometry == "Polygons":
            c.create_rectangle(X(bx0), Y(by1), X(bx1), Y(by0), outline=line_color)
        # The requested extent.
        c.create_rectangle(X(w), Y(n), X(e), Y(s), outline="#d0452f", width=2, dash=(5, 3))
        if step_x > 1 or step_y > 1:
            c.create_text(W - 4, 2, anchor="ne", fill="#777",
                          text="preview shows every {} line".format(
                              "{}th / {}th".format(step_x, step_y) if step_x != step_y else "{}th".format(step_x)))
        c.create_text(X(vx0), Y(vy0) + 2, anchor="nw", fill="#555", text="{:g}°, {:g}°".format(vx0, vy0))
        c.create_text(X(vx1), Y(vy1) - 2, anchor="se", fill="#555", text="{:g}°, {:g}°".format(vx1, vy1))

    # ---------- run ----------
    def run(self):
        try:
            w, s, e, n, dx, dy, geometry, clip = self.values()
            output = self.output.get().strip()
            if output and not output.lower().endswith(".shp"):
                output += ".shp"
                self.output.set(output)
            grid_core.validate(w, s, e, n, dx, dy, geometry)
            grid_core.check_output(output)
        except ValueError as err:
            messagebox.showerror(APP_TITLE, str(err))
            return
        self.cancel_flag.clear()
        self.run_btn.configure(state="disabled")
        self.cancel_btn.configure(state="normal")
        self.progress.configure(value=0, maximum=100)
        self.status.set("Creating grid…")

        # The worker thread never touches Tk; it reports through a queue polled by the UI thread.
        events = queue.Queue()

        def work():
            try:
                count = grid_core.create_grid(
                    output, w, s, e, n, dx, dy, geometry, clip,
                    progress=lambda done, total: events.put(("progress", 100 * done / max(total, 1))),
                    cancelled=self.cancel_flag.is_set)
                events.put(("done", True, "Created {:,} {} in WGS 84: {}".format(count, geometry.lower(), output)))
            except Exception as err:  # report every failure in the window
                events.put(("done", False, str(err)))

        def poll():
            try:
                while True:
                    event = events.get_nowait()
                    if event[0] == "progress":
                        self.progress.configure(value=min(100, event[1]))
                    else:
                        self.finished(event[1], event[2])
                        return
            except queue.Empty:
                pass
            self.root.after(50, poll)

        self.worker = threading.Thread(target=work, daemon=True)
        self.worker.start()
        self.root.after(50, poll)

    def finished(self, ok, message):
        self.run_btn.configure(state="normal")
        self.cancel_btn.configure(state="disabled")
        self.status.set(message)
        if ok:
            self.progress.configure(value=100)
            messagebox.showinfo(APP_TITLE, message)
        else:
            self.progress.configure(value=0)
            messagebox.showerror(APP_TITLE, message)


def main():
    try:
        import ctypes
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except Exception:
        pass
    root = tk.Tk()
    root.title(APP_TITLE)
    try:
        root.iconbitmap(resource("degree_grid.ico"))
    except tk.TclError:
        pass
    App(root)
    root.minsize(780, 470)
    root.mainloop()


if __name__ == "__main__":
    main()
