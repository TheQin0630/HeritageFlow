# HeritageFlow：知识增强的文物叙事视频生成核心框架

> 本科毕业设计 **《知识增强的文物叙事视频生成算法设计与实现》**（*Design and Implementation of a Knowledge-Enhanced Narrative Video Generation Algorithm for Cultural Artifacts*）核心算法框架与科研工作台。

**HeritageFlow**（Heritage 文化遗产知识流 + Flow 扩散生成与 KV-Cache 调度流）面向历史文物多镜头叙事视频生成任务，构建了从**权威博物馆知识库与混合检索（RAG）**、**纯正向多镜头叙事协议编译**、**CausVid 内核级 KV-Cache 场景路由与 3D VAE 真品图锚定渲染**，到**持久化任务队列与四路受控消融评测**的完整端到端闭环。

---

## 为什么需要 HeritageFlow？（核心痛点与解法）

通用文生视频模型直接生成中国历史文物叙事视频时，存在三大结构性难题：

| 痛点 | 传统方法表现 | HeritageFlow 解决方案 |
| :--- | :--- | :--- |
| **1. 史实与器型幻觉** | 材质张冠李戴（如把纯银局部鎏金银壶生成全黄铜水壶）、跨朝代服饰建筑穿帮、对未收录文物硬编细节 | **三层权威知识库（60 核心 + 3,000 扩展）** + **BM25/Dense RRF 混合检索** + **Out-of-KB 置信度硬拦截门控（100% 拒识）** + **史实/推演边界分离** |
| **2. 蒸馏模型否定词反向激活** | 少步蒸馏视频模型（无 CFG）看到 `"no gold / without modern kettle"` 反而把否定对象画出来 | **V4 两层继承镜头规格（8 大品类原型 + 单件精调）** + **纯正向提示词编译与自动剥离否定子句**（100% 正向合规） |
| **3. 多镜头切景重影与长链漂移** | 长视频跨场景强行延续 KV-Cache 导致残影/过爆；独立生成又导致文物外观首尾漂移 | **CausVid 内核级 KV-Cache 场景边界路由**（同景连续保留、跨景硬切重置、长链截断）+ **3D VAE 真品参考图首尾/任意镜潜空间重锚定** |

---

## 系统总体架构图

```mermaid
flowchart TB
    subgraph L1["1. 交互与持久调度层 (Web Workbench & CLI)"]
        direction LR
        UI["React + TS 科研工作台\n(规划台 · 知识库图谱 · 消融剧场)"]
        CLI["统一 CLI 入口\nrun_demo.py / src.planner"]
        API["Zero-Dep Thin HTTP API\nsrc/api/server.py"]
        Q["持久化 FIFO 任务队列与审计日志\noutputs/task_queue/ (防刷新/防断网/防GPU冲突)"]
        UI <--> API
        API <--> Q
        CLI --> Q
    end

    subgraph L2["2. 分层知识库与混合检索层 (src/kb)"]
        direction LR
        KB["核心知识库 60 件\n(Tier-1 Gold 12 · Tier-2 Silver 48)\n58/60 博物馆真品图 · 416 条轻 KG 三元组"]
        T3["Tier-3 扩展资料库 3,000 条\n(台北故宫 Open Data + CiQi-VQA)\n仅检索参考与消融 · 支持逐级晋升"]
        RET["Hybrid Retriever (BM25 + Dense + RRF)\n+ Out-of-KB 拒识防幻觉门控"]
        KB --> RET
        T3 -. "多规模消融 / 晋升入库" .-> KB
    end

    subgraph L3["3. 知识增强叙事规划与 V4 协议编译层 (src/planner)"]
        direction LR
        SPEC["V4 两层继承镜头规格\n8 大器物原型 + 单件精调 Spec"]
        PLAN["统一叙事规划器\nDeepSeek 动态规划 / 离线确定性编译"]
        COMP["纯正向提示词与路由协议编译器\n剥离否定词 · 绑定真品参考图 · 溯源 citation"]
        SPEC --> PLAN --> COMP
    end

    subgraph L4["4. CausVid 内核级多镜头生成引擎 (src/engine · RTX 3090)"]
        direction LR
        VAE["3D VAE 真品参考图编码\ninit_from_reference / reanchor_reference"]
        KV["KV-Cache 场景边界路由器\nkeep_kv_cache (同景) / reset_kv_cache (硬切)"]
        DIT["CausVid Wan2.1-1.3B 流式自回归 DiT\n多镜头无缝合成 + 关键帧拼图"]
        VAE --> DIT
        KV --> DIT
    end

    subgraph L5["5. 自动化消融与定量评测层 (src/evaluation)"]
        direction LR
        EVAL1["检索与 OOK 门控基准\nRecall@1 · Aspect-Hit@3 · MRR@5"]
        EVAL2["规划层同场消融\nNo-RAG vs RAG (--compare-no-rag / --show-diff)"]
        EVAL3["视频层四路受控消融对比\n01_no_rag · 02_no_routing · 03_no_ref · 04_ours"]
    end

    Q --> RET
    RET --> PLAN
    COMP -->|"outputs/manifests/*_causvid_manifest.json"| KV
    COMP -->|"data/reference_images/<id>/"| VAE
    DIT -->|"outputs/videos/*.mp4 + *_sheet.jpg"| EVAL3
    RET --> EVAL1
    COMP --> EVAL2
    EVAL3 -->|"HTTP Range 同步四路对比播放"| UI
```

