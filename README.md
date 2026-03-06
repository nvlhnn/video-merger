# Video Merger (5 Inputs) - Python UI

Desktop Python app with a simple UI to merge exactly 5 videos into one output file.

Each video has a custom target duration in seconds. The app dynamically adjusts clip length by changing playback speed (faster or slower) so each clip matches the requested duration, then concatenates all 5 clips.

This project is modularized, so UI, validation, and FFmpeg logic are separated for easier maintenance.

## Features

- Select 5 input videos
- Set target duration for each video independently
- Choose output path (`.mp4`)
- Configure output resolution and FPS
- Quick aspect-ratio presets: 16:9, 9:16, 1:1, 4:3, 3:4, 21:9, or Custom
- Resolution-ready presets include 1080p/2K for both landscape and portrait, including 9:16 `1080x1920` and `1440x2560`
- Burn-in watermark (customizable):
  - Mode: None, Text, or Image
  - Position: top-left, top-right, bottom-left, bottom-right, center
  - Opacity: 0.0 to 1.0
  - Image scale: 0.05 to 2.0
  - Text style: font size and font color
  - Live thumbnail preview button before merge
- Merge in order: Video 1 -> Video 2 -> Video 3 -> Video 4 -> Video 5

## Requirements

- Python 3.9+
- FFmpeg + FFprobe installed and available in PATH

Check FFmpeg:

```bash
ffmpeg -version
ffprobe -version
```

## Run

```bash
py -3 app.py
```

## Project Structure

- `app.py`: tiny launcher
- `video_merger/main.py`: app bootstrap and startup error handling
- `video_merger/ui.py`: Tkinter UI and user interaction
- `video_merger/validation.py`: input parsing and validation to typed config
- `video_merger/models.py`: dataclasses for merge and watermark config
- `video_merger/merge_service.py`: merge pipeline orchestration
- `video_merger/ffmpeg_ops.py`: FFmpeg/FFprobe command execution and filters

## How Duration Adjustment Works

For each input clip:

1. Read original duration with `ffprobe`
2. Compute speed multiplier = `target_duration / source_duration`
3. Apply `setpts` in FFmpeg to speed up / slow down video
4. Export normalized segments to consistent resolution/FPS
5. Concatenate all segments into the final output

Note: this version merges video only (audio is removed) to ensure robust concatenation.

## Watermark Notes

- Text watermark uses FFmpeg `drawtext`.
- Image watermark is overlaid using FFmpeg `overlay` filter.
- Watermark is applied during segment rendering, then all segments are concatenated.
- Use `Preview Watermark` in the UI to render a quick thumbnail from the first valid selected video.

## Troubleshooting

- `FFmpeg or FFprobe is not available in PATH`
  - Install FFmpeg and add its `bin` folder to your PATH
- Merge fails on startup
  - Verify all 5 inputs exist and each target duration is a valid number > 0
