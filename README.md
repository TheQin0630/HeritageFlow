# HeritageFlow：知识增强的文物叙事视频生成核心框架（`HeritageFlow`）

本目录为本科毕业设计《知识增强的文物叙事视频生成算法设计与实现》的核心算法框架 **HeritageFlow**（Heritage + Flow：文化遗产知识流与生成/KV 调度流），覆盖**文物知识库与混合检索（RAG）**、**多镜头叙事分镜规划**、**下游 CausVid 内核级 KV-Cache 多镜头转场路由**以及**自动评测基准**。

## 目录结构

```text
HeritageFlow/
├── README.md
├── .env.example                  # DeepSeek / OpenAI 兼容 API 配置模板
├── .gitignore                    # 忽略 .env、缓存与临时报告
├── requirements.txt              # 可选依赖（升级 BGE-M3 / ChromaDB）
├── schema/
│   └── artifact.schema.json      # 面向视频生成的 6 模块文物档案 Schema
├── data/
│   ├── artifacts/                # 12 件跨朝代全品类权威文物档案（*.json）
│   ├── chunks/                   # 多粒度切分块（chunks.jsonl，61 条）与统计
│   ├── eval/                     # 15 条中英双语检索评测基准集
│   ├── sample_plans/             # 离线确定性规划样例
│   ├── ablation_reports/         # DeepSeek No-RAG vs RAG 消融对比报告
│   ├── causvid_exports/          # 下游 CausVid 多镜头 manifest 与 prompts 导出包
│   └── media/                    # 多模态参考图与动作视频索引目录
├── scripts/
│   ├── setup_causvid_server.sh   # 远程 server3090-6 CausVid 环境与权重安装脚本
│   ├── causvid_multishot_router.py # 自研多镜头 KV-Cache 转场路由推理器（Baseline vs Ours）
│   └── causvid_deploy_and_run.md # 远程服务器部署与多镜头推理手册
└── src/
    ├── validate_kb.py            # Schema 与引用完整性校验
    ├── build_index.py            # 面向视频生成的多维度切分与索引构建
    ├── retriever.py              # 元数据过滤 + BM25 + 可插拔 Dense(TF-IDF/BGE-M3/OpenAI) + RRF
    ├── plan_generator.py         # RAG -> 结构化多镜头叙事 Plan 与 CausVid 协议导出
    ├── ablation_compare.py       # DeepSeek No-RAG vs RAG 自动消融对比报告生成
    └── evaluator.py              # 检索基准评测（Recall@K/MRR/Aspect-Hit）与规划审计打分
```

## 已收录文物清单（12 件，覆盖 9 大博物馆与全品类材质）

| 编号 | `artifact_id` | 文物名称 | 朝代 | 馆藏单位 | 材质类别 |
| :--- | :--- | :--- | :--- | :--- | :--- |
| 1 | `tang_gilt_silver_ewer` | 鎏金舞马衔杯纹银壶 | 唐代（盛唐） | 陕西历史博物馆 | 银胎局部鎏金 |
| 2 | `qin_kneeling_archer` | 秦始皇陵跪射武士俑 | 秦代 | 秦始皇帝陵博物院 | 彩绘陶俑 |
| 3 | `tang_sancai_camel_musicians` | 唐三彩载乐骆驼俑（8人版） | 唐代（盛唐） | 陕西历史博物馆 | 三彩釉陶 |
| 4 | `han_galloping_horse` | 东汉铜奔马（马踏飞燕） | 东汉 | 甘肃省博物馆 | 青铜雕塑 |
| 5 | `spring_autumn_goujian_sword` | 越王勾践剑 | 春秋晚期 | 湖北省博物馆 | 青铜兵器 |
| 6 | `warring_states_zenghouyi_bells` | 曾侯乙编钟 | 战国早期 | 湖北省博物馆 | 青铜礼乐器 |
| 7 | `shang_fuhao_owl_zun` | 妇好鸮尊 | 商代晚期 | 河南博物院 | 青铜礼器酒器 |
| 8 | `shang_sanxingdui_standing_figure` | 三星堆青铜大立人像 | 商代晚期（古蜀） | 三星堆博物馆 | 青铜宗教雕塑 |
| 9 | `spring_autumn_lotus_crane_fanghu` | 莲鹤方壶 | 春秋中期 | 河南博物院 | 青铜礼器酒器 |
| 10 | `western_han_changxin_palace_lamp` | 长信宫灯 | 西汉 | 河北博物院 | 鎏金青铜实用器 |
| 11 | `western_han_plain_gauze_gown` | 直裾素纱襌衣 | 西汉 | 湖南博物院 | 丝织品服饰 |
| 12 | `northern_song_thousand_li_rivers` | 王希孟《千里江山图》 | 北宋 | 故宫博物院 | 青绿山水绢本设色 |

