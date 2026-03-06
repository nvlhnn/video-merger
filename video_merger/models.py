from dataclasses import dataclass


@dataclass
class WatermarkConfig:
    mode: str = "None"
    text: str = ""
    image_path: str = ""
    position: str = "Bottom Right"
    opacity: float = 0.75
    scale: float = 0.6
    font_size: int = 36
    font_color: str = "white"


@dataclass
class MergeConfig:
    videos: list[str]
    target_lengths: list[float]
    output_path: str
    width: int
    height: int
    fps: int
    watermark: WatermarkConfig
