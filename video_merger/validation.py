import os

from .constants import FIXED_TARGET_LENGTHS, VIDEO_SLOTS, WATERMARK_MODES, WATERMARK_POSITIONS
from .models import MergeConfig, WatermarkConfig


def _parse_positive_float(raw: str, label: str) -> float:
    try:
        value = float(raw)
    except ValueError as exc:
        raise ValueError(f"{label} must be a number.") from exc
    if value <= 0:
        raise ValueError(f"{label} must be greater than 0.")
    return value


def _parse_float_in_range(raw: str, label: str, min_val: float, max_val: float) -> float:
    try:
        value = float(raw)
    except ValueError as exc:
        raise ValueError(f"{label} must be a number.") from exc
    if value < min_val or value > max_val:
        raise ValueError(f"{label} must be between {min_val} and {max_val}.")
    return value


def _parse_positive_int(raw: str, label: str) -> int:
    try:
        value = int(raw)
    except ValueError as exc:
        raise ValueError(f"{label} must be an integer.") from exc
    if value <= 0:
        raise ValueError(f"{label} must be greater than 0.")
    return value


def build_watermark_config(raw: dict) -> WatermarkConfig:
    mode = str(raw["watermark_mode"]).strip()
    if mode not in WATERMARK_MODES:
        raise ValueError("Invalid watermark mode.")

    position = str(raw["watermark_position"]).strip()
    if position not in WATERMARK_POSITIONS:
        raise ValueError("Invalid watermark position.")

    opacity = _parse_float_in_range(str(raw["watermark_opacity"]).strip(), "Watermark opacity", 0.0, 1.0)
    scale = _parse_float_in_range(str(raw["watermark_scale"]).strip(), "Watermark scale", 0.05, 2.0)
    font_size = _parse_positive_int(str(raw["watermark_font_size"]).strip(), "Watermark font size")
    font_color = str(raw["watermark_font_color"]).strip() or "white"

    text = str(raw["watermark_text"]).strip()
    image_path = str(raw["watermark_image_path"]).strip()

    if mode == "Text" and not text:
        raise ValueError("Watermark text is required when mode is Text.")

    if mode == "Image":
        if not image_path:
            raise ValueError("Watermark image path is required when mode is Image.")
        if not os.path.isfile(image_path):
            raise ValueError(f"Watermark image path is invalid: {image_path}")

    return WatermarkConfig(
        mode=mode,
        text=text,
        image_path=image_path,
        position=position,
        opacity=opacity,
        scale=scale,
        font_size=font_size,
        font_color=font_color,
    )


def build_merge_config(raw: dict) -> MergeConfig:
    videos = [str(v).strip() for v in raw["videos"]]
    lengths = [str(v).strip() for v in raw["lengths"]]
    output_path = str(raw["output_path"]).strip()

    if len(videos) != VIDEO_SLOTS or len(lengths) != VIDEO_SLOTS:
        raise ValueError(f"Exactly {VIDEO_SLOTS} videos and lengths are required.")

    if not output_path:
        raise ValueError("Please choose an output file.")

    target_lengths: list[float] = list(FIXED_TARGET_LENGTHS)
    for idx, video in enumerate(videos, start=1):
        if not video:
            raise ValueError(f"Please choose Video {idx}.")
        if not os.path.isfile(video):
            raise ValueError(f"Video {idx} path is invalid: {video}")

    width = _parse_positive_int(str(raw["width"]).strip(), "Width")
    height = _parse_positive_int(str(raw["height"]).strip(), "Height")
    fps = _parse_positive_int(str(raw["fps"]).strip(), "FPS")

    watermark = build_watermark_config(raw)

    return MergeConfig(
        videos=videos,
        target_lengths=target_lengths,
        output_path=output_path,
        width=width,
        height=height,
        fps=fps,
        watermark=watermark,
    )
