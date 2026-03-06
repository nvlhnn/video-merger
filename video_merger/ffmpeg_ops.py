import os
import subprocess

from .models import WatermarkConfig


def run_cmd(cmd: list[str]) -> str:
    if os.name == "nt":
        startupinfo = subprocess.STARTUPINFO()
        startupinfo.dwFlags |= subprocess.STARTF_USESHOWWINDOW
        startupinfo.wShowWindow = getattr(subprocess, "SW_HIDE", 0)
        process = subprocess.run(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            shell=False,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            startupinfo=startupinfo,
        )
    else:
        process = subprocess.run(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            shell=False,
        )
    if process.returncode != 0:
        raise RuntimeError(process.stderr.strip() or process.stdout.strip() or "Command failed")
    return process.stdout


def check_ffmpeg_available() -> None:
    try:
        run_cmd(["ffmpeg", "-version"])
        run_cmd(["ffprobe", "-version"])
    except Exception as err:  # noqa: BLE001
        raise RuntimeError(
            "FFmpeg or FFprobe is not available in PATH. Install FFmpeg and restart the app."
        ) from err


def ffprobe_duration(path: str) -> float:
    cmd = [
        "ffprobe",
        "-v",
        "error",
        "-show_entries",
        "format=duration",
        "-of",
        "default=noprint_wrappers=1:nokey=1",
        path,
    ]
    out = run_cmd(cmd).strip()
    try:
        value = float(out)
    except ValueError as exc:
        raise RuntimeError(f"Could not read duration for file: {path}") from exc

    if value <= 0:
        raise RuntimeError(f"Invalid duration detected for file: {path}")
    return value


def _escape_drawtext(value: str) -> str:
    escaped = value.replace("\\", "\\\\")
    escaped = escaped.replace(":", "\\:")
    escaped = escaped.replace("'", "\\'")
    escaped = escaped.replace("%", "\\%")
    return escaped


def _position_expr(position: str, obj_w: str, obj_h: str, main_w: str, main_h: str) -> tuple[str, str]:
    margin = "20"
    bottom_right_x_margin = "19"
    bottom_right_y_margin = "3"
    if position == "Top Left":
        return margin, margin
    if position == "Top Right":
        return f"{main_w}-{obj_w}-{margin}", margin
    if position == "Bottom Left":
        return margin, f"{main_h}-{obj_h}-{margin}"
    if position == "Center":
        return f"({main_w}-{obj_w})/2", f"({main_h}-{obj_h})/2"
    return f"{main_w}-{obj_w}-{bottom_right_x_margin}", f"{main_h}-{obj_h}-{bottom_right_y_margin}"


def _build_video_base_filter(width: int, height: int, fps: int, multiplier: float) -> str:
    return (
        f"scale={width}:{height}:force_original_aspect_ratio=decrease,"
        f"pad={width}:{height}:(ow-iw)/2:(oh-ih)/2,"
        f"setsar=1,"
        f"fps={fps},"
        f"setpts={multiplier:.10f}*PTS"
    )


def _build_text_filter(base_filter: str, watermark: WatermarkConfig) -> str:
    text = _escape_drawtext(watermark.text)
    x_expr, y_expr = _position_expr(watermark.position, "text_w", "text_h", "w", "h")
    return (
        f"{base_filter},"
        f"drawtext=text='{text}':"
        f"x={x_expr}:y={y_expr}:"
        f"fontsize={watermark.font_size}:"
        f"fontcolor={watermark.font_color}@{watermark.opacity:.3f}:"
        "box=1:boxcolor=black@0.25:boxborderw=8"
    )


def _build_image_filter(base_filter: str, watermark: WatermarkConfig) -> str:
    x_expr, y_expr = _position_expr(
        watermark.position,
        "overlay_w",
        "overlay_h",
        "main_w",
        "main_h",
    )
    return (
        f"[0:v]{base_filter}[base];"
        f"[1:v]format=rgba,colorchannelmixer=aa={watermark.opacity:.3f},"
        f"scale=iw*{watermark.scale:.4f}:ih*{watermark.scale:.4f}[wm];"
        f"[base][wm]overlay={x_expr}:{y_expr}[vout]"
    )


