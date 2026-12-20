from dataclasses import dataclass, asdict
import json
import math
import os
import httpx
from media import extract_parts

SCENES = {"commerce": (12, 100), "launch": (12, 120), "promotion": (8, 65)}
WORDS = {"commerce": ("试穿", "面料", "尺码", "优惠"), "launch": ("新款", "上新", "设计", "面料"),
         "promotion": ("限时", "优惠", "立减", "库存")}

@dataclass(frozen=True)
class Segment:
    start: float
    end: float
    text: str

def parse_segments(items):
    segments = sorted((Segment(float(x["start"]), float(x["end"]), str(x["text"]).strip()) for x in items),
                      key=lambda x: x.start)
    if not segments or any(not (math.isfinite(x.start) and math.isfinite(x.end) and 0 <= x.start < x.end and x.text) for x in segments):
        raise ValueError("invalid transcript segment")
    return segments

def batches(segments, limit=6000, overlap=2):
    # A conservative character-based budget avoids splitting timestamped rows.
    batch, size = [], 0
    for segment in segments:
        cost = len(segment.text) + 32
        if batch and size + cost > limit:
            yield batch
            batch = batch[-overlap:] if overlap else []
            size = sum(len(x.text)+32 for x in batch)
            while batch and size+cost > limit:
                size -= len(batch.pop(0).text)+32
        batch.append(segment)
        size += cost
    if batch:
        yield batch

def overlap_ratio(a,b):
    intersection = max(0, min(a["end"], b["end"]) - max(a["start"], b["start"]))
    return intersection / min(a["end"]-a["start"], b["end"]-b["start"])

def deduplicate(items, threshold=0.3):
    kept=[]
    for clip in sorted(items, key=lambda x: (-x["score"], x["start"])):
        if all(overlap_ratio(clip, other) <= threshold for other in kept):
            kept.append(clip)
    return sorted(kept, key=lambda x: x["start"])

def rule_candidates(group, scene):
    low, high = SCENES[scene]
    keywords = WORDS[scene]
    for i, row in enumerate(group):
        matches = [word for word in keywords if word in row.text]
        if not matches:
            continue
        end = row.end
        evidence = [row.text]
        for after in group[i+1:]:
            if end-row.start >= low or after.start-end > 8 or after.end-row.start > high:
                break
            end = after.end
            evidence.append(after.text)
        if low <= end-row.start <= high:
            yield {"start": row.start, "end": end, "score": min(10, 5+len(matches)),
                   "title": " · ".join(matches), "evidence": " ".join(evidence)}

def model_candidates(group, scene):
    low, high = SCENES[scene]
    key = os.environ["DEEPSEEK_API_KEY"]
    prompt = f"Select commerce highlights from timestamped transcript. Scene={scene}. Duration {low}-{high} seconds. Return JSON object clips array with start,end,score(1-10),title. Use only transcript timestamps."
    with httpx.Client(timeout=90) as client:
        response = client.post("https://api.deepseek.com/chat/completions", headers={"Authorization": "Bearer "+key},
            json={"model": "deepseek-chat", "response_format": {"type": "json_object"}, "messages": [
                {"role":"system","content":prompt}, {"role":"user","content":json.dumps([asdict(s) for s in group], ensure_ascii=False)}]})
        response.raise_for_status()
    raw = json.loads(response.json()["choices"][0]["message"]["content"])["clips"]
    for c in raw:
        try:
            start,end,score = float(c["start"]),float(c["end"]),float(c["score"])
            if not (group[0].start <= start < end <= max(r.end for r in group) and low <= end-start <= high and 1 <= score <= 10):
                continue
            evidence = " ".join(r.text for r in group if r.end>start and r.start<end)
            if evidence:
                yield {"start":start,"end":end,"score":score,"title":str(c["title"])[:100],"evidence":evidence}
        except (KeyError, ValueError, TypeError):
            continue

def analyze(segments, scene="commerce", progress=lambda *args:None):
    groups=list(batches(segments))
    candidates=[]
    for index,group in enumerate(groups,1):
        analyze_batch = model_candidates if os.getenv("DEEPSEEK_API_KEY") else rule_candidates
        candidates.extend(analyze_batch(group, scene))
        progress("analysis", 55+int(40*index/len(groups)))
    return deduplicate(candidates)

def transcribe(video, directory, progress):
    key = os.getenv("GROQ_API_KEY")
    if not key:
        raise RuntimeError("Set GROQ_API_KEY to transcribe video, or submit a transcript.")
    result=[]
    for part,offset in extract_parts(video, directory):
        progress("transcription", 30)
        with httpx.Client(timeout=180) as client, part.open("rb") as f:
            response=client.post("https://api.groq.com/openai/v1/audio/transcriptions",
              headers={"Authorization":"Bearer "+key}, files={"file":(part.name,f,"audio/mpeg")},
              data={"model":"whisper-large-v3-turbo","response_format":"verbose_json","timestamp_granularities[]":"segment"})
            response.raise_for_status()
        result.extend({"start":x["start"]+offset,"end":x["end"]+offset,"text":x["text"]} for x in response.json()["segments"])
    return parse_segments(result)
