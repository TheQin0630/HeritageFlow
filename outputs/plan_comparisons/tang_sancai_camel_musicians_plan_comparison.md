# 知识增强分镜规划对比报告（V3 统一纯正向协议）：唐三彩载乐骆驼俑

- **生成时间**：2026-12-03 15:32:18
- **规划模型**：`deepseek-chat`
- **输入指令**：`请为唐代三彩载乐骆驼俑设计多镜头历史叙事视频规划，重点展现釉色工艺与胡汉乐师乐舞场景`
- **检索命中**：`tang_sancai_camel_musicians`（证据块：`tang_sancai_camel_musicians__narrative_cues, tang_sancai_camel_musicians__camel_p1, tang_sancai_camel_musicians__visual_spec, tang_sancai_camel_musicians__camel_p2`）

## 一、核心维度对比

| 维度 | Baseline（No-RAG 零外部知识） | Ours（RAG 知识增强 + V3 纯正向编译） |
| :--- | :--- | :--- |
| **文物概述** | 唐代三彩载乐骆驼俑，陶质施黄绿白釉，骆驼昂首载胡汉乐师，展现丝路乐舞与三彩工艺。 | 唐三彩载乐骆驼俑为盛唐时期低温铅釉三彩陶器，1959年出土于西安西郊中堡村唐墓，通高58厘米，现藏陕西历史博物馆；双峰驼昂首嘶鸣，驼背花毯平台上共有8名乐舞俑（7名盘坐男乐伎演奏笙、琵琶、排箫、拍板、箜篌、笛、箫，1名女乐伎站立歌舞），生动再现了丝绸之路“胡部新声”与长安百戏的融合。 |
| **主体视觉锚点** | A Tang dynasty sancai glazed pottery camel carrying a platform with musicians, amber, green, and cream glazes, textured clay, historical artifact. | Tang Dynasty Sancai glazed pottery Bactrian camel standing tall with head raised roaring, glossy amber-yellow, emerald-green, and cream-white tri-color glaze, carrying a patterned carpeted platform on its back with eight Tang musicians: seven seated male musicians playing pipa, konghou, sheng, flute, panpipes, clappers, and xiao around one standing female singer-dancer. |
| **审计负向标签** | modern, plastic, cartoon, low resolution, blurry, distorted, extra limbs, text, watermark, oversaturated, CGI, 3D render | single-humped camel, blue-and-white porcelain, unglazed gray pottery, five-musician version, modern western instruments, violin, guitar, Qing dynasty clothing, modern signage, concrete road |
| **史实/推演边界拆分** | 无 | 有（4 条史实 / 2 条合理演绎） |

## 二、逐镜规划对比（同模型、同镜头数、同纯正向无 CFG 约束）

