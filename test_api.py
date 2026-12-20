import json
import os
import shutil
import subprocess
from tempfile import TemporaryDirectory
from pathlib import Path
from unittest.mock import patch
import unittest
from fastapi.testclient import TestClient
from app import app
from media import export_clips,extract_parts

class APITest(unittest.TestCase):
    def test_sse_lifecycle(self):
        with patch.dict(os.environ,{},clear=True), TestClient(app) as client:
            payload={"segments":client.get("/sample").json()}
            r=client.post("/tasks",json=payload)
            self.assertEqual(r.status_code,202)
            events=client.get("/tasks/"+r.json()["id"]+"/events")
            frames=[json.loads(line[6:]) for line in events.text.splitlines() if line.startswith("data: ")]
            self.assertEqual(frames[-1]["status"],"done")
            self.assertTrue(frames[-1]["result"]["clips"])
    @unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"),"requires FFmpeg")
    def test_real_media_export(self):
        with TemporaryDirectory() as tmp:
            root=Path(tmp)
            video=root/"source.mp4"
            subprocess.run(["ffmpeg","-nostdin","-y","-f","lavfi","-i","color=c=blue:s=160x120:r=10","-f","lavfi","-i","sine=frequency=440","-t","3","-c:v","libx264","-c:a","aac",str(video)],check=True,capture_output=True)
            parts=list(extract_parts(video,root/"audio"))
            self.assertEqual(len(parts),1)
            self.assertEqual(parts[0][1],0)
            archive=export_clips(video,[{"start":0.5,"end":1.5}],root/"export")
            import zipfile
            with zipfile.ZipFile(archive) as z:
                self.assertEqual(z.namelist(),["clip-01.mp4","clips.json"])
                self.assertGreater(len(z.read("clip-01.mp4")),1000)
