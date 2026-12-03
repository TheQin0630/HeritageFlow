# 知识增强分镜规划对比报告（V3 统一纯正向协议）：曾侯乙编钟

- **生成时间**：2026-12-03 15:32:31
- **规划模型**：`deepseek-chat`
- **输入指令**：`请为战国曾侯乙编钟设计多镜头历史叙事视频规划，重点展现一钟双音结构、错金铭文与礼乐演奏`
- **检索命中**：`warring_states_zenghouyi_bells`（证据块：`warring_states_zenghouyi_bells__narrative_cues, warring_states_zenghouyi_bells__bells_p2, warring_states_zenghouyi_bells__visual_spec, warring_states_zenghouyi_bells__bells_p1`）

## 一、核心维度对比

| 维度 | Baseline（No-RAG 零外部知识） | Ours（RAG 知识增强 + V3 纯正向编译） |
| :--- | :--- | :--- |
| **文物概述** | 战国早期曾侯乙编钟，青铜铸造，65件编钟分三层八组悬挂，钟体饰错金铭文，一钟双音，代表中国先秦礼乐文明巅峰。 | 战国早期曾侯乙编钟，1978年出土于湖北随州擂鼓墩，全套65件青铜钟悬挂于通长7.48米、高2.73米的曲尺形三层铜木钟架上，由6名佩剑青铜武士立柱承托，钟体刻有错金乐律铭文3755字，具备“一钟双音”声学特性，音域跨五个八度。 |
| **主体视觉锚点** | A set of 65 bronze bianzhong bells from the Warring States period, arranged in three tiers and eight groups on a lacquered wooden frame, with intricate gold-inlaid inscriptions and a greenish patina. | Early Warring States period Bianzhong of Marquis Yi of Zeng, monumental L-shaped three-tier bronze-and-lacquered-wood rack 7.48 meters long and 2.73 meters tall holding 65 graduated almond-shaped bronze bells in eight groups, supported by six sword-bearing bronze warrior pillars, dark bronze patina accented with gold-inlaid seal inscriptions and black-and-vermilion painted dragon motifs on wooden beams. |
| **审计负向标签** | modern, contemporary, plastic, cartoon, low resolution, blurry, distorted, extra bells, missing inscriptions, wrong proportions, text, watermark | single-row small bells, round church bells, missing painted beams, missing warrior pillars, pipa, erhu, Tang-Song attire, iron hammer, solo player, anachronistic instruments |
| **史实/推演边界拆分** | 无 | 有（6 条史实 / 3 条合理演绎） |

## 二、逐镜规划对比（同模型、同镜头数、同纯正向无 CFG 约束）

### 1. Baseline（No-RAG）
```json
[
  {
    "shot_id": 1,
    "shot_role": "establishing",
    "shot_scale": "wide",
    "scene_summary_zh": "全景展示曾侯乙编钟的宏伟阵列，三层八组钟架，青铜钟体错落有致，背景为战国宫廷殿堂。",
    "primary_motion_en": "Slow camera pan from left to right across the entire bell set, revealing the three-tier structure and the ornate wooden frame.",
    "shot_prompt_en": "A wide shot of a magnificent set of 65 bronze bianzhong bells from the Warring States period, arranged in three tiers and eight groups on a lacquered wooden frame, with intricate gold-inlaid inscriptions and a greenish patina, in a dimly lit ancient Chinese palace hall, slow camera pan from left to right, cinematic lighting, highly detailed, 4k.",
    "transition_type": "start",
    "kv_cache_policy": "init_from_anchor",
    "claimed_citations": [],
    "verified_source_ids": []
  },
  {
    "shot_id": 2,
    "shot_role": "detail",
    "shot_scale": "macro",
    "scene_summary_zh": "微距特写钟体上的错金铭文，金色文字在青铜锈色中闪耀，展现古代错金工艺的精湛。",
    "primary_motion_en": "Camera slowly moves along the surface of a bell, focusing on the gold-inlaid inscriptions, with shallow depth of field.",
    "shot_prompt_en": "A macro shot of a bronze bell surface with intricate gold-inlaid inscriptions, the golden characters shining against the greenish patina, delicate ancient craftsmanship, shallow depth of field, camera slowly moves along the text, warm museum lighting, ultra-detailed, 8k.",
    "transition_type": "hard_cut",
    "kv_cache_policy": "reset_kv_cache",
    "claimed_citations": [],
    "verified_source_ids": []
  },
  {
    "shot_id": 3,
    "shot_role": "performance",
    "shot_scale": "medium",
    "scene_summary_zh": "中景展示乐师用木槌敲击编钟，一钟双音，同时呈现钟体振动与礼乐演奏的庄重场景。",
    "primary_motion_en": "A musician strikes a bell with a wooden mallet, the bell vibrates, and the camera captures the dual-tone effect with subtle slow motion, then pulls back to show the ensemble.",
    "shot_prompt_en": "A medium shot of a musician in ancient Chinese robes striking a bronze bell with a wooden mallet, the bell vibrating with a dual-tone resonance, the camera captures the strike in slow motion then pulls back to reveal the entire bell ensemble in a ritual performance, warm candlelight, cinematic, highly detailed.",
    "transition_type": "hard_cut",
    "kv_cache_policy": "reset_kv_cache",
    "claimed_citations": [],
    "verified_source_ids": []
  }
]
```

