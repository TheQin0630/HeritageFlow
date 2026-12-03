# 知识增强分镜规划对比报告（V3 统一纯正向协议）：鎏金舞马衔杯纹银壶

- **生成时间**：2026-12-03 15:31:47
- **规划模型**：`deepseek-chat`
- **输入指令**：`请为唐代鎏金舞马衔杯纹银壶设计多镜头历史叙事视频规划，重点展现仿皮囊银壶形制、纯银胎体与局部鎏金舞马纹`
- **检索命中**：`tang_gilt_silver_ewer`（证据块：`tang_gilt_silver_ewer__visual_spec, tang_gilt_silver_ewer__ewer_p1, tang_gilt_silver_ewer__narrative_cues, tang_gilt_silver_ewer__ewer_p2`）

## 一、核心维度对比

| 维度 | Baseline（No-RAG 零外部知识） | Ours（RAG 知识增强 + V3 纯正向编译） |
| :--- | :--- | :--- |
| **文物概述** | 唐代鎏金舞马衔杯纹银壶，银质胎体局部鎏金，仿皮囊形制，壶身饰舞马衔杯纹，为唐代宫廷宴乐与马舞文化的珍贵见证。 | 唐代鎏金舞马衔杯纹银壶，何家村窖藏出土，纯银胎体仿皮囊壶形，局部鎏金舞马纹饰，是盛唐宫廷舞马祝寿绝艺的唯一实物见证。 |
| **主体视觉锚点** | A Tang dynasty silver ewer with a leather pouch shape, featuring a pure silver body and partial gilding, decorated with a dancing horse holding a cup in its mouth. | Tang Dynasty gilt silver leather-pouch-shaped ewer (pinanghu), pure matte silver flat-oval body with minimal warm gold gilt accents strictly on the embossed dancing horse relief holding a wine cup, lotus-petal lid connected by a delicate silver chain to an arched handle, authentic museum artifact proportions. |
| **审计负向标签** | blurry, low resolution, distorted shape, extra limbs, text, watermark, modern elements, cartoon, oversaturated, flickering | all-gold, brass, modern kettle, tall vase, missing chain, saturated golden lights, red walls yellow tiles, Qing dynasty, modern glass cup, western equestrian gear, warhorse armor |
| **史实/推演边界拆分** | 无 | 有（3 条史实 / 3 条合理演绎） |

## 二、逐镜规划对比（同模型、同镜头数、同纯正向无 CFG 约束）

