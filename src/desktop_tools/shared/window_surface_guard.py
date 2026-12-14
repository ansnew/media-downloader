"""Windows surface-recovery guardian and MSIX StartupTask detection for Tk windows.

Tk 8.6/9.0 on Windows paints asynchronously via Tcl idle callbacks into a
DWM-redirected GDI bitmap. When Windows reallocates or invalidates that
redirection surface (after sleep/wake, monitor power-on, lock/unlock, display
or DPI changes, DWM resets, or an external ShowWindow on a withdrawn Tk
toplevel), the window can appear solid white — including the native HMENU
menubar — until the user manually clicks the tray icon.

This module provides:
- ``inspect_window_surface(widget)``: read native Win32 visibility, iconic
  state, child-window mapping count, rect, and Win32/Tk desync status.
- ``WindowsSurfaceEventWatcher``: a lightweight hidden top-level Win32 message
  window on a daemon thread that listens for system display/power/session/DWM
  recovery broadcasts without touching Tk's own WndProc.
- ``WindowSurfaceGuardian``: attaches to a Tk root window to debounce safe
  non-erasing repaints (``RDW_INVALIDATE | RDW_ALLCHILDREN | RDW_FRAME`` +
  ``DrawMenuBar``) across ``<Map>`` / ``<Visibility>`` / ``<FocusIn>``, system
  wake/unlock events, and periodic Win32/Tk desync self-healing.
- ``is_msix_startup_task_launch()``: pure-ctypes WinRT check for MSIX
  ``desktop:StartupTask`` activation (``ActivationKind_StartupTask == 1020``).
"""

from __future__ import annotations

import ctypes
import sys
import threading
import time
from ctypes import wintypes

from desktop_tools.shared.capture_privacy import force_window_repaint
from desktop_tools.shared.crash_report import log_swallowed

GA_ROOT = 2

WM_DESTROY = 0x0002
WM_CLOSE = 0x0010
WM_SYSCOLORCHANGE = 0x0015
WM_SETTINGCHANGE = 0x001A
WM_DISPLAYCHANGE = 0x007E
WM_POWERBROADCAST = 0x0218
WM_WTSSESSION_CHANGE = 0x02B1
WM_DPICHANGED = 0x02E0
WM_THEMECHANGED = 0x031A
WM_DWMCOMPOSITIONCHANGED = 0x031E

PBT_APMRESUMESUSPEND = 0x0007
PBT_APMRESUMEAUTOMATIC = 0x0012
PBT_POWERSETTINGCHANGE = 0x8013

WTS_CONSOLE_CONNECT = 0x1
WTS_REMOTE_CONNECT = 0x3
WTS_SESSION_UNLOCK = 0x8
NOTIFY_FOR_THIS_SESSION = 0
DEVICE_NOTIFY_WINDOW_HANDLE = 0x00000000

WS_OVERLAPPED = 0x00000000

ACTIVATION_KIND_STARTUP_TASK = 1020


class _GUID(ctypes.Structure):
    _fields_ = [
        ("Data1", wintypes.DWORD),
        ("Data2", wintypes.WORD),
        ("Data3", wintypes.WORD),
        ("Data4", ctypes.c_ubyte * 8),
    ]


# {6FE69556-704A-47A0-8F24-C28D936FDA47}
GUID_CONSOLE_DISPLAY_STATE = _GUID(
    0x6FE69556,
    0x704A,
    0x47A0,
    (ctypes.c_ubyte * 8)(0x8F, 0x24, 0xC2, 0x8D, 0x93, 0x6F, 0xDA, 0x47),
)

# {2B84C20E-AD23-4DDF-93DB-05FFBD7EFCA5}
GUID_SESSION_DISPLAY_STATUS = _GUID(
    0x2B84C20E,
    0xAD23,
    0x4DDF,
    (ctypes.c_ubyte * 8)(0x93, 0xDB, 0x05, 0xFF, 0xBD, 0x7E, 0xFC, 0xA5),
)

