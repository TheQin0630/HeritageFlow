<p align="center">
  <img src="docs/images/heritageflow_banner.jpg" width="100%" alt="HeritageFlow: Knowledge-Enhanced Narrative Video Generation for Cultural Artifacts" />
</p>

<h1 align="center">HeritageFlow：知识增强的文物叙事视频生成研究框架</h1>

<p align="center">
  <em>Design and Implementation of a Knowledge-Enhanced Narrative Video Generation Algorithm for Cultural Artifacts</em>
</p>

<p align="center">
  <img src="https://img.shields.io/badge/Python-3.10%2B-1E40AF?style=flat-square&logo=python&logoColor=white" alt="Python" />
  <img src="https://img.shields.io/badge/Knowledge_Graph-Neo4j_%2B_Hybrid_RAG-0F766E?style=flat-square" alt="Neo4j" />
  <img src="https://img.shields.io/badge/Multimodal_Grounding-Full_%2F_Part_%2F_Historical_Ref-9B2226?style=flat-square" alt="Multimodal" />
  <img src="https://img.shields.io/badge/Video_Engine-CausVid_(Wan2.1--1.3B)-B45309?style=flat-square" alt="CausVid" />
  <img src="https://img.shields.io/badge/Verification-VLM--as--a--Judge-15803D?style=flat-square" alt="VLM" />
</p>

> 本科毕业设计 **《知识增强的文物叙事视频生成算法设计与实现》** 核心研究代码与实验平台。

---

[银壶有声短片与 Wan2.2 单镜实验指南](docs/film.md)

## 核心研究问题

> **如何将文物的历史知识与多视角、局部视觉证据关联起来，使生成视频既保持文物身份与关键细节，又准确表达这些细节承载的文化含义？**

以**唐代鎏金舞马衔杯纹银壶**为例，目标不只是“生成一个银色水壶”，而是：
- 准确呈现皮囊式壶身、提梁与壶腹**鎏金舞马衔杯纹**等关键器型与纹饰；
- 当旁白讲解“舞马衔杯”的工艺与唐代千秋节典故时，画面能真正呈现对应部位与文化语境；
- 跨镜头（全貌 → 局部特写 → 历史情境 → 回归本体）仍保持同一件文物的视觉身份；
- 明确区分**馆藏实证（直接证据）**与**历史情境复原（依据同朝代文献/壁画的推演边界）**。

---

## 三条研究主线与拟主要贡献

全框架围绕 **“知识库 → 多模态 → 多镜头”** 三条主线展开，**VLM 细粒度核验与人工校准**贯穿全链路，作为客观验证与反馈修正手段：

**知识库提供可信依据 → 多模态让依据进入画面 → 多镜头把画面组织成准确、连贯的故事。**

| 主线 | 核心问题 | 拟主要贡献 | 核心验证目标 |
| :--- | :--- | :--- | :--- |
| **1. 知识库**<br>知识如何组织与获取 | 文物资料分散，器物、部位、纹饰、工艺与历史背景缺乏细粒度关联，难以为叙事提供完整、可追溯且带证据边界的依据。 | **面向文物叙事的知识图谱与证据检索方法**：基于 **Neo4j** 组织“文物—部位—纹饰—文化含义—图像区域—音频—来源”的多模态关联，按叙事需求检索带出处与适用边界的结构化证据包。 | 能否按镜头需求精准查出对应的部位知识、视觉区域与证据边界 |
| **2. 多模态**<br>知识如何落实到画面 | 即使文本知识正确，生成画面仍可能出现器型失真、纹饰糊化与跨朝代穿帮，存在显著的知识到视觉转化断层。 | **知识—视觉协同的文物视频生成约束方法**：建立知识条目与全貌图、局部特写区域图、历史参考图的显式绑定，通过分通道条件注入（文本语义 + 视觉锚点/经核验情境关键帧 + 音频节奏）约束单镜头生成。 | **单镜头是否画对**（器型保真、局部纹饰、消除跨朝代穿帮） |
| **3. 多镜头**<br>如何形成连贯叙事 | 全貌、特写与情境镜头之间容易发生主体漂移、画面重复与讲画失配，难以兼顾文物身份一致与叙事推进。 | **身份一致与讲画对齐的多镜头叙事生成方法**：依据叙事结构调度各镜头的视觉锚点与讲解时间段，结合 **VLM 跨镜头核验与反馈修正**定位失配镜头，支持定向调整锚点或重生成。 | **多个镜头能否连贯地讲对**（跨镜头身份一致、讲画声同步） |