---

## 三层知识库定位与逐级晋升流

系统将文物资料按精编程度划分为三层，严格隔离 **“大语料检索参考”** 与 **“视频生成真值库”**，并内置 **OOK（Out-of-KB）保留评测集防污染守卫**：

```mermaid
flowchart LR
    T3["Tier-3 · Bronze 扩展资料库\n(3,000 条公开编目语料)\n仅用于大语料检索与消融，不直接生成视频"]
    T2["Tier-2 · Silver 核心馆藏\n(48 件结构化文物档案)\n含英文视觉锚点、防穿帮红线、分镜与轻图谱"]
    T1["Tier-1 · Gold 精编标杆\n(12 件核心国宝)\n博物馆真品参考图 + 精调 V4 镜头规格"]

    T3 -->|"OOK 防污染校验 + LLM 精编 / 结构化升级\nPOST /api/kb/promote (tier3_to_tier2)"| T2
    T2 -->|"真品图与分镜就绪校验 + 人工确认晋升\nPOST /api/kb/promote (tier2_to_tier1)"| T1
```

---

## 核心特性一览

1. **权威可溯源知识库与轻量知识图谱（`src/kb/`）**
   - 60 件核心文物覆盖 **16 个朝代**（新石器时代至清代）与 **8 大博物馆器物门类**，产出 **351 个多维度检索块** 与 **416 条 Entity-Relation 三元组**（JSON + SQLite 零运维，无需 Neo4j）。
   - **博物馆真品图防伪核验**：内置 AI 水印签名检测（SynthID / C2PA / Midjourney / SD 等），`validate_kb.py --strict-authentic-images` 实现 `60/60` 通过、`ai_flagged_images = 0`（58/60 具备人工目检确认的博物馆真品实拍图）。
   - **权威出处具体子链接**：通过 `src/kb/source_urls.py` 拦截裸官网首页，核心库 59/60 具备具体详情子页链接（故宫博物院 17/17、中国国家博物馆 7/7、河南博物院 2/2、陕历博、台北故宫等均直达藏品详情页）。

2. **统一叙事规划与 V4 纯正向协议编译（`src/planner/`）**
   - 支持 **DeepSeek LLM 动态规划** 与 **零延迟离线确定性编译** 双引擎无缝切换。
   - **V4 两层继承规格**（`configs/shot_specs/`）：8 大品类通用模板 `_archetypes/category_archetypes.json` + 跨朝代单件精调规格，并支持 `--save-shot-spec` 一键固化闭环。
   - **No-RAG vs RAG 同场对比**：内置 `--compare-no-rag` 自动生成结构化对比报告，以及 `--show-diff` 零消耗终端逐镜差距速览。

3. **CausVid 内核级多镜头路由与参考图重锚引擎（`src/engine/`）**
   - 单卡 **RTX 3090 (24GB)** 即可端到端跑通 `Wan2.1-1.3B` 少步流式自回归多镜头生成。
   - 支持任意镜号挂载/禁用真品参考图（`--shot-ref 1=full.jpg:pad --shot-ref last=detail.jpg:crop`），自动按场景边界决定 `init_from_reference` / `keep_kv_cache` / `reset_kv_cache` / `reanchor_reference`。

4. **全链路 Web 科研工作台与持久化任务队列（`src/api/` + `web/`）**
   - 三大视图：**叙事规划工作台**、**文物知识库与轻图谱**（含 Tier-3 3,000 条分页检索与一键晋升）、**评测与四路视频同步对比剧场**。
   - **全局顶部持久化 FIFO 任务队列**：所有视频生成与批量入库任务落盘至 `outputs/task_queue/tasks.json` 与 `logs/<id>.log`，支持刷新恢复、断网自动重连、排队防 GPU 冲突、随时取消与一键重新入队，全程时间线与命令行可溯源。

---

## 定量评测基准（实测结果）

### 1. 混合检索与库外拒识门控（`python3 -m src.evaluation.evaluator`）

