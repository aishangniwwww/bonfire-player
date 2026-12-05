# -*- utf-8 -*-
"""Bonfire 安装向导（纯 Win32，参照 Inno Setup 那种经典安装界面）

页面 1 安装选项：安装位置 + 桌面快捷图标 + 开始菜单 + 运行 Bonfire
页面 2 正在安装 Bonfire…（进度条）
页面 3 安装成功
"""
import ctypes
import os
import subprocess
import threading
import time
from ctypes import wintypes

user32 = ctypes.windll.user32
gdi32 = ctypes.windll.gdi32
kernel32 = ctypes.windll.kernel32
shell32 = ctypes.windll.shell32
comctl32 = ctypes.windll.comctl32

# ---- 常量 ----
WS_OVERLAPPED = 0x00000000
WS_CAPTION = 0x00C00000
WS_SYSMENU = 0x00080000
WS_MINIMIZEBOX = 0x00020000
WS_CHILD = 0x40000000
WS_VISIBLE = 0x10000000
WS_TABSTOP = 0x00010000
WS_BORDER = 0x00800000
BS_PUSHBUTTON = 0x00000000
BS_DEFPUSHBUTTON = 0x00000001
BS_AUTOCHECKBOX = 0x00000003
BS_AUTORADIOBUTTON = 0x00000009
SS_LEFT = 0x00000000
SS_ETCHEDHORZ = 0x00000010
SS_RIGHT = 0x00000002
ES_AUTOHSCROLL = 0x00000080
ES_READONLY = 0x00000800
WM_COMMAND = 0x0111
WM_SETFONT = 0x0030
WM_CLOSE = 0x0010
WM_DESTROY = 0x0002
WM_PAINT = 0x000F
PBM_SETPOS = 0x0402
PBM_SETRANGE32 = 0x0406
BM_GETCHECK = 0x00F0
BM_SETCHECK = 0x00F1
BST_CHECKED = 1
IDC_ARROW = 32512

C_BG = 0x00FFFFFF          # COLORREF 白
C_TXT = 0x00201A14         # 深褐
C_DIM = 0x00705A48

ID_NEXT = 1001
ID_CANCEL = 1002
ID_BROWSE = 1003
ID_DESK = 1010
ID_MENU = 1011
ID_RUN = 1012

LRESULT = ctypes.c_ssize_t
WNDPROC = ctypes.WINFUNCTYPE(LRESULT, wintypes.HWND, ctypes.c_uint,
                             wintypes.WPARAM, wintypes.LPARAM)

user32.DefWindowProcW.restype = LRESULT
user32.DefWindowProcW.argtypes = [wintypes.HWND, ctypes.c_uint, wintypes.WPARAM, wintypes.LPARAM]
user32.SendMessageW.restype = LRESULT
user32.SendMessageW.argtypes = [wintypes.HWND, ctypes.c_uint, wintypes.WPARAM, wintypes.LPARAM]
user32.CreateWindowExW.restype = wintypes.HWND
user32.CreateWindowExW.argtypes = [wintypes.DWORD, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD,
                                   ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                                   wintypes.HWND, wintypes.HMENU, wintypes.HINSTANCE, wintypes.LPVOID]
user32.GetDlgItem.restype = wintypes.HWND
user32.GetDlgItem.argtypes = [wintypes.HWND, ctypes.c_int]
gdi32.CreateSolidBrush.restype = wintypes.HBRUSH
gdi32.CreateSolidBrush.argtypes = [ctypes.c_uint]
gdi32.CreateFontW.restype = wintypes.HFONT
user32.LoadCursorW.restype = wintypes.HANDLE
gdi32.SetBkMode.argtypes = [wintypes.HDC, ctypes.c_int]
gdi32.SetTextColor.argtypes = [wintypes.HDC, ctypes.c_uint]
gdi32.SetBkColor.argtypes = [wintypes.HDC, ctypes.c_uint]
user32.AdjustWindowRect.argtypes = [ctypes.POINTER(wintypes.RECT), wintypes.DWORD, wintypes.BOOL]


def _font(size, bold=False):
    weight = 700 if bold else 400
    return gdi32.CreateFontW(-size, 0, 0, 0, weight, 0, 0, 0, 0, 0, 0, 0, 0, "Microsoft YaHei UI")