---

## 端到端数据流（两阶段检索 + 分通道多模态注入）

```mermaid
flowchart LR
    Q["用户查询 / 文物入口"] --> S1["1. 文物知识子图检索<br/>Neo4j + 混合检索"]
    S1 --> P["2. 细粒度叙事规划<br/>拆镜 + 分配知识条目与证据边界"]
    P --> S2["3. 镜头级多模态证据绑定<br/>Neo4j 多跳查询 + 跨模态匹配"]
    S2 --> T["文本通道<br/>语义/动作提示词 + 旁白脚本"]
    S2 --> V["视觉通道<br/>全貌图 / 局部特写图 / 史实对齐关键帧"]
    S2 --> A["音频通道<br/>讲解人声时长 + 朝代器乐/音效"]
    T --> G["4. 多镜头视频生成引擎<br/>CausVid (Wan2.1-1.3B) / I2V 锚定"]
    V --> G
    A --> M["视听对齐合成"]
    G --> M
    G --> J["5. VLM 核验与人工校准<br/>器型 / 纹饰 / 防穿帮 / 讲画对齐"]
    J -. "失配镜头定向修正 / 换锚点" .-> S2
```

> **说明**：系统并非将文本、图片、音频无差别拼接后直接输入视频模型，而是先通过**文物子图检索 → 细粒度叙事规划**确定每镜的叙事目标，再由图谱按镜头分别检索对应的**视觉区域证据与音频素材**，分通道注入生成引擎与视听合成管线；早期工程阶段处理的底座适配细节（如无 CFG 蒸馏模型的纯正向提示词编译、KV-Cache 场景边界路由）保留为底层引擎实现基础，不作为核心学术贡献。

---

## 当前进展与诚实基线诊断

本项目正在从**早期工程原型（V3/V4：文本 RAG + 整图锚定 + 科研工作台）**向**上述三条主线（V5：Neo4j 细粒度多模态图谱 + 区域/关键帧视觉约束 + VLM 单变量评测）**收敛：

### 1. 已建成的基础设施（复用底座）
- **结构化文物源数据（`data/`）**：60 件核心文物档案（12 Gold + 48 Silver）与 3,000 条公开编目语料，具备真品图防伪校验（`validate_kb.py --strict-authentic-images`）与博物馆馆藏详情子页溯源（`source_urls.py`）。
- **检索与规划基础（`src/kb/`, `src/planner/`）**：BM25 + Dense + RRF 混合检索、库外拒识门控、DeepSeek 动态规划与离线确定性规划双模式、No-RAG vs RAG 同场规划对比工具。
- **视频渲染与工作台（`src/engine/`, `src/api/`, `web/`）**：单卡 RTX 3090 (24GB) 可运行的 `CausVid (Wan2.1-1.3B)` 多镜头 I2V/路由引擎、任意镜挂载参考图 CLI（`--shot-ref`）、本地 Web 工作台与持久化 FIFO 任务队列。

### 2. 早期基线成片暴露的真实问题（V5 重点攻关）
通过对 V3/V4 阶段实测成片（如 `outputs/videos/tang_gilt_silver_ewer_ours_20261204_010128/`、`qin_kneeling_archer_ours_20261203_185318/`）的逐帧核验，仅靠文本 RAG + 单张整图锚定存在明显短板，检索指标高并不能等同于视频画质与史实准确：
1. **历史情境跨朝代穿帮**：银壶 Shot 2 文本写明唐代舞马祝寿，画面人物却生成清代官帽服饰，说明纯文本条件无法锁住 1.3B 模型的历史视觉先验。
2. **局部纹饰缺失与整图复用白边**：缺少绑定到“舞马衔杯纹”节点的局部特写图，导致特写镜只能复用白底全貌图，出现明显白边且“衔杯”细部糊化。
3. **无视觉锚定时主体严重漂移**：跪射武士俑在缺少对应视角参考图时，出现现代人偶化、服饰错色与雕塑退化。

