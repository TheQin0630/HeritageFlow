# 实拍图短片和 Wan 单镜实验

在仓库根目录执行。银壶使用固定四镜设计，继承 V5 馆方事实。旁白默认走 `--tts-engine auto`（检测到 `.env` 或环境变量中的 `GEMINI_API_KEY` / `VLM_API_KEY` 时优先调用 **Gemini 3.8 Flash TTS** `Charon` 声线，离线或无 Key 时自动回退 macOS `Tingting`）；其他平台可通过 `--recordings` 指定包含 `voice_01.wav` 到 `voice_04.wav` 的目录，通过 `--font` 指定中文字体。

```sh
python3 -m venv .venv-film
source .venv-film/bin/activate
python3 -m pip install -r requirements-film.txt
python3 run_demo.py --film ewer --dry-run
python3 run_demo.py --film ewer
# 指定 TTS 后端或离线备用人声时使用下列入口
python3 -m src.engine.run_film --tts-engine gemini --gemini-voice Charon
python3 -m src.engine.run_film --tts-engine say --voice Tingting --rate 178
```

工作台需在相同环境中启动。先进入 web 运行 npm run build，再回到根目录执行 bash scripts/start_workbench.sh。创作页初始界面可合成或回放最近的银壶短片。影片、音轨、分镜和逐帧统计位于 outputs/videos/ewer_film_*。图像及音乐许可见生成的 README.md。

## 《韩熙载夜宴图》听乐局部

运行 python3 -m src.engine.wan_adapter 生成独立任务目录，将该目录传到装有官方 Wan2.2 的 GPU 环境。将官方仓库根目录加入 PYTHONPATH，在任务目录用 python worker.py --weights /path/to/Wan2.2-TI2V-5B 执行。仅使用 TI2V 组件。测试参数见 configs/films/han_listening.json，49 帧、24 fps、30 步，面积上限 832×480，实际尺寸由 Wan 根据原图比例取整。下载结果后用 python3 -m src.evaluation.check_render 传入任务目录做逐帧解码检查。另需目视核验人物、拨弦、琵琶和画风。该任务独立于工作台的银壶路径。
