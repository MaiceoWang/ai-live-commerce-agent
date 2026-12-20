# Live Commerce Agent

跨境直播内容处理工作台。将长视频转写、精彩片段定位、片段审核和切片导出串成可独立运行的流程。

## 处理链路

```mermaid
flowchart TD
    A[视频或带时间戳转写] --> B[音频提取与分段]
    B --> C[Whisper 转写]
    C --> D[分批分析]
    D --> E[时间范围校验与重叠去重]
    E --> F[高光清单]
    F --> G[FFmpeg 批量导出 ZIP]
    H[(任务状态)] --> I[SSE 进度]
    B --> H
    D --> H
    F --> H
```

### 技术实现

- FastAPI + SQLite WAL 持久化任务队列，单 Worker 处理，重启恢复运行中的任务。
- FFmpeg 提取 16 kHz 单声道 64 kbps MP3，按 25 分钟分段，转写时间戳恢复到绝对时间轴。
- 可选 Groq Whisper ASR 与 DeepSeek 结构化分析；分批窗口、边界重叠、场景时长限制、按覆盖比例去重。
- 提供不依赖模型 API 的转写样例及关键词分析模式，可本地复现实验。
- SSE 读取持久化任务状态，页面显示片段标题、时间、评分、原文；审核后可选择剪辑区间。
- 原生 FFmpeg 精确裁切、ZIP 归档、错误反馈。

此仓库为面向公开展示的独立实现，使用合成转写文本。原项目浏览器端 FFmpeg.wasm / WORKERFS、PostgreSQL 和企业数据回流接口在此版本中以本地 FFmpeg、SQLite 与 JSON 输出替代。没有客户数据或内部配置，不包含原项目源码。

## 本地启动

Python 3.11+，系统需安装 ffmpeg、ffprobe。

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
uvicorn app:app --host 127.0.0.1 --port 8000
```

访问 http://127.0.0.1:8000，选择「加载示例」即可验证任务队列和片段分析。也可上传本地视频（视频转写需要 GROQ_API_KEY）。Swagger: http://127.0.0.1:8000/docs。

启用模型分析时在启动前设置 `DEEPSEEK_API_KEY`；不配置时使用确定性规则。密钥仅来自进程环境，不进入仓库。视频仅用于本地实验；配置外部 ASR 后会将音频送往相应服务，请使用有权处理的素材。

```bash
python -m unittest discover -v
```

## 目录

| 文件 | 作用 |
| --- | --- |
| app.py | API、生命周期、SSE、下载 |
| queue_store.py | 持久化任务、原子抢占 |
| pipeline.py | 转写、分批及切片定位 |
| media.py | 音频分段、视频裁切 |
| index.html | 本地操作台 |
| transcript.json | 合成直播语料 |
| tests/ | 边界与恢复测试 |

队列只支持单个本地 Worker；需要多实例时应增加租约或迁移 PostgreSQL。片段评分只用于人工筛选，不代表真实播放或转化表现。