### 1. Baseline（No-RAG）
```json
[
  {
    "shot_id": 1,
    "shot_role": "establishing artifact",
    "shot_scale": "wide",
    "scene_summary_zh": "全景展示三彩载乐骆驼俑整体造型，骆驼昂首站立，背上平台乐师环绕。",
    "primary_motion_en": "Slow camera dolly in from wide to medium, revealing the full artifact against a neutral museum backdrop.",
    "shot_prompt_en": "A wide shot of a Tang dynasty sancai glazed pottery camel standing proudly, carrying a platform with several musician figures, amber green and cream glazes glistening under soft museum lighting, the camera slowly dollies in to reveal the intricate details of the camel's harness and the musicians' poses, historical artifact, ultra detailed, cinematic lighting.",
    "transition_type": "start",
    "kv_cache_policy": "init_from_anchor",
    "claimed_citations": [],
    "verified_source_ids": []
  },
  {
    "shot_id": 2,
    "shot_role": "glaze detail",
    "shot_scale": "macro",
    "scene_summary_zh": "微距特写骆驼颈部釉色流淌交融，黄绿白三色斑驳，展现三彩工艺。",
    "primary_motion_en": "Camera slowly pans across the glazed surface, focusing on the dripping and blending of colors.",
    "shot_prompt_en": "A macro shot of the camel's neck, showcasing the flowing and blending of amber, green, and cream glazes, the glossy surface with fine crackles and drips, the camera slowly pans to highlight the dynamic glaze effects, soft directional light enhancing the texture, ultra detailed, historical ceramic art.",
    "transition_type": "hard_cut",
    "kv_cache_policy": "reset_kv_cache",
    "claimed_citations": [],
    "verified_source_ids": []
  },
  {
    "shot_id": 3,
    "shot_role": "musicians performance",
    "shot_scale": "medium",
    "scene_summary_zh": "中景展现骆驼背上乐师们演奏姿态，胡汉乐师手持琵琶、笛子等乐器，神态生动。",
    "primary_motion_en": "Camera orbits around the platform, capturing the musicians from different angles, with subtle movements of their hands and instruments.",
    "shot_prompt_en": "A medium shot of the musicians on the camel's back, a group of Hu and Han performers playing instruments like pipa and flute, their expressions lively, the camera slowly orbits around them, capturing the details of their clothing and instruments, warm lighting, historical scene, ultra detailed, cinematic.",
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
    "scene_summary_zh": "展台柔和灯光下，镜头从双峰驼昂首嘶鸣的头部平滑环绕至驼背花毯平台上的8位乐舞俑，展现三彩釉色与细节。",
    "key_entities": [
      "sancai_camel",
      "bactrian_camel",
      "eight_musicians",
      "tri_color_glaze"
    ],
    "primary_motion_en": "smooth orbital pan around the glazed camel and the eight miniature musicians",
    "visual_anchor_en": "Tang Dynasty Sancai glazed pottery Bactrian camel standing tall with head raised roaring, glossy amber-yellow, emerald-green, and cream-white tri-color glaze, carrying a patterned carpeted platform on its back with eight Tang musicians: seven seated male musicians playing pipa, konghou, sheng, flute, panpipes, clappers, and xiao around one standing female singer-dancer",
    "negative_constraints": [
      "禁止混淆为单峰骆驼（必须为双峰驼）",
      "禁止将釉色生成为青花瓷蓝白风格或无釉灰陶",
      "禁止与国家博物馆藏1957年鲜于庭诲墓5人胡俑版混淆（陕历博此件为7男1女共8人）",
      "禁止出现现代西洋乐器（如小提琴、吉他）"
    ],
    "evidence_source_ids": [
      "sxhm_camel",
      "ncha_ban3"
    ],
    "transition_type": "start",
    "kv_cache_policy": "init_from_anchor",
    "routing_reason": "first shot (text-only anchor)",
    "chunk_count": 2,
    "duration_sec": 3.3,
    "reference_anchor_required": true,
    "reference_image": null,
    "reference_fit": null,
    "shot_prompt_en": "Museum display under soft warm light, a Tang Dynasty Sancai glazed pottery Bactrian camel with head raised roaring, glossy amber-yellow, emerald-green, and cream-white glaze flowing naturally, carrying a patterned carpeted platform with eight miniature musicians: seven seated male musicians in round-collar robes and soft caps playing pipa, konghou, sheng, flute, panpipes, clappers, and xiao around one standing female singer-dancer in high-bun dress, smooth orbital pan from the camel's head to the platform.",
    "negative_prompt_en": "modern objects, modern glass, anachronistic clothing, Qing dynasty palace, wrong material texture, distorted proportions, deformed anatomy, blurry details, flickering artifacts, watermark, text overlay, low quality"
  },
  {
    "shot_id": 2,
    "shot_role": "historical_scene",
    "shot_scale": "wide",
    "scene_summary_zh": "三彩釉光化作盛唐长安西市晨光，高大双峰驼迈步前行、昂首嘶鸣，驼背乐团齐奏，中央女乐伎翩然歌舞，市井人群驻足欢呼。",
    "key_entities": [
      "bactrian_camel",
      "tang_musicians",
      "female_dancer",
      "changan_market",
      "hu_merchants"
    ],
    "primary_motion_en": "camel walks steadily through Chang'an market while musicians strum pipa and konghou and the central dancer sways",
    "visual_anchor_en": "Tang Dynasty Sancai glazed pottery Bactrian camel standing tall with head raised roaring, glossy amber-yellow, emerald-green, and cream-white tri-color glaze, carrying a patterned carpeted platform on its back with eight Tang musicians: seven seated male musicians playing pipa, konghou, sheng, flute, panpipes, clappers, and xiao around one standing female singer-dancer",
    "negative_constraints": [
      "禁止混淆为单峰骆驼（必须为双峰驼）",
      "禁止将釉色生成为青花瓷蓝白风格或无釉灰陶",
      "禁止与国家博物馆藏1957年鲜于庭诲墓5人胡俑版混淆（陕历博此件为7男1女共8人）",
      "禁止出现现代西洋乐器（如小提琴、吉他）"
    ],
    "evidence_source_ids": [
      "sxhm_camel",
      "ncha_ban3"
    ],
    "transition_type": "hard_cut",
    "kv_cache_policy": "reset_kv_cache",
    "routing_reason": "cut-in: shot scale close -> wide",
    "chunk_count": 3,
    "duration_sec": 5.0,
    "reference_anchor_required": true,
    "reference_image": null,
    "reference_fit": null,
    "shot_prompt_en": "Morning light in the bustling West Market of Chang'an, a tall Bactrian camel with two humps walks steadily, head raised roaring, carrying a patterned carpeted platform with seven seated male musicians in Tang round-collar robes and soft caps playing pipa, konghou, sheng, flute, panpipes, clappers, and xiao around one standing female singer-dancer in high-bun dress swaying and singing, Hu merchants in robes and Chang'an citizens watching and cheering, wooden stalls and wine houses lining the street.",
    "negative_prompt_en": "modern objects, modern glass, anachronistic clothing, Qing dynasty palace, wrong material texture, distorted proportions, deformed anatomy, blurry details, flickering artifacts, watermark, text overlay, low quality"
  },
  {
    "shot_id": 3,
    "shot_role": "climax_action",
    "shot_scale": "medium",
    "scene_summary_zh": "镜头聚焦驼背平台，7位男乐伎拨动琵琶与箜篌、吹响笙与排箫，中央女乐伎挥袖歌唱，展现“胡部新声”的盛唐气象。",
    "key_entities": [
      "tang_musicians",
      "female_dancer",
      "pipa",
      "konghou",
      "sheng",
      "panpipes"
    ],
    "primary_motion_en": "camera slowly pushes in on the platform as musicians play and dancer twirls",
    "visual_anchor_en": "Tang Dynasty Sancai glazed pottery Bactrian camel standing tall with head raised roaring, glossy amber-yellow, emerald-green, and cream-white tri-color glaze, carrying a patterned carpeted platform on its back with eight Tang musicians: seven seated male musicians playing pipa, konghou, sheng, flute, panpipes, clappers, and xiao around one standing female singer-dancer",
    "negative_constraints": [
      "禁止混淆为单峰骆驼（必须为双峰驼）",
      "禁止将釉色生成为青花瓷蓝白风格或无釉灰陶",
      "禁止与国家博物馆藏1957年鲜于庭诲墓5人胡俑版混淆（陕历博此件为7男1女共8人）",
      "禁止出现现代西洋乐器（如小提琴、吉他）"
    ],
    "evidence_source_ids": [
      "sxhm_camel",
      "ncha_ban3"
    ],
    "transition_type": "hard_cut",
    "kv_cache_policy": "reset_kv_cache",
    "routing_reason": "cut-in: shot scale wide -> medium",
    "chunk_count": 3,
    "duration_sec": 5.0,
    "reference_anchor_required": true,
    "reference_image": null,
    "reference_fit": null,
    "shot_prompt_en": "Close view of the carpeted platform on the Bactrian camel, seven seated male musicians in Tang round-collar robes and soft caps play pipa, konghou, sheng, panpipes, flute, clappers, and xiao with focused expressions, the central female singer-dancer in high-bun dress and long sleeves twirls and sings, the camel's amber-yellow, emerald-green, and cream-white glaze shimmering, surrounding crowd blurred in motion, camera slowly pushes in.",
    "negative_prompt_en": "modern objects, modern glass, anachronistic clothing, Qing dynasty palace, wrong material texture, distorted proportions, deformed anatomy, blurry details, flickering artifacts, watermark, text overlay, low quality"
  }
]
```
