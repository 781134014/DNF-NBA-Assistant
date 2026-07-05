"""
DNF NBA — 图色识别按键助手
"""
import ctypes
import json
import os
import sys

# Require admin (DNF anti-cheat blocks non-admin SendInput)
if not ctypes.windll.shell32.IsUserAnAdmin():
    ctypes.windll.shell32.ShellExecuteW(
        None, "runas", sys.executable, __file__, None, 1)
    sys.exit()
import threading
import time
import tkinter as tk
from tkinter import ttk, messagebox

import numpy as np
import mss

# -- SendInput (matches OneStepRun reference: Union, not padding) --
LONG = ctypes.c_long
DWORD = ctypes.c_ulong
WORD = ctypes.c_ushort

class _KBD(ctypes.Structure):
    _fields_ = [("wVk", WORD), ("wScan", WORD),
                ("dwFlags", DWORD), ("time", DWORD),
                ("dwExtraInfo", ctypes.POINTER(DWORD))]

class _MOUSE(ctypes.Structure):
    _fields_ = [("dx", LONG), ("dy", LONG), ("mouseData", DWORD),
                ("dwFlags", DWORD), ("time", DWORD),
                ("dwExtraInfo", ctypes.POINTER(DWORD))]

class _HW(ctypes.Structure):
    _fields_ = [("uMsg", DWORD), ("wParamL", WORD), ("wParamH", WORD)]

class _INPUT_UNION(ctypes.Union):
    _fields_ = [("mi", _MOUSE), ("ki", _KBD), ("hi", _HW)]

class _INP(ctypes.Structure):
    _fields_ = [("type", DWORD), ("union", _INPUT_UNION)]

_SI = ctypes.windll.user32.SendInput

def _game_focused():
    """Return True if the foreground window is DNF/DNF-related."""
    try:
        hwnd = ctypes.windll.user32.GetForegroundWindow()
        if not hwnd:
            return False
        buf = ctypes.create_unicode_buffer(256)
        ctypes.windll.user32.GetWindowTextW(hwnd, buf, 256)
        title = buf.value
        if not title:
            return False
        for kw in ("地下城", "DNF", "WeGame", "dnf"):
            if kw in title:
                return True
        return False
    except Exception:
        return True  # can't check — allow

def _send_key(flags):
    """Low-level: send space scan code with given flags."""
    inp = _INP()
    inp.type = 1
    inp.union.ki.wVk = 0
    inp.union.ki.wScan = 0x39
    inp.union.ki.dwFlags = flags
    inp.union.ki.time = 0
    inp.union.ki.dwExtraInfo = None
    _SI(1, ctypes.pointer(inp), ctypes.sizeof(inp))

# ============================================================
# CONFIGURATION
# ============================================================

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
SETTINGS_FILE = os.path.join(SCRIPT_DIR, "settings.json")

DEFAULT_SETTINGS = {
    "region": {"x": 0, "y": 0, "w": 0, "h": 0},
}

DETECT_INTERVAL = 0.001   # 尽量快地连续抓屏判定（白线会越来越快）
SPAM_INTERVAL   = 0.100   # 保留（未使用）

# ---- 颜色阈值（根据取色器实测值设定，可微调） ----
# 白色竖线：实测 #E3E5E3 / #F5F3F5 / #EFEFEE  → 灰白，三通道都很高且相近
WHITE_MIN      = 200      # 三通道最小值下限
WHITE_MAX_DIFF = 30       # 三通道最大差值（排除彩色高亮，保证是"灰白"）
# 绿色区域：实测 #83E906 #82E709 #88FD00 #82EE05 rgb(139,254,1)
#   R 130~139 / G 231~254 / B 0~9  → 留余量
GREEN_R_MIN = 90
GREEN_R_MAX = 180
GREEN_G_MIN = 195
GREEN_B_MAX = 80

# ---- 命中判定与节奏（可微调） ----
MIN_GREEN_PIXELS = 15     # 绿色带有效的最小像素数（防噪点误触发）
MIN_WHITE_PIXELS = 3      # 白线列有效的最小像素数
LEAD_COLS        = 2      # 提前量：白线列进入绿色列范围前 N 列就按（补偿延迟）
HIT_COOLDOWN_MS  = 250    # 命中后冷却时间（等下一轮画面稳定）


