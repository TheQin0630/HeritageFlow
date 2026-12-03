# 知识增强分镜规划对比报告（V3 统一纯正向协议）：秦始皇陵跪射武士俑

- **生成时间**：2026-12-03 15:32:04
- **规划模型**：`deepseek-chat`
- **输入指令**：`请为秦始皇陵跪射俑设计多镜头历史叙事视频规划，重点展现甲片细节、发髻与鞋底针脚`
- **检索命中**：`qin_kneeling_archer`（证据块：`qin_kneeling_archer__narrative_cues, qin_kneeling_archer__archer_p1, qin_kneeling_archer__visual_spec, qin_kneeling_archer__archer_p2`）

## 一、核心维度对比

| 维度 | Baseline（No-RAG 零外部知识） | Ours（RAG 知识增强 + V3 纯正向编译） |
| :--- | :--- | :--- |
| **文物概述** | 秦始皇陵跪射俑为秦代陶质文物，呈跪射姿态，铠甲甲片、发髻与鞋底针脚细节精湛，是秦代军事与雕塑艺术的代表。 | 秦始皇陵跪射武士俑出土于二号坑东端弓弩兵阵心，通高约1.22米，呈左腿蹲曲、右膝与右足尖着地的稳固跪姿，身穿战袍外披方形札甲，头挽偏髻束朱红发带，足登方口齐头履，鞋底刻画细密针脚，表面残留赭黑、朱红、粉绿等矿物彩绘痕迹。 |
| **主体视觉锚点** | A terracotta kneeling archer from the Mausoleum of the First Qin Emperor, with detailed armor plates, a topknot hairstyle, and shoes with stitched soles, in a dynamic kneeling pose. | Qin Dynasty terracotta kneeling archer warrior, 1.22m tall, left knee raised and right knee grounded on the right toe, torso turned slightly left, hands positioned on the right side holding a Qin wooden crossbow with bronze trigger, wearing detailed square-plate armor with red lacquer cords, topknot hair tied with a red ribbon, earthy grey terracotta with traces of mineral pigments. |
| **审计负向标签** | blurry, low resolution, distorted proportions, extra limbs, missing details, modern clothing, cartoonish, oversaturated, flickering, watermark, text | standing pose, both knees grounded, Tang-Song bright armor, European chainmail, modern compound bow, medieval crossbow, exaggerated facial expression, cartoonish face, stirrups, firearms, later flags, identical clone faces |
| **史实/推演边界拆分** | 无 | 有（5 条史实 / 3 条合理演绎） |

## 二、逐镜规划对比（同模型、同镜头数、同纯正向无 CFG 约束）