### 2. Ours（RAG + V3 编译路由）
```json
[
  {
    "shot_id": 1,
    "shot_role": "artifact_introduction",
    "shot_scale": "wide",
    "scene_summary_zh": "广角缓推镜头展现曾侯乙编钟通长7.48米的三层曲尺形宏伟钟架、65件青铜编钟与承托的青铜武士立柱，突出其宏大规制。",
    "key_entities": [
      "L-shaped three-tier rack",
      "65 bronze bells",
      "bronze warrior pillars",
      "painted dragon beams"
    ],
    "primary_motion_en": "slow sweeping wide shot gliding across the monumental three-tier L-shaped bronze bell rack",
    "visual_anchor_en": "Early Warring States period Bianzhong of Marquis Yi of Zeng, monumental L-shaped three-tier bronze-and-lacquered-wood rack (7.48m long, 2.73m tall) holding 65 graduated almond-shaped bronze bells in eight groups, supported by six sword-bearing bronze warrior pillars, dark bronze patina accented with gold-inlaid seal inscriptions and black-and-vermilion painted dragon motifs on wooden beams",
    "negative_constraints": [
      "禁止生成为单排几个小铜铃（必须呈现三层宏大曲尺形编钟架规模）",
      "禁止将合瓦形编钟生成为现代圆口教堂大钟",
      "禁止丢失彩绘漆木横梁或青铜武士立柱特征"
    ],
    "evidence_source_ids": [
      "hbmu_bells",
      "zhy_report"
    ],
    "transition_type": "start",
    "kv_cache_policy": "init_from_anchor",
    "routing_reason": "first shot (text-only anchor)",
    "chunk_count": 2,
    "duration_sec": 3.3,
    "reference_anchor_required": true,
    "reference_image": null,
    "reference_fit": null,
    "shot_prompt_en": "A slow sweeping wide shot glides across the monumental three-tier L-shaped bronze bell rack of the Bianzhong of Marquis Yi of Zeng, 7.48 meters long and 2.73 meters tall, holding 65 graduated almond-shaped bronze bells in eight groups, supported by six sword-bearing bronze warrior pillars, dark bronze patina with gold-inlaid inscriptions, black-and-vermilion painted dragon motifs on wooden beams, in a candlelit Warring States palace hall.",
    "negative_prompt_en": "modern objects, modern glass, anachronistic clothing, Qing dynasty palace, wrong material texture, distorted proportions, deformed anatomy, blurry details, flickering artifacts, watermark, text overlay, low quality"
  },
  {
    "shot_id": 2,
    "shot_role": "craft_macro",
    "shot_scale": "macro",
    "scene_summary_zh": "微距特写钟体错金乐律铭文与漆木横梁上的黑红龙纹，展现战国青铜礼器工艺与“一钟双音”的合瓦形结构。",
    "key_entities": [
      "gold-inlaid inscriptions",
      "lacquered wood beam",
      "dragon motif",
      "almond-shaped bell"
    ],
    "primary_motion_en": "macro focus pulls along the gold-inlaid seal inscriptions on the bell surface, then tilts to the black-and-vermilion painted dragon beam",
    "visual_anchor_en": "Early Warring States period Bianzhong of Marquis Yi of Zeng, monumental L-shaped three-tier bronze-and-lacquered-wood rack (7.48m long, 2.73m tall) holding 65 graduated almond-shaped bronze bells in eight groups, supported by six sword-bearing bronze warrior pillars, dark bronze patina accented with gold-inlaid seal inscriptions and black-and-vermilion painted dragon motifs on wooden beams",
    "negative_constraints": [
      "禁止生成为单排几个小铜铃（必须呈现三层宏大曲尺形编钟架规模）",
      "禁止将合瓦形编钟生成为现代圆口教堂大钟",
      "禁止丢失彩绘漆木横梁或青铜武士立柱特征"
    ],
    "evidence_source_ids": [
      "hbmu_bells",
      "zhy_report"
    ],
    "transition_type": "hard_cut",
    "kv_cache_policy": "reset_kv_cache",
    "routing_reason": "cross-time/space jump",
    "chunk_count": 3,
    "duration_sec": 5.0,
    "reference_anchor_required": true,
    "reference_image": null,
    "reference_fit": null,
    "shot_prompt_en": "Macro shot focuses on the gold-inlaid seal inscriptions on the dark bronze surface of an almond-shaped bell, then tilts to reveal the black-and-vermilion painted dragon motifs on the lacquered wooden beam, with the bell's almond-shaped cross-section clearly visible, in a candlelit Warring States palace hall.",
    "negative_prompt_en": "modern objects, modern glass, anachronistic clothing, Qing dynasty palace, wrong material texture, distorted proportions, deformed anatomy, blurry details, flickering artifacts, watermark, text overlay, low quality"
  },
  {
    "shot_id": 3,
    "shot_role": "historical_scene",
    "shot_scale": "medium",
    "scene_summary_zh": "战国曾国礼乐大殿烛光摇曳，5位身着曲裾深衣的乐师分立钟架两侧，3人持T形木槌敲击上中层编钟正鼓与侧鼓，2人执长撞木撞击下层大钟，协同演奏。",
    "key_entities": [
      "five musicians",
      "T-shaped wooden mallets",
      "long wooden poles",
      "mid-tier bells",
      "lower giant bells"
    ],
    "primary_motion_en": "musicians strike mid-tier bells with T-shaped wooden mallets and push long wooden poles against lower giant bells in solemn rhythm",
    "visual_anchor_en": "Early Warring States period Bianzhong of Marquis Yi of Zeng, monumental L-shaped three-tier bronze-and-lacquered-wood rack (7.48m long, 2.73m tall) holding 65 graduated almond-shaped bronze bells in eight groups, supported by six sword-bearing bronze warrior pillars, dark bronze patina accented with gold-inlaid seal inscriptions and black-and-vermilion painted dragon motifs on wooden beams",
    "negative_constraints": [
      "禁止生成为单排几个小铜铃（必须呈现三层宏大曲尺形编钟架规模）",
      "禁止将合瓦形编钟生成为现代圆口教堂大钟",
      "禁止丢失彩绘漆木横梁或青铜武士立柱特征"
    ],
    "evidence_source_ids": [
      "hbmu_bells",
      "zhy_report"
    ],
    "transition_type": "hard_cut",
    "kv_cache_policy": "reset_kv_cache",
    "routing_reason": "cross-time/space jump",
    "chunk_count": 3,
    "duration_sec": 5.0,
    "reference_anchor_required": true,
    "reference_image": null,
    "reference_fit": null,
    "shot_prompt_en": "In a candlelit Warring States palace hall, five musicians in black-and-red patterned deep robes and tied hair crowns stand on both sides of the three-tier L-shaped bell rack, three striking mid-tier bells with T-shaped wooden mallets and two pushing long wooden poles against lower giant bells in solemn rhythm, with golden dust motes vibrating in the air.",
    "negative_prompt_en": "modern objects, modern glass, anachronistic clothing, Qing dynasty palace, wrong material texture, distorted proportions, deformed anatomy, blurry details, flickering artifacts, watermark, text overlay, low quality"
  }
]
```