# ============================================================
# SETTINGS
# ============================================================

def load_settings():
    if os.path.exists(SETTINGS_FILE):
        with open(SETTINGS_FILE, "r", encoding="utf-8") as f:
            s = json.load(f)
            # Merge missing keys from defaults (handles old config formats)
            for k, v in DEFAULT_SETTINGS.items():
                if k not in s:
                    s[k] = v
            return s
    return json.loads(json.dumps(DEFAULT_SETTINGS))

def save_settings(s):
    with open(SETTINGS_FILE, "w", encoding="utf-8") as f:
        json.dump(s, f, indent=2, ensure_ascii=False)

# ============================================================
# REGION SELECTOR OVERLAY
# ============================================================

class RegionSelector:
    def __init__(self, root: tk.Tk, prev: dict):
        self._result = None
        self._prev = prev

        with mss.mss() as sct:
            m = sct.monitors[0]
            self.virt_left = m["left"]
            self.virt_top  = m["top"]
            self.virt_w    = m["width"]
            self.virt_h    = m["height"]

        self.win = tk.Toplevel(root)
        self.win.title("")
        self.win.configure(bg="black")
        self.win.attributes("-topmost", True)
        self.win.attributes("-alpha", 0.35)
        self.win.overrideredirect(True)
        self.win.geometry(
            f"{self.virt_w}x{self.virt_h}+{self.virt_left}+{self.virt_top}")

        self.canvas = tk.Canvas(self.win, bg="black", highlightthickness=0,
                                cursor="cross")
        self.canvas.pack(fill=tk.BOTH, expand=True)

        tags = list(self.canvas.bindtags())
        if "Canvas" in tags:
            tags.remove("Canvas")
        self.canvas.bindtags(tuple(tags))

        cx = self.virt_w // 2
        self.canvas.create_text(cx, 60,
            text="框选检测区域\n按住左键拖拽，松开确认",
            fill="white", font=("Microsoft YaHei", 16, "bold"))
        self.canvas.create_text(cx, 120,
            text="右键: 跳过    ESC: 取消",
            fill="#AAAAAA", font=("Microsoft YaHei", 11))

        pw, ph = prev.get("w", 0), prev.get("h", 0)
        if pw > 0 and ph > 0:
            px, py = prev["x"] - self.virt_left, prev["y"] - self.virt_top
            self.canvas.create_rectangle(
                px, py, px + pw, py + ph, outline="#00FF00", width=2)
            self.canvas.create_text(cx, 160,
                text=f"当前: ({prev['x']}, {prev['y']}) {pw}x{ph}",
                fill="#00FF00", font=("Microsoft YaHei", 10))

        self._start_x = None
        self._start_y = None
        self._rect_id = None

        self.canvas.bind("<ButtonPress-1>",   self._on_press)
        self.canvas.bind("<B1-Motion>",       self._on_drag)
        self.canvas.bind("<ButtonRelease-1>", self._on_release)
        self.win.bind("<Button-3>",           self._on_skip)
        self.win.bind("<Escape>",             self._on_cancel)

        self.win.focus_force()
        self.win.lift()
        self.win.grab_set()
        root.wait_window(self.win)

    def _on_press(self, event):
        self._start_x = event.x
        self._start_y = event.y
        if self._rect_id:
            self.canvas.delete(self._rect_id)
        self._rect_id = self.canvas.create_rectangle(
            event.x, event.y, event.x + 1, event.y + 1,
            outline="#FF4444", width=2)

    def _on_drag(self, event):
        if self._start_x is not None and self._rect_id is not None:
            self.canvas.coords(
                self._rect_id, self._start_x, self._start_y, event.x, event.y)

    def _on_release(self, event):
        if self._start_x is None:
            return
        x1 = min(self._start_x, event.x) + self.virt_left
        y1 = min(self._start_y, event.y) + self.virt_top
        x2 = max(self._start_x, event.x) + self.virt_left
        y2 = max(self._start_y, event.y) + self.virt_top
        w, h = x2 - x1, y2 - y1
        if w >= 5 and h >= 5:
            self._close({"x": x1, "y": y1, "w": w, "h": h})
        else:
            self._start_x = None
            if self._rect_id:
                self.canvas.delete(self._rect_id)
                self._rect_id = None

    def _on_skip(self, _event):
        self._close(dict(self._prev))

    def _on_cancel(self, _event):
        self._close(None)

    def _close(self, value):
        self._result = value
        self.win.destroy()

    @property
    def result(self):
        return self._result


