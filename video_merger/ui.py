import os
import sys
import tempfile
import threading
import tkinter as tk
from typing import Optional
from tkinter import filedialog, messagebox, ttk

from .constants import (
    ASPECT_PRESETS,
    DEFAULT_FPS,
    FIXED_TARGET_LENGTHS,
    VIDEO_SLOTS,
    WATERMARK_MODES,
    WATERMARK_POSITIONS,
)
from .ffmpeg_ops import render_video_thumbnail, render_watermark_preview
from .merge_service import merge_videos
from .models import MergeConfig
from .validation import build_merge_config, build_watermark_config


def _asset_path(filename: str) -> str:
    """Resolve bundled asset path (works both in dev and PyInstaller bundle)."""
    base = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
    return os.path.join(base, filename)


class VideoMergerApp:
    def __init__(self, root: tk.Tk):
        self.root = root
        self.root.title("Video Merger (5 Videos)")
        self.root.geometry("1020x720")

        self.video_vars = [tk.StringVar() for _ in range(VIDEO_SLOTS)]
        default_lengths = [str(int(length)) for length in FIXED_TARGET_LENGTHS]
        self.length_vars = [tk.StringVar(value=default_lengths[idx]) for idx in range(VIDEO_SLOTS)]
        self.output_var = tk.StringVar(value=os.path.abspath("merged_output.mp4"))

        default_aspect_name = "9:16 (2K Portrait)"
        default_width, default_height = ASPECT_PRESETS[default_aspect_name]

        self.width_var = tk.StringVar(value=str(default_width))
        self.height_var = tk.StringVar(value=str(default_height))
        self.fps_var = tk.StringVar(value=str(DEFAULT_FPS))
        self.aspect_var = tk.StringVar(value=default_aspect_name)

        self.watermark_mode_var = tk.StringVar(value="Image")
        self.watermark_text_var = tk.StringVar(value="")
        self.watermark_image_var = tk.StringVar(value=_asset_path("default_watermark.png"))
        self.watermark_position_var = tk.StringVar(value="Bottom Right")
        self.watermark_opacity_var = tk.StringVar(value="1")
        self.watermark_scale_var = tk.StringVar(value="0.6")
        self.watermark_font_size_var = tk.StringVar(value="36")
        self.watermark_font_color_var = tk.StringVar(value="white")

        self.status_var = tk.StringVar(value="Ready")
        self.merge_btn: Optional[ttk.Button] = None
        self.queue_listbox: Optional[tk.Listbox] = None
        self.project_queue: list[MergeConfig] = []
        self._queue_lock = threading.Lock()
        self._queue_running = False
        self.preview_btn: Optional[ttk.Button] = None
        self.preview_image: Optional[tk.PhotoImage] = None
        self.video_preview_labels: list[ttk.Label] = []
        self.video_preview_images: list[Optional[tk.PhotoImage]] = [None for _ in range(VIDEO_SLOTS)]
        self.video_preview_tokens: list[int] = [0 for _ in range(VIDEO_SLOTS)]
        self.preview_status_var = tk.StringVar(value="Preview not generated")
        self._preview_temp_dir = tempfile.TemporaryDirectory(prefix="video_merger_preview_")
        self._scroll_canvas: Optional[tk.Canvas] = None
        self._scrollable_frame: Optional[ttk.Frame] = None

        self._build_ui()
        self._apply_aspect_preset()
        self.root.protocol("WM_DELETE_WINDOW", self._on_close)

    def _build_ui(self) -> None:
        container = ttk.Frame(self.root)
        container.pack(fill=tk.BOTH, expand=True)

        canvas = tk.Canvas(container, highlightthickness=0)
        scrollbar = ttk.Scrollbar(container, orient="vertical", command=canvas.yview)
        canvas.configure(yscrollcommand=scrollbar.set)

        scrollbar.pack(side=tk.RIGHT, fill=tk.Y)
        canvas.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)

        outer = ttk.Frame(canvas, padding=12)
        canvas_window = canvas.create_window((0, 0), window=outer, anchor="nw")

        def _sync_scroll_region(_event=None) -> None:
            canvas.configure(scrollregion=canvas.bbox("all"))

        def _fit_inner_width(event) -> None:
            canvas.itemconfigure(canvas_window, width=event.width)

        outer.bind("<Configure>", _sync_scroll_region)
        canvas.bind("<Configure>", _fit_inner_width)

        self._scroll_canvas = canvas
        self._scrollable_frame = outer
        self._bind_mousewheel()

        title = ttk.Label(
            outer,
            text="Merge 5 videos with fixed durations (5,3,3,3,6), ratio, and watermark",
            font=("Segoe UI", 11, "bold"),
        )
        title.pack(anchor="w", pady=(0, 10))

        videos_frame = ttk.LabelFrame(outer, text="Input Videos", padding=10)
        videos_frame.pack(fill=tk.X, pady=(0, 10))

        ttk.Label(videos_frame, text="Video File").grid(row=0, column=0, sticky="w", padx=4, pady=4)
        ttk.Label(videos_frame, text="Target Length (fixed sec)").grid(row=0, column=1, sticky="w", padx=4, pady=4)
        ttk.Label(videos_frame, text="Select").grid(row=0, column=2, sticky="w", padx=4, pady=4)
        ttk.Label(videos_frame, text="Preview").grid(row=0, column=3, sticky="w", padx=4, pady=4)
        ttk.Label(videos_frame, text="Order").grid(row=0, column=4, sticky="w", padx=4, pady=4)

        ttk.Button(
            videos_frame,
            text="Browse Multiple",
            command=self._browse_videos_batch,
        ).grid(row=0, column=6, sticky="w", padx=4, pady=4)

        for idx in range(VIDEO_SLOTS):
            ttk.Entry(videos_frame, textvariable=self.video_vars[idx], width=88).grid(
                row=idx + 1, column=0, sticky="we", padx=4, pady=4
            )
            ttk.Entry(videos_frame, textvariable=self.length_vars[idx], width=20, state="readonly").grid(
                row=idx + 1, column=1, sticky="w", padx=4, pady=4
            )
            ttk.Button(
                videos_frame,
                text=f"Browse {idx + 1}",
                command=lambda i=idx: self._browse_video(i),
            ).grid(row=idx + 1, column=2, sticky="w", padx=4, pady=4)
            preview_label = ttk.Label(videos_frame, text="No preview", width=16)
            preview_label.grid(row=idx + 1, column=3, sticky="w", padx=4, pady=4)
            self.video_preview_labels.append(preview_label)
            ttk.Button(
                videos_frame,
                text="Up",
                command=lambda i=idx: self._move_slot(i, -1),
                width=5,
            ).grid(row=idx + 1, column=4, sticky="w", padx=(4, 2), pady=4)
            ttk.Button(
                videos_frame,
                text="Down",
                command=lambda i=idx: self._move_slot(i, 1),
                width=5,
            ).grid(row=idx + 1, column=5, sticky="w", padx=(2, 4), pady=4)

        videos_frame.columnconfigure(0, weight=1)

        settings = ttk.LabelFrame(outer, text="Output Settings", padding=10)
        settings.pack(fill=tk.X, pady=(0, 10))

        ttk.Label(settings, text="Output File").grid(row=0, column=0, sticky="w", padx=4, pady=4)
        ttk.Entry(settings, textvariable=self.output_var, width=88).grid(row=0, column=1, sticky="we", padx=4, pady=4)
        ttk.Button(settings, text="Browse", command=self._browse_output).grid(row=0, column=2, sticky="w", padx=4, pady=4)

        ttk.Label(settings, text="Width").grid(row=1, column=0, sticky="w", padx=4, pady=4)
        ttk.Entry(settings, textvariable=self.width_var, width=10).grid(row=1, column=1, sticky="w", padx=4, pady=4)

        ttk.Label(settings, text="Height").grid(row=1, column=1, sticky="w", padx=(120, 4), pady=4)
        ttk.Entry(settings, textvariable=self.height_var, width=10).grid(row=1, column=1, sticky="w", padx=(170, 4), pady=4)

        ttk.Label(settings, text="FPS").grid(row=1, column=1, sticky="w", padx=(260, 4), pady=4)
        ttk.Entry(settings, textvariable=self.fps_var, width=10).grid(row=1, column=1, sticky="w", padx=(295, 4), pady=4)

        ttk.Label(settings, text="Aspect Ratio").grid(row=2, column=0, sticky="w", padx=4, pady=4)
        aspect_menu = ttk.Combobox(
            settings,
            textvariable=self.aspect_var,
            values=list(ASPECT_PRESETS.keys()),
            state="readonly",
            width=24,
        )
        aspect_menu.grid(row=2, column=1, sticky="w", padx=4, pady=4)
        aspect_menu.bind("<<ComboboxSelected>>", self._apply_aspect_preset)

        settings.columnconfigure(1, weight=1)

        watermark_frame = ttk.LabelFrame(outer, text="Watermark", padding=10)
        watermark_frame.pack(fill=tk.X, pady=(0, 10))

        ttk.Label(watermark_frame, text="Mode").grid(row=0, column=0, sticky="w", padx=4, pady=4)
        mode_menu = ttk.Combobox(
            watermark_frame,
            textvariable=self.watermark_mode_var,
            values=WATERMARK_MODES,
            state="readonly",
            width=10,
        )
        mode_menu.grid(row=0, column=1, sticky="w", padx=4, pady=4)
        mode_menu.bind("<<ComboboxSelected>>", self._toggle_watermark_inputs)

        ttk.Label(watermark_frame, text="Position").grid(row=0, column=2, sticky="w", padx=4, pady=4)
        position_menu = ttk.Combobox(
            watermark_frame,
            textvariable=self.watermark_position_var,
            values=WATERMARK_POSITIONS,
            state="readonly",
            width=14,
        )
        position_menu.grid(row=0, column=3, sticky="w", padx=4, pady=4)

        ttk.Label(watermark_frame, text="Opacity (0-1)").grid(row=0, column=4, sticky="w", padx=4, pady=4)
        ttk.Entry(watermark_frame, textvariable=self.watermark_opacity_var, width=8).grid(
            row=0, column=5, sticky="w", padx=4, pady=4
        )

        ttk.Label(watermark_frame, text="Scale (image)").grid(row=0, column=6, sticky="w", padx=4, pady=4)
        ttk.Entry(watermark_frame, textvariable=self.watermark_scale_var, width=8).grid(
            row=0, column=7, sticky="w", padx=4, pady=4
        )

        ttk.Label(watermark_frame, text="Text").grid(row=1, column=0, sticky="w", padx=4, pady=4)
        self.watermark_text_entry = ttk.Entry(watermark_frame, textvariable=self.watermark_text_var, width=40)
        self.watermark_text_entry.grid(row=1, column=1, columnspan=3, sticky="we", padx=4, pady=4)

        ttk.Label(watermark_frame, text="Font Size").grid(row=1, column=4, sticky="w", padx=4, pady=4)
        self.watermark_font_size_entry = ttk.Entry(
            watermark_frame,
            textvariable=self.watermark_font_size_var,
            width=8,
        )
        self.watermark_font_size_entry.grid(row=1, column=5, sticky="w", padx=4, pady=4)

        ttk.Label(watermark_frame, text="Font Color").grid(row=1, column=6, sticky="w", padx=4, pady=4)
        self.watermark_font_color_entry = ttk.Entry(
            watermark_frame,
            textvariable=self.watermark_font_color_var,
            width=10,
        )
        self.watermark_font_color_entry.grid(row=1, column=7, sticky="w", padx=4, pady=4)

        ttk.Label(watermark_frame, text="Image").grid(row=2, column=0, sticky="w", padx=4, pady=4)
        self.watermark_image_entry = ttk.Entry(
            watermark_frame,
            textvariable=self.watermark_image_var,
            width=70,
        )
        self.watermark_image_entry.grid(row=2, column=1, columnspan=6, sticky="we", padx=4, pady=4)
        self.watermark_image_btn = ttk.Button(watermark_frame, text="Browse", command=self._browse_watermark_image)
        self.watermark_image_btn.grid(row=2, column=7, sticky="w", padx=4, pady=4)

        self.preview_btn = ttk.Button(watermark_frame, text="Preview Watermark", command=self._start_preview)
        self.preview_btn.grid(row=3, column=0, sticky="w", padx=4, pady=6)

        ttk.Label(watermark_frame, textvariable=self.preview_status_var).grid(
            row=3,
            column=1,
            columnspan=3,
            sticky="w",
            padx=4,
            pady=6,
        )

        self.preview_panel = ttk.Label(watermark_frame, text="Preview will appear here", anchor="center")
        self.preview_panel.grid(row=4, column=0, columnspan=8, sticky="we", padx=4, pady=6)

        watermark_frame.columnconfigure(1, weight=1)

        actions = ttk.Frame(outer)
        actions.pack(fill=tk.X, pady=(0, 8))
        self.merge_btn = ttk.Button(actions, text="Export", command=self._export)
        self.merge_btn.pack(side=tk.LEFT)
        ttk.Label(actions, textvariable=self.status_var).pack(side=tk.LEFT, padx=12)

        queue_frame = ttk.LabelFrame(outer, text="Queue", padding=10)
        queue_frame.pack(fill=tk.X, pady=(0, 8))
        self.queue_listbox = tk.Listbox(queue_frame, height=5)
        self.queue_listbox.pack(fill=tk.X)
        self._refresh_queue_listbox()

        info = ttk.Label(
            outer,
            text=(
                "Duration is adjusted by speed change. Fixed durations are 5s, 3s, 3s, 3s, 6s."
                " Watermark can be text or image and is burned into output."
            ),
            foreground="#444",
        )
        info.pack(anchor="w")

        self._toggle_watermark_inputs()

    def _bind_mousewheel(self) -> None:
        self.root.bind_all("<MouseWheel>", self._on_mousewheel)
        self.root.bind_all("<Button-4>", self._on_mousewheel)
        self.root.bind_all("<Button-5>", self._on_mousewheel)

    def _is_in_scroll_area(self, widget: Optional[tk.Misc]) -> bool:
        if widget is None or self._scroll_canvas is None:
            return False

        current: Optional[tk.Misc] = widget
        while current is not None:
            if current == self._scroll_canvas or current == self._scrollable_frame:
                return True
            current = current.master
        return False

    def _on_mousewheel(self, event) -> None:
        if self._scroll_canvas is None:
            return

        hovered_widget = self.root.winfo_containing(self.root.winfo_pointerx(), self.root.winfo_pointery())
        if not self._is_in_scroll_area(hovered_widget):
            return

        if hasattr(event, "delta") and event.delta:
            step = -1 if event.delta > 0 else 1
            self._scroll_canvas.yview_scroll(step, "units")
            return

        if getattr(event, "num", None) == 4:
            self._scroll_canvas.yview_scroll(-1, "units")
        elif getattr(event, "num", None) == 5:
            self._scroll_canvas.yview_scroll(1, "units")

    def _collect_raw_config(self) -> dict:
        return {
            "videos": [v.get() for v in self.video_vars],
            "lengths": [l.get() for l in self.length_vars],
            "output_path": self.output_var.get(),
            "width": self.width_var.get(),
            "height": self.height_var.get(),
            "fps": self.fps_var.get(),
            "watermark_mode": self.watermark_mode_var.get(),
            "watermark_text": self.watermark_text_var.get(),
            "watermark_image_path": self.watermark_image_var.get(),
            "watermark_position": self.watermark_position_var.get(),
            "watermark_opacity": self.watermark_opacity_var.get(),
            "watermark_scale": self.watermark_scale_var.get(),
            "watermark_font_size": self.watermark_font_size_var.get(),
            "watermark_font_color": self.watermark_font_color_var.get(),
        }

    def _apply_aspect_preset(self, _event=None) -> None:
        preset = ASPECT_PRESETS.get(self.aspect_var.get())
        if preset is None:
            return
        width, height = preset
        self.width_var.set(str(width))
        self.height_var.set(str(height))

    def _toggle_watermark_inputs(self, _event=None) -> None:
        mode = self.watermark_mode_var.get()

        text_state = "normal" if mode == "Text" else "disabled"
        image_state = "normal" if mode == "Image" else "disabled"

        self.watermark_text_entry.configure(state=text_state)
        self.watermark_font_size_entry.configure(state=text_state)
        self.watermark_font_color_entry.configure(state=text_state)

        self.watermark_image_entry.configure(state=image_state)
        self.watermark_image_btn.configure(state=image_state)

    def _browse_video(self, idx: int) -> None:
        path = filedialog.askopenfilename(
            title=f"Select Video {idx + 1}",
            filetypes=[
                ("Video files", "*.mp4 *.mov *.mkv *.avi *.webm *.m4v"),
                ("All files", "*.*"),
            ],
        )
        if path:
            self._set_video_slot(idx, path)

    def _browse_videos_batch(self) -> None:
        paths = filedialog.askopenfilenames(
            title="Select videos in desired order",
            filetypes=[
                ("Video files", "*.mp4 *.mov *.mkv *.avi *.webm *.m4v"),
                ("All files", "*.*"),
            ],
        )
        if not paths:
            return

        selected_paths = list(paths)
        if len(selected_paths) > VIDEO_SLOTS:
            messagebox.showwarning(
                "Too Many Videos",
                f"Only the first {VIDEO_SLOTS} selected files will be used.",
            )
            selected_paths = selected_paths[:VIDEO_SLOTS]

        for var in self.video_vars:
            var.set("")
        for idx in range(VIDEO_SLOTS):
            self._clear_video_preview(idx)

        for idx, path in enumerate(selected_paths):
            self._set_video_slot(idx, path)

    def _set_video_slot(self, idx: int, path: str) -> None:
        self.video_vars[idx].set(path)
        self._request_video_preview(idx, path)

    def _clear_video_preview(self, idx: int) -> None:
        self.video_preview_tokens[idx] += 1
        self.video_preview_images[idx] = None
        if idx < len(self.video_preview_labels):
            self.video_preview_labels[idx].configure(image="", text="No preview")

    def _request_video_preview(self, idx: int, path: str) -> None:
        clean_path = path.strip()
        if not clean_path or not os.path.isfile(clean_path):
            self._clear_video_preview(idx)
            return

        self.video_preview_tokens[idx] += 1
        token = self.video_preview_tokens[idx]
        if idx < len(self.video_preview_labels):
            self.video_preview_labels[idx].configure(image="", text="Loading...")

        thumbnail_path = os.path.join(self._preview_temp_dir.name, f"slot_{idx}_{token}.png")
        worker = threading.Thread(
            target=self._video_preview_worker,
            args=(idx, clean_path, thumbnail_path, token),
            daemon=True,
        )
        worker.start()

    def _video_preview_worker(self, idx: int, source_path: str, thumbnail_path: str, token: int) -> None:
        try:
            render_video_thumbnail(source_path, thumbnail_path)
            self.root.after(0, lambda: self._on_video_preview_success(idx, thumbnail_path, token))
        except Exception:
            self.root.after(0, lambda: self._on_video_preview_failure(idx, token))

    def _on_video_preview_success(self, idx: int, thumbnail_path: str, token: int) -> None:
        if self.video_preview_tokens[idx] != token:
            return
        try:
            image = tk.PhotoImage(file=thumbnail_path)
        except Exception:
            self._on_video_preview_failure(idx, token)
            return

        self.video_preview_images[idx] = image
        if idx < len(self.video_preview_labels):
            self.video_preview_labels[idx].configure(image=image, text="")

    def _on_video_preview_failure(self, idx: int, token: int) -> None:
        if self.video_preview_tokens[idx] != token:
            return
        self.video_preview_images[idx] = None
        if idx < len(self.video_preview_labels):
            self.video_preview_labels[idx].configure(image="", text="No preview")

    def _move_slot(self, idx: int, delta: int) -> None:
        target = idx + delta
        if target < 0 or target >= VIDEO_SLOTS:
            return

        current_video = self.video_vars[idx].get()
        target_video = self.video_vars[target].get()

        self.video_vars[idx].set(target_video)
        self.video_vars[target].set(current_video)

        self._request_video_preview(idx, self.video_vars[idx].get())
        self._request_video_preview(target, self.video_vars[target].get())

    def _refresh_queue_listbox(self) -> None:
        if self.queue_listbox is None:
            return

        self.queue_listbox.delete(0, tk.END)
        with self._queue_lock:
            queue_snapshot = list(self.project_queue)
            queue_running = self._queue_running

        if queue_running:
            self.queue_listbox.insert(tk.END, "[Running background queue]")

        if not queue_snapshot:
            if not queue_running:
                self.queue_listbox.insert(tk.END, "Queue is empty")
            return

        for idx, cfg in enumerate(queue_snapshot, start=1):
            self.queue_listbox.insert(tk.END, f"{idx}. {os.path.basename(cfg.output_path)}")

    def _export(self) -> None:
        try:
            config = build_merge_config(self._collect_raw_config())
        except ValueError as err:
            messagebox.showerror("Input Error", str(err))
            return

        with self._queue_lock:
            self.project_queue.append(config)

        self._refresh_queue_listbox()
        with self._queue_lock:
            if not self._queue_running:
                self._queue_running = True
                threading.Thread(target=self._queue_worker, daemon=True).start()
                self.status_var.set(f"Export started in background: {os.path.basename(config.output_path)}")
            else:
                self.status_var.set(f"Queued in background: {os.path.basename(config.output_path)}")

        self._refresh_queue_listbox()

    def _queue_worker(self) -> None:
        success_paths: list[str] = []
        failures: list[str] = []
        processed_count = 0

        while True:
            with self._queue_lock:
                if not self.project_queue:
                    break
                config = self.project_queue.pop(0)
                pending_after_pop = len(self.project_queue)

            processed_count += 1

            self.root.after(0, self._refresh_queue_listbox)

            def _queue_status(msg: str, idx: int = processed_count, pending: int = pending_after_pop) -> None:
                self._update_status(f"Queue job {idx} (pending {pending}) - {msg}")

            try:
                merge_videos(config, _queue_status)
                success_paths.append(config.output_path)
            except Exception as err:  # noqa: BLE001
                failures.append(f"Queue item {processed_count}: {err}")

        self.root.after(0, lambda: self._finish_queue_ui(success_paths, failures))

    def _finish_queue_ui(self, success_paths: list[str], failures: list[str]) -> None:
        with self._queue_lock:
            self._queue_running = False
        self._refresh_queue_listbox()

        if failures:
            self.status_var.set(f"Queue finished with {len(failures)} error(s)")
            detail = "\n".join(failures)
            messagebox.showerror("Queue Finished with Errors", detail)
            return

        self.status_var.set(f"Queue complete: {len(success_paths)} item(s) processed")
        if success_paths:
            detail = "\n".join(success_paths)
            messagebox.showinfo("Queue Finished", f"Created outputs:\n\n{detail}")

    def _browse_output(self) -> None:
        path = filedialog.asksaveasfilename(
            title="Save merged video as",
            defaultextension=".mp4",
            filetypes=[("MP4 file", "*.mp4")],
        )
        if path:
            self.output_var.set(path)

    def _browse_watermark_image(self) -> None:
        path = filedialog.askopenfilename(
            title="Select watermark image",
            filetypes=[
                ("Image files", "*.png *.jpg *.jpeg *.webp"),
                ("All files", "*.*"),
            ],
        )
        if path:
            self.watermark_image_var.set(path)

    def _resolve_preview_source_video(self) -> str:
        for var in self.video_vars:
            candidate = var.get().strip()
            if candidate and os.path.isfile(candidate):
                return candidate
        raise ValueError("Pick at least one valid input video to generate preview.")

    def _set_preview_busy(self, busy: bool) -> None:
        if self.preview_btn is not None:
            self.preview_btn.configure(state=(tk.DISABLED if busy else tk.NORMAL))

    def _collect_preview_context(self) -> tuple[str, int, int]:
        source_video = self._resolve_preview_source_video()
        try:
            width = int(self.width_var.get().strip())
            height = int(self.height_var.get().strip())
        except ValueError as exc:
            raise ValueError("Width and Height must be integers for preview.") from exc
        if width <= 0 or height <= 0:
            raise ValueError("Width and Height must be greater than 0 for preview.")
        return source_video, width, height

    def _compute_preview_size(self, width: int, height: int) -> tuple[int, int]:
        max_side = 420
        if width >= height:
            preview_width = max_side
            preview_height = max(1, round(max_side * (height / width)))
        else:
            preview_height = max_side
            preview_width = max(1, round(max_side * (width / height)))
        return preview_width, preview_height

    def _start_preview(self) -> None:
        try:
            watermark = build_watermark_config(self._collect_raw_config())
            source_video, width, height = self._collect_preview_context()
        except ValueError as err:
            messagebox.showerror("Preview Error", str(err))
            return

        self._set_preview_busy(True)
        self.preview_status_var.set("Rendering preview...")
        worker = threading.Thread(
            target=self._preview_worker,
            args=(source_video, width, height, watermark),
            daemon=True,
        )
        worker.start()

    def _preview_worker(self, source_video: str, width: int, height: int, watermark) -> None:
        try:
            output_png = os.path.join(self._preview_temp_dir.name, "watermark_preview.png")
            preview_width, preview_height = self._compute_preview_size(width, height)
            render_watermark_preview(
                input_path=source_video,
                output_image_path=output_png,
                width=width,
                height=height,
                watermark=watermark,
                preview_width=preview_width,
                preview_height=preview_height,
            )
            self.root.after(0, lambda: self._on_preview_success(output_png))
        except Exception as err:  # noqa: BLE001
            self.root.after(0, lambda: self._on_preview_failure(str(err)))

    def _on_preview_success(self, output_png: str) -> None:
        try:
            image = tk.PhotoImage(file=output_png)
        except Exception as err:  # noqa: BLE001
            self._on_preview_failure(f"Preview rendered but cannot load image: {err}")
            return

        self.preview_image = image
        self.preview_panel.configure(image=self.preview_image, text="")
        self.preview_status_var.set("Preview updated")
        self._set_preview_busy(False)

    def _on_preview_failure(self, error_message: str) -> None:
        self.preview_status_var.set("Preview failed")
        self._set_preview_busy(False)
        messagebox.showerror("Preview Error", error_message)

    def _on_close(self) -> None:
        try:
            self._preview_temp_dir.cleanup()
        except Exception:
            pass
        self.root.destroy()

    def _update_status(self, message: str) -> None:
        self.root.after(0, lambda: self.status_var.set(message))