# {9D11E77F-9EA6-47AF-A6EC-46784C5BA254} - ABI::Windows::ApplicationModel::IAppInstanceStatics
_IID_IAPP_INSTANCE_STATICS = _GUID(
    0x9D11E77F,
    0x9EA6,
    0x47AF,
    (ctypes.c_ubyte * 8)(0xA6, 0xEC, 0x46, 0x78, 0x4C, 0x5B, 0xA2, 0x54),
)


class _POWERBROADCAST_SETTING(ctypes.Structure):
    _fields_ = [
        ("PowerSetting", _GUID),
        ("DataLength", wintypes.DWORD),
        ("Data", wintypes.DWORD),
    ]


def is_msix_packaged_process() -> bool:
    """Return True when the current process runs with an MSIX package identity."""
    if sys.platform != "win32":
        return False
    try:
        length = ctypes.c_uint32(0)
        rc = ctypes.windll.kernel32.GetCurrentPackageFullName(ctypes.byref(length), None)
        return int(rc) == 122 and int(length.value) > 0
    except Exception:
        return False


def is_msix_startup_task_launch() -> bool:
    """Return True when an MSIX process was activated by a Windows StartupTask.

    Uses ``Windows.ApplicationModel.AppInstance.GetActivatedEventArgs()`` via
    ``combase.dll`` so zero external WinRT packages or PowerShell subprocesses
    are needed. Safely returns False outside MSIX or on any failure.
    """
    if not is_msix_packaged_process():
        return False
    combase = None
    ro_inited = False
    hstr = ctypes.c_void_p()
    factory = ctypes.c_void_p()
    args_ptr = ctypes.c_void_p()
    try:
        combase = ctypes.windll.combase
        combase.RoInitialize.argtypes = [wintypes.DWORD]
        combase.RoInitialize.restype = ctypes.c_long
        combase.RoUninitialize.argtypes = []
        combase.RoUninitialize.restype = None
        combase.WindowsCreateString.argtypes = [wintypes.LPCWSTR, wintypes.UINT, ctypes.POINTER(ctypes.c_void_p)]
        combase.WindowsCreateString.restype = ctypes.c_long
        combase.WindowsDeleteString.argtypes = [ctypes.c_void_p]
        combase.WindowsDeleteString.restype = ctypes.c_long
        combase.RoGetActivationFactory.argtypes = [
            ctypes.c_void_p,
            ctypes.POINTER(_GUID),
            ctypes.POINTER(ctypes.c_void_p),
        ]
        combase.RoGetActivationFactory.restype = ctypes.c_long

        hr_init = int(combase.RoInitialize(0))  # RO_INIT_SINGLETHREADED
        if hr_init in (0, 1):  # S_OK or S_FALSE
            ro_inited = True
        elif (hr_init & 0xFFFFFFFF) != 0x80010106:  # RPC_E_CHANGED_MODE is fine
            return False

        class_name = "Windows.ApplicationModel.AppInstance"
        if int(combase.WindowsCreateString(class_name, len(class_name), ctypes.byref(hstr))) != 0:
            return False

        hr_factory = int(
            combase.RoGetActivationFactory(
                hstr,
                ctypes.byref(_IID_IAPP_INSTANCE_STATICS),
                ctypes.byref(factory),
            )
        )
        if hr_factory != 0 or not factory.value:
            return False

        vtable = ctypes.cast(
            ctypes.cast(factory.value, ctypes.POINTER(ctypes.c_void_p)).contents.value,
            ctypes.POINTER(ctypes.c_void_p),
        )
        get_args_fn = ctypes.WINFUNCTYPE(
            ctypes.c_long,
            ctypes.c_void_p,
            ctypes.POINTER(ctypes.c_void_p),
        )(vtable[7])  # IAppInstanceStatics::GetActivatedEventArgs
        if int(get_args_fn(factory.value, ctypes.byref(args_ptr))) != 0 or not args_ptr.value:
            return False

        args_vtable = ctypes.cast(
            ctypes.cast(args_ptr.value, ctypes.POINTER(ctypes.c_void_p)).contents.value,
            ctypes.POINTER(ctypes.c_void_p),
        )
        get_kind_fn = ctypes.WINFUNCTYPE(
            ctypes.c_long,
            ctypes.c_void_p,
            ctypes.POINTER(ctypes.c_int32),
        )(args_vtable[6])  # IActivatedEventArgs::get_Kind
        kind = ctypes.c_int32(0)
        if int(get_kind_fn(args_ptr.value, ctypes.byref(kind))) != 0:
            return False
        return int(kind.value) == ACTIVATION_KIND_STARTUP_TASK
    except Exception as exc:
        log_swallowed("window_surface_guard.is_msix_startup_task_launch", exc)
        return False
    finally:
        for ptr in (args_ptr, factory):
            if ptr.value:
                try:
                    vt = ctypes.cast(
                        ctypes.cast(ptr.value, ctypes.POINTER(ctypes.c_void_p)).contents.value,
                        ctypes.POINTER(ctypes.c_void_p),
                    )
                    release_fn = ctypes.WINFUNCTYPE(wintypes.ULONG, ctypes.c_void_p)(vt[2])
                    release_fn(ptr.value)
                except Exception as exc:
                    log_swallowed("window_surface_guard.is_msix_startup_task_launch.release", exc)
        if combase is not None and hstr.value:
            try:
                combase.WindowsDeleteString(hstr)
            except Exception as exc:
                log_swallowed("window_surface_guard.is_msix_startup_task_launch.delete_hstring", exc)
        if combase is not None and ro_inited:
            try:
                combase.RoUninitialize()
            except Exception as exc:
                log_swallowed("window_surface_guard.is_msix_startup_task_launch.ro_uninit", exc)