## 常用复现命令

```bash
cd /Users/theqin/XDU/毕业设计/HeritageFlow

# 1. 全量校验与重建索引
python3 src/validate_kb.py && python3 src/build_index.py

# 2. 运行检索消融评测 + DeepSeek 规划审计
python3 src/evaluator.py
# 若在 GPU 服务器或 venv 安装了 sentence-transformers，可切换 BGE-M3：
# python3 src/evaluator.py --backend bge-m3

# 3. 运行 DeepSeek No-RAG vs RAG 消融对比（需先配置 .env）
python3 src/ablation_compare.py "请为西汉长信宫灯生成3镜头历史叙事视频分镜"

# 4. 批量导出下游 CausVid 多镜头清单与 Prompt
python3 src/plan_generator.py --export-all-causvid
```

## 变更记录（Changelog）

### 2026-12-03：正式确立框架名称与目录更名（`artifact_narrative_gen` → `HeritageFlow`）
- **更名原因**：确立整套毕设方法论与工程框架的正式名称 **HeritageFlow**（Heritage 文化遗产 + Flow 生成流/KV 调度流），便于论文写作与开源展示。
- **路径变更**：`/Users/theqin/XDU/毕业设计/artifact_narrative_gen` → `/Users/theqin/XDU/毕业设计/HeritageFlow`
- **同步更新文件**：`README.md`、`阶段性成果与核心贡献汇总.md`、`schema/artifact.schema.json`、`src/plan_generator.py`、`scripts/causvid_multishot_router.py`、`scripts/causvid_deploy_and_run.md`、`.env` 与 `.env.example`。

### 2026-12-02：项目目录更名（`artifact_rag` → `artifact_narrative_gen`）
- **更名原因**：本项目已从单纯的文物 RAG 检索原型扩展为涵盖“文物知识库 RAG + 多镜头叙事分镜规划 + CausVid 因果视频生成路由（`scripts/`）+ 自动评测基准”的完整毕设核心工程，原名 `artifact_rag` 不足以概括下游多镜头生成与路由控制能力。
- **路径变更**：`/Users/theqin/XDU/毕业设计/artifact_rag` → `/Users/theqin/XDU/毕业设计/artifact_narrative_gen`
- **同步更新文件**：
  - `README.md`（标题、目录结构、复现命令及本变更记录）
  - `schema/artifact.schema.json`（更新 `$id` 路径）
  - `src/plan_generator.py`（更新 `.env` 错误提示路径）
  - `scripts/causvid_multishot_router.py`（更新文档注释中的来源路径）
  - `scripts/causvid_deploy_and_run.md`（更新所有本地 `scp` 与上游导出路径）
  - `.env.example` 与 `.env`（仅更新顶部路径注释，未改动密钥配置）
- **兼容性说明**：所有 Python 脚本均通过 `Path(__file__).resolve().parent.parent` 动态定位项目根目录，且远程服务器目录 `~/projects/artifact_causvid/` 与 `~/projects/CausVid/` 不受本地更名影响。