### 1. Baseline（No-RAG）
```json
[
  {
    "shot_id": 1,
    "shot_role": "detail introduction",
    "shot_scale": "macro",
    "scene_summary_zh": "微距镜头缓慢横移，展现跪射俑铠甲甲片的层叠结构与精细纹路。",
    "primary_motion_en": "Slow lateral camera pan across the armor plates, with subtle light shifts highlighting the texture.",
    "shot_prompt_en": "Macro shot of the terracotta kneeling archer's armor, camera slowly panning across overlapping rectangular plates with fine incised lines, soft museum lighting revealing the clay texture and subtle color variations, shallow depth of field, highly detailed, realistic, 4k.",
    "transition_type": "start",
    "kv_cache_policy": "init_from_anchor",
    "claimed_citations": [],
    "verified_source_ids": []
  },
  {
    "shot_id": 2,
    "shot_role": "hairstyle focus",
    "shot_scale": "close",
    "scene_summary_zh": "特写镜头从侧面环绕，展示跪射俑发髻的编织细节与发丝纹理。",
    "primary_motion_en": "Camera orbits around the head, focusing on the topknot, with a slight tilt to show the hair texture.",
    "shot_prompt_en": "Close-up of the terracotta archer's head, camera orbiting to reveal the intricately braided topknot hairstyle, fine strands and knots sculpted in clay, soft directional light casting gentle shadows, realistic texture, museum setting, 4k.",
    "transition_type": "hard_cut",
    "kv_cache_policy": "reset_kv_cache",
    "claimed_citations": [],
    "verified_source_ids": []
  },
  {
    "shot_id": 3,
    "shot_role": "sole stitching",
    "shot_scale": "macro",
    "scene_summary_zh": "微距镜头从鞋底一侧缓慢推进，展现针脚纹理与鞋底结构。",
    "primary_motion_en": "Camera slowly pushes in along the sole, focusing on the stitched pattern.",
    "shot_prompt_en": "Macro shot of the terracotta archer's shoe sole, camera slowly pushing in to reveal precise stitching marks and tread pattern, clay texture with fine details, soft lighting, shallow depth of field, realistic, 4k.",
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
    "scene_summary_zh": "在二号坑遗址的幽暗光影中，镜头从跪射俑鞋底细密针脚开始，缓慢上摇，经过方口齐头履、战袍下摆、方形铠甲甲片与朱红连缀甲带，最终定格在挽着偏髻、束朱红发带、双目凝视左前方的跪射武士俑面容。",
    "key_entities": [
      "kneeling_archer",
      "shoe_sole_stitches",
      "square_armor",
      "topknot",
      "red_ribbon"
    ],
    "primary_motion_en": "slow vertical tilt-up from shoe sole stitches to face",
    "visual_anchor_en": "Qin Dynasty terracotta kneeling archer warrior, 1.22m tall, left knee raised and right knee grounded on the right toe, torso turned slightly left, hands positioned on the right side ready to hold a Qin crossbow, wearing detailed square-plate armor with red lacquer cords, topknot hair tied with a red ribbon, earthy grey terracotta with traces of mineral pigments",
    "negative_constraints": [
      "禁止生成为站立姿态或双膝同时着地",
      "禁止将秦代方形札甲替换为唐宋明光铠或欧洲锁子甲",
      "禁止使用现代复合弓或中世纪西洋十字弩（应符合秦代木臂青铜弩机形制）",
      "禁止出现面部表情夸张或漫画化"
    ],
    "evidence_source_ids": [
      "bmy_archer",
      "pit2_report"
    ],
    "transition_type": "start",
    "kv_cache_policy": "init_from_anchor",
    "routing_reason": "first shot (text-only anchor)",
    "chunk_count": 2,
    "duration_sec": 3.3,
    "reference_anchor_required": true,
    "reference_image": null,
    "reference_fit": null,
    "shot_prompt_en": "In the dim light of Pit 2, a Qin Dynasty terracotta kneeling archer warrior, 1.22m tall, left knee raised and right knee grounded on the right toe, torso turned slightly left. Camera slowly tilts up from the detailed stitches on the shoe sole of his square-toed flat shoes, past the robe hem, over the square-plate armor with red lacquer cords, to his topknot tied with a red ribbon and his focused face gazing left forward. Earthy grey terracotta with traces of mineral pigments.",
    "negative_prompt_en": "modern objects, modern glass, anachronistic clothing, Qing dynasty palace, wrong material texture, distorted proportions, deformed anatomy, blurry details, flickering artifacts, watermark, text overlay, low quality"
  },
  {
    "shot_id": 2,
    "shot_role": "craft_macro",
    "shot_scale": "macro",
    "scene_summary_zh": "微距镜头贴近跪射俑的方形铠甲，甲片上的朱红连缀甲带与白色甲带细节清晰可见，随后镜头缓缓平移至发髻，展示偏髻的束发结构与朱红发带，再下移至鞋底，呈现针脚与防滑纹路的写实雕刻。",
    "key_entities": [
      "square_armor_plates",
      "red_lacquer_cords",
      "topknot",
      "shoe_sole_stitches"
    ],
    "primary_motion_en": "slow macro pan from armor plates to topknot then down to shoe sole",
    "visual_anchor_en": "Qin Dynasty terracotta kneeling archer warrior, 1.22m tall, left knee raised and right knee grounded on the right toe, torso turned slightly left, hands positioned on the right side ready to hold a Qin crossbow, wearing detailed square-plate armor with red lacquer cords, topknot hair tied with a red ribbon, earthy grey terracotta with traces of mineral pigments",
    "negative_constraints": [
      "禁止生成为站立姿态或双膝同时着地",
      "禁止将秦代方形札甲替换为唐宋明光铠或欧洲锁子甲",
      "禁止使用现代复合弓或中世纪西洋十字弩（应符合秦代木臂青铜弩机形制）",
      "禁止出现面部表情夸张或漫画化"
    ],
    "evidence_source_ids": [
      "bmy_archer"
    ],
    "transition_type": "hard_cut",
    "kv_cache_policy": "reset_kv_cache",
    "routing_reason": "cut-in: shot scale close -> macro",
    "chunk_count": 3,
    "duration_sec": 5.0,
    "reference_anchor_required": true,
    "reference_image": null,
    "reference_fit": null,
    "shot_prompt_en": "Extreme macro view of the Qin terracotta kneeling archer's square-plate armor, each plate connected by red and white lacquer cords, then camera slowly pans to the topknot hair tied with a red ribbon, revealing the twisted bun structure, and tilts down to the shoe sole with fine stitches and anti-slip patterns. Earthy grey terracotta surface with remnants of red and green mineral pigments, realistic sculptural details of Qin Dynasty craftsmanship.",
    "negative_prompt_en": "modern objects, modern glass, anachronistic clothing, Qing dynasty palace, wrong material texture, distorted proportions, deformed anatomy, blurry details, flickering artifacts, watermark, text overlay, low quality"
  },
  {
    "shot_id": 3,
    "shot_role": "historical_scene",
    "shot_scale": "medium",
    "scene_summary_zh": "镜头拉远，跪射俑表面灰土渐次恢复为赭黑铠甲、朱红甲带与粉绿战袍的秦代彩绘原貌，他双手紧握秦代木臂青铜弩机，沉稳瞄准左前方；背景中二号坑弓弩兵阵的立射俑与跪射俑交替装填与齐射，展现轮番射击战术，最终定格回博物馆中的陶俑群阵。",
    "key_entities": [
      "kneeling_archer",
      "qin_crossbow",
      "standing_archer",
      "formation"
    ],
    "primary_motion_en": "camera pulls back to reveal formation with alternating volley fire",
    "visual_anchor_en": "Qin Dynasty terracotta kneeling archer warrior, 1.22m tall, left knee raised and right knee grounded on the right toe, torso turned slightly left, hands positioned on the right side ready to hold a Qin crossbow, wearing detailed square-plate armor with red lacquer cords, topknot hair tied with a red ribbon, earthy grey terracotta with traces of mineral pigments",
    "negative_constraints": [
      "禁止生成为站立姿态或双膝同时着地",
      "禁止将秦代方形札甲替换为唐宋明光铠或欧洲锁子甲",
      "禁止使用现代复合弓或中世纪西洋十字弩（应符合秦代木臂青铜弩机形制）",
      "禁止出现面部表情夸张或漫画化"
    ],
    "evidence_source_ids": [
      "bmy_archer",
      "pit2_report"
    ],
    "transition_type": "hard_cut",
    "kv_cache_policy": "reset_kv_cache",
    "routing_reason": "cross-time/space jump",
    "chunk_count": 3,
    "duration_sec": 5.0,
    "reference_anchor_required": true,
    "reference_image": null,
    "reference_fit": null,
    "shot_prompt_en": "Camera pulls back as the kneeling archer's surface transforms from grey terracotta to full polychrome: ochre-black armor, vermilion cords, pink-green robe. He grips a Qin wooden crossbow with bronze trigger, aiming steadily left forward. In the background, standing archers at the formation edge and kneeling archers in the center alternate loading and volley firing, dust and smoke rising. The scene then freezes back to the museum terracotta army formation.",
    "negative_prompt_en": "modern objects, modern glass, anachronistic clothing, Qing dynasty palace, wrong material texture, distorted proportions, deformed anatomy, blurry details, flickering artifacts, watermark, text overlay, low quality"
  }
]
```
