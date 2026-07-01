# Video Compress Tool

Windows GUI and CLI tool for compressing MP4 videos in place.

## Features

- Bundled `ffmpeg.exe` and `ffprobe.exe`, so the target PC does not need FFmpeg installed.
- GUI mode for choosing a folder and starting compression.
- CLI mode for automation.
- Optional recursive scan for folders named `_video_out`.
- In-place replacement workflow: each video is first written to a temporary file, validated, then moved over the original.

## GUI Usage

Run:

```bat
视频压缩覆盖原文件.exe
```

Choose a folder, select a mode, and start compression.

Modes:

- `original`: keep the original resolution.
- `720p`: downscale videos above 720p.

The checkbox `Only compress videos inside folders named _video_out` lets you choose a parent course folder and process every `_video_out` folder under it.

## CLI Usage

```bat
视频压缩覆盖原文件.exe --path "D:\path\to\course" --mode original --scan-video-out --yes
```

Options:

- `--path`: folder to process.
- `--mode original`: keep resolution.
- `--mode 720p`: downscale videos above 720p.
- `--scan-video-out`: recursively process only folders named `_video_out`.
- `--yes`: skip confirmation.

## Build

```bat
pyinstaller --noconfirm --onefile --windowed --name 视频压缩覆盖原文件 --add-binary "vendor\ffmpeg\ffmpeg.exe;ffmpeg" --add-binary "vendor\ffmpeg\ffprobe.exe;ffmpeg" video_compress_ui.py
```
