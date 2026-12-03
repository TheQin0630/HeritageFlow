# HeritageFlow：知识增强的文物叙事视频生成核心框架（`HeritageFlow`）

本仓库为本科毕业设计《知识增强的文物叙事视频生成算法设计与实现》的核心算法框架 **HeritageFlow**（Heritage + Flow：文化遗产知识流与生成/KV 调度流），覆盖**权威文物知识库与混合检索（RAG）**、**纯正向多镜头叙事协议编译**、**下游 CausVid 内核级 KV-Cache 动态路由与 3D VAE 参考图首尾锚定引擎**以及**自动化评测基准**。

## 目录结构（五层职责分离架构）

```text
HeritageFlow/
├── README.md
├── requirements.txt                  # 可选扩展依赖（BGE-M3 / ChromaDB）
├── .env.example                      # DeepSeek / OpenAI 兼容 API 配置模板
├── .gitignore
├── run_demo.py                       # 一键端到端 CLI 入口（检索编译 -> 远程/本机 GPU 推理 -> 成片与说明）
│
├── configs/                          # 【1. 配置层】环境与模型精调参数
│   ├── servers.json                  # 远程 SSH / 本机 GPU 服务器环境配置
│   └── shot_specs/                   # 面向 CausVid 的精调镜头控制规格（景别、正向词、参考图绑定）
│
├── data/                             # 【2. 静态源数据层】只读真值资产（绝不混放脚本生成物）
│   ├── schema/
│   │   └── artifact.schema.json      # 6 模块文物知识库 JSON Schema
│   ├── artifacts/                    # 12 件跨朝代全品类权威文物源档案（*.json）
│   ├── reference_images/             # 文物标准参考图库（按 <artifact_id>/ 组织，供 I2V 锚定）
│   └── eval/
│       └── retrieval_eval_queries.json # 15 条中英双语检索评测基准真值集
│
├── src/                              # 【3. 核心算法源码层】模块化 Python 包
│   ├── paths.py                      # 全仓统一路径常量中心
│   ├── kb/                           # 知识库校验、分块构建、混合检索（带未收录拦截）与半自动入库（validate_kb, build_index, retriever, ingest_artifact）
│   ├── planner/                      # 统一叙事规划与 V3 纯正向协议编译、No-RAG 对比引擎（planner）
│   ├── engine/                       # 内核级 KV-Cache 多镜头路由引擎与抽帧工具（causvid_multishot_engine, make_contact_sheets）
│   └── evaluation/                   # 检索基准评测与规划审计打分（evaluator）

├── scripts/                          # 【4. 运维部署脚本层】
│   └── setup_causvid_server.sh       # GPU 服务器 CausVid 环境与权重初始化脚本

└── outputs/                          # 【5. 编译产物与实验报告层】
    ├── index/                        # 分块检索索引（chunks.jsonl，61 条）与词表统计
    ├── manifests/                    # 编译导出的下游 CausVid 多镜头路由协议包（manifest JSON + prompts TXT）
    ├── plan_comparisons/             # DeepSeek No-RAG vs RAG V3 规划对比报告与结构化数据
    └── videos/                       # 仓内默认视频输出目录（默认忽略大体积视频文件）
```

## 已收录文物清单（12 件，覆盖 9 大博物馆与全品类材质）

> 随时可运行 `python3 run_demo.py --list-artifacts` 在终端查看当前列表。