class Wizard(object):
    def __init__(self, app, exe_name, version, default_dir, do_install, pick_dir,
                 on_log=None, launch=False):
        self.app = app
        self.exe_name = exe_name
        self.version = version
        self.dir = default_dir
        self.do_install = do_install
        self.pick_dir = pick_dir
        self.on_log = on_log or (lambda m: None)
        self.launch = bool(launch)
        self.page = 1
        self.installing = False
        self.result = {"ok": False, "note": ""}
        self.hwnd = None
        self.ctl = {}
        self._proc = None
        self.bg = gdi32.CreateSolidBrush(C_BG)

    # ---------- 小工具 ----------
    def _mk(self, cls, text, style, x, y, w, h, key="", font=None, wid=0):
        hw = user32.CreateWindowExW(0, cls, text, WS_CHILD | WS_VISIBLE | style,
                                    x, y, w, h, self.hwnd, wid, None, None)
        if font:
            user32.SendMessageW(hw, WM_SETFONT, font, 1)
        if key:
            self.ctl[key] = hw
        return hw

    def _label(self, text, x, y, w, h, font, ident=0, style=SS_LEFT):
        return self._mk("STATIC", text, style, x, y, w, h, ident, font)

    def _button(self, text, x, y, w, h, ident, font, default=False):
        st = BS_PUSHBUTTON | WS_TABSTOP | (BS_DEFPUSHBUTTON if default else 0)
        return self._mk("BUTTON", text, st, x, y, w, h, ident, font, ident)

    def _check(self, text, x, y, w, h, ident, font):
        return self._mk("BUTTON", text, BS_AUTOCHECKBOX | WS_TABSTOP, x, y, w, h, ident, font, ident)

    # ---------- 界面 ----------
    def build(self):
        W, H = 520, 380
        sw = user32.GetSystemMetrics(0)
        sh = user32.GetSystemMetrics(1)
        r = wintypes.RECT(0, 0, W, H)
        user32.AdjustWindowRect(ctypes.byref(r), WS_CAPTION | WS_SYSMENU | WS_MINIMIZEBOX, False)
        ow, oh = r.right - r.left, r.bottom - r.top
        self.hwnd = user32.CreateWindowExW(
            0, "BonfireInstWnd", "%s 安装" % self.app,
            WS_CAPTION | WS_SYSMENU | WS_MINIMIZEBOX,
            (sw - ow) // 2, (sh - oh) // 3, ow, oh, None, None, None, None)
        if not self.hwnd:
            return False
        try:
            ico = os.path.join(getattr(__import__("sys"), "_MEIPASS", ""), "app.ico")
            if os.path.exists(ico):
                user32.SendMessageW(self.hwnd, 0x0080, 1,  # WM_SETICON
                                    user32.LoadImageW(None, ico, 1, 0, 0, 0x0010))
                user32.SendMessageW(self.hwnd, 0x0080, 0,
                                    user32.LoadImageW(None, ico, 1, 0, 0, 0x0010))
        except Exception:
            pass

        f_title = _font(15, True)
        f_head = _font(11)
        f_body = _font(9)
        f_small = _font(8)
        self.f = (f_title, f_head, f_body, f_small)

        # 头部（类似 Inno 的标题区）
        self._label(self.app, 16, 10, 380, 24, f_title, "h_title")
        self._label("安装选项", 16, 36, 380, 18, f_head, "h_sub")
        self._label("为 Bonfire 选择安装位置与快捷方式。", 16, 54, 420, 16, f_small, "h_desc")
        self._mk("STATIC", "", SS_ETCHEDHORZ, 12, 78, W - 24, 2, "line1")

        # 页 1
        self._label("安装位置", 16, 92, 200, 16, f_head, "d_lab")
        self._mk("EDIT", self.dir, WS_BORDER | ES_AUTOHSCROLL,
                 16, 112, 400, 22, "d_edit", f_body)
        self._button("浏览…", 424, 111, 74, 24, ID_BROWSE, f_body)
        self._label("路径可以直接输入，也可以点「浏览…」。不会弹 UAC。", 16, 138, 420, 16, f_small, "d_tip")

        self._label("快捷方式", 16, 168, 200, 16, f_head, "s_lab")
        self._check("创建桌面快捷图标", 22, 190, 220, 20, ID_DESK, f_body)
        user32.SendMessageW(self.ctl[ID_DESK], BM_SETCHECK, BST_CHECKED, 0)
        self._check("固定到开始菜单", 22, 214, 220, 20, ID_MENU, f_body)
        user32.SendMessageW(self.ctl[ID_MENU], BM_SETCHECK, BST_CHECKED, 0)
        self._check("安装完成后运行 Bonfire", 22, 246, 260, 20, ID_RUN, f_body)
        user32.SendMessageW(self.ctl[ID_RUN], BM_SETCHECK, BST_CHECKED, 0)

        # 页 2（先不显示）
        self._label("正在安装 Bonfire…", 16, 100, 380, 20, f_head, "p_lab")
        self.ctl["p_lab"] = self.ctl["p_lab"]  # keep
        prog = user32.CreateWindowExW(0, "msctls_progress32", None, WS_CHILD,
                                      16, 130, 482, 16, self.hwnd, 0, None, None)
        self.ctl["prog"] = prog
        self._label("正在写入文件…", 16, 156, 400, 16, f_small, "p_tip")
        self._label("安装完成后会自动创建卸载入口。", 16, 178, 400, 16, f_small, "p_tip2")

        # 页 3
        self._label("安装成功！", 16, 100, 380, 22, f_head, "f_lab")
        self._label("Bonfire 已经装好了，设置与收藏会保存在用户目录。", 16, 128, 460, 16, f_small, "f_tip")

        # 底部
        self._mk("STATIC", "", SS_ETCHEDHORZ, 12, H - 56, W - 24, 2, "line2")
        self._label("%s %s" % (self.app, self.version), 16, H - 38, 260, 16, f_small, "ver")
        self._button("下一步(N)", W - 218, H - 36, 100, 26, ID_NEXT, f_body, True)
        self._button("取消(C)", W - 112, H - 36, 96, 26, ID_CANCEL, f_body)

        self.show_page(1)
        user32.ShowWindow(self.hwnd, 5)  # SW_SHOW
        user32.UpdateWindow(self.hwnd)
        return True

    def _kids(self, keys):
        for k in keys:
            if k in self.ctl:
                user32.ShowWindow(self.ctl[k], 5)
            elif k in self.ctl:
                pass

    def show_page(self, n):
        self.page = n
        p1 = ["d_lab", "d_edit", ID_BROWSE, "d_tip", "s_lab", ID_DESK, ID_MENU, ID_RUN]
        p2 = ["p_lab", "prog", "p_tip", "p_tip2"]
        p3 = ["f_lab", "f_tip", ID_RUN]
        allk = p1 + p2 + p3
        vis = {1: p1, 2: p2, 3: p3}[n]
        for k in allk:
            h = self.ctl.get(k)
            if h:
                user32.ShowWindow(h, 5 if k in vis else 0)
        if n == 3:
            user32.SetWindowTextW(self.ctl[ID_NEXT], "完成(F)")
            user32.EnableWindow(self.ctl[ID_NEXT], True)
            texts = {"h_title": self.app, "h_sub": "安装完成", "h_desc": "Bonfire 已经装好了。"}
        elif n == 2:
            user32.SetWindowTextW(self.ctl[ID_NEXT], "安装中…")
            user32.EnableWindow(self.ctl[ID_NEXT], False)
            texts = {"h_title": self.app, "h_sub": "正在安装", "h_desc": "请稍候，很快就好。"}
        else:
            user32.SetWindowTextW(self.ctl[ID_NEXT], "下一步(N)")
            user32.EnableWindow(self.ctl[ID_NEXT], True)
            texts = {"h_title": self.app, "h_sub": "安装选项",
                     "h_desc": "为 Bonfire 选择安装位置与快捷方式。"}
        for k, v in texts.items():
            user32.SetWindowTextW(self.ctl[k], v)
        user32.InvalidateRect(self.hwnd, None, True)

    # ---------- 行为 ----------
    def _checked(self, ident):
        return user32.SendMessageW(self.ctl[ident], BM_GETCHECK, 0, 0) == BST_CHECKED

    def browse(self):
        try:
            p = self.pick_dir("选择 Bonfire 安装目录", self.dir, self.hwnd)
        except TypeError:
            p = self.pick_dir("选择 Bonfire 安装目录", self.dir)
        if p:
            p = p.rstrip("\\")
            self.dir = p if os.path.basename(p).lower() == self.app.lower() else os.path.join(p, self.app)
            user32.SetWindowTextW(self.ctl["d_edit"], self.dir)
        else:
            user32.MessageBoxW(self.hwnd, "系统目录选择器打不开，直接在输入框里改路径也一样。",
                               self.app, 0x00000040)

    def start_install(self):
        buf = ctypes.create_unicode_buffer(300)
        user32.GetWindowTextW(self.ctl["d_edit"], buf, 300)
        if buf.value.strip():
            self.dir = buf.value.strip()
        self.installing = True
        desk = self._checked(ID_DESK)
        menu = self._checked(ID_MENU)
        self.on_log("wizard install dir=%s desk=%s menu=%s" % (self.dir, desk, menu))
        self.show_page(2)

        def prog(x):
            try:
                user32.SendMessageW(self.ctl["prog"], PBM_SETPOS, int(x * 100), 0)
            except Exception:
                pass

        def work():
            try:
                ok, note = self.do_install(self.dir, desk, menu, self.launch, prog)
                self.result["ok"], self.result["note"] = ok, note
            except Exception:
                import traceback
                self.on_log("EXC " + traceback.format_exc())
                self.result["ok"], self.result["note"] = False, "安装出错"

        th = threading.Thread(target=work)
        th.start()
        while th.is_alive():
            self.pump(0.06)
        th.join()
        user32.SendMessageW(self.ctl["prog"], PBM_SETPOS, 100, 0)
        self.installing = False
        if self.result["ok"]:
            self.on_log("wizard ok %s" % self.result["note"])
            self.show_page(3)
        else:
            user32.MessageBoxW(self.hwnd, "安装失败：\n\n%s" % self.result["note"],
                               self.app, 0x00000030)

    def finish(self):
        if self._checked(ID_RUN):
            try:
                subprocess.Popen([os.path.join(self.dir, self.exe_name)], cwd=self.dir)
            except Exception:
                pass
        self.close()

    def close(self):
        try:
            user32.DestroyWindow(self.hwnd)
        except Exception:
            pass

    def pump(self, sec):
        msg = wintypes.MSG()
        end = time.time() + sec
        while time.time() < end:
            while user32.PeekMessageW(ctypes.byref(msg), None, 0, 0, 1):
                user32.TranslateMessage(ctypes.byref(msg))
                user32.DispatchMessageW(ctypes.byref(msg))
            time.sleep(0.01)

    # ---------- 消息 ----------
    def wndproc(self, h, msg, wp, lp):
        if msg == 0x0138 or msg == 0x0133:   # WM_CTLCOLORSTATIC / EDIT
            gdi32.SetBkMode(wintypes.HDC(lp), 1)
            gdi32.SetTextColor(wintypes.HDC(lp), C_TXT)
            gdi32.SetBkColor(wintypes.HDC(lp), C_BG)
            return self.bg
        if msg == WM_COMMAND:
            cid = wp & 0xFFFF
            if cid == ID_NEXT:
                if self.installing:
                    return 0
                if self.page == 1:
                    self.start_install()
                elif self.page == 3:
                    self.finish()
                return 0
            if cid == ID_CANCEL:
                if not self.installing:
                    self.close()
                return 0
            if cid == ID_BROWSE:
                if not self.installing:
                    self.browse()
                return 0
        if msg == WM_CLOSE:
            if not self.installing:
                self.close()
            return 0
        if msg == WM_DESTROY:
            try:
                user32.PostQuitMessage(0)
            except Exception:
                pass
            return 0
        return user32.DefWindowProcW(h, msg, wp, lp)


def run_wizard(app, exe_name, version, default_dir, do_install, pick_dir, on_log=None, launch=False):
    try:
        user32.SetProcessDPIAware()
        comctl32.InitCommonControls()
    except Exception:
        pass
    if not hasattr(run_wizard, "_cls"):
        proc = WNDPROC(lambda h, m, w, l: _wizard_ref[0].wndproc(h, m, w, l) if _wizard_ref else 0)
        cls = "BonfireInstWnd"
        user32.RegisterClassW(ctypes.byref(_mk_wc(cls, proc)))
        run_wizard._cls = (cls, proc)
    wiz = Wizard(app, exe_name, version, default_dir, do_install, pick_dir, on_log, launch)
    _wizard_ref[0] = wiz
    if not wiz.build():
        return False
    # 消息循环（直到窗口销毁）
    msg = wintypes.MSG()
    while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
        user32.TranslateMessage(ctypes.byref(msg))
        user32.DispatchMessageW(ctypes.byref(msg))
    return True


_wizard_ref = [None]


def _mk_wc(cls, proc):
    class WNDCLASS(ctypes.Structure):
        _fields_ = [("style", ctypes.c_uint),
                    ("lpfnWndProc", WNDPROC),
                    ("cbClsExtra", ctypes.c_int),
                    ("cbWndExtra", ctypes.c_int),
                    ("hInstance", wintypes.HINSTANCE),
                    ("hIcon", wintypes.HICON),
                    ("hCursor", wintypes.HANDLE),
                    ("hbrBackground", wintypes.HBRUSH),
                    ("lpszMenuName", wintypes.LPCWSTR),
                    ("lpszClassName", wintypes.LPCWSTR)]

    brush = gdi32.CreateSolidBrush(0x00FFFFFF)
    cur = user32.LoadCursorW(None, IDC_ARROW)
    return WNDCLASS(0x0001 | 0x0002, proc, 0, 0, kernel32.GetModuleHandleW(None),
                    None, cur, brush, None, cls)
