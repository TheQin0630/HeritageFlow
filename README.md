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

| 编号 | `artifact_id` | 文物名称 | 朝代 | 馆藏单位 | 材质类别 |
| :--- | :--- | :--- | :--- | :--- | :--- |
| 1 | `tang_gilt_silver_ewer` | 鎏金舞马衔杯纹银壶 | 唐代（盛唐） | 陕西历史博物馆 | 银胎局部鎏金 |
| 2 | `qin_kneeling_archer` | 秦始皇陵跪射武士俑 | 秦代 | 秦始皇帝陵博物院 | 彩绘陶俑 |
| 3 | `tang_sancai_camel_musicians` | 唐三彩载乐骆驼俑（8人版） | 唐代（盛唐） | 陕西历史博物馆 | 三彩釉陶 |
| 4 | `han_galloping_horse` | 东汉铜奔马（马踏飞燕） | 东汉 | 甘肃省博物馆 | 青铜雕塑 |
| 5 | `spring_autumn_goujian_sword` | 越王勾践剑 | 春秋晚期 | 湖北省博物馆 | 青铜兵器 |
| 6 | `warring_states_zenghouyi_bells` | 曾侯乙编钟 | 春秋/战国早期 | 湖北省博物馆 | 青铜礼乐器 |
| 7 | `shang_fuhao_owl_zun` | 妇好鸮尊 | 商代晚期 | 河南博物院 | 青铜礼器酒器 |
| 8 | `shang_sanxingdui_standing_figure` | 三星堆青铜大立人像 | 商代晚期（古蜀） | 三星堆博物馆 | 青铜宗教雕塑 |
| 9 | `spring_autumn_lotus_crane_fanghu` | 莲鹤方壶 | 春秋中期 | 河南博物院 | 青铜礼器酒器 |
| 10 | `western_han_changxin_palace_lamp` | 长信宫灯 | 西汉 | 河北博物院 | 鎏金青铜实用器 |
| 11 | `western_han_plain_gauze_gown` | 直裾素纱襌衣 | 西汉 | 湖南博物院 | 丝织品服饰 |
| 12 | `northern_song_thousand_li_rivers` | 王希孟《千里江山图》 | 北宋 | 故宫博物院 | 青绿山水绢本设色 |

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
