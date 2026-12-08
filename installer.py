# -*- utf-8 -*-
"""Bonfire 安装程序（单文件 exe）

安装内容：Bonfire.exe + 开源包 zip
默认装到 D:\\Bonfire（不需要管理员）
可选：桌面快捷方式、开始菜单、装完即启动；带卸载入口（注册表 + 卸载.exe）
"""
import argparse
import io
import json
import os
import shutil
import subprocess
import sys
import time
import winreg

APP = "Bonfire"
VER = "1.10.0"
EXE_NAME = "Bonfire.exe"
ZIP_NAME = "bonfire-player-开源包.zip"
UNINST_NAME = "卸载 Bonfire.exe"
REG_PATH = r"Software\Microsoft\Windows\CurrentVersion\Uninstall\Bonfire"
NO_WIN = 0x08000000

BASE = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
LOGF = os.path.join(os.environ.get("TEMP", BASE), "film_installer.log")


def log(msg):
    try:
        with io.open(LOGF, "a", encoding="utf-8") as f:
            f.write("%s %s\n" % (time.strftime("%H:%M:%S"), msg))
    except Exception:
        pass
SELF = os.path.abspath(sys.executable if getattr(sys, "frozen", False) else __file__)


def payload_dir():
    for p in (os.path.join(BASE, "payload"), os.path.join(BASE, "dist")):
        if os.path.isdir(p):
            return p
    return BASE


def default_dir():
    """默认装到 D:\\Bonfire；没有 D 盘就退回用户目录"""
    for root in ("D:\\", "E:\\"):
        try:
            if os.path.isdir(root):
                return os.path.join(root, APP)
        except Exception:
            pass
    return os.path.join(os.environ.get("LOCALAPPDATA") or os.path.expanduser("~"), APP)


def ps_exe():
    """powershell 的绝对路径：从 python 起的进程 PATH 里常常没有它"""
    cands = [os.path.join(os.environ.get("WINDIR", r"C:\Windows"),
                          r"System32\WindowsPowerShell\v1.0\powershell.exe"),
             os.path.join(os.environ.get("WINDIR", r"C:\Windows"),
                          r"SysWOW64\WindowsPowerShell\v1.0\powershell.exe"),
             shutil.which("powershell"), shutil.which("pwsh")]
    for p in cands:
        if p and os.path.exists(p):
            return p
    return None


def hidden_ps(cmd):
    """跑一段 PowerShell，不弹窗；命令走 base64（-EncodedCommand），中文不会被 console 编码改坏"""
    try:
        import base64
        exe = ps_exe()
        if not exe:
            return
        head = "$ProgressPreference='SilentlyContinue';$ErrorActionPreference='Stop';"
        blob = base64.b64encode((chr(0xFEFF) + head + cmd).encode("utf-16-le")).decode("ascii")
        subprocess.run([exe, "-NoProfile", "-NonInteractive", "-WindowStyle", "Hidden",
                        "-EncodedCommand", blob],
                       creationflags=NO_WIN, capture_output=True, timeout=90)
    except Exception:
        pass


def make_shortcut(lnk, target, workdir, icon):
    # 用 WScript.Shell 建 .lnk（避免依赖 pywin32）
    ps = (
        "$s=(New-Object -ComObject WScript.Shell).CreateShortcut('%s');"
        "$s.TargetPath='%s';$s.WorkingDirectory='%s';$s.IconLocation='%s';"
        "$s.Description='Bonfire';$s.Save()"
    ) % (lnk.replace("'", "''"), target.replace("'", "''"),
         workdir.replace("'", "''"), icon.replace("'", "''"))
    hidden_ps(ps)
    return os.path.exists(lnk)


def refresh_autostart(exe):
    """用户已开启开机自启时，安装/升级后把注册表指向新位置"""
    import winreg
    path = r"Software\Microsoft\Windows\CurrentVersion\Run"
    name = "Bonfire"
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, path, 0, winreg.KEY_READ) as k:
            winreg.QueryValueEx(k, name)
    except Exception:
        return False
    try:
        with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, path, 0, winreg.KEY_SET_VALUE) as k:
            winreg.SetValueEx(k, name, 0, winreg.REG_SZ, '"%s"' % exe)
        return True
    except Exception:
        return False