### 3. 银壶最小验证闭环（V5 阶段性进展与边界说明）
以**唐代鎏金舞马衔杯纹银壶**为核心样本，已建成 T1–T7 独立实验路径与 T9 人工核验记录（本地启用 Neo4j 时单元测试 **34/34 通过**；无 Neo4j 环境的离线沙箱中 2 条实时集成测试会自动跳过）：
- [x] **Neo4j 细粒度多模态图谱与端到端接通（T5–T7：`src/kb/neo4j_store.py` + `src/engine/causvid_adapter.py` + `src/engine/run_v5_pipeline.py`）**：建立 8 类节点（`Artifact / Part / Motif / Claim / VisualAsset / Region / Source / Passage`）与 6 类关系，幂等 `MERGE` 导入；查询 `"舞马纹饰"` 返回多跳证据路径与 `ewer_belly_dancing_horse_crop`，未知部位显式返回 `missing_evidence`，断连显式报错不静默回退。`causvid_adapter.py` 与 `run_v5_pipeline.py` 已默认从 Neo4j 实时取证驱动 V2 分镜参考图绑定，并按 `run_id` 隔离输出快照与执行清单。
- [x] **多视角与局部区域视觉资产（T3：`configs/evidence/` + `src/kb/region_evidence.py`）**：原图只读校验 SHA-256 与 bbox，派生出无水印无白边 `832×480` 全貌图 `ewer_full_clean.jpg` 与从 `2592×3872` 真品图裁出的舞马局部特写 `ewer_belly_dancing_horse_crop.jpg`。
- [x] **T4 单变量视觉证据消融与人工核验（`src/evaluation/video_audit.py` + `human_video_audit.json`）**：固定底座（`CausVid / Wan2.1-1.3B`）、同一套 3 镜实物英文提示词、`seed=42` 与 `243` 帧（`15.19s`），仅改变视觉参考条件（验证**全貌图 vs 局部区域图**的视觉约束差异），在**非参考后续生成帧**上逐镜人工核验结果如下（单文物单种子个案，不据此宣称跨文物泛化或底座最终上限；其中 `narration_visual_alignment` 仅评价**旁白脚本文本与画面对应**，尚未接入真实音轨）：

| 实验组 | 唯一变量（视觉参考条件） | 严格通过项 | Partial | Fail | 实测观察与残留问题 |
| :--- | :--- | :---: | :---: | :---: | :--- |
| `V0_text_only` | 无参考图（纯文本） | `0/15` (0.0%) | 5 | 10 | 严重器型/全金幻觉（茶壶/糖罐）与跨镜头身份断裂 |
| `V1_full_ref_all` | 3 镜均用干净全貌真品图 | `8/15` (53.3%) | 3 | 4 | Shot 1/3 全貌与首尾身份保真；Shot 2 全貌图硬塞特写诱发巨马畸变 |
| `V2_region_bound_ref` | 仅 Shot 2 替换为标注裁出的局部舞马特写图 | `11/15` (73.3%) | 4 | 0 | 消除巨马畸变，舞马姿态/飘带/细银链明显改善；但仍有偶发盖钮、足部微变与极小酒杯细部模糊，尚未达到完全保真 |

- [ ] **待完成项（明确边界，未宣称完成）**：
  - **T8 旁白音轨与视听同步**：尚未接入真实讲解人声音轨与唐代器乐 BGM，当前无音轨时间轴同步验证。
  - **T10 真实 VLM 核验校准**：`video_audit.py` 已实现 VLM 调用接口与一致率统计协议，但当前 `vlm_verdicts` 实测数为 **0**，待接入视觉模型 API 补齐实测校准。
  - **旧入口/工作台合入与多文物扩展**：旧版 `generate_plan()` 与 `web/` 工作台仍走 4 镜链路，V5 当前为独立实验路径；且尚未扩展多种子与第 2–3 件文物验证。

---

## 仓库目录结构

