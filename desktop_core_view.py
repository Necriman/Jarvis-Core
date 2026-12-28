"""Audio-reactive particle surface for the native Jarvis window."""

import ctypes
import math
import sys
import time
import tkinter as tk
from functools import lru_cache

import numpy as np
from PIL import Image, ImageChops, ImageColor, ImageFilter, ImageTk

from desktop_theme import ACCENT, ERROR, MUTED, SURFACE

MODE_ACCENTS = {
    "offline": MUTED, "starting": MUTED, "idle": ACCENT, "off": MUTED, "listening": "#B8E5FF",
    "thinking": "#BAD5FF", "speaking": ACCENT, "error": ERROR,
}
SPEED = {"starting": 0.55, "listening": 0.68, "thinking": 1.15, "speaking": 0.56}
AUDIO_MODES = ("listening", "speaking")


def _motion_enabled():
    if sys.platform == "win32":
        enabled = ctypes.c_int(1)
        # SPI_GETCLIENTAREAANIMATION follows the Windows animation setting.
        ctypes.windll.user32.SystemParametersInfoW(0x1042, 0, ctypes.byref(enabled), 0)
        return bool(enabled.value)
    return True


def _palette():
    # The densest folds reflect white light. Empty pixels match the window exactly.
    colors = (ImageColor.getrgb(SURFACE), (15, 24, 42), (32, 66, 117), (65, 126, 213),
              (110, 185, 251), (170, 221, 255), (222, 241, 255), (249, 254, 255))
    stops = [0, 3, 13, 28, 56, 90, 154, 255]
    rgb = [np.interp(np.arange(256), stops, channel) for channel in zip(*colors)]
    return np.array(rgb, dtype="uint8").T.tobytes()


PALETTE = _palette()
HAZE = [round(v * .36) for v in range(256)]


@lru_cache(maxsize=1)
def _surface():
    """Project a corrugated torus. Cache the constant and periodic parts of each vertex."""
    count = 186_000
    rng = np.random.default_rng(8413)
    u = rng.random(count, dtype="f") * math.tau
    v = (rng.integers(0, 94, count).astype("f") + rng.standard_normal(count, dtype="f") * .055) * (math.tau / 94)
    grain = rng.random(count, dtype="f")
    radius = .69 + .225 * np.cos(v) + rng.standard_normal(count, dtype="f") * (.0006 + .037 * grain**12)
    a = 2*u + 2*v + .4*np.sin(3*u)
    b = 2*u + 1.5*np.cos(v)
    depth = .41*np.sin(v)
    def project(r, z):
        x = r * np.cos(u)
        y = r * .883 * np.sin(u) + z * .47
        return x*.866 + y*.5, y*.866 - x*.5, z*.883 - r*.47*np.sin(u)

    base = project(radius, depth)
    sine = project(.08*np.cos(a), .25*np.cos(b))
    cosine = project(.08*np.sin(a), .25*np.sin(b))
    return tuple(zip(base, sine, cosine)), .6 + grain*.5


def _turn(yaw, pitch):
    # Rotate about screen axes, so the surface under the pointer follows the drag.
    a, b = math.cos(yaw), math.sin(yaw)
    c, d = math.cos(pitch), math.sin(pitch)
    return np.array(((a, 0, b), (-b*d, c, a*d), (-b*c, -d, a*c)))


def _render(width, height, diameter, phase, level, rotation, pan, *, stride=1):
    axes, grain = _surface()
    if stride > 1:
        axes = tuple(tuple(axis[::stride] for axis in channel) for channel in axes)
        grain = grain[::stride]
    s, c = math.sin(phase) * (1 + .38*level), math.cos(phase) * (1 + .38*level)
    vertices = [base + sine*s + cosine*c for base, sine, cosine in axes]
    # Retain depth until the last step. Lighting follows the camera, not the model.
    px, py, pz = vertices
    if rotation is None:
        x, y, z = vertices
        shift = .035
    else:
        x, y, z = (a*px + b*py + c*pz for a, b, c in rotation.astype("f"))
        shift = .035*max(0., rotation[2, 2])
    scale = diameter * (.418 + .012*level)
    x = (x*scale + float(width/2 + diameter*(pan[0]+shift))).astype("i")
    y = (y*scale + float(height/2 + diameter*(pan[1]-shift))).astype("i")
    power = grain * np.maximum(.17, .96+z)**1.8

    # Crop before accumulating light. At high zoom allocate only the visible viewport.
    index = y*width+x
    index[(x < 0) | (x >= width) | (y < 0) | (y >= height)] = width*height
    light = np.bincount(index, weights=power, minlength=width*height+1)[:-1]
    light *= min(7., (diameter/480)**1.7) * (12 + level*5) * stride
    pixels = Image.fromarray(np.minimum(light, 255).astype("uint8").reshape(height, width))
    haze = pixels.reduce(4).filter(ImageFilter.GaussianBlur(min(3.5, diameter*.0035)))
    pixels = ImageChops.add(pixels, haze.point(HAZE).resize(pixels.size, Image.Resampling.BILINEAR))
    pixels.putpalette(PALETTE)
    return pixels.convert("RGB")