| 编号 | `artifact_id` | 文物名称（常用别名） | 朝代 | 馆藏单位 | 材质类别 | 精调 `shot_spec` | 真品参考图 |
| :--- | :--- | :--- | :--- | :--- | :--- | :---: | :--- |
| 1 | `tang_gilt_silver_ewer` | 鎏金舞马衔杯纹银壶（舞马衔杯纹银壶） | 唐代（盛唐） | 陕西历史博物馆 | 银胎局部鎏金 | 有 | 4 张（`ewer_1~4.jpg`） |
| 2 | `qin_kneeling_archer` | 秦始皇陵跪射武士俑（跪射俑、绿面跪射俑） | 秦代 | 秦始皇帝陵博物院 | 彩绘陶俑 | 通用模板 | 待补充 |
| 3 | `tang_sancai_camel_musicians` | 唐三彩载乐骆驼俑（8人版、三彩载乐骆驼俑） | 唐代（盛唐） | 陕西历史博物馆 | 三彩釉陶 | 通用模板 | 待补充 |
| 4 | `han_galloping_horse` | 东汉铜奔马（马踏飞燕、马超龙雀） | 东汉 | 甘肃省博物馆 | 青铜雕塑 | 通用模板 | 待补充 |
| 5 | `spring_autumn_goujian_sword` | 越王勾践剑（天下第一剑） | 春秋晚期 | 湖北省博物馆 | 青铜兵器 | 通用模板 | 待补充 |
| 6 | `warring_states_zenghouyi_bells` | 曾侯乙编钟（战国曾侯乙编钟） | 春秋/战国早期 | 湖北省博物馆 | 青铜礼乐器 | 通用模板 | 待补充 |
| 7 | `shang_fuhao_owl_zun` | 妇好鸮尊（殷墟妇好鸮尊） | 商代晚期 | 河南博物院 | 青铜礼器酒器 | 通用模板 | 待补充 |
| 8 | `shang_sanxingdui_standing_figure` | 三星堆青铜大立人像（青铜大立人） | 商代晚期（古蜀） | 三星堆博物馆 | 青铜宗教雕塑 | 通用模板 | 待补充 |
| 9 | `spring_autumn_lotus_crane_fanghu` | 莲鹤方壶（郑公大墓莲鹤方壶） | 春秋中期 | 河南博物院 | 青铜礼器酒器 | 通用模板 | 待补充 |
| 10 | `western_han_changxin_palace_lamp` | 长信宫灯（中华第一灯） | 西汉 | 河北博物院 | 鎏金青铜实用器 | 通用模板 | 待补充 |
| 11 | `western_han_plain_gauze_gown` | 直裾素纱襌衣（素纱单衣、马王堆素纱襌衣） | 西汉 | 湖南博物院 | 丝织品服饰 | 通用模板 | 待补充 |
| 12 | `northern_song_thousand_li_rivers` | 王希孟《千里江山图》（千里江山图） | 北宋 | 故宫博物院 | 青绿山水绢本设色 | 通用模板 | 待补充 |

## 知识库扩展与参考图使用指南

### 1. 查询未收录文物时会发生什么？（硬拦截机制）
当调用 `run_demo.py` 或 `python3 -m src.planner` 请求的文物不在上述资料库内时，系统会在本地阶段直接拦截退出，**不会误用其他文物强行生成，也不会消耗 LLM Token 或远程 GPU 算力**：
- **指定 `--artifact <不存在的ID>`**：在 `resolve_query()` 阶段检测到 `data/artifacts/<id>.json` 不存在，立即报错退出。
- **指定 `--query "<库外文物>"`**：在 `ArtifactHybridRetriever.get_knowledge_pack()` 触发未收录置信度门控：若零命中，或同时满足「未直接命中任何库内文物的 ID / 中英文名 / 别名 / 核心词」且「`max_vector_score < 0.15` 或 `max_bm25_score < 26.0`」，会打印 `[拦截] 知识库当前未收录与『...』匹配的文物... 请先运行 python3 -m src.kb.ingest_artifact 一键入库该文物` 并以非 0 状态码退出。
- **边界提示**：若自然语言 query 中碰巧包含了库内某文物的名称/别名，或词面与语义分数同时高于阈值，仍可能命中该库内文物。

### 2. 添加新文物到知识库（半自动入库）
使用 `src/kb/ingest_artifact.py`，只需提供文物名称与博物馆官网/考古报告等权威文本，脚本会自动完成 **LLM 结构化提取 → Schema 校验 → 拷贝参考图 → 重建混合检索索引 → 导出 CausVid 清单**：

