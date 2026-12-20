import asyncio
from contextlib import asynccontextmanager
import json
from pathlib import Path
import uuid
from typing import Literal
from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, StreamingResponse
from pydantic import BaseModel
from queue_store import Queue
from pipeline import analyze, parse_segments, transcribe
from media import export_clips

ROOT = Path(__file__).resolve().parent
WORK = ROOT / "work"
store = Queue(WORK/"tasks.db")

def process(job):
    task_id, payload = job
    def progress(stage, percent):
        store.update(task_id,stage,percent)
    try:
        if payload.get("video"):
            segments = transcribe(payload["video"], WORK/task_id/"audio", progress)
        else:
            segments = parse_segments(payload["transcript"])
        progress("analysis",55)
        clips = analyze(segments,payload["scene"],progress)
        store.finish(task_id, {"segments":len(segments),"clips":clips,"video":bool(payload.get("video"))})
    except Exception as exc:
        store.fail(task_id,type(exc).__name__ + ": " + str(exc))

async def worker(stop):
    while not stop.is_set():
        job = store.claim()
        if job:
            await asyncio.to_thread(process,job)
        else:
            try:
                await asyncio.wait_for(stop.wait(),1)
            except TimeoutError:
                pass

@asynccontextmanager
async def lifespan(app):
    store.recover()
    stop=asyncio.Event()
    task=asyncio.create_task(worker(stop))
    yield
    stop.set()
    await task

app=FastAPI(title="Live Commerce Agent",lifespan=lifespan)

class Transcript(BaseModel):
    scene: Literal["commerce","launch","promotion"]="commerce"
    segments: list[dict]

@app.get("/")
def home():
    return FileResponse(ROOT/"index.html")

@app.get("/sample")
def sample():
    return json.loads((ROOT/"transcript.json").read_text())

@app.post("/tasks",status_code=202)
def submit(data: Transcript):
    try:
        parse_segments(data.segments)
    except (ValueError,TypeError,KeyError) as exc:
        raise HTTPException(422,"Invalid transcript") from exc
    return {"id":store.submit({"transcript":data.segments,"scene":data.scene})}

@app.post("/video",status_code=202)
async def upload(video:UploadFile=File(...),scene:Literal["commerce","launch","promotion"]=Form("commerce")):
    path=WORK/"uploads"/(uuid.uuid4().hex+".mp4")
    path.parent.mkdir(parents=True,exist_ok=True)
    size=0
    try:
        with path.open("wb") as f:
            while chunk:=await video.read(1024*1024):
                size+=len(chunk)
                if size>1024**3*4:
                    raise HTTPException(413,"File limit is 4 GB")
                f.write(chunk)
    except Exception:
        path.unlink(missing_ok=True)
        raise
    finally:
        await video.close()
    return {"id":store.submit({"video":str(path),"scene":scene})}

@app.get("/tasks/{task_id}")
def status(task_id:str):
    result=store.get(task_id)
    if not result:
        raise HTTPException(404,"Task not found")
    return result

@app.get("/tasks/{task_id}/events")
async def events(task_id:str,request:Request):
    status(task_id)
    async def stream():
        while not await request.is_disconnected():
            data=status(task_id)
            yield "data: "+json.dumps(data,ensure_ascii=False)+"\n\n"
            if data["status"] in ("done","failed"):
                break
            await asyncio.sleep(1)
    return StreamingResponse(stream(),media_type="text/event-stream",headers={"Cache-Control":"no-cache"})

@app.post("/tasks/{task_id}/export")
def export(task_id:str, indices:list[int]):
    task=status(task_id)
    if task["status"]!="done" or not task["result"]["video"]:
        raise HTTPException(409,"Completed video task required")
    clips=task["result"]["clips"]
    if not indices or len(indices)>30 or len(set(indices))!=len(indices) or any(i<0 or i>=len(clips) for i in indices):
        raise HTTPException(422,"Select valid clip indices")
    with store.connect() as db:
        payload=json.loads(db.execute("SELECT payload FROM tasks WHERE id=?",(task_id,)).fetchone()[0])
    path=export_clips(payload["video"],[clips[i] for i in indices],WORK/task_id/("export-"+uuid.uuid4().hex))
    return FileResponse(path,filename="clips.zip")