def register_uninstall(dst):
    exe = os.path.join(dst, EXE_NAME)
    un = os.path.join(dst, UNINST_NAME)
    total = 0
    for n in os.listdir(dst):
        p = os.path.join(dst, n)
        try:
            total += os.path.getsize(p)
        except Exception:
            pass
    key = winreg.CreateKey(winreg.HKEY_CURRENT_USER, REG_PATH)
    strs = [("DisplayName", "Bonfire"),
            ("DisplayVersion", VER),
            ("Publisher", "Bonfire"),
            ("DisplayIcon", '"%s",0' % exe),
            ("InstallLocation", dst),
            ("InstallSource", os.path.dirname(os.path.abspath(SELF))),
            ("UninstallString", '"%s" --uninstall' % un),
            ("QuietUninstallString", '"%s" --uninstall --quiet' % un),
            ("ModifyPath", '"%s" --uninstall' % un),
            ("Comments", "Bonfire 篝火 · 小窗音乐播放器")]
    for k, v in strs:
        winreg.SetValueEx(key, k, 0, winreg.REG_SZ, v)
    winreg.SetValueEx(key, "EstimatedSize", 0, winreg.REG_DWORD, int(total / 1024))
    winreg.SetValueEx(key, "NoModify", 0, winreg.REG_DWORD, 1)
    winreg.SetValueEx(key, "NoRepair", 0, winreg.REG_DWORD, 1)
    winreg.CloseKey(key)
    log("uninstall key written %s -> %s" % (REG_PATH, un))


def unregister_uninstall():
    try:
        winreg.DeleteKey(winreg.HKEY_CURRENT_USER, REG_PATH)
    except Exception:
        pass


def copy_self(dst):
    try:
        if getattr(sys, "frozen", False) and os.path.abspath(SELF) != os.path.abspath(os.path.join(dst, UNINST_NAME)):
            shutil.copy2(SELF, os.path.join(dst, UNINST_NAME))
            return True
    except Exception:
        pass
    return False


def do_install(dst, desk=True, menu=True, launch=False, progress=None, logger=None):
    """真正安装：返回 (ok, 说明)"""
    src = payload_dir()
    log("install start dst=%s payload=%s" % (dst, src))
    app_src = os.path.join(src, EXE_NAME)
    zip_src = os.path.join(src, ZIP_NAME)
    if not os.path.exists(app_src):
        log("payload missing: %r" % os.listdir(src))
        return False, "安装包里找不到 %s" % EXE_NAME
    try:
        subprocess.run(["taskkill", "/f", "/im", EXE_NAME], capture_output=True,
                       creationflags=0x08000000)
    except Exception:
        pass
    os.makedirs(dst, exist_ok=True)
    steps = []
    if progress:
        progress(0.05)
    target_exe = os.path.join(dst, EXE_NAME)
    # 覆盖安装时旧进程可能还没完全退干净，等它把文件句柄放开再复制
    for _ in range(40):
        try:
            if not os.path.exists(target_exe):
                break
            with open(target_exe, "ab"):
                pass
            break
        except Exception:
            time.sleep(0.25)
    last = None
    for _ in range(6):
        try:
            shutil.copy2(app_src, target_exe)
            last = None
            break
        except Exception as e:
            last = e
            try:
                subprocess.run(["taskkill", "/f", "/im", EXE_NAME], capture_output=True,
                               creationflags=0x08000000)
            except Exception:
                pass
            time.sleep(0.6)
    if last is not None:
        log("copy exe fail %r" % last)
        return False, "写不进 %s（旧进程还占着，先关掉再装）" % EXE_NAME
    steps.append("主程序")
    try:
        refresh_autostart(os.path.join(dst, EXE_NAME))
    except Exception:
        pass
    if progress:
        progress(0.55)
    if os.path.exists(zip_src):
        shutil.copy2(zip_src, os.path.join(dst, ZIP_NAME))
        steps.append("源码包")
    if progress:
        progress(0.72)
    copy_self(dst)
    icon = os.path.join(dst, EXE_NAME)
    if desk:
        d = os.path.join(os.environ["USERPROFILE"], "Desktop")
        make_shortcut(os.path.join(d, APP + ".lnk"), icon, dst, icon)
        steps.append("桌面快捷方式")
    if progress:
        progress(0.85)
    if menu:
        m = os.path.join(os.environ.get("APPDATA", ""), r"Microsoft\Windows\Start Menu\Programs")
        os.makedirs(m, exist_ok=True)
        make_shortcut(os.path.join(m, APP + ".lnk"), icon, dst, icon)
        steps.append("开始菜单")
    try:
        register_uninstall(dst)
        steps.append("卸载入口")
    except Exception:
        pass
    if progress:
        progress(1.0)
    if launch:
        time.sleep(0.4)
        try:
            subprocess.Popen([os.path.join(dst, EXE_NAME)], cwd=dst)
            steps.append("已启动")
        except Exception as e:
            if logger:
                logger("启动失败 %r" % e)
    return True, "、".join(steps)