```bash
# 方式 A：从本地 txt/md 文件读取权威资料，并同时归档多张真品参考图
python3 -m src.kb.ingest_artifact \
  --name "后母戊鼎" \
  --artifact-id "shang_houmuwu_ding" \
  --source-file /path/to/museum_intro.txt \
  --source-title "中国国家博物馆藏品档案" \
  --source-institution "中国国家博物馆" \
  --source-url "https://www.chnmuseum.cn/..." \
  --ref-images /path/to/ding_full.jpg /path/to/ding_detail.jpg

# 方式 B：直接命令行粘贴权威文本；可先加 --dry-run 仅预览校验结果、不落盘
python3 -m src.kb.ingest_artifact \
  --name "四羊方尊" \
  --source-text "商代晚期青铜礼器，1938年出土于湖南宁乡，现藏中国国家博物馆……" \
  --dry-run
```

常用参数说明：
- `--source-file` / `--source-text`：二选一或同时提供，作为权威史料依据。
- `--artifact-id`：可选，默认由模型按朝代+英文名生成（需符合 `^[a-z0-9_]+$`）。
- `--ref-images`：可选，传入 1~N 张本地图片路径，自动拷贝至 `data/reference_images/<artifact_id>/` 并写入档案 `media_assets.reference_images`。
- `--overwrite`：覆盖已有同 `artifact_id` 的档案时必须显式添加。

### 3. 为已有文物永久添加参考图（支持任意多镜头自动匹配）
将真品高清图放入对应文物的目录 `data/reference_images/<artifact_id>/`（支持 `.jpg` / `.jpeg` / `.png` / `.webp`），例如：
```bash
mkdir -p data/reference_images/qin_kneeling_archer
cp /path/to/01_full.jpg /path/to/02_macro.jpg /path/to/shot4_back.jpg data/reference_images/qin_kneeling_archer/
```
- **多镜自动选图规则**（见 `src/planner/planner.py`）：
  1. **按镜号精准命名**（最高自动优先级）：目录中以 `shot{N}_` 开头的文件（如 `shot1_full.jpg`、`shot3_macro.jpg`、`shot6_return.jpg`）会自动精准绑定到第 `N` 镜，适合 6~10 镜长视频。
  2. **按镜头语义自动分配**：未显式指定参考图的**博物馆实拍/特写/工艺微距/回归文物镜头**（不限首尾镜，均自动跳过同景别连续镜与动态历史实景镜），会根据文件名关键词（`full`/`front`/`overview` vs `detail`/`macro`/`closeup`/`relief`）及轮换策略从该文物全部参考图池中挑选不重复的角度图，并按景别自动选 `pad`（中/全景）或 `crop`（微距/近景）。
  3. **精细控制**：若需在配置文件中逐镜锁定参考图、缩放模式或单镜时长（`num_latent_frames`），可在 `configs/shot_specs/<artifact_id>.json` 中直接为任意镜编写 `reference_image`、`reference_fit`、`num_latent_frames`（设 `"reference_image": "none"` 可显式禁用某镜自动配图）。

### 4. 执行 `run_demo.py` 时任意镜挂载参考图与生成更长多镜视频（不修改资料库）
无需把图片拷进 `data/reference_images/`，也**不会污染 Git 追踪文件**，可通过 `--shot-ref`（可重复指定任意镜号）或 `--shot-refs-json` 自由挂载/禁用任意镜参考图，并用 `--num-shots` 生成更长的多幕叙事视频：

```bash
# 按任意镜号挂载或禁用参考图（支持 1..N、first、last、负索引，及末尾 :pad / :crop）
python3 run_demo.py \
  --artifact tang_sancai_camel_musicians \
  --shot-ref 1=/path/to/camel_full.jpg:pad \
  --shot-ref 3=/path/to/camel_musicians_macro.jpg:crop \
  --shot-ref last=/path/to/camel_side.jpg:crop

# 禁用某镜自动参考图（例如让第 3 镜纯文本生成）
python3 run_demo.py --artifact tang_gilt_silver_ewer --shot-ref 4=none

# 6~8 镜长视频 + 批量 JSON 参考图映射 + 同步保存每镜独立 MP4 切片
python3 run_demo.py \
  --query "请为唐三彩载乐骆驼俑设计6镜头丝路音乐纪录片" \
  --num-shots 6 \
  --shot-refs-json /path/to/camel_6shots_refs.json \
  --save-shot-clips

# 向后兼容的快捷写法（等价于 --shot-ref 1=<path>:pad 与 --shot-ref last=<path>:crop）
python3 run_demo.py \
  --artifact tang_gilt_silver_ewer \
  --ref-image /path/to/my_ewer_front.jpg --ref-fit pad \
  --return-ref-image /path/to/my_ewer_horse_closeup.jpg --return-ref-fit crop
```