class CoreView(tk.Canvas):
    """A rotatable point cloud. A single timer handles speech, dragging and inertia."""

    def __init__(self, parent, inspect, camera_changed):
        super().__init__(parent, width=1, height=1, background=SURFACE,
                         highlightthickness=0, borderwidth=0, takefocus=True)
        self.inspect = inspect
        self.camera_changed = camera_changed
        self.inspecting = False
        self.zoom = 1.
        self._pan = np.zeros(2)
        self._rotation = None
        self._press = None
        self._drag = False
        self._velocity = (0., 0.)
        self._mode = "idle"
        self._reduced_motion = not _motion_enabled()
        self._frame = self._resize_job = None
        self._phase = 2.4
        self._size = 0
        self._level_target = self._level = 0.0
        self._image = self.create_image(0, 0)
        self._bars = []
        self.bind("<Configure>", self._schedule_resize)
        self.bind("<Map>", self._paint_state)
        self.bind("<Unmap>", self._stop)
        self.bind("<Destroy>", self._stop)
        self.bind("<ButtonPress-1>", self._begin_drag)
        self.bind("<B1-Motion>", self._move)
        self.bind("<ButtonRelease-1>", self._end_drag)
        self.bind("<Motion>", self._hover)
        self.bind("<MouseWheel>", self._wheel)
        self.bind("<Button-3>", self.reset_view)
        self.bind("<Home>", self.reset_view)
        self.bind("<Return>", self.inspect)
        self.bind("<space>", self.inspect)
        for key, x, y in (("Left", -1, 0), ("Right", 1, 0), ("Up", 0, -1), ("Down", 0, 1)):
            self.bind(f"<{key}>", lambda _, dx=x, dy=y: self._rotate(.18*dx, .18*dy))
        for key in ("plus", "equal", "KP_Add", "minus", "KP_Subtract"):
            step = -1 if key in ("minus", "KP_Subtract") else 1
            self.bind(f"<{key}>", lambda _, n=step: self.change_zoom(n))

    @property
    def adjusted(self):
        return self._rotation is not None or self.zoom != 1.

    def _contains(self, event):
        return (self.inspecting or self.adjusted or
                math.hypot(event.x-self.winfo_width()/2, event.y-self.winfo_height()/2) < self._size*.46)

    def _hover(self, event):
        cursor = "fleur" if self._contains(event) else ""
        if self.cget("cursor") != cursor:
            self.configure(cursor=cursor)

    def _begin_drag(self, event):
        if not self._contains(event):
            return
        self.focus_set()
        self._press = (event.x, event.y)
        self._drag = False
        self._panning = bool(event.state & 1) and self.zoom > 1.
        self._velocity = (0., 0.)
        self._last_input = time.perf_counter()

    def _move(self, event):
        if self._press is None or not self._size:
            return
        dx, dy = event.x-self._press[0], event.y-self._press[1]
        if not self._drag and math.hypot(dx, dy) < 4*self.master._get_widget_scaling():
            return
        self._drag = True
        self._press = event.x, event.y
        now = time.perf_counter()
        if self._panning:
            self._pan += np.array((dx, dy))/(self.zoom*self._size)
            self._limit_pan()
            self._queue_draw()
        else:
            speed = 3.4/(self._size*self.zoom)
            yaw, pitch = dx*speed, dy*speed
            dt = max(.012, now-self._last_input)
            self._rotate(yaw, pitch)
            self._velocity = tuple(max(-4., min(4., angle/dt)) for angle in (yaw, pitch))
        self._last_input = now

    def _rotate(self, yaw, pitch):
        first = not self.adjusted
        turn = _turn(yaw, pitch)
        self._rotation = turn if self._rotation is None else turn @ self._rotation
        if first:
            self.camera_changed()
        self._queue_draw()
        return "break"

    def _end_drag(self, event):
        if self._press is None:
            return
        if not self._drag:
            self._move(event)
        self._press = None
        if not self._drag:
            if not self.inspecting:
                self.inspect()
            return
        if self._reduced_motion or time.perf_counter()-self._last_input > .08:
            self._velocity = (0., 0.)
        self._previous = time.perf_counter()
        self._queue_draw()

    def _wheel(self, event):
        if self._contains(event):
            self.change_zoom(max(-3., min(3., event.delta/120)), event)
            return "break"

    def _limit_pan(self):
        bound = max(0., (1.-1./self.zoom)*.5)
        self._pan = np.clip(self._pan, -bound, bound)

    def change_zoom(self, steps, event=None):
        before = self.zoom
        self.zoom = min(3., max(.62, before * 1.14**steps))
        if abs(self.zoom-1.) < .001:
            self.zoom = 1.
        if event and self._size:
            anchor = np.array((event.x-self.winfo_width()/2, event.y-self.winfo_height()/2))
            self._pan += anchor/self._size * (1./self.zoom-1./before)
        self._limit_pan()
        self._velocity = (0., 0.)
        self.camera_changed()
        self._queue_draw()
        return "break"

    def reset_view(self, _event=None):
        self._press = self._rotation = None
        self._velocity = (0., 0.)
        self.zoom = 1.
        self._pan.fill(0.)
        self.camera_changed()
        self._queue_draw()
        return "break"

    def set_inspecting(self, active):
        self.inspecting = active
        self._velocity = (0., 0.)
        self._press = None
        self._schedule_resize()

    def _queue_draw(self):
        if self._frame is None and self.winfo_ismapped() and self._size:
            self._frame = self.after(1, self._draw)

    def set_mode(self, mode):
        if mode in MODE_ACCENTS and self._mode != mode:
            self._mode = mode
            self._level = self._level_target = 0.0
            self._paint_state()

    def set_level(self, level):
        self._level_target = max(0.0, min(1.0, float(level)))

    def set_reduced_motion(self, enabled):
        self._reduced_motion = bool(enabled) or not _motion_enabled()
        self._paint_state()

    def _schedule_resize(self, _event=None):
        if self._resize_job is None:
            self._resize_job = self.after(45, self._paint_state)

    def _paint_state(self, _event=None):
        self._stop()
        if not self.winfo_ismapped() or min(self.winfo_width(), self.winfo_height()) < 2:
            return
        width, height = self.winfo_width(), self.winfo_height()
        scale = self.master._get_widget_scaling()
        size = min(width, height)
        self._size = size if self.inspecting else min(size, round(408*scale))
        self.coords(self._image, width//2, height//2)
        self._layout_meter(width, height, scale)
        if self._mode not in SPEED or self._reduced_motion:
            self._phase = 2.4
        self._previous = time.perf_counter()
        self._draw()

    def _layout_meter(self, width, height, scale):
        self.delete("meter")
        self._bars.clear()
        if self.inspecting:
            return
        span = min(width*.42, 390*scale) - self._size*.54
        if span < 65*scale:
            return
        count = int(span/(5*scale))
        for i in range(count):
            fraction = i / count
            fade = math.sin(math.pi*fraction)**.85
            tint = round(12 + 70*fade)
            color = f"#{tint:02x}{tint+6:02x}{tint+14:02x}"
            for sign in (-1, 1):
                x = round(width/2 + sign*(self._size*.54 + fraction*span))
                bar = self.create_line(x, 0, x, 1, fill=color, width=max(1, round(scale*1.2)),
                                       capstyle="round", tags="meter")
                self._bars.append((bar, x, i, sign, fade))

    def _draw(self):
        self._frame = None
        now = time.perf_counter()
        dt = min(.08, now-self._previous)
        self._previous = now
        moving = self._mode in SPEED and not self._reduced_motion
        if moving:
            self._phase += dt*SPEED[self._mode]
        if self._reduced_motion:
            self._velocity = (0., 0.)
        spinning = self._press is None and math.hypot(*self._velocity) > .08
        if spinning:
            vx, vy = self._velocity
            self._rotation = _turn(vx*dt, vy*dt) @ self._rotation
            damping = math.exp(-6.5*dt)
            self._velocity = vx*damping, vy*damping

        target = self._level_target if moving and self._mode in AUDIO_MODES else 0.0
        self._level += (target-self._level)*(.52 if target > self._level else .23)
        level = self._level if moving else 0.
        diameter = self._size*self.zoom
        width = min(self.winfo_width(), round(diameter*(1+2*abs(self._pan[0]))))
        height = min(self.winfo_height(), round(diameter*(1+2*abs(self._pan[1]))))
        # Reproject rather than magnify a bitmap. Bound work on large monitors.
        factor = min(1., (1280 if self.inspecting or self.adjusted else 512)/max(width, height))
        frame = _render(max(1, round(width*factor)), max(1, round(height*factor)),
                        diameter*factor, self._phase, level, self._rotation, self._pan)
        if self._mode in ("offline", "off", "error") and not self.inspecting:
            frame = Image.blend(Image.new("RGB", frame.size, SURFACE), frame, .44)
        if frame.size != (width, height):
            frame = frame.resize((width, height), Image.Resampling.BILINEAR)
        self._photo = ImageTk.PhotoImage(frame, master=self)
        self.itemconfigure(self._image, image=self._photo)
        self.itemconfigure("meter", state="hidden" if self.zoom > 1 else "normal")
        cy = self.winfo_height()//2
        for bar, x, i, sign, fade in self._bars:
            wave = math.sin(1.71*i + sign*self._phase*6)**2
            amp = self._size*.14*level*wave*fade
            self.coords(bar, x, cy-round(amp), x, cy+1+round(amp))
        if moving or spinning:
            elapsed = int((time.perf_counter()-now)*1000)
            self._frame = self.after(max(6, (26 if spinning else 42)-elapsed), self._draw)

    def _stop(self, event=None):
        if event is not None:
            self._press = None
            self._velocity = (0., 0.)
        for job in (self._frame, self._resize_job):
            if job is not None:
                self.after_cancel(job)
        self._frame = self._resize_job = None