def do_uninstall(quiet=False):
    try:
        subprocess.run(["taskkill", "/f", "/im", EXE_NAME], capture_output=True, creationflags=0x08000000)
        import time as _t
        _t.sleep(1.0)
    except Exception:
        pass
    d = default_dir()
    ok = True
    try:
        if os.path.exists(os.path.join(d, UNINST_NAME)):
            pass
    except Exception:
        pass
    for lnk in (os.path.join(os.environ["USERPROFILE"], "Desktop", APP + ".lnk"),
                os.path.join(os.environ.get("APPDATA", ""), r"Microsoft\Windows\Start Menu\Programs", APP + ".lnk")):
        try:
            if os.path.exists(lnk):
                os.remove(lnk)
        except Exception:
            ok = False
    unregister_uninstall()
    try:
        for f in os.listdir(d):
            p = os.path.join(d, f)
            if os.path.abspath(p) == os.path.abspath(SELF):
                continue
            try:
                if os.path.isdir(p):
                    shutil.rmtree(p, ignore_errors=True)
                else:
                    os.remove(p)
            except Exception:
                ok = False
    except Exception:
        ok = False
    # 自己删自己：交给隐藏进程，等本进程退出后清目录
    if os.path.abspath(SELF).startswith(os.path.abspath(d)):
        hidden_ps("Start-Sleep -Milliseconds 900; Remove-Item -LiteralPath '%s' -Force -Recurse -ErrorAction SilentlyContinue"
                  % d.replace("'", "''"))
    return ok


# ---------------- GUI（纯 Win32 ctypes，不依赖 tkinter） ----------------
import ctypes
import threading
from ctypes import wintypes

MB_OK = 0x00000000
MB_YESNO = 0x00000004
MB_ICONQUESTION = 0x00000020
MB_ICONINFORMATION = 0x00000040
MB_ICONWARNING = 0x00000030
IDYES = 6

WS_POPUP = 0x80000000
WS_BORDER = 0x00800000
WS_VISIBLE = 0x10000000
WS_CHILD = 0x40000000
SS_CENTER = 0x00000001
WM_SETFONT = 0x0030
HWND_TOPMOST = -1
SWP_NOMOVE = 0x0002
SWP_NOSIZE = 0x0001
SWP_SHOWWINDOW = 0x0040


def _mb(text, flags=MB_OK | MB_ICONINFORMATION, title=None):
    try:
        return ctypes.windll.user32.MessageBoxW(None, text, title or (APP + " · 安装"), flags)
    except Exception:
        return 0


def _ask(text, title=None):
    return _mb(text, MB_YESNO | MB_ICONQUESTION, title) == IDYES