- `--shot-ref <镜号>=<路径|none>[:pad|crop]`：可重复传入多次，支持任意镜号（1..N / `first` / `last` / `-1`），自动将 Shot 1 设为 `init_from_reference`、其余任意挂图镜设为 `reanchor_reference`；传入 `none` 则显式取消该镜参考图并恢复为纯文本路由。
- `--shot-refs-json <file.json>`：长视频批量绑定多镜参考图，格式如 `{"1": {"image": "full.jpg", "fit": "pad"}, "3": "macro.jpg:crop", "6": "none"}`（若同时传 `--shot-ref`，以 `--shot-ref` 优先）。
- `--num-shots N` / `--shot-latent-frames K` / `--save-shot-clips`：控制更长多幕视频的总镜头数、每镜潜帧长度（3 的倍数，默认 21 潜帧 ≈ 5.06s）以及额外导出每镜独立切片 MP4。
- 底层会自动将临时参考图同步上传到远程 GPU 服务器的工作目录，并在实验输出目录的 `README.md` 中如实记录逐镜参考图、缩放模式与潜帧数。

## 常用运行与复现命令

```bash
cd /Users/theqin/XDU/毕业设计/HeritageFlow

# 1. 端到端一键生成（本地检索 + 动态细粒度规划 + 自动选空闲 GPU + 拉回成片与规范 README）
python3 run_demo.py --query "请为唐代鎏金舞马衔杯纹银壶生成视频，重点微距展示纯银胎体与局部鎏金工艺"  # 自动调 DeepSeek 按提问动态规划分镜与路由
python3 run_demo.py --artifact tang_gilt_silver_ewer --mode ablation                                    # 走固化精调规格跑全套 4 组受控消融
python3 run_demo.py --query "西汉长信宫灯右袖导烟原理" --planner offline                                # 强制离线零 API 编译
python3 run_demo.py --list-artifacts                                                                    # 查看全部已收录文物 ID

# 2. 半自动扩充新文物入库（输入权威史料文本 + 可选参考图 -> 自动生成 JSON + Schema 校验 + 重建索引）
python3 -m src.kb.ingest_artifact --name "后母戊鼎" --source-file museum_intro.txt --ref-images img1.jpg

# 3. 知识库校验与检索索引重建
python3 -m src.kb.validate_kb && python3 -m src.kb.build_index

# 4. 检索消融评测（BM25 / Dense / Hybrid）与 DeepSeek 规划审计
python3 -m src.evaluation.evaluator

# 5. 批量编译导出全部 12 件文物的下游 CausVid 多镜头协议清单（输出至 outputs/manifests/）
python3 -m src.planner --export-all

# 6. 运行 DeepSeek No-RAG vs RAG V3 规划对比（需在 .env 配置 API Key，输出至 outputs/plan_comparisons/）
python3 -m src.planner --compare-no-rag "请为西汉长信宫灯生成3镜头历史叙事视频分镜"
```

## 变更记录（Changelog）

### 2026-12-03：`HeritageFlow` 框架立项与初始版本发布
- **框架定位**：确立知识增强的文物叙事视频生成核心框架 **HeritageFlow**（Heritage 文化遗产 + Flow 生成流/KV 调度流），采用 `configs / data / src / scripts / outputs` 五层标准架构，整合 12 件权威文物知识库、多路混合检索（RAG）、纯正向叙事协议编译器、CausVid 内核级 KV-Cache 多镜头路由与参考图首尾重锚定引擎，以及自动化定量评测基准。