| 检索模式（`N=15` 中英双语评测） | Recall@1 | Recall@3 | Aspect-Hit@3 | MRR@5 |
| :--- | :---: | :---: | :---: | :---: |
| `bm25`（词法检索） | 100.00% | 100.00% | 86.67% | 1.0000 |
| `dense`（语义向量） | 100.00% | 100.00% | 86.67% | 1.0000 |
| **`hybrid`（BM25 + Dense + RRF）** | **100.00%** | **100.00%** | **93.33%** | **1.0000** |

- **Out-of-KB 防幻觉拒识率（`N=8` 库外与比较型干扰查询）**：**`100.00%` (8/8 True Negative)**
- **单元测试覆盖（`python3 -m unittest discover -s tests`）**：**`13/13` 全部通过**

### 2. 规划层同场消融对比（DeepSeek 同模型 `No-RAG` vs `HeritageFlow RAG`）

| 评测文物 | 镜头数 | No-RAG 可验证溯源率 | RAG 可验证溯源率 | 纯正向合规率 | 史实 / 推演分离 |
| :--- | :---: | :---: | :---: | :---: | :---: |
| 唐代鎏金舞马衔杯纹银壶 (`tang_gilt_silver_ewer`) | 4 | 0% | **100%** | **100%** | 是 |
| 秦始皇陵跪射武士俑 (`qin_kneeling_archer`) | 3 | 0% | **100%** | **100%** | 是 |
| 唐三彩载乐骆驼俑 (`tang_sancai_camel_musicians`) | 3 | 0% | **100%** | **100%** | 是 |
| 战国曾侯乙编钟 (`warring_states_zenghouyi_bells`) | 3 | 0% | **100%** | **100%** | 是 |

### 3. 视频层四路受控消融设计（固定 Seed、同总帧数）

| 实验组 | 知识库 RAG 提示词 | 场景边界 KV-Cache 路由 | 3D VAE 真品图锚定 | 验证目标 |
| :--- | :---: | :---: | :---: | :--- |
| `01_baseline_no_rag` | ✗ | ✗（独立镜头） | ✗ | 纯基线（展示幻觉与一致性缺失） |
| `02_rag_ref_no_routing` | ✓ | ✗（朴素连续流） | ✓（首帧） | 消融 KV 路由（验证跨景重影与长链漂移） |
| `03_rag_routed_no_ref` | ✓ | ✓ | ✗（纯 T2V） | 消融真品参考图（验证外观保真增益） |
| **`04_ours_rag_routed_ref`** | **✓** | **✓** | **✓（首尾/任意镜）** | **HeritageFlow 完整主方案** |

---

## 仓库目录结构（五层分离 + Web 工作台）

```text
HeritageFlow/
├── README.md
├── run_demo.py                         # 一键端到端 CLI（检索规划 -> 远程/本机 GPU 渲染 -> 回传成片与实验报告）
├── requirements.txt                    # 可选扩展依赖（BGE-M3 / ChromaDB 等）
├── .env.example                        # DeepSeek / OpenAI 兼容 API 配置模板
│
├── configs/                            # 【1. 配置层】环境与镜头控制规格
│   ├── servers.json                    # 远程 SSH / 本机 GPU 节点配置
│   └── shot_specs/                     # V4 两层继承镜头规格（_archetypes/ 8 大品类 + 单件精调 JSON）
│
├── data/                               # 【2. 只读源数据层】权威真值资产
│   ├── schema/artifact.schema.json     # 6 模块文物知识库 JSON Schema
│   ├── artifacts/                      # 60 件核心文物源档案（12 Gold + 48 Silver）
│   ├── corpus_extended/                # 3,000 条 Tier-3 公开编目语料（NPM Open Data + CiQi-VQA）
│   ├── reference_images/               # 博物馆真品参考图库与人工核验 provenance.json
│   ├── ingest/manifests/               # 批量扩建候选清单
│   └── eval/                           # 中英检索评测集（15 条）与 OOK 保留测试集（8 条）
│
├── src/                                # 【3. 核心源码层】模块化 Python 包
│   ├── paths.py                        # 全仓统一路径常量中心
│   ├── kb/                             # 知识库校验、索引构建、混合检索、单件/批量入库、子链接规范化
│   ├── planner/                        # 统一叙事规划器、V4 纯正向协议编译、No-RAG 对比与 --show-diff
│   ├── engine/                         # CausVid 内核级多镜头 KV 路由引擎与关键帧拼图工具
│   ├── evaluation/                     # 检索/OOK/规划综合定量评测与多规模 RAG 压力消融
│   └── api/                            # 零依赖 Thin HTTP API、Range 视频流、持久化 FIFO 任务队列
│
├── web/                                # 【4. 科研工作台前端】React 19 + TypeScript + Tailwind + Vite
│   └── src/
│       ├── components/                 # 全局顶部 TaskQueueBar、轻 KG 图谱可视化、基础 UI 组件
│       └── views/                      # StudioView（规划）、KnowledgeBaseView（馆藏/Tier-3）、EvaluationView（四路剧场）
│
├── scripts/                            # 【5. 运维部署脚本层】GPU 节点环境与权重初始化
├── tests/                              # 自动化单元测试（13/13）
└── outputs/                            # 【6. 派生输出层】索引、编译清单、规划对比、任务队列日志、视频成片
    ├── index/                          # chunks.jsonl（351 块）、extended_chunks.jsonl、kg.sqlite
    ├── manifests/                      # 下游 CausVid 多镜头路由协议包（*_manifest.json + *_prompts.txt）
    ├── plan_comparisons/               # No-RAG vs RAG 同场规划对比报告（.json + .md）
    ├── task_queue/                     # 持久化任务队列 tasks.json 与审计日志 logs/<id>.log（默认忽略）
    └── videos/                         # 渲染成片、关键帧拼图与自动生成的实验对照 README（默认忽略大视频）
```