def pick_dir(title="选择安装位置", start=None):
    """原生「选择文件夹」对话框"""
    try:
        shell32 = ctypes.windll.shell32
        ole32 = ctypes.windll.ole32
        ole32.CoInitialize(None)
        BIF_RETURNONLYFSDIRS = 0x0001
        BIF_NEWDIALOGSTYLE = 0x0040
        BIF_EDITBOX = 0x0010

        class BROWSEINFO(ctypes.Structure):
            _fields_ = [("hwndOwner", wintypes.HWND),
                        ("pidlRoot", ctypes.c_void_p),
                        ("pszDisplayName", wintypes.LPWSTR),
                        ("lpszTitle", wintypes.LPWSTR),
                        ("ulFlags", ctypes.c_uint),
                        ("lpfn", ctypes.c_void_p),
                        ("lParam", wintypes.LPARAM),
                        ("iImage", ctypes.c_int)]

        buf = ctypes.create_unicode_buffer(260)
        bi = BROWSEINFO()
        bi.hwndOwner = None
        bi.pidlRoot = None
        bi.pszDisplayName = ctypes.cast(buf, wintypes.LPWSTR)
        bi.lpszTitle = str(title)
        bi.ulFlags = BIF_RETURNONLYFSDIRS | BIF_NEWDIALOGSTYLE | BIF_EDITBOX
        bi.lpfn = None
        bi.lParam = 0
        bi.iImage = 0
        shell32.SHBrowseForFolderW.restype = ctypes.c_void_p
        pidl = shell32.SHBrowseForFolderW(ctypes.byref(bi))
        if not pidl:
            return None
        out = ctypes.create_unicode_buffer(260)
        ok = shell32.SHGetPathFromIDListW(ctypes.c_void_p(pidl), out)
        try:
            ole32.CoTaskMemFree(ctypes.c_void_p(pidl))
        except Exception:
            pass
        return out.value if ok else None
    except Exception:
        import traceback
        log("pick_dir EXC " + traceback.format_exc())
        return None


def _progress_win(text="正在安装 Bonfire…"):
    """一个居中的小窗，安装期间持续刷新；返回 (hwnd, 关闭函数)"""
    try:
        user32 = ctypes.windll.user32
        gdi32 = ctypes.windll.gdi32
        kernel32 = ctypes.windll.kernel32
        hinst = kernel32.GetModuleHandleW(None)
        WNDPROC = ctypes.WINFUNCTYPE(ctypes.c_long, wintypes.HWND, ctypes.c_uint,
                                     wintypes.WPARAM, wintypes.LPARAM)
        proc = WNDPROC(lambda h, m, w, l: user32.DefWindowProcW(h, m, w, l))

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

        cls = "BonfireInstSplash"
        brush = gdi32.CreateSolidBrush(0x000C1012)   # #12100C
        wc = WNDCLASS(0x0002 | 0x0001, proc, 0, 0, hinst, None, None, brush, None, cls)
        user32.RegisterClassW(ctypes.byref(wc))

        sw = user32.GetSystemMetrics(0)
        sh = user32.GetSystemMetrics(1)
        W, H = 400, 120
        hwnd = user32.CreateWindowExW(0x00000008, cls, "Bonfire 安装",
                                      WS_POPUP | WS_BORDER | WS_VISIBLE,
                                      (sw - W) // 2, (sh - H) // 2, W, H,
                                      None, None, hinst, None)
        if not hwnd:
            return None, (lambda: None), (lambda s: time.sleep(s))
        font = gdi32.CreateFontW(-26, 0, 0, 0, 500, 0, 0, 0, 0, 0, 0, 0, 0, "Microsoft YaHei UI")
        lbl = user32.CreateWindowExW(0, "STATIC", text, WS_CHILD | WS_VISIBLE | SS_CENTER,
                                     0, 36, W, 44, hwnd, None, hinst, None)
        user32.SendMessageW(lbl, WM_SETFONT, font, 1)
        user32.SetWindowPos(hwnd, HWND_TOPMOST, 0, 0, 0, 0,
                            SWP_NOMOVE | SWP_NOSIZE | SWP_SHOWWINDOW)
        user32.UpdateWindow(hwnd)

        def pump(sec):
            end = time.time() + sec
            msg = wintypes.MSG()
            while time.time() < end:
                while user32.PeekMessageW(ctypes.byref(msg), None, 0, 0, 1):
                    user32.TranslateMessage(ctypes.byref(msg))
                    user32.DispatchMessageW(ctypes.byref(msg))
                time.sleep(0.02)

        def close():
            try:
                user32.DestroyWindow(hwnd)
            except Exception:
                pass

        pump(0.25)
        return hwnd, close, pump
    except Exception:
        log("progress window failed")
        return None, (lambda: None), (lambda s: time.sleep(s))