def _typed_user32():
    if sys.platform != "win32":
        return None
    u32 = ctypes.windll.user32
    if not getattr(u32, "_md_surface_guard_typed", False):
        u32.GetAncestor.argtypes = [wintypes.HWND, wintypes.UINT]
        u32.GetAncestor.restype = wintypes.HWND
        u32.IsWindowVisible.argtypes = [wintypes.HWND]
        u32.IsWindowVisible.restype = wintypes.BOOL
        u32.IsIconic.argtypes = [wintypes.HWND]
        u32.IsIconic.restype = wintypes.BOOL
        u32.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
        u32.GetWindowRect.restype = wintypes.BOOL
        u32.EnumChildWindows.argtypes = [wintypes.HWND, ctypes.c_void_p, wintypes.LPARAM]
        u32.EnumChildWindows.restype = wintypes.BOOL
        u32._md_surface_guard_typed = True
    return u32


def inspect_window_surface(widget) -> dict:
    """Return Win32 + Tk visibility diagnostics for a top-level Tk window."""
    result = {
        "exists": False,
        "hwnd": 0,
        "tk_state": "",
        "is_visible": False,
        "is_iconic": False,
        "child_count": 0,
        "visible_child_count": 0,
        "tk_widget_children": 0,
        "rect": None,
        "offscreen": False,
        "desynced": False,
    }
    if widget is None:
        return result
    try:
        if not widget.winfo_exists():
            return result
        result["exists"] = True
        result["tk_state"] = str(widget.state()) if hasattr(widget, "state") else "normal"
        try:
            result["tk_widget_children"] = sum(
                1
                for child in widget.winfo_children()
                if not child.winfo_class() == "Menu"
            )
        except Exception:
            result["tk_widget_children"] = 0
    except Exception:
        return result

    u32 = _typed_user32()
    if u32 is None:
        return result

    try:
        raw_hwnd = int(widget.winfo_id())
        hwnd = int(u32.GetAncestor(raw_hwnd, GA_ROOT) or 0) or raw_hwnd
        result["hwnd"] = hwnd
        is_vis = bool(u32.IsWindowVisible(hwnd))
        is_ico = bool(u32.IsIconic(hwnd))
        result["is_visible"] = is_vis
        result["is_iconic"] = is_ico

        rect = wintypes.RECT()
        if u32.GetWindowRect(hwnd, ctypes.byref(rect)):
            coords = (int(rect.left), int(rect.top), int(rect.right), int(rect.bottom))
            result["rect"] = coords
            if coords[0] <= -10000 or coords[1] <= -10000:
                result["offscreen"] = True

        counts = [0, 0]
        cb_type = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

        def _enum_cb(child_hwnd, _lparam):
            counts[0] += 1
            if u32.IsWindowVisible(child_hwnd):
                counts[1] += 1
            return True

        u32.EnumChildWindows(hwnd, cb_type(_enum_cb), 0)
        result["child_count"] = counts[0]
        result["visible_child_count"] = counts[1]

        # Desync: outer Win32 window is visible on screen (not iconic), yet Tk
        # still thinks it is withdrawn OR zero child HWNDs are mapped/visible.
        if is_vis and not is_ico:
            if result["tk_state"] == "withdrawn":
                result["desynced"] = True
            elif result["tk_widget_children"] > 0 and counts[1] == 0:
                result["desynced"] = True
    except Exception as exc:
        log_swallowed("window_surface_guard.inspect_window_surface", exc)
    return result


