"""Sample reconstructed-sandbox observations into a head-camera video."""

import json
import shutil
import subprocess
import threading
from pathlib import Path

from PIL import Image, UnidentifiedImageError


class SimulationRecording:
    def __init__(self, public: Path, camera: dict):
        self.source = public / "sandbox_observations"
        self.output = public / "videos"
        self.camera = dict(camera)
        self.frames = self.output / "simulation_execution_frames"
        self.seen = {}
        self.count = 0
        self.stop = threading.Event()
        self.thread = threading.Thread(target=self.record, daemon=True)
        self.thread.start()

    def capture(self):
        candidates = []
        for path in self.source.glob("import_*/*/*/cam_high.png"):
            try:
                stat = path.stat()
            except FileNotFoundError:
                continue
            signature = (stat.st_mtime_ns, stat.st_size, stat.st_ino)
            if self.seen.get(path) != signature:
                candidates.append((stat.st_mtime_ns, path, signature))
        for _, path, signature in sorted(candidates):
            try:
                data = path.read_bytes()
                with Image.open(path) as image:
                    image.verify()
                stat = path.stat()
            except (FileNotFoundError, UnidentifiedImageError, OSError):
                continue
            if (stat.st_mtime_ns, stat.st_size, stat.st_ino) != signature:
                continue
            self.frames.mkdir(parents=True, exist_ok=True)
            (self.frames / f"frame_{self.count:08d}.png").write_bytes(data)
            self.seen[path] = signature
            self.count += 1

    def record(self):
        while not self.stop.wait(1):
            self.capture()
        self.capture()

    def close(self):
        self.stop.set()
        self.thread.join()
        self.output.mkdir(parents=True, exist_ok=True)
        video = self.output / "simulation_execution.mp4"
        error = None
        if self.count:
            ffmpeg = shutil.which("ffmpeg")
            if ffmpeg is None:
                try:
                    from imageio_ffmpeg import get_ffmpeg_exe

                    ffmpeg = get_ffmpeg_exe()
                except (ImportError, RuntimeError):
                    error = "ffmpeg not found on PATH or in imageio_ffmpeg"
            if ffmpeg is not None:
                pending = self.output / "simulation_execution.partial.mp4"
                result = subprocess.run(
                    [ffmpeg, "-hide_banner", "-loglevel", "error", "-n", "-framerate", "5",
                     "-i", str(self.frames / "frame_%08d.png"), "-pix_fmt", "yuv420p",
                     str(pending)],
                    check=False, capture_output=True, text=True,
                )
                if result.returncode == 0:
                    pending.rename(video)
                else:
                    error = result.stderr
        (self.output / "simulation_execution.json").write_text(json.dumps({
            "frames": self.count, "fps": 5, "sampling_interval_s": 1,
            "source": "public reconstructed sandbox head camera",
            "evaluation_camera": self.camera,
            "video": str(video) if video.exists() else None, "error": error,
            "limitations": ("Polling can miss frames and overwritten reset states; "
                            "playback is sampled, not realtime."),
        }, indent=2) + "\n")
