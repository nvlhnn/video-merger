import os
import tempfile
from typing import Callable

from .constants import VIDEO_SLOTS
from .ffmpeg_ops import concat_segments, normalize_segment
from .models import MergeConfig


def _next_available_output_path(output_path: str) -> str:
    if not os.path.exists(output_path):
        return output_path

    base, ext = os.path.splitext(output_path)
    counter = 1
    while True:
        candidate = f"{base}_{counter}{ext}"
        if not os.path.exists(candidate):
            return candidate
        counter += 1


def merge_videos(config: MergeConfig, on_status: Callable[[str], None]) -> None:
    final_output_path = _next_available_output_path(config.output_path)
    if final_output_path != config.output_path:
        config.output_path = final_output_path

    with tempfile.TemporaryDirectory(prefix="video_merger_") as temp_dir:
        segments: list[str] = []
        for idx, (video, target) in enumerate(zip(config.videos, config.target_lengths), start=1):
            on_status(f"Processing video {idx}/{VIDEO_SLOTS}...")
            segment_path = os.path.join(temp_dir, f"segment_{idx}.mp4")
            normalize_segment(
                input_path=video,
                output_path=segment_path,
                target_duration=target,
                width=config.width,
                height=config.height,
                fps=config.fps,
                watermark=config.watermark,
            )
            segments.append(segment_path)

        on_status("Merging segments...")
        concat_segments(segments, config.output_path)