class WindowsSurfaceEventWatcher:
    """Background hidden top-level Win32 window listening for display/power/session events.

    Runs on its own daemon thread so it never hooks or interferes with Tk's
    internal WndProc, and notifies ``on_surface_event(reason: str)`` whenever
    Windows wakes from sleep, turns the monitor on, unlocks the session,
    changes displays/DPI/theme, or resets DWM composition.
    """

    def __init__(self, on_surface_event):
        self._on_surface_event = on_surface_event
        self._thread: threading.Thread | None = None
        self._hwnd: int = 0
        self._stop_event = threading.Event()
        self._ready_event = threading.Event()
        self._class_name = f"MediaDownloaderSurfaceWatcher_{id(self)}"

    @property
    def hwnd(self) -> int:
        return self._hwnd

    @property
    def is_running(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    def start(self, wait_timeout: float = 1.0) -> bool:
        if sys.platform != "win32":
            return False
        if self.is_running:
            return True
        self._stop_event.clear()
        self._ready_event.clear()
        self._thread = threading.Thread(
            target=self._run_loop,
            name="win32-surface-watcher",
            daemon=True,
        )
        self._thread.start()
        self._ready_event.wait(timeout=max(0.0, float(wait_timeout)))
        return bool(self._hwnd)

    def stop(self) -> None:
        self._stop_event.set()
        if sys.platform != "win32":
            return
        hwnd = self._hwnd
        if hwnd:
            try:
                user32 = ctypes.windll.user32
                user32.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
                user32.PostMessageW.restype = wintypes.BOOL
                user32.PostMessageW(hwnd, WM_CLOSE, 0, 0)
            except Exception as exc:
                log_swallowed("window_surface_guard.WindowsSurfaceEventWatcher.stop", exc)
        if self._thread is not None and self._thread.is_alive():
            self._thread.join(timeout=1.0)
        self._thread = None

    def _emit(self, reason: str) -> None:
        if self._stop_event.is_set():
            return
        try:
            self._on_surface_event(reason)
        except Exception as exc:
            log_swallowed("window_surface_guard.WindowsSurfaceEventWatcher._emit", exc)

    def _run_loop(self) -> None:
        user32 = ctypes.windll.user32
        kernel32 = ctypes.windll.kernel32
        wtsapi32 = None
        try:
            wtsapi32 = ctypes.windll.wtsapi32
        except Exception as exc:
            log_swallowed("window_surface_guard.WindowsSurfaceEventWatcher.wtsapi32", exc)

        WNDPROC = ctypes.WINFUNCTYPE(
            ctypes.c_ssize_t,
            wintypes.HWND,
            wintypes.UINT,
            wintypes.WPARAM,
            wintypes.LPARAM,
        )

        class WNDCLASSEXW(ctypes.Structure):
            _fields_ = [
                ("cbSize", wintypes.UINT),
                ("style", wintypes.UINT),
                ("lpfnWndProc", WNDPROC),
                ("cbClsExtra", ctypes.c_int),
                ("cbWndExtra", ctypes.c_int),
                ("hInstance", wintypes.HINSTANCE),
                ("hIcon", wintypes.HICON),
                ("hCursor", wintypes.HANDLE),
                ("hbrBackground", wintypes.HBRUSH),
                ("lpszMenuName", wintypes.LPCWSTR),
                ("lpszClassName", wintypes.LPCWSTR),
                ("hIconSm", wintypes.HICON),
            ]

        user32.DefWindowProcW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
        user32.DefWindowProcW.restype = ctypes.c_ssize_t
        user32.RegisterClassExW.argtypes = [ctypes.POINTER(WNDCLASSEXW)]
        user32.RegisterClassExW.restype = wintypes.ATOM
        user32.UnregisterClassW.argtypes = [wintypes.LPCWSTR, wintypes.HINSTANCE]
        user32.UnregisterClassW.restype = wintypes.BOOL
        user32.CreateWindowExW.argtypes = [
            wintypes.DWORD, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD,
            ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
            wintypes.HWND, wintypes.HMENU, wintypes.HINSTANCE, wintypes.LPVOID,
        ]
        user32.CreateWindowExW.restype = wintypes.HWND
        user32.DestroyWindow.argtypes = [wintypes.HWND]
        user32.DestroyWindow.restype = wintypes.BOOL
        user32.GetMessageW.argtypes = [ctypes.POINTER(wintypes.MSG), wintypes.HWND, wintypes.UINT, wintypes.UINT]
        user32.GetMessageW.restype = wintypes.BOOL
        user32.TranslateMessage.argtypes = [ctypes.POINTER(wintypes.MSG)]
        user32.TranslateMessage.restype = wintypes.BOOL
        user32.DispatchMessageW.argtypes = [ctypes.POINTER(wintypes.MSG)]
        user32.DispatchMessageW.restype = ctypes.c_ssize_t
        user32.PostQuitMessage.argtypes = [ctypes.c_int]
        user32.PostQuitMessage.restype = None
        user32.RegisterPowerSettingNotification.argtypes = [
            wintypes.HANDLE,
            ctypes.POINTER(_GUID),
            wintypes.DWORD,
        ]
        user32.RegisterPowerSettingNotification.restype = wintypes.HANDLE
        user32.UnregisterPowerSettingNotification.argtypes = [wintypes.HANDLE]
        user32.UnregisterPowerSettingNotification.restype = wintypes.BOOL
        kernel32.GetModuleHandleW.argtypes = [wintypes.LPCWSTR]
        kernel32.GetModuleHandleW.restype = wintypes.HMODULE

        if wtsapi32 is not None:
            wtsapi32.WTSRegisterSessionNotification.argtypes = [wintypes.HWND, wintypes.DWORD]
            wtsapi32.WTSRegisterSessionNotification.restype = wintypes.BOOL
            wtsapi32.WTSUnRegisterSessionNotification.argtypes = [wintypes.HWND]
            wtsapi32.WTSUnRegisterSessionNotification.restype = wintypes.BOOL

        def _wnd_proc(hwnd, msg, wparam, lparam):
            try:
                if msg == WM_CLOSE:
                    user32.DestroyWindow(hwnd)
                    return 0
                if msg == WM_DESTROY:
                    user32.PostQuitMessage(0)
                    return 0
                if msg == WM_DISPLAYCHANGE:
                    self._emit("WM_DISPLAYCHANGE")
                elif msg == WM_DPICHANGED:
                    self._emit("WM_DPICHANGED")
                elif msg == WM_DWMCOMPOSITIONCHANGED:
                    self._emit("WM_DWMCOMPOSITIONCHANGED")
                elif msg == WM_THEMECHANGED:
                    self._emit("WM_THEMECHANGED")
                elif msg == WM_SYSCOLORCHANGE:
                    self._emit("WM_SYSCOLORCHANGE")
                elif msg == WM_SETTINGCHANGE:
                    self._emit("WM_SETTINGCHANGE")
                elif msg == WM_WTSSESSION_CHANGE:
                    if int(wparam) in (WTS_SESSION_UNLOCK, WTS_CONSOLE_CONNECT, WTS_REMOTE_CONNECT):
                        self._emit(f"WM_WTSSESSION_CHANGE:{int(wparam)}")
                elif msg == WM_POWERBROADCAST:
                    wp = int(wparam)
                    if wp in (PBT_APMRESUMEAUTOMATIC, PBT_APMRESUMESUSPEND):
                        self._emit(f"WM_POWERBROADCAST:{wp}")
                    elif wp == PBT_POWERSETTINGCHANGE and lparam:
                        try:
                            setting = ctypes.cast(lparam, ctypes.POINTER(_POWERBROADCAST_SETTING)).contents
                            # Data != 0 means display turned ON (1) or dimmed (2)
                            if setting.DataLength >= 4 and int(setting.Data) != 0:
                                self._emit(f"WM_POWERSETTING_DISPLAY:{int(setting.Data)}")
                        except Exception as exc:
                            log_swallowed("window_surface_guard._wnd_proc.power_setting", exc)
            except Exception as exc:
                log_swallowed("window_surface_guard._wnd_proc", exc)
            return user32.DefWindowProcW(hwnd, msg, wparam, lparam)

        wndproc_ref = WNDPROC(_wnd_proc)
        hinstance = kernel32.GetModuleHandleW(None)
        wc = WNDCLASSEXW()
        wc.cbSize = ctypes.sizeof(WNDCLASSEXW)
        wc.lpfnWndProc = wndproc_ref
        wc.hInstance = hinstance
        wc.lpszClassName = self._class_name

        atom = user32.RegisterClassExW(ctypes.byref(wc))
        if not atom:
            self._ready_event.set()
            return

        hwnd = 0
        wts_registered = False
        power_handles: list[int] = []
        try:
            # Hidden top-level WS_OVERLAPPED window (NOT HWND_MESSAGE) so
            # Windows delivers top-level broadcasts (WM_DISPLAYCHANGE, etc.).
            hwnd = int(
                user32.CreateWindowExW(
                    0,
                    self._class_name,
                    "MediaDownloaderSurfaceWatcher",
                    WS_OVERLAPPED,
                    0, 0, 0, 0,
                    None,
                    None,
                    hinstance,
                    None,
                )
                or 0
            )
            self._hwnd = hwnd
            if not hwnd:
                self._ready_event.set()
                return

            if wtsapi32 is not None:
                try:
                    wts_registered = bool(wtsapi32.WTSRegisterSessionNotification(hwnd, NOTIFY_FOR_THIS_SESSION))
                except Exception as exc:
                    log_swallowed("window_surface_guard.WTSRegisterSessionNotification", exc)

            for guid in (GUID_CONSOLE_DISPLAY_STATE, GUID_SESSION_DISPLAY_STATUS):
                try:
                    handle = user32.RegisterPowerSettingNotification(
                        hwnd,
                        ctypes.byref(guid),
                        DEVICE_NOTIFY_WINDOW_HANDLE,
                    )
                    if handle:
                        power_handles.append(handle)
                except Exception as exc:
                    log_swallowed("window_surface_guard.RegisterPowerSettingNotification", exc)

            self._ready_event.set()

            msg = wintypes.MSG()
            while not self._stop_event.is_set():
                res = int(user32.GetMessageW(ctypes.byref(msg), None, 0, 0))
                if res <= 0:
                    break
                user32.TranslateMessage(ctypes.byref(msg))
                user32.DispatchMessageW(ctypes.byref(msg))
        except Exception as exc:
            log_swallowed("window_surface_guard.WindowsSurfaceEventWatcher._run_loop", exc)
            self._ready_event.set()
        finally:
            for handle in power_handles:
                try:
                    user32.UnregisterPowerSettingNotification(handle)
                except Exception as exc:
                    log_swallowed("window_surface_guard.UnregisterPowerSettingNotification", exc)
            if wts_registered and wtsapi32 is not None and hwnd:
                try:
                    wtsapi32.WTSUnRegisterSessionNotification(hwnd)
                except Exception as exc:
                    log_swallowed("window_surface_guard.WTSUnRegisterSessionNotification", exc)
            self._hwnd = 0
            try:
                user32.UnregisterClassW(self._class_name, hinstance)
            except Exception as exc:
                log_swallowed("window_surface_guard.UnregisterClassW", exc)


class WindowSurfaceGuardian:
    """Keep a Tk top-level window's DWM surface and menubar cleanly painted.

    Handles:
    - Debounced multi-stage non-erasing repaints on ``<Map>``, ``<Visibility>``,
      ``<FocusIn>``, and explicit ``schedule_repaint()`` calls.
    - System wake / unlock / monitor-on / display-change / DWM-reset recovery
      via ``WindowsSurfaceEventWatcher`` routed onto ``enqueue_ui``.
    - Lightweight periodic Win32/Tk desync watchdog that auto-heals if the
      outer ``TkTopLevel`` becomes visible while Tk thinks it is withdrawn or
      while zero ``TkChild`` windows are visible.
    """

    def __init__(
        self,
        root,
        *,
        enqueue_ui=None,
        on_desync_heal=None,
        enable_system_watcher: bool = True,
        watchdog_interval_ms: int = 1000,
    ):
        self.root = root
        self._enqueue_ui = enqueue_ui
        self._on_desync_heal = on_desync_heal
        self._enable_system_watcher = enable_system_watcher
        self._watchdog_interval_ms = max(200, int(watchdog_interval_ms))
        self._repaint_jobs: list[str] = []
        self._watchdog_job: str | None = None
        self._watcher: WindowsSurfaceEventWatcher | None = None
        self._last_focus_repaint_at = 0.0
        self._last_visibility_repaint_at = 0.0
        self._last_seen_visible = False
        self._stopped = False
        self._bind_ids: list[tuple[str, str]] = []

    def start(self) -> None:
        if self._stopped or self.root is None:
            return
        try:
            if not self.root.winfo_exists():
                return
            for seq, handler in (
                ("<Map>", self._on_map),
                ("<Visibility>", self._on_visibility),
                ("<FocusIn>", self._on_focus_in),
            ):
                bid = self.root.bind(seq, handler, add="+")
                if bid:
                    self._bind_ids.append((seq, bid))
        except Exception as exc:
            log_swallowed("window_surface_guard.WindowSurfaceGuardian.start.bind", exc)

        if self._enable_system_watcher and sys.platform == "win32":
            self._watcher = WindowsSurfaceEventWatcher(self._on_system_surface_event)
            self._watcher.start(wait_timeout=0.5)

        self._schedule_watchdog()

    def stop(self) -> None:
        self._stopped = True
        self._cancel_repaint_jobs()
        if self._watchdog_job is not None:
            try:
                if self.root is not None and self.root.winfo_exists():
                    self.root.after_cancel(self._watchdog_job)
            except Exception as exc:
                log_swallowed("window_surface_guard.WindowSurfaceGuardian.stop.watchdog", exc)
            self._watchdog_job = None
        if self._watcher is not None:
            self._watcher.stop()
            self._watcher = None
        for seq, bid in self._bind_ids:
            try:
                if self.root is not None and self.root.winfo_exists():
                    self.root.unbind(seq, bid)
            except Exception as exc:
                log_swallowed("window_surface_guard.WindowSurfaceGuardian.stop.unbind", exc)
        self._bind_ids.clear()

    def _cancel_repaint_jobs(self) -> None:
        if self.root is None:
            self._repaint_jobs.clear()
            return
        for job in self._repaint_jobs:
            try:
                if self.root.winfo_exists():
                    self.root.after_cancel(job)
            except Exception as exc:
                log_swallowed("window_surface_guard.WindowSurfaceGuardian._cancel_repaint_jobs", exc)
        self._repaint_jobs.clear()

    def repaint_now(self) -> None:
        if self._stopped or self.root is None:
            return
        force_window_repaint(self.root)

    def schedule_repaint(self, delays_ms: tuple[int, ...] = (0, 80, 260)) -> None:
        """Schedule debounced safe repaints so DWM animations settle fully painted."""
        if self._stopped or self.root is None:
            return
        try:
            if not self.root.winfo_exists():
                return
        except Exception:
            return
        self._cancel_repaint_jobs()
        for delay in delays_ms:
            try:
                if delay <= 0:
                    job = self.root.after_idle(self.repaint_now)
                else:
                    job = self.root.after(int(delay), self.repaint_now)
                self._repaint_jobs.append(job)
            except Exception as exc:
                log_swallowed("window_surface_guard.WindowSurfaceGuardian.schedule_repaint", exc)

    def _on_map(self, event) -> None:
        if event.widget is self.root:
            self._last_seen_visible = True
            self.schedule_repaint((0, 80, 260))

    def _on_visibility(self, event) -> None:
        if event.widget is not self.root:
            return
        state = str(getattr(event, "state", "") or "")
        if state == "VisibilityFullyObscured":
            return
        now = time.monotonic()
        if now - self._last_visibility_repaint_at < 0.45:
            return
        self._last_visibility_repaint_at = now
        self.schedule_repaint((0, 90))

    def _on_focus_in(self, event) -> None:
        if event.widget is not self.root:
            return
        now = time.monotonic()
        if now - self._last_focus_repaint_at < 0.50:
            return
        self._last_focus_repaint_at = now
        self.schedule_repaint((0,))

    def _on_system_surface_event(self, _reason: str) -> None:
        if self._stopped:
            return

        def _recover():
            if self._stopped or self.root is None:
                return
            info = inspect_window_surface(self.root)
            if not info["exists"] or not info["is_visible"] or info["is_iconic"]:
                return
            if info["desynced"] and callable(self._on_desync_heal):
                self._on_desync_heal()
                return
            # System wake/unlock/display changes settle over ~150-500ms in DWM.
            self.schedule_repaint((0, 150, 500))

        if callable(self._enqueue_ui):
            try:
                self._enqueue_ui(_recover)
                return
            except Exception as exc:
                log_swallowed("window_surface_guard._on_system_surface_event.enqueue", exc)
        try:
            if self.root is not None and self.root.winfo_exists():
                self.root.after(0, _recover)
        except Exception as exc:
            log_swallowed("window_surface_guard._on_system_surface_event.after", exc)

    def check_surface_health(self) -> dict:
        """Inspect Win32/Tk synchronization once and auto-heal if desynced."""
        info = inspect_window_surface(self.root)
        if not info["exists"]:
            return info

        visible_now = bool(info["is_visible"] and not info["is_iconic"])
        if info["desynced"]:
            if callable(self._on_desync_heal):
                try:
                    self._on_desync_heal()
                except Exception as exc:
                    log_swallowed("window_surface_guard.check_surface_health.heal", exc)
            else:
                try:
                    self.root.deiconify()
                    self.root.state("normal")
                except Exception as exc:
                    log_swallowed("window_surface_guard.check_surface_health.deiconify", exc)
                self.schedule_repaint((0, 80, 260))
        elif visible_now and not self._last_seen_visible:
            # Transitioned from hidden -> visible (possibly via external Win32).
            self.schedule_repaint((0, 80, 260))

        self._last_seen_visible = visible_now
        return info

    def _schedule_watchdog(self) -> None:
        if self._stopped or self.root is None:
            return
        try:
            if not self.root.winfo_exists():
                return
            self._watchdog_job = self.root.after(self._watchdog_interval_ms, self._watchdog_tick)
        except Exception as exc:
            log_swallowed("window_surface_guard._schedule_watchdog", exc)

    def _watchdog_tick(self) -> None:
        self._watchdog_job = None
        if self._stopped:
            return
        try:
            self.check_surface_health()
        finally:
            self._schedule_watchdog()
