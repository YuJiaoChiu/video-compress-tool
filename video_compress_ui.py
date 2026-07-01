import argparse
import os
import sys
import shutil
import subprocess
import threading
from datetime import datetime
from pathlib import Path
import tkinter as tk
from tkinter import filedialog, messagebox, ttk


def find_command(name: str) -> str:
    bundled = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent)) / "ffmpeg" / f"{name}.exe"
    if bundled.exists():
        return str(bundled)

    path = shutil.which(name)
    if not path:
        raise RuntimeError(f"Required command not found: {name}")
    return path


def ffprobe_height(ffprobe: str, file_path: str) -> int:
    result = subprocess.run(
        [
            ffprobe,
            "-v",
            "error",
            "-select_streams",
            "v:0",
            "-show_entries",
            "stream=height",
            "-of",
            "csv=p=0",
            file_path,
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    return int(result.stdout.strip())


def ffprobe_duration(ffprobe: str, file_path: str) -> str:
    result = subprocess.run(
        [
            ffprobe,
            "-v",
            "error",
            "-show_entries",
            "format=duration",
            "-of",
            "csv=p=0",
            file_path,
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    return result.stdout.strip()


def collect_video_files(source_dir: str, scan_video_out: bool) -> list[Path]:
    root = Path(source_dir)
    if not scan_video_out:
        return sorted(root.glob("*.mp4"))

    video_dirs = [path for path in root.rglob("_video_out") if path.is_dir()]
    if root.name == "_video_out":
        video_dirs.insert(0, root)

    seen: set[Path] = set()
    files: list[Path] = []
    for video_dir in video_dirs:
        resolved_dir = video_dir.resolve()
        if resolved_dir in seen:
            continue
        seen.add(resolved_dir)
        files.extend(sorted(video_dir.glob("*.mp4")))
    return files


def compress_one_file(
    ffmpeg: str,
    ffprobe: str,
    file_path: Path,
    target_height: int,
    log_func,
) -> float:
    temp_dir = file_path.parent / ".__compressing"
    temp_dir.mkdir(exist_ok=True)
    temp_path = temp_dir / file_path.name
    partial_path = Path(str(temp_path) + ".partial.mp4")

    try:
        if temp_path.exists():
            temp_path.unlink()
        if partial_path.exists():
            partial_path.unlink()

        height = ffprobe_height(ffprobe, str(file_path))
        args = [ffmpeg, "-y", "-hide_banner"]

        if target_height > 0 and height > target_height:
            args += ["-hwaccel", "cuda", "-hwaccel_output_format", "cuda"]

        args += ["-i", str(file_path), "-map", "0"]

        if target_height > 0 and height > target_height:
            args += ["-vf", f"scale_cuda=-2:{target_height}"]

        args += [
            "-c:v",
            "h264_nvenc",
            "-preset",
            "p1",
            "-rc",
            "vbr",
            "-cq",
            "27",
            "-b:v",
            "0",
            "-maxrate",
            "5M",
            "-bufsize",
            "10M",
            "-c:a",
            "copy",
            "-c:s",
            "copy",
            "-movflags",
            "+faststart",
            str(partial_path),
        ]

        proc = subprocess.run(args, capture_output=True, text=True)
        if proc.returncode != 0:
            raise RuntimeError(f"ffmpeg failed on {file_path}\n{proc.stderr}")

        duration = ffprobe_duration(ffprobe, str(partial_path))
        if not duration:
            raise RuntimeError(f"Validation failed on {file_path}")

        shutil.move(str(partial_path), str(temp_path))
        file_path.unlink()
        shutil.move(str(temp_path), str(file_path))

        size_mb = round(file_path.stat().st_size / 1024 / 1024, 1)
        log_func(f"Done {file_path} -> {size_mb} MB")
        return size_mb
    finally:
        if temp_dir.exists():
            shutil.rmtree(temp_dir, ignore_errors=True)


class VideoCompressApp:
    def __init__(self, root: tk.Tk) -> None:
        self.root = root
        self.root.title("Video Compress Tool")
        self.root.geometry("760x540")

        self.tool_dir = Path(__file__).resolve().parent
        self.log_dir = self.tool_dir / "video-compress-logs"
        self.log_dir.mkdir(exist_ok=True)
        self.log_file = self.log_dir / f"compress_{datetime.now():%Y%m%d_%H%M%S}.log"

        self.folder_var = tk.StringVar()
        self.mode_var = tk.StringVar(value="original")
        self.status_var = tk.StringVar(value="Status: waiting")
        self.scan_video_out_var = tk.BooleanVar(value=True)

        self.build_ui()

    def build_ui(self) -> None:
        tk.Label(self.root, text="Folder:").place(x=20, y=22)
        tk.Entry(self.root, textvariable=self.folder_var, width=78).place(x=90, y=20)
        self.browse_button = tk.Button(self.root, text="Browse", command=self.choose_folder)
        self.browse_button.place(x=660, y=16, width=80, height=30)

        tk.Label(self.root, text="Mode:").place(x=20, y=62)
        mode_box = ttk.Combobox(
            self.root,
            textvariable=self.mode_var,
            values=["original", "720p"],
            state="readonly",
            width=16,
        )
        mode_box.place(x=90, y=60)

        tk.Label(
            self.root,
            text="original keeps resolution. 720p downsizes videos above 720p.",
        ).place(x=250, y=62)

        self.scan_check = tk.Checkbutton(
            self.root,
            text="Only compress videos inside folders named _video_out",
            variable=self.scan_video_out_var,
        )
        self.scan_check.place(x=20, y=86)

        self.start_button = tk.Button(
            self.root,
            text="Compress and replace originals",
            command=self.start_compress,
        )
        self.start_button.place(x=20, y=116, width=240, height=34)

        tk.Label(self.root, textvariable=self.status_var).place(x=280, y=123)

        self.log_box = tk.Text(self.root, wrap="word")
        self.log_box.place(x=20, y=166, width=720, height=344)

    def choose_folder(self) -> None:
        folder = filedialog.askdirectory()
        if folder:
            self.folder_var.set(folder)

    def write_log(self, message: str) -> None:
        line = f"{datetime.now():%Y-%m-%d %H:%M:%S}  {message}"
        self.log_box.insert("end", line + "\n")
        self.log_box.see("end")
        with self.log_file.open("a", encoding="utf-8") as f:
            f.write(line + "\n")

    def set_running(self, running: bool) -> None:
        state = "disabled" if running else "normal"
        self.start_button.config(state=state)
        self.browse_button.config(state=state)

    def start_compress(self) -> None:
        source_dir = self.folder_var.get().strip()
        mode = self.mode_var.get()

        if not source_dir:
            messagebox.showwarning("Video Compress Tool", "Please choose a folder first.")
            return

        if not os.path.isdir(source_dir):
            messagebox.showwarning("Video Compress Tool", "The selected folder does not exist.")
            return

        scan_video_out = self.scan_video_out_var.get()
        files = collect_video_files(source_dir, scan_video_out)
        if not files:
            messagebox.showwarning("Video Compress Tool", "No mp4 files were found for the selected scan mode.")
            return

        confirmed = messagebox.askokcancel(
            "Video Compress Tool",
            f"This will compress and replace the original files.\n\n"
            f"Folder: {source_dir}\n"
            f"Video count: {len(files)}\n"
            f"Mode: {mode}\n\n"
            f"Scan mode: {'_video_out folders only' if scan_video_out else 'selected folder only'}\n\n"
            f"Make sure this is the folder you want.",
        )
        if not confirmed:
            return

        self.set_running(True)
        self.status_var.set("Status: starting")
        self.write_log(f"Starting job. Folder: {source_dir} ; Mode: {mode} ; Scan _video_out: {scan_video_out}")

        thread = threading.Thread(target=self.run_compress, args=(source_dir, mode, scan_video_out), daemon=True)
        thread.start()

    def run_compress(self, source_dir: str, mode: str, scan_video_out: bool) -> None:
        try:
            ffmpeg = find_command("ffmpeg")
            ffprobe = find_command("ffprobe")
            target_height = 0 if mode == "original" else 720
            files = collect_video_files(source_dir, scan_video_out)
            total = len(files)

            for index, file_path in enumerate(files, start=1):
                self.root.after(0, self.status_var.set, f"Status: [{index}/{total}] Compressing {file_path.name}")
                self.root.after(0, self.write_log, f"[{index}/{total}] Compressing {file_path}")
                size_mb = compress_one_file(
                    ffmpeg,
                    ffprobe,
                    file_path,
                    target_height,
                    lambda message: None,
                )
                self.root.after(0, self.status_var.set, f"Status: [{index}/{total}] Done {file_path.name} -> {size_mb} MB")
                self.root.after(0, self.write_log, f"[{index}/{total}] Done {file_path} -> {size_mb} MB")

            self.root.after(0, self.finish_success)
        except Exception as exc:
            self.root.after(0, self.finish_error, str(exc))

    def finish_success(self) -> None:
        self.set_running(False)
        self.status_var.set("Status: complete")
        self.write_log("All files completed. Originals were replaced.")
        messagebox.showinfo(
            "Video Compress Tool",
            f"Compression complete.\nOriginal files were replaced.\n\nLog: {self.log_file}",
        )

    def finish_error(self, error_message: str) -> None:
        self.set_running(False)
        self.status_var.set("Status: failed")
        self.write_log("Failed: " + error_message)
        messagebox.showerror(
            "Video Compress Tool",
            f"Compression failed.\n{error_message}\n\nLog: {self.log_file}",
        )


def run_cli(source_dir: str, mode: str, scan_video_out: bool, yes: bool) -> None:
    if not Path(source_dir).is_dir():
        raise RuntimeError(f"Folder does not exist: {source_dir}")

    files = collect_video_files(source_dir, scan_video_out)
    if not files:
        raise RuntimeError("No mp4 files were found for the selected scan mode.")

    if not yes:
        print(f"Folder: {source_dir}")
        print(f"Video count: {len(files)}")
        print(f"Mode: {mode}")
        print(f"Scan _video_out only: {scan_video_out}")
        confirm = input("Type YES to compress and replace originals: ")
        if confirm != "YES":
            print("Cancelled.")
            return

    ffmpeg = find_command("ffmpeg")
    ffprobe = find_command("ffprobe")
    target_height = 0 if mode == "original" else 720
    log_dir = Path(__file__).resolve().parent / "video-compress-logs"
    log_dir.mkdir(exist_ok=True)
    log_file = log_dir / f"cli_compress_{datetime.now():%Y%m%d_%H%M%S}.log"

    def log(message: str) -> None:
        line = f"{datetime.now():%Y-%m-%d %H:%M:%S}  {message}"
        print(line, flush=True)
        with log_file.open("a", encoding="utf-8") as f:
            f.write(line + "\n")

    total = len(files)
    log(f"Starting CLI job. Folder: {source_dir} ; Mode: {mode} ; Scan _video_out: {scan_video_out} ; Videos: {total}")
    for index, file_path in enumerate(files, start=1):
        log(f"[{index}/{total}] Compressing {file_path}")
        compress_one_file(ffmpeg, ffprobe, file_path, target_height, log)
    log(f"Complete. Log: {log_file}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Compress mp4 videos in place.")
    parser.add_argument("--path", help="Folder to process.")
    parser.add_argument("--mode", choices=["original", "720p"], default="original")
    parser.add_argument("--scan-video-out", action="store_true", help="Recursively process folders named _video_out.")
    parser.add_argument("--yes", action="store_true", help="Skip confirmation prompt.")
    args = parser.parse_args()

    if args.path:
        run_cli(args.path, args.mode, args.scan_video_out, args.yes)
        return

    root = tk.Tk()
    VideoCompressApp(root)
    root.mainloop()


if __name__ == "__main__":
    main()