# ============================================================
# COLOR PICKER — manual white/green sampling
# ============================================================

# ============================================================
# DETECTION ENGINE
# ============================================================

class DetectionEngine:
    def __init__(self, settings, on_detect=None, on_status=None, on_space=None):
        self.settings = settings
        self.on_detect = on_detect
        self.on_status = on_status
        self.on_space = on_space
        self._active = False
        self._stop_event = threading.Event()
        self._pause_event = threading.Event()
        self._pause_event.set()
        self._thread = None

    def start(self):
        if self._active:
            return
        self._active = True
        self._stop_event.clear()
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def stop(self):
        self._active = False
        self._stop_event.set()
        self._pause_event.set()

    def pause(self):
        self._pause_event.clear()

    def resume(self):
        self._pause_event.set()

    @property
    def is_running(self):
        return self._active

    def _masks(self, rgb):
        """返回 (white_mask, green_mask)，均为 HxW 的布尔数组。"""
        R, G, B = rgb[..., 0], rgb[..., 1], rgb[..., 2]
        # 白线：三通道都高，且彼此接近（灰白，排除彩色高亮）
        mx = np.max(rgb, axis=2)
        mn = np.min(rgb, axis=2)
        w_mask = (mn >= WHITE_MIN) & ((mx - mn) <= WHITE_MAX_DIFF)
        # 绿色带
        g_mask = (
            (R >= GREEN_R_MIN) & (R <= GREEN_R_MAX) &
            (G >= GREEN_G_MIN) & (B <= GREEN_B_MAX)
        )
        return w_mask, g_mask

    def _grab_and_check(self, sct, r, rw, rh):
        """
        抓当前帧，返回 (w_any, g_any, rgb, arr)。
        w_any / g_any 仅用于界面指示灯。
        """
        arr = np.array(sct.grab({
            "left": r["x"], "top": r["y"],
            "width": rw, "height": rh,
        }))
        rgb = arr[..., [2, 1, 0]].astype(np.int16)
        w_mask, g_mask = self._masks(rgb)
        w_any = bool(w_mask.sum() >= MIN_WHITE_PIXELS)
        g_any = bool(g_mask.sum() >= MIN_GREEN_PIXELS)
        return w_any, g_any, rgb, arr

    def _is_hit(self, w_any, g_any, rgb, arr):
        """
        NBA 是一条竖直白线左右扫过，绿色是固定的一段竖条区域。
        命中判定：白线所在的“列”落入绿色带覆盖的“列范围”内（含提前量）。
        每帧实时定位，绿色带位置/大小变化都能自适应。
        """
        if not (w_any and g_any):
            return False

        w_mask, g_mask = self._masks(rgb)

        # 每列的白/绿像素数
        w_cols = w_mask.sum(axis=0)          # 长度 = 宽度
        g_cols = g_mask.sum(axis=0)

        # 绿色带覆盖的列范围
        green_col_idx = np.where(g_cols > 0)[0]
        if green_col_idx.size == 0:
            return False
        g_left  = int(green_col_idx.min())
        g_right = int(green_col_idx.max())

        # 白线所在列 = 白像素最多的那一列（必须够多，排除噪点）
        white_col = int(np.argmax(w_cols))
        if w_cols[white_col] < MIN_WHITE_PIXELS:
            return False

        # 命中：白线列落入 [g_left - LEAD, g_right + LEAD]（提前量补偿延迟）
        return (g_left - LEAD_COLS) <= white_col <= (g_right + LEAD_COLS)

    def _run(self):
        """
        NBA投篮逻辑（多轮递进，白线越来越快、绿色带会变位置）：
        - 每帧实时定位绿色带列范围与白线列
        - 白线列进入绿色列范围（含提前量）→ 点按空格
        - 命中后进入时间冷却，等下一轮画面稳定再继续
        """
        was_hit = False              # 防止同一次进入绿色带重复投篮
        cooldown_until = 0.0         # 命中后冷却截止时间戳

        with mss.mss() as sct:
            while not self._stop_event.is_set():
                self._pause_event.wait()

                try:
                    if not _game_focused():
                        was_hit = False
                        time.sleep(0.02)
                        continue

                    s = self.settings
                    r = s["region"]
                    rw, rh = max(r["w"], 1), max(r["h"], 1)

                    w_any, g_any, rgb, arr = self._grab_and_check(sct, r, rw, rh)
                    hit_ready = self._is_hit(w_any, g_any, rgb, arr)

                    if self.on_detect:
                        self.on_detect(w_any, g_any)

                    now = time.time()
                    in_cooldown = now < cooldown_until

                    if hit_ready and not was_hit and not in_cooldown:
                        # 白线列进入绿色列范围 → 点按空格
                        _send_key(0x0008)
                        time.sleep(0.02)
                        _send_key(0x0008 | 0x0002)
                        was_hit = True
                        cooldown_until = time.time() + HIT_COOLDOWN_MS / 1000.0
                        if self.on_space:
                            self.on_space()
                    elif not hit_ready:
                        # 白线离开绿色列后才允许下一次投篮
                        was_hit = False

                except Exception as e:
                    if self.on_status:
                        self.on_status(f"error: {e}")

                time.sleep(DETECT_INTERVAL)



