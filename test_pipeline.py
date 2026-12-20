import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from pipeline import parse_segments,batches,analyze,deduplicate
from queue_store import Queue

class PipelineTest(unittest.TestCase):
    def test_sample(self):
        with patch.dict(os.environ,{},clear=True):
            clips=analyze(parse_segments(json.loads(Path("transcript.json").read_text())))
        self.assertGreaterEqual(len(clips),2)
        self.assertTrue(all(c["end"]>c["start"] for c in clips))
    def test_batches(self):
        segments=parse_segments([{"start":i*10,"end":i*10+8,"text":"试穿"*20} for i in range(8)])
        groups=list(batches(segments,limit=250,overlap=1))
        self.assertEqual(groups[0][-1],groups[1][0])
        self.assertEqual(groups[-1][-1],segments[-1])
    def test_overlap(self):
        a={"start":10,"end":40,"score":6}
        b={"start":20,"end":42,"score":8}
        c={"start":60,"end":80,"score":7}
        self.assertEqual(deduplicate([a,b,c]),[b,c])
    def test_invalid(self):
        with self.assertRaises(ValueError):
            parse_segments([{"start":3,"end":2,"text":"bad"}])
    def test_queue_recovery(self):
        with TemporaryDirectory() as tmp:
            q=Queue(Path(tmp)/"tasks.db")
            id=q.submit({"scene":"commerce"})
            self.assertEqual(q.claim()[0],id)
            self.assertIsNone(q.claim())
            self.assertEqual(q.recover(),1)
            self.assertEqual(q.claim()[0],id)
            q.finish(id,{"clips":[]})
            self.assertEqual(q.get(id)["progress"],100)