def normalize_segment(
    input_path: str,
    output_path: str,
    target_duration: float,
    width: int,
    height: int,
    fps: int,
    watermark: WatermarkConfig,
) -> None:
    src_duration = ffprobe_duration(input_path)
    multiplier = target_duration / src_duration
    if multiplier <= 0:
        raise RuntimeError(f"Invalid duration multiplier for file: {input_path}")

    base_filter = _build_video_base_filter(width, height, fps, multiplier)

    if watermark.mode == "Text":
        filter_graph = _build_text_filter(base_filter, watermark)
        cmd = [
            "ffmpeg",
            "-y",
            "-i",
            input_path,
            "-vf",
            filter_graph,
            "-t",
            f"{target_duration:.4f}",
            "-an",
            "-c:v",
            "libx264",
            "-preset",
            "fast",
            "-crf",
            "23",
            "-pix_fmt",
            "yuv420p",
            output_path,
        ]
        run_cmd(cmd)
        return

    if watermark.mode == "Image":
        filter_graph = _build_image_filter(base_filter, watermark)
        cmd = [
            "ffmpeg",
            "-y",
            "-i",
            input_path,
            "-i",
            watermark.image_path,
            "-filter_complex",
            filter_graph,
            "-map",
            "[vout]",
            "-t",
            f"{target_duration:.4f}",
            "-an",
            "-c:v",
            "libx264",
            "-preset",
            "fast",
            "-crf",
            "23",
            "-pix_fmt",
            "yuv420p",
            output_path,
        ]
        run_cmd(cmd)
        return

    cmd = [
        "ffmpeg",
        "-y",
        "-i",
        input_path,
        "-vf",
        base_filter,
        "-t",
        f"{target_duration:.4f}",
        "-an",
        "-c:v",
        "libx264",
        "-preset",
        "fast",
        "-crf",
        "23",
        "-pix_fmt",
        "yuv420p",
        output_path,
    ]
    run_cmd(cmd)


def render_watermark_preview(
    input_path: str,
    output_image_path: str,
    width: int,
    height: int,
    watermark: WatermarkConfig,
    preview_width: int = 480,
    preview_height: int = 270,
    seek_seconds: float = 0.5,
) -> None:
    base_filter = _build_video_base_filter(width, height, fps=30, multiplier=1.0)

    if watermark.mode == "Text":
        filter_graph = _build_text_filter(base_filter, watermark)
        final_filter = (
            f"{filter_graph},"
            f"scale={preview_width}:{preview_height}:force_original_aspect_ratio=decrease,"
            f"pad={preview_width}:{preview_height}:(ow-iw)/2:(oh-ih)/2"
        )
        cmd = [
            "ffmpeg",
            "-y",
            "-ss",
            f"{seek_seconds:.3f}",
            "-i",
            input_path,
            "-frames:v",
            "1",
            "-vf",
            final_filter,
            output_image_path,
        ]
        run_cmd(cmd)
        return

    if watermark.mode == "Image":
        filter_graph = _build_image_filter(base_filter, watermark)
        final_filter = (
            f"{filter_graph};"
            f"[vout]scale={preview_width}:{preview_height}:force_original_aspect_ratio=decrease,"
            f"pad={preview_width}:{preview_height}:(ow-iw)/2:(oh-ih)/2[preview]"
        )
        cmd = [
            "ffmpeg",
            "-y",
            "-ss",
            f"{seek_seconds:.3f}",
            "-i",
            input_path,
            "-i",
            watermark.image_path,
            "-frames:v",
            "1",
            "-filter_complex",
            final_filter,
            "-map",
            "[preview]",
            output_image_path,
        ]
        run_cmd(cmd)
        return

    final_filter = (
        f"{base_filter},"
        f"scale={preview_width}:{preview_height}:force_original_aspect_ratio=decrease,"
        f"pad={preview_width}:{preview_height}:(ow-iw)/2:(oh-ih)/2"
    )
    cmd = [
        "ffmpeg",
        "-y",
        "-ss",
        f"{seek_seconds:.3f}",
        "-i",
        input_path,
        "-frames:v",
        "1",
        "-vf",
        final_filter,
        output_image_path,
    ]
    run_cmd(cmd)


def render_video_thumbnail(
    input_path: str,
    output_image_path: str,
    preview_width: int = 112,
    preview_height: int = 64,
    seek_seconds: float = 0.5,
) -> None:
    filter_graph = (
        f"scale={preview_width}:{preview_height}:force_original_aspect_ratio=decrease,"
        f"pad={preview_width}:{preview_height}:(ow-iw)/2:(oh-ih)/2"
    )
    cmd = [
        "ffmpeg",
        "-y",
        "-ss",
        f"{seek_seconds:.3f}",
        "-i",
        input_path,
        "-frames:v",
        "1",
        "-vf",
        filter_graph,
        output_image_path,
    ]
    run_cmd(cmd)


def concat_segments(segment_paths: list[str], output_path: str) -> None:
    inputs: list[str] = []
    labels: list[str] = []
    for idx, path in enumerate(segment_paths):
        inputs.extend(["-i", path])
        labels.append(f"[{idx}:v]")

    filter_complex = "".join(labels) + f"concat=n={len(segment_paths)}:v=1:a=0[v]"

    cmd = [
        "ffmpeg",
        "-y",
        *inputs,
        "-filter_complex",
        filter_complex,
        "-map",
        "[v]",
        "-c:v",
        "libx264",
        "-preset",
        "medium",
        "-crf",
        "20",
        "-pix_fmt",
        "yuv420p",
        output_path,
    ]
    run_cmd(cmd)
