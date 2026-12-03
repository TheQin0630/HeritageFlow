# 知识增强分镜规划消融对比报告：唐三彩载乐骆驼俑

- **实验时间**：2026-12-01 17:36:29
- **调用模型**：`deepseek-chat`
- **测试指令**：请为陕西历史博物馆的唐三彩载乐骆驼俑生成3镜头历史叙事视频分镜
- **RAG 检索命中**：`tang_sancai_camel_musicians`（证据块：`tang_sancai_camel_musicians__camel_p1, tang_sancai_camel_musicians__narrative_cues, tang_sancai_camel_musicians__camel_p2, tang_sancai_camel_musicians__visual_spec`）
- **Token 消耗**：No-RAG `{'prompt_tokens': 193, 'completion_tokens': 418, 'total_tokens': 611, 'prompt_tokens_details': {'cached_tokens': 0}, 'prompt_cache_hit_tokens': 0, 'prompt_cache_miss_tokens': 193}` vs RAG `{'prompt_tokens': 1882, 'completion_tokens': 1286, 'total_tokens': 3168, 'prompt_tokens_details': {'cached_tokens': 128}, 'prompt_cache_hit_tokens': 128, 'prompt_cache_miss_tokens': 1754}`

---

## 一、核心指标对比总览

| 对比维度 | Baseline（无 RAG） | Ours（知识增强 RAG） |
| :--- | :--- | :--- |
| **文物概述** | 唐三彩载乐骆驼俑，唐代陶器，骆驼昂首站立，背上驮载乐舞俑，展现丝路文化交流。 | 唐三彩载乐骆驼俑为盛唐时期低温铅釉三彩陶器，1959年出土于西安西郊中堡村唐墓，通高58厘米，现藏陕西历史博物馆；双峰驼昂首嘶鸣，驼背花毯平台上共有8名乐舞俑（7名盘坐男乐伎演奏笙、琵琶、排箫、拍板、箜篌、笛、箫，1名站立女乐伎歌舞），是丝绸之路“胡部新声”与中外音乐文化交流的珍贵实物见证。 |
| **主体英文视觉锚点** | A Tang dynasty sancai glazed pottery camel carrying a group of musicians and dancers on its back, standing on a rectangular base, with amber, green, and cream glazes, detailed modeling, historical artifact. | Tang Dynasty Sancai glazed pottery Bactrian camel standing tall with head raised roaring, glossy amber-yellow, emerald-green, and cream-white tri-color glaze, carrying a patterned carpeted platform on its back with eight Tang musicians: seven seated male musicians playing pipa, konghou, sheng, flute, panpipes, clappers, and xiao around one standing female singer-dancer; the camel stands on a rectangular base, with natural glaze drips and a warm luster, and the musicians wear Tang-style round-collar narrow-sleeve Han clothing with soft headscarves. |
| **负向防幻觉约束** | modern elements, cartoonish, low resolution, distorted proportions, missing glaze, incorrect colors, extra limbs, floating objects, text, watermark | single-humped camel, dromedary, blue-and-white porcelain style, celadon, unglazed gray pottery, five musicians, modern Western instruments such as violin or guitar, Qing Dynasty long robe and mandarin jacket, modern clothing, modern concrete road, modern shop signs, anachronistic elements |
| **事实/演绎边界显式拆分** | 无 | 有（6 条史实 / 3 条演绎） |

## 二、分镜规划逐镜头对比

### 1. Baseline（无 RAG）
```json
[
  {
    "shot_id": 1,
    "scene_zh": "全景展示骆驼俑整体造型，背景为博物馆展厅，灯光柔和。",
    "prompt_en": "Full shot of the Tang sancai camel with musicians, in a museum gallery with soft lighting, showcasing the entire artifact.",
    "motion_en": "Slow pan from left to right, revealing the camel and riders.",
    "evidence_citation": "none"
  },
  {
    "shot_id": 2,
    "scene_zh": "特写骆驼头部和颈部，展现釉色流淌和细节。",
    "prompt_en": "Close-up of the camel's head and neck, showing the dripping sancai glaze and detailed facial features.",
    "motion_en": "Slow zoom in on the camel's face, highlighting the glaze texture.",
    "evidence_citation": "none"
  },
  {
    "shot_id": 3,
    "scene_zh": "中景展示骆驼背上的乐舞俑，突出人物姿态和乐器。",
    "prompt_en": "Medium shot of the musicians and dancers on the camel's back, focusing on their poses and musical instruments.",
    "motion_en": "Camera slowly orbits around the artifact, showing the figures from different angles.",
    "evidence_citation": "none"
  }
]
```