### 1. Baseline（No-RAG）
```json
[
  {
    "shot_id": 1,
    "shot_role": "establishing",
    "shot_scale": "wide",
    "scene_summary_zh": "在柔和灯光下，银壶整体呈现仿皮囊造型，银光与鎏金交相辉映。",
    "primary_motion_en": "Slow camera pan from left to right around the ewer, revealing its full shape.",
    "shot_prompt_en": "A wide shot of a Tang dynasty silver ewer with a leather pouch shape, pure silver body with partial gilding, displayed on a dark wooden stand under soft museum lighting. The camera slowly pans from left to right, revealing the elegant curves and the contrast between silver and gold. The background is a blurred ancient Chinese palace interior, creating a historical atmosphere.",
    "transition_type": "start",
    "kv_cache_policy": "init_from_anchor",
    "claimed_citations": [],
    "verified_source_ids": []
  },
  {
    "shot_id": 2,
    "shot_role": "detail",
    "shot_scale": "macro",
    "scene_summary_zh": "特写镜头聚焦壶身舞马衔杯纹，鎏金线条细腻，马匹姿态生动。",
    "primary_motion_en": "Camera slowly zooms in on the gilded dancing horse pattern, highlighting the intricate details.",
    "shot_prompt_en": "A macro shot of the gilded dancing horse pattern on the silver ewer. The horse is depicted with a cup in its mouth, its body dynamically posed as if dancing. The gilding shines against the silver background. The camera slowly zooms in, capturing the fine craftsmanship of the Tang dynasty. Soft light reflects off the gold, creating a warm glow.",
    "transition_type": "hard_cut",
    "kv_cache_policy": "reset_kv_cache",
    "claimed_citations": [],
    "verified_source_ids": []
  },
  {
    "shot_id": 3,
    "shot_role": "context",
    "shot_scale": "medium",
    "scene_summary_zh": "银壶置于宴席场景中，周围有唐代乐舞氛围，暗示其使用场合。",
    "primary_motion_en": "Camera tracks around the ewer as dancers and musicians perform in the background.",
    "shot_prompt_en": "A medium shot of the silver ewer placed on a banquet table, surrounded by Tang dynasty-style food and wine vessels. In the background, dancers and musicians perform, evoking a lively palace feast. The camera slowly moves around the ewer, capturing the atmosphere of celebration. The ewer's gilded horse pattern catches the light, symbolizing the harmony of art and festivity.",
    "transition_type": "hard_cut",
    "kv_cache_policy": "reset_kv_cache",
    "claimed_citations": [],
    "verified_source_ids": []
  },
  {
    "shot_id": 4,
    "shot_role": "closing",
    "shot_scale": "close",
    "scene_summary_zh": "银壶在光影中渐隐，留下历史余韵。",
    "primary_motion_en": "Camera slowly pulls back, the ewer fading into darkness with a spotlight effect.",
    "shot_prompt_en": "A close shot of the silver ewer as the camera slowly pulls back. The lighting focuses on the gilded horse pattern, which glows warmly. The background fades to black, leaving only the ewer illuminated. The scene conveys a sense of timeless beauty and historical legacy, as the ewer stands as a testament to Tang dynasty artistry.",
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
    "shot_scale": "close",
    "scene_summary_zh": "古朴木案上静置唐代鎏金舞马衔杯纹银壶，侧逆光突出哑光纯银壶身、细银链与壶腹局部鎏金舞马浮雕。",
    "key_entities": [
      "silver ewer",
      "wooden table",
      "dancing horse relief"
    ],
    "primary_motion_en": "slow dolly-in around the silver ewer highlighting the embossed gilt dancing horse",
    "visual_anchor_en": "Tang Dynasty gilt silver leather-pouch-shaped ewer (pinanghu), pure matte silver flat-oval body with minimal warm gold gilt accents strictly on the embossed dancing horse relief holding a wine cup, lotus-petal lid connected by a delicate silver chain to an arched handle, authentic museum artifact proportions",
    "negative_constraints": [
      "禁止将整个银壶生成为全金色或黄铜材质（必须保持纯银胎体为主、局部鎏金）",
      "禁止改变皮囊壶的扁圆竖口器型为现代水壶或细长青花瓶",
      "禁止丢失壶盖与提梁之间的细银链结构",
      "禁止背景出现过度饱和的金黄色灯海掩盖银胎质感"
    ],
    "evidence_source_ids": [
      "sxhm_ewer",
      "hejiacun_report"
    ],
    "transition_type": "start",
    "kv_cache_policy": "init_from_reference",
    "routing_reason": "first shot anchored on artifact reference image",
    "chunk_count": 2,
    "duration_sec": 3.3,
    "reference_anchor_required": true,
    "reference_image": "tang_gilt_silver_ewer/ewer_2.jpg",
    "reference_fit": "pad",
    "shot_prompt_en": "A Tang Dynasty gilt silver ewer rests on a rustic wooden table, its pure matte silver flat-oval body gleaming under soft side-backlight. The embossed dancing horse relief on the belly shows warm gold gilt accents, while the lotus-petal lid connects via a delicate silver chain to an arched handle. The camera slowly dollies in, emphasizing the contrast between silver and gold.",
    "negative_prompt_en": "modern objects, modern glass, anachronistic clothing, Qing dynasty palace, wrong material texture, distorted proportions, deformed anatomy, blurry details, flickering artifacts, watermark, text overlay, low quality, all-gold body, solid brass, overly golden lighting, missing silver chain, modern kettle, blue-and-white porcelain vase, warhorse armor, medieval European saddle, modern glass cup, Ming or Qing dynasty red wall yellow glazed roof"
  },
  {
    "shot_id": 2,
    "shot_role": "historical_scene",
    "shot_scale": "wide",
    "scene_summary_zh": "盛唐兴庆宫寿宴厅内，唐代乐师演奏《倾杯乐》，一匹披挂锦绣鞍鞯与飘带的唐代白马踏节步入殿中起舞。",
    "key_entities": [
      "white horse",
      "Tang musicians",
      "palace hall",
      "silk trappings"
    ],
    "primary_motion_en": "the decorated white horse prances and sways rhythmically to court music",
    "visual_anchor_en": "Tang Dynasty gilt silver leather-pouch-shaped ewer (pinanghu), pure matte silver flat-oval body with minimal warm gold gilt accents strictly on the embossed dancing horse relief holding a wine cup, lotus-petal lid connected by a delicate silver chain to an arched handle, authentic museum artifact proportions",
    "negative_constraints": [
      "禁止将整个银壶生成为全金色或黄铜材质（必须保持纯银胎体为主、局部鎏金）",
      "禁止改变皮囊壶的扁圆竖口器型为现代水壶或细长青花瓶",
      "禁止丢失壶盖与提梁之间的细银链结构",
      "禁止背景出现过度饱和的金黄色灯海掩盖银胎质感"
    ],
    "evidence_source_ids": [
      "minghuang_zalu",
      "sxhm_ewer"
    ],
    "transition_type": "hard_cut",
    "kv_cache_policy": "reset_kv_cache",
    "routing_reason": "cross-time/space jump",
    "chunk_count": 3,
    "duration_sec": 5.0,
    "reference_anchor_required": false,
    "reference_image": null,
    "reference_fit": null,
    "shot_prompt_en": "In a grand Tang Dynasty palace hall, court musicians in round-collar robes and futou caps play the QINGBEI YUE on traditional instruments. A white horse adorned with embroidered silk trappings, silver-gilt tassels, and flowing ribbons prances gracefully to the rhythm, its hooves stepping in time with the music. Warm candlelight illuminates the wooden architecture and the festive atmosphere.",
    "negative_prompt_en": "modern objects, modern glass, anachronistic clothing, Qing dynasty palace, wrong material texture, distorted proportions, deformed anatomy, blurry details, flickering artifacts, watermark, text overlay, low quality, all-gold body, solid brass, overly golden lighting, missing silver chain, modern kettle, blue-and-white porcelain vase, warhorse armor, medieval European saddle, modern glass cup, Ming or Qing dynasty red wall yellow glazed roof"
  },
  {
    "shot_id": 3,
    "shot_role": "climax_action",
    "shot_scale": "medium",
    "scene_summary_zh": "舞马前膝弯曲蹲踞，低头稳稳衔起金杯致意祝寿，随后画面渐变为银壶壶腹上凝固的鎏金舞马纹饰。",
    "key_entities": [
      "kneeling white horse",
      "gold wine cup",
      "banquet guests"
    ],
    "primary_motion_en": "horse kneels smoothly and lifts a wine cup in its mouth, cross-fading back to the relief on the silver ewer",
    "visual_anchor_en": "Tang Dynasty gilt silver leather-pouch-shaped ewer (pinanghu), pure matte silver flat-oval body with minimal warm gold gilt accents strictly on the embossed dancing horse relief holding a wine cup, lotus-petal lid connected by a delicate silver chain to an arched handle, authentic museum artifact proportions",
    "negative_constraints": [
      "禁止将整个银壶生成为全金色或黄铜材质（必须保持纯银胎体为主、局部鎏金）",
      "禁止改变皮囊壶的扁圆竖口器型为现代水壶或细长青花瓶",
      "禁止丢失壶盖与提梁之间的细银链结构",
      "禁止背景出现过度饱和的金黄色灯海掩盖银胎质感"
    ],
    "evidence_source_ids": [
      "minghuang_zalu",
      "sxhm_ewer"
    ],
    "transition_type": "return_to_artifact",
    "kv_cache_policy": "reset_kv_cache",
    "routing_reason": "return to artifact: reset KV (no reference image)",
    "chunk_count": 3,
    "duration_sec": 5.0,
    "reference_anchor_required": true,
    "reference_image": null,
    "reference_fit": null,
    "shot_prompt_en": "The white horse bends its front knees and kneels gracefully, lowering its head to gently take a gold wine cup in its mouth, raising it in a toast to the banquet guests. The camera captures the elegant motion, then the scene.",
    "negative_prompt_en": "modern objects, modern glass, anachronistic clothing, Qing dynasty palace, wrong material texture, distorted proportions, deformed anatomy, blurry details, flickering artifacts, watermark, text overlay, low quality, all-gold body, solid brass, overly golden lighting, missing silver chain, modern kettle, blue-and-white porcelain vase, warhorse armor, medieval European saddle, modern glass cup, Ming or Qing dynasty red wall yellow glazed roof"
  },
  {
    "shot_id": 4,
    "shot_role": "artifact_return",
    "shot_scale": "macro",
    "scene_summary_zh": "镜头回归静止的银壶特写，定格大唐历史记忆。",
    "key_entities": [
      "silver ewer",
      "dancing horse relief",
      "silver chain"
    ],
    "primary_motion_en": "static macro shot slowly panning across the ewer's surface",
    "visual_anchor_en": "Tang Dynasty gilt silver leather-pouch-shaped ewer (pinanghu), pure matte silver flat-oval body with minimal warm gold gilt accents strictly on the embossed dancing horse relief holding a wine cup, lotus-petal lid connected by a delicate silver chain to an arched handle, authentic museum artifact proportions",
    "negative_constraints": [
      "禁止将整个银壶生成为全金色或黄铜材质（必须保持纯银胎体为主、局部鎏金）",
      "禁止改变皮囊壶的扁圆竖口器型为现代水壶或细长青花瓶",
      "禁止丢失壶盖与提梁之间的细银链结构",
      "禁止背景出现过度饱和的金黄色灯海掩盖银胎质感"
    ],
    "evidence_source_ids": [
      "sxhm_ewer",
      "hejiacun_report"
    ],
    "transition_type": "return_to_artifact",
    "kv_cache_policy": "reanchor_reference",
    "routing_reason": "return to artifact: reset KV + re-anchor on reference image",
    "chunk_count": 3,
    "duration_sec": 5.0,
    "reference_anchor_required": true,
    "reference_image": "tang_gilt_silver_ewer/ewer_3.jpg",
    "reference_fit": "crop",
    "shot_prompt_en": "A macro shot of the Tang Dynasty gilt silver ewer, focusing on the embossed dancing horse relief with its warm gold gilt against the matte silver body. The delicate silver chain connecting the lotus-petal lid to the arched handle is clearly visible. The camera slowly pans across the surface, highlighting the exquisite craftsmanship and the contrast of silver and gold.",
    "negative_prompt_en": "modern objects, modern glass, anachronistic clothing, Qing dynasty palace, wrong material texture, distorted proportions, deformed anatomy, blurry details, flickering artifacts, watermark, text overlay, low quality, all-gold body, solid brass, overly golden lighting, missing silver chain, modern kettle, blue-and-white porcelain vase, warhorse armor, medieval European saddle, modern glass cup, Ming or Qing dynasty red wall yellow glazed roof"
  }
]
```
