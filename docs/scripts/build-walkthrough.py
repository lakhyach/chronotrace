from pathlib import Path
import subprocess
from PIL import Image
import imageio_ffmpeg

ROOT = Path(__file__).resolve().parents[1]
MEDIA = ROOT / "media"
FRAMES = [
    "walkthrough-01-home.png",
    "walkthrough-02-directory.png",
    "walkthrough-03-filter.png",
    "walkthrough-04-playground.png",
    "walkthrough-05-validated.png",
    "walkthrough-06-step.png",
    "walkthrough-07-fork.png",
    "walkthrough-08-cta.png",
]
WIDTH, HEIGHT, FPS = 1280, 720, 30
HOLD_FRAMES = 42
FADE_FRAMES = 9
OUTPUT = MEDIA / "chronotrace-homepage-walkthrough.mp4"

images = [Image.open(MEDIA / name).convert("RGB").resize((WIDTH, HEIGHT)) for name in FRAMES]
command = [
    imageio_ffmpeg.get_ffmpeg_exe(), "-y", "-f", "rawvideo", "-pixel_format", "rgb24",
    "-video_size", f"{WIDTH}x{HEIGHT}", "-framerate", str(FPS), "-i", "-", "-an",
    "-c:v", "libx264", "-preset", "medium", "-crf", "22", "-pix_fmt", "yuv420p",
    "-movflags", "+faststart", str(OUTPUT),
]
process = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
try:
    for index, image in enumerate(images):
        frame_bytes = image.tobytes()
        for _ in range(HOLD_FRAMES):
            process.stdin.write(frame_bytes)
        if index < len(images) - 1:
            next_image = images[index + 1]
            for step in range(1, FADE_FRAMES + 1):
                blend = Image.blend(image, next_image, step / (FADE_FRAMES + 1))
                process.stdin.write(blend.tobytes())
    process.stdin.close()
    error = process.stderr.read()
    if process.wait() != 0:
        raise RuntimeError(error.decode("utf-8", errors="replace"))
finally:
    if process.poll() is None:
        process.kill()
print(f"Wrote {OUTPUT} ({OUTPUT.stat().st_size:,} bytes)")