def pick_dir_modern(title="选择安装位置", start=None, owner=None):
    """原生文件夹选择框（BROWSEINFO）：先把自己窗口抬到前台再弹，确保看得见"""
    shell32 = ctypes.windll.shell32
    ole32 = ctypes.windll.ole32
    try:
        ole32.CoInitialize(None)
    except Exception:
        pass
    if owner:
        try:
            ctypes.windll.user32.SetForegroundWindow(owner)
            ctypes.windll.user32.BringWindowToTop(owner)
        except Exception:
            pass
    BIF_RETURNONLYFSDIRS = 0x0001
    BIF_NEWDIALOGSTYLE = 0x0040
    BIF_EDITBOX = 0x0010

    class BROWSEINFO(ctypes.Structure):
        _fields_ = [("hwndOwner", wintypes.HWND),
                    ("pidlRoot", ctypes.c_void_p),
                    ("pszDisplayName", wintypes.LPWSTR),
                    ("lpszTitle", wintypes.LPWSTR),
                    ("ulFlags", ctypes.c_uint),
                    ("lpfn", ctypes.c_void_p),
                    ("lParam", wintypes.LPARAM),
                    ("iImage", ctypes.c_int)]

    buf = ctypes.create_unicode_buffer(260)
    bi = BROWSEINFO()
    bi.hwndOwner = owner
    bi.pidlRoot = None
    bi.pszDisplayName = ctypes.cast(buf, wintypes.LPWSTR)
    bi.lpszTitle = str(title)
    bi.ulFlags = BIF_RETURNONLYFSDIRS | BIF_NEWDIALOGSTYLE | BIF_EDITBOX
    bi.lpfn = None
    bi.lParam = 0
    bi.iImage = 0
    shell32.SHBrowseForFolderW.restype = ctypes.c_void_p
    shell32.SHBrowseForFolderW.argtypes = [ctypes.POINTER(BROWSEINFO)]
    pidl = shell32.SHBrowseForFolderW(ctypes.byref(bi))
    if not pidl:
        return None
    out = ctypes.create_unicode_buffer(520)
    shell32.SHGetPathFromIDListW.argtypes = [ctypes.c_void_p, wintypes.LPWSTR]
    shell32.SHGetPathFromIDListW.restype = ctypes.c_int
    ok = shell32.SHGetPathFromIDListW(ctypes.c_void_p(pidl), out)
    try:
        ole32.CoTaskMemFree(ctypes.c_void_p(pidl))
    except Exception:
        pass
    if owner:
        try:
            ctypes.windll.user32.SetForegroundWindow(owner)
        except Exception:
            pass
    return out.value if ok else None


def pick_dir_any(title="选择安装位置", start=None, owner=None):
    """先试现代选择器，失败退回老式；两者都拿不到就返回 None 让界面提示手输"""
    try:
        ctypes.windll.ole32.CoInitializeEx(None, 0x2)
    except Exception:
        pass
    try:
        p = pick_dir_modern(title, start, owner)
        if p:
            log("pick_dir_modern ok %s" % p)
            return p
        log("pick_dir_modern cancelled")
    except Exception:
        import traceback
        log("pick_dir_modern EXC " + traceback.format_exc().replace("\n", " | "))
    try:
        return pick_dir(title, start)
    except Exception:
        return None


