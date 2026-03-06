VIDEO_SLOTS = 5
DEFAULT_WIDTH = 1280
DEFAULT_HEIGHT = 720
DEFAULT_FPS = 30
FIXED_TARGET_LENGTHS = (5.0, 3.0, 3.0, 3.0, 6.0)

ASPECT_PRESETS = {
    "16:9 (Landscape)": (1280, 720),
    "16:9 (1080p)": (1920, 1080),
    "16:9 (2K QHD)": (2560, 1440),
    "17:9 (2K DCI)": (2048, 1080),
    "9:16 (Portrait)": (720, 1280),
    "9:16 (1080p Portrait)": (1080, 1920),
    "9:16 (2K Portrait)": (1440, 2560),
    "1:1 (Square)": (1080, 1080),
    "4:3 (Landscape)": (1024, 768),
    "3:4 (Portrait)": (768, 1024),
    "21:9 (Ultrawide)": (1680, 720),
    "Custom": None,
}

WATERMARK_MODES = ("None", "Text", "Image")
WATERMARK_POSITIONS = (
    "Top Left",
    "Top Right",
    "Bottom Left",
    "Bottom Right",
    "Center",
)
