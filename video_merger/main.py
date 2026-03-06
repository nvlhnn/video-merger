import tkinter as tk
from tkinter import messagebox

from .ffmpeg_ops import check_ffmpeg_available
from .ui import VideoMergerApp


def run() -> None:
    check_ffmpeg_available()
    root = tk.Tk()
    VideoMergerApp(root)
    root.mainloop()


def run_with_error_dialog() -> None:
    try:
        run()
    except Exception as exc:  # noqa: BLE001
        msg = str(exc)
        print(msg)
        try:
            root = tk.Tk()
            root.withdraw()
            messagebox.showerror("Startup Error", msg)
        except Exception:
            pass


if __name__ == "__main__":
    run_with_error_dialog()