def run_gui(preset=None, launch=False):
    log("gui start preset=%r launch=%s" % (preset, launch))
    import instgui
    instgui.run_wizard(APP, EXE_NAME, VER,
                       preset or default_dir(), do_install, pick_dir_any, log, launch)


def purge_folder(folder):
    """从 TEMP 的副本执行：把安装目录整个删掉，然后自删"""
    import time as _t
    t_start = _t.time()
    for _ in range(70):
        exe_now = os.path.join(folder, EXE_NAME)
        try:
            if os.path.exists(exe_now) and os.path.getmtime(exe_now) > t_start:
                log("purge aborted: 目录里出现了新的安装")
                return False
        except Exception:
            pass
        try:
            shutil.rmtree(folder, ignore_errors=True)
        except Exception:
            pass
        if not os.path.isdir(folder):
            break
        _t.sleep(0.3)
    ok = not os.path.isdir(folder)
    log("purge %s -> %s" % (folder, ok))
    try:
        subprocess.Popen(["cmd", "/c", 'ping -n 2 127.0.0.1 >nul & del /f /q "%s"' % sys.executable],
                         creationflags=0x08000000)
    except Exception:
        pass
    return ok


def run_uninstall_gui(quiet=False):
    target = default_dir()
    if getattr(sys, "frozen", False):
        me_dir = os.path.dirname(os.path.abspath(sys.executable))
        if os.path.exists(os.path.join(me_dir, EXE_NAME)):
            target = me_dir
    if not os.path.isdir(target):
        _mb("没找到安装目录，可能已经卸载过了。", MB_OK | MB_ICONINFORMATION, APP)
        return
    if not quiet and not _ask("要卸载 Bonfire 吗？\n\n会删掉程序、源码包和快捷方式，下载的音乐不受影响。",
                APP + " · 卸载"):
        return
    do_uninstall()
    left = []
    try:
        left = [n for n in os.listdir(target) if n != UNINST_NAME]
    except Exception:
        pass
    log("uninstall done left=%s" % (left,))

    if getattr(sys, "frozen", False):
        try:
            tmp = os.path.join(os.environ.get("TEMP", "."), "_bonfire_uninst_tmp.exe")
            if os.path.exists(tmp):
                os.remove(tmp)
            shutil.copy2(sys.executable, tmp)
            subprocess.Popen([tmp, "--purge", target], creationflags=0x08000000)
            log("purge queued %s" % tmp)
        except Exception:
            import traceback
            log("copy-to-temp failed " + traceback.format_exc())
    if not quiet:
        _mb("卸载完成，文件夹会自动清理。" if not left else "已清理，剩余请手动删除：" + "、".join(left),
            MB_OK | (MB_ICONINFORMATION if not left else MB_ICONWARNING), APP)


def main():
    ap = argparse.ArgumentParser(add_help=False)
    ap.add_argument("--uninstall", action="store_true")
    ap.add_argument("--headless", metavar="DIR")
    ap.add_argument("--no-desk", action="store_true")
    ap.add_argument("--no-menu", action="store_true")
    ap.add_argument("--launch", action="store_true")
    ap.add_argument("--purge", metavar="DIR")
    ap.add_argument("--quiet", action="store_true")
    ap.add_argument("--dir", metavar="DIR")
    a, _ = ap.parse_known_args()
    if a.purge:
        purge_folder(a.purge)
        return
    me = os.path.basename(sys.executable if getattr(sys, "frozen", False) else sys.argv[0])
    if me.startswith("卸载") or "uninst" in me.lower():
        a.uninstall = True
    if a.uninstall:
        run_uninstall_gui(a.quiet)
        return
    if a.headless:
        log("headless mode")
        try:
            ok, note = do_install(a.headless, not a.no_desk, not a.no_menu, a.launch)
        except Exception:
            import traceback
            log("EXC " + traceback.format_exc())
            ok, note = (False, "见日志")
        log("result ok=%s note=%s" % (ok, note))
        print(json.dumps({"ok": ok, "note": note, "dir": a.headless},
                         ensure_ascii=False))
        return
    run_gui(a.dir, a.launch)


if __name__ == "__main__":
    main()