```text
HeritageFlow/
├── README.md
├── run_demo.py                         # 端到端 CLI（规划 -> 远程/本机 GPU 渲染 -> 回传成片与报告）
├── requirements.txt                    # 可选扩展依赖
├── .env.example                        # DeepSeek / OpenAI 兼容 API 配置模板
│
├── configs/                            # 【配置层】GPU 节点配置与分镜控制规格
│   ├── servers.json                    # 远程 SSH / 本机 GPU 节点配置
│   └── shot_specs/                     # 品类原型与单件分镜规格
│
├── data/                               # 【只读源数据层】文物档案、参考图与评测集
│   ├── schema/artifact.schema.json     # 文物档案 JSON Schema
│   ├── artifacts/                      # 60 件核心文物档案（12 Gold + 48 Silver）
│   ├── corpus_extended/                # 3,000 条公开编目扩展语料
│   ├── reference_images/               # 博物馆真品参考图库与核验 provenance.json
│   └── eval/                           # 检索评测集与 OOK 测试集
│
├── src/                                # 【核心源码层】模块化 Python 包
│   ├── paths.py                        # 全仓统一路径常量中心
│   ├── kb/                             # 知识库校验、索引构建、混合检索、溯源规范化（后续对接 Neo4j）
│   ├── planner/                        # 叙事规划器、分镜协议编译、No-RAG 对比与 --show-diff
│   ├── engine/                         # CausVid 多镜头生成与任意镜参考图锚定引擎
│   ├── evaluation/                     # 检索/规划评测（后续扩展 VLM 视频层核验）
│   └── api/                            # 本地 Thin HTTP API 与持久化任务队列
│
├── web/                                # 【科研工作台前端】React 19 + TypeScript + Tailwind + Vite
├── scripts/                            # GPU 节点环境与模型权重初始化脚本
├── tests/                              # 自动化单元测试
└── outputs/                            # 【派生输出层】索引、编译清单、对比报告与视频成片
```

---

## 快速开始

### 1. 环境准备

```bash
cd HeritageFlow
cp .env.example .env
# 如需启用 DeepSeek 动态规划，在 .env 中填入 DEEPSEEK_API_KEY
# 未配置 API Key 时，离线确定性规划、混合检索与基础校验均可零依赖运行
```

### 2. 常用 CLI 命令

```bash
# ① 运行基础校验与单元测试
python3 -m unittest discover -s tests
python3 -m src.kb.validate_kb --strict-authentic-images
python3 -m src.evaluation.evaluator

# ② Dry-Run 演练（仅走检索、规划与分镜协议编译，不占用 GPU）
python3 run_demo.py --query "唐代鎏金舞马衔杯纹银壶" --mode ours --dry-run

# ③ 查看 No-RAG vs RAG 规划对比
python3 -m src.planner "唐代鎏金舞马衔杯纹银壶" --show-diff

# ④ 任意镜绑定多视角/局部参考图生成（支持 1..N / first / last / :pad / :crop）
python3 run_demo.py \
  --query "唐代鎏金舞马衔杯纹银壶" \
  --shot-ref 1=/path/to/ewer_full_clean.jpg:pad \
  --shot-ref 4=/path/to/ewer_dancing_horse_detail.jpg:crop \
  --save-shot-clips
```

### 3. 启动本地 Web 工作台（可选）

```bash
cd web && npm install && npm run build && cd ..
python3 -m src.api.server --host 127.0.0.1 --port 8000
# 浏览器打开 http://127.0.0.1:8000
```

---

## 迭代里程碑（Changelog）

- **2026-12-09（V5 方向重构）**：明确研究主线收拢为**“知识库（Neo4j 多模态证据图谱）→ 多模态（分镜视觉/音频约束）→ 多镜头（身份一致与讲画对齐 + VLM 核验）”**；将底座否定词/KV-Cache 适配降级为工程实现基础；完成早期基线成片逐帧问题定位，进入银壶最小单变量验证闭环。
- **2026-12-04（V4.2）**：完善本地工作台持久化 FIFO 任务队列、权威馆藏详情子页规范化与 `--show-diff` 对比工具。
- **2026-12-03（V4.0）**：完成 60 件核心文物档案真品图核验、混合检索与规划层基础评测、Web 工作台原型。
- **2026-12-01（V3.0）**：打通单卡 3090 `CausVid (Wan2.1-1.3B)` 多镜头生成与任意镜参考图潜空间锚定基础引擎。
