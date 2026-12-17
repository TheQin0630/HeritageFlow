# 本地科研专用受限音视频导入目录（不上传 GitHub）

> 本目录用于存放你通过合法学术/个人途径获取的文物实拍视频、博物馆讲解音频或编钟/器乐录音，**仅限本机毕业设计科研实验与工作台预览，已由 `.gitignore` 严格排除，绝不提交或推送到 GitHub**。

## 使用方法（两步完成）

1. 按 `artifact_id` 建子目录，把视频（`.mp4/.mov/.mkv/.webm`）或音频（`.mp3/.wav/.m4a/.ogg/.flac`）拖进去，例如：
   - `data/ingest/local_academic_only/warring_states_zenghouyi_bells/曾侯乙编钟复制件正击侧击对比.mp4`
   - `data/ingest/local_academic_only/tang_gilt_silver_ewer/舞马衔杯纹银壶讲解.mp4`
2. 运行一键入库脚本：
   ```bash
   cd /Users/theqin/XDU/毕业设计/HeritageFlow
   .venv-film/bin/python scripts/import_local_academic_media.py
   ```
3. 脚本会自动完成：
   - 转码为 Safari / Chrome 原生可播的 H.264/AAC `.mp4` 或 `.m4a`（输出至 `data/reference_videos/academic_local/` 与 `data/audio/academic_local/`）；
   - 自动从视频无损提取人声/器乐音轨 `.m4a`；
   - 实测时长、计算 SHA-256，写入本机忽略的 `local_academic_registry.json`（标明 `scope: "local_academic_only"`、`redistribution_allowed: false`）；
   - 自动同步到本机 Neo4j（`VideoAsset` / `AudioAsset`），刷新 `http://127.0.0.1:8000`「Neo4j 知识图谱 → 视听资料库」即可直接播放。
