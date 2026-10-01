import importlib
mods = ["yt_dlp", "PIL", "pyperclip", "pystray", "validators", "requests",
        "rembg", "onnxruntime", "customtkinter", "keyboard", "win32api",
        "certifi", "numpy", "pooch"]
missing = []
for m in mods:
    try:
        importlib.import_module(m)
    except Exception:
        missing.append(m)
print("MISSING:", missing if missing else "none")
