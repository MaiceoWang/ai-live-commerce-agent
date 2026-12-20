import json
import subprocess
import zipfile
from pathlib import Path

def run(*args):
    proc = subprocess.run(args, capture_output=True, text=True, timeout=900, check=False)
    if proc.returncode:
        raise RuntimeError("media command failed: " + proc.stderr[-500:])
    return proc.stdout

def duration(path):
    return float(run("ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "default=nw=1:nk=1", str(path)).strip())

def extract_parts(video, directory, minutes=25):
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    audio = directory / "source.mp3"
    run("ffmpeg", "-nostdin", "-y", "-i", str(video), "-vn", "-ar", "16000", "-ac", "1", "-b:a", "64k", str(audio))
    run("ffmpeg", "-nostdin", "-y", "-i", str(audio), "-c", "copy", "-f", "segment",
        "-segment_time", str(minutes * 60), "-reset_timestamps", "1", str(directory / "part%04d.mp3"))
    offset = 0.0
    for part in sorted(directory.glob("part*.mp3")):
        yield part, offset
        offset += duration(part)

def export_clips(video, clips, directory):
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    total = duration(video)
    result = directory / "clips.zip"
    with zipfile.ZipFile(result, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for i, clip in enumerate(clips, 1):
            start, end = float(clip["start"]), float(clip["end"])
            if not 0 <= start < end <= total + 0.1:
                raise ValueError("clip exceeds video duration")
            filename = directory / f"clip-{i:02}.mp4"
            run("ffmpeg", "-nostdin", "-y", "-ss", str(start), "-i", str(video),
                "-t", str(end-start), "-map", "0:v:0", "-map", "0:a?", "-c:v", "libx264",
                "-c:a", "aac", "-movflags", "+faststart", str(filename))
            archive.write(filename, filename.name)
        archive.writestr("clips.json", json.dumps(clips, ensure_ascii=False, indent=2))
    return result