# ============================================================
# MAIN APPLICATION WINDOW
# ============================================================

PAD = {"padx": 12, "pady": 4}

class App:
    def __init__(self):
        self.settings = load_settings()
        self.engine = DetectionEngine(
            self.settings,
            on_detect=self._on_detect_update,
            on_status=self._set_status,
            on_space=self._on_space_sent,
        )

        self.root = tk.Tk()
        self.root.title("DNF NBA")
        self.root.geometry("400x230")
        self.root.resizable(False, False)
        self.root.protocol("WM_DELETE_WINDOW", self._on_close)

        style = ttk.Style()
        style.theme_use("clam")
        style.configure("TLabelframe.Label", font=("Microsoft YaHei", 9, "bold"))
        style.configure("TButton", font=("Microsoft YaHei", 9))

        self._build_ui()
        self._update_display()
        self.root.mainloop()

    def _build_ui(self):
        frame = ttk.LabelFrame(self.root, text="检测", padding=10)
        frame.pack(fill=tk.X, **PAD)

        self.lbl_region = ttk.Label(frame, text="", font=("Consolas", 9))
        self.lbl_region.pack(anchor=tk.W, **PAD)

        # Colors (hardcoded)
        cr = ttk.Frame(frame)
        cr.pack(fill=tk.X, **PAD)
        ttk.Label(cr, text="白 灰白(>200)   绿 #83E906系   判定:白线列∈绿色列",
                  font=("Consolas", 9)).pack(side=tk.LEFT)


        # Indicators
        ir = ttk.Frame(frame)
        ir.pack(fill=tk.X, pady=(8, 0))
        ttk.Label(ir, text="W:", font=("Consolas", 10, "bold")).pack(side=tk.LEFT)
        self.ind_w = tk.Canvas(ir, width=16, height=16, highlightthickness=0, bg="#333")
        self.ind_w.pack(side=tk.LEFT, padx=(2, 6))
        ttk.Label(ir, text="G:", font=("Consolas", 10, "bold")).pack(side=tk.LEFT)
        self.ind_g = tk.Canvas(ir, width=16, height=16, highlightthickness=0, bg="#333")
        self.ind_g.pack(side=tk.LEFT, padx=(2, 6))
        ttk.Label(ir, text="SPC:", font=("Consolas", 10, "bold")).pack(side=tk.LEFT)
        self.ind_spc = tk.Canvas(ir, width=16, height=16, highlightthickness=0, bg="#333")
        self.ind_spc.pack(side=tk.LEFT, padx=(2, 6))
        ttk.Label(ir, text="亮=检测到  SPC=已发送", font=("Consolas", 8)).pack(side=tk.LEFT)

        # Buttons
        br = ttk.Frame(self.root)
        br.pack(fill=tk.X, **PAD)

        self.btn_start = ttk.Button(br, text="开始 (F9)", command=self._toggle_start,
                                    takefocus=False)
        self.btn_start.pack(side=tk.LEFT, padx=(0, 6))
        self.btn_pause = ttk.Button(br, text="暂停 (F10)", command=self._toggle_pause,
                                    state=tk.DISABLED, takefocus=False)
        self.btn_pause.pack(side=tk.LEFT, padx=(0, 6))
        self.btn_reconf = ttk.Button(br, text="框选区域 (F11)",
                                     command=self._reconfigure, takefocus=False)
        self.btn_reconf.pack(side=tk.LEFT)

        # Status
        self.status_var = tk.StringVar(value="就绪 — F11 框选，F9 开始")
        ttk.Label(self.root, textvariable=self.status_var,
                  relief=tk.SUNKEN, anchor=tk.W, padding=4).pack(
            fill=tk.X, side=tk.BOTTOM)

        self.root.bind_all("<F9>",  lambda e: self._toggle_start())
        self.root.bind_all("<F10>", lambda e: self._toggle_pause())
        self.root.bind_all("<F11>", lambda e: self._reconfigure())

    # -- display ----------------------------------------------------------

    def _update_display(self):
        r = self.settings["region"]
        if r["w"] > 0:
            self.lbl_region.configure(
                text=f"({r['x']}, {r['y']})  {r['w']} x {r['h']}")
        else:
            self.lbl_region.configure(text="未设置")

    def _on_detect_update(self, white, green):
        def _upd():
            self.ind_w.configure(bg="#00FF00" if white else "#333333")
            self.ind_g.configure(bg="#00FF00" if green else "#333333")
        self.root.after(0, _upd)

    def _on_space_sent(self):
        def _flash():
            self.ind_spc.configure(bg="#FFAA00")
            self.root.after(150, lambda: self.ind_spc.configure(bg="#333333"))
        self.root.after(0, _flash)

    def _set_status(self, text):
        self.root.after(0, lambda: self.status_var.set(text))

    def _update_button_states(self):
        if self.engine.is_running:
            self.btn_start.configure(text="停止 (F9)")
            self.btn_pause.configure(state=tk.NORMAL)
        else:
            self.btn_start.configure(text="开始 (F9)")
            self.btn_pause.configure(state=tk.DISABLED)

    # -- actions ----------------------------------------------------------

    def _toggle_start(self):
        if self.engine.is_running:
            self.engine.stop()
            self._set_status("已停止")
        else:
            r = self.settings["region"]
            if r["w"] == 0:
                messagebox.showwarning("提示", "请先按 F11 框选检测区域。")
                return
            self.engine.start()
            self._set_status("运行中...")
        self._update_button_states()

    def _toggle_pause(self):
        if not self.engine.is_running:
            return
        if self.btn_pause.cget("text").startswith("暂停"):
            self.engine.pause()
            self.btn_pause.configure(text="恢复 (F10)")
            self._set_status("已暂停")
        else:
            self.engine.resume()
            self.btn_pause.configure(text="暂停 (F10)")
            self._set_status("运行中...")

    def _reconfigure(self):
        was_running = self.engine.is_running
        if was_running:
            self.engine.stop()

        self._set_controls_state(tk.DISABLED)
        self.root.update()

        try:
            sel = RegionSelector(self.root, self.settings["region"])
            if sel.result is None:
                self._set_status("已取消")
                return
            self.settings["region"] = sel.result
            save_settings(self.settings)
            self._update_display()
            self._set_status("区域设置完成  白=#FFFFFF±20  绿=#00FF00±50")
        finally:
            self._set_controls_state(tk.NORMAL)

        if was_running:
            self.engine.start()
            self._set_status("运行中...")
        self._update_button_states()

    def _set_controls_state(self, state):
        for w in (self.btn_start, self.btn_pause, self.btn_reconf):
            try:
                w.configure(state=state)
            except Exception:
                pass

    def _on_close(self):
        if self.engine.is_running:
            self.engine.stop()
        self.root.destroy()


if __name__ == "__main__":
    App()