---

## 快速开始

### 1. 环境准备

```bash
cd HeritageFlow
cp .env.example .env
# 如需启用 DeepSeek 动态规划与单件 LLM 入库，在 .env 中填入 DEEPSEEK_API_KEY
# 未配置 API Key 时，离线确定性规划、混合检索、知识库浏览与评测均可零依赖运行
```

### 2. 启动 Web 科研工作台（推荐）

```bash
# 首次或修改前端后打包静态资源
cd web && npm install && npm run build && cd ..

# 启动零依赖后端 API + 托管静态前端 + 持久化任务队列
python3 -m src.api.server --host 127.0.0.1 --port 8000
# 浏览器打开 http://127.0.0.1:8000
```

### 3. 高频 CLI 命令

```bash
# ① 一键端到端多镜头视频生成（自动规划 -> SSH 调度空闲 3090 -> 拉回成片与关键帧拼图）
python3 run_demo.py --query "唐代鎏金舞马衔杯纹银壶" --mode ours

# ② 跑完整四路受控消融（01_no_rag / 02_no_routing / 03_no_ref / 04_ours）
python3 run_demo.py --query "唐代鎏金舞马衔杯纹银壶" --mode ablation

# ③ Dry-Run 演练（仅走检索、规划与协议编译，不占用 GPU）
python3 run_demo.py --query "秦始皇陵跪射武士俑" --mode ours --dry-run

# ④ 零消耗直接查看两套提示词（No-RAG vs RAG）的逐镜差距
python3 -m src.planner --show-diff
python3 -m src.planner "唐代鎏金舞马衔杯纹银壶" --show-diff

# ⑤ 同场生成新文物的 No-RAG vs RAG 规划对比报告
python3 -m src.planner "北宋汝窑天青釉弦纹樽" --compare-no-rag

# ⑥ 知识库严格真品图校验、重建索引、定量评测与单元测试
python3 -m src.kb.validate_kb --strict-authentic-images
python3 -m src.kb.build_index
python3 -m src.evaluation.evaluator
python3 -m unittest discover -s tests
```

### 4. 任意镜挂载参考图与长视频扩展

```bash
# 为任意镜号绑定/禁用本地参考图（支持 1..N / first / last / :pad / :crop），支持 --num-shots 生成 6~8 镜长视频
python3 run_demo.py \
  --query "请为唐三彩载乐骆驼俑设计6镜头丝路音乐纪录片" \
  --num-shots 6 \
  --shot-ref 1=/path/to/camel_full.jpg:pad \
  --shot-ref 3=/path/to/camel_detail.jpg:crop \
  --shot-ref last=none \
  --save-shot-clips
```

---

## 迭代里程碑（Changelog）

- **2026-12-04（V4.2）**：新增**持久化 FIFO 任务队列与落盘审计日志**（全局顶部 `TaskQueueBar`，抗刷新/断网、支持取消与重试）；新增 **Tier-3 3,000 条资料库前端浏览与 Tier-3 → Tier-2 → Tier-1 逐级晋升**；升级权威出处跳转至真实馆藏详情子页（`source_urls.py`）；新增 `python3 -m src.planner --show-diff` 提示词差距终端速览。
- **2026-12-03（V4.0）**：核心知识库扩建至 **60 件（12 Gold + 48 Silver）**，并引入 **3,000 条 Tier-3 公开语料**完成四档规模 RAG 压力消融；上线 **V4 两层继承 `configs/shot_specs/`**（8 大品类原型 + 4 件核心精调）；推出零依赖 Thin HTTP API 与 React 科研工作台。
- **2026-12-01（V3.0）**：确立 `HeritageFlow` 五层架构，打通 `CausVid (Wan2.1-1.3B)` 内核级 KV-Cache 场景边界路由与 3D VAE 真品图首尾重锚定，完成鎏金舞马衔杯纹银壶四路受控消融成片验证。