### 2. Ours（知识增强 RAG）
```json
[
  {
    "shot_id": 1,
    "scene_zh": "展台柔和灯光下，镜头由双峰驼昂首嘶鸣的头部平滑移至驼背花毯平台上的8位唐三彩乐舞俑，环绕展示温润流淌的黄、绿、白釉色与微缩乐俑细节。",
    "prompt_en": "Museum display under soft lighting, a Tang Dynasty Sancai glazed pottery Bactrian camel with head raised roaring, glossy amber-yellow, emerald-green, and cream-white tri-color glaze, carrying a patterned carpeted platform with eight miniature Tang musicians: seven seated male musicians playing pipa, konghou, sheng, flute, panpipes, clappers, and xiao around one standing female singer-dancer; smooth orbital pan from the camel's head to the platform, revealing natural glaze drips and warm luster, rectangular base visible.",
    "motion_en": "smooth orbital pan around the glazed camel and the eight miniature musicians, starting from the roaring head and moving to the carpeted platform",
    "evidence_citation": [
      "sxhm_camel",
      "ncha_ban3"
    ]
  },
  {
    "shot_id": 2,
    "scene_zh": "三彩釉光化作盛唐长安西市晨光，高大双峰驼迈步前行、昂首嘶鸣，驼背花毯平台上7位男乐伎拨动琵琶与箜篌、吹响笙与排箫，中央女乐伎挥袖歌唱。",
    "prompt_en": "Tang Dynasty Chang'an West Market at dawn, a tall Bactrian camel walking steadily with head raised roaring, carrying a patterned carpeted platform with seven seated male musicians in Tang round-collar narrow-sleeve Han clothing playing pipa, konghou, sheng, panpipes, flute, clappers, and xiao, and one standing female singer-dancer in the center swaying and singing; amber-yellow, emerald-green, and cream-white Sancai glaze glow, market street with Tang-style architecture, no modern elements.",
    "motion_en": "camel walks steadily through Chang'an market while musicians strum pipa and konghou, blow sheng and panpipes, and the central dancer sways",
    "evidence_citation": [
      "sxhm_camel",
      "ncha_ban3"
    ]
  },
  {
    "shot_id": 3,
    "scene_zh": "市井人群驻足欢呼，骆驼载乐乐队继续前行，展现丝路“胡部新声”的盛唐气象，画面定格于骆驼昂首与乐团齐奏的瞬间。",
    "prompt_en": "Tang Dynasty Chang'an West Market bustling with onlookers cheering, the Bactrian camel with Sancai glaze continues walking, the eight musicians on the carpeted platform play pipa, konghou, sheng, flute, panpipes, clappers, and xiao, the female dancer sings and dances; warm sunlight, Tang-style wooden buildings and banners, no modern concrete roads or signs, capturing the grandeur of Silk Road cultural exchange.",
    "motion_en": "camel advances slowly, musicians play energetically, crowd cheers and follows, camera pulls back to show the parade and market atmosphere",
    "evidence_citation": [
      "sxhm_camel",
      "ncha_ban3"
    ]
  }
]
```

## 三、知识库核验基准（Ground Truth 禁忌与史料）

- **视觉禁忌**：
  - 禁止混淆为单峰骆驼（必须为双峰驼）
  - 禁止将釉色生成为青花瓷蓝白风格或无釉灰陶
  - 禁止与国家博物馆藏1957年鲜于庭诲墓5人胡俑版混淆（陕历博此件为7男1女共8人）
  - 禁止出现现代西洋乐器（如小提琴、吉他）
- **时代穿帮警示**：
  - 不可将乐伎服饰错绘为清代长袍马褂或近代服饰
  - 不可在长安街市背景中出现近代牌匾或现代水泥道路
