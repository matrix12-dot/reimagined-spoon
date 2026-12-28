from __future__ import annotations

import os
import secrets
import shutil
import sys
import threading
import time
import urllib.request
import webbrowser
import tkinter as tk
from tkinter import ttk
from pathlib import Path
import traceback

import uvicorn


APP_URL = "http://127.0.0.1:8000"


def prepare_app() -> None:
    executable_dir = Path(sys.executable).resolve().parent
    data_dir = executable_dir / "data"
    data_dir.mkdir(parents=True, exist_ok=True)

    database_path = data_dir / "flights.db"
    os.environ.setdefault("FLIGHT_DATABASE_PATH", str(database_path))
    os.environ.setdefault("RIHAL_USERNAME", "admin")
    os.environ.setdefault("RIHAL_PASSWORD", "Rihal-Admin-2026")
    os.environ.setdefault("RIHAL_SESSION_SECRET", secrets.token_urlsafe(32))

    if not database_path.exists():
        bundled_database = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent)) / "data" / "flights.db"
        if bundled_database.exists():
            shutil.copy2(bundled_database, database_path)


def open_browser_when_ready() -> None:
    for _ in range(100):
        try:
            with urllib.request.urlopen(APP_URL, timeout=0.25):
                webbrowser.open(APP_URL)
                return
        except Exception:
            time.sleep(0.1)


def main() -> None:
    prepare_app()
    from main import app

    threading.Thread(target=open_browser_when_ready, daemon=True).start()

    def run_server() -> None:
        try:
            uvicorn.run(
                app,
                host="127.0.0.1",
                port=8000,
                log_level="info",
                access_log=False,
                log_config=None,
            )
        except Exception:
            log_path = Path(sys.executable).resolve().parent / "Rihal-startup-error.txt"
            log_path.write_text(traceback.format_exc(), encoding="utf-8")

    server_thread = threading.Thread(
        target=run_server,
        daemon=True,
    )
    server_thread.start()

    root = tk.Tk()
    root.title("رِحال")
    root.geometry("360x180")
    root.resizable(False, False)
    root.attributes("-topmost", True)
    root.after(300, lambda: root.attributes("-topmost", False))

    frame = ttk.Frame(root, padding=24)
    frame.pack(fill="both", expand=True)
    ttk.Label(
        frame,
        text="تعمل رِحال على جهازك",
        font=("Segoe UI", 16, "bold"),
    ).pack(pady=(8, 6))
    ttk.Label(
        frame,
        text="http://127.0.0.1:8000",
        foreground="#5570a8",
    ).pack(pady=(0, 14))
    ttk.Button(
        frame,
        text="فتح البرنامج",
        command=lambda: webbrowser.open_new_tab(APP_URL),
    ).pack(fill="x")

    root.mainloop()


if __name__ == "__main__":
    main()
