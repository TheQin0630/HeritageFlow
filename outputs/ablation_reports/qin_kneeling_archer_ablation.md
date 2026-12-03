# 知识增强分镜规划消融对比报告：秦始皇陵跪射武士俑

- **实验时间**：2026-12-01 19:29:39
- **调用模型**：`deepseek-chat`
- **测试指令**：请为秦始皇帝陵博物院的跪射武士俑生成3镜头历史叙事视频分镜，突出彩绘复原与防时代穿帮
- **RAG 检索命中**：`qin_kneeling_archer`（证据块：`qin_kneeling_archer__narrative_cues, qin_kneeling_archer__archer_p1, qin_kneeling_archer__visual_spec, qin_kneeling_archer__archer_p2`）
- **Token 消耗**：No-RAG `{'prompt_tokens': 203, 'completion_tokens': 730, 'total_tokens': 933, 'prompt_tokens_details': {'cached_tokens': 0}, 'prompt_cache_hit_tokens': 0, 'prompt_cache_miss_tokens': 203}` vs RAG `{'prompt_tokens': 1939, 'completion_tokens': 1358, 'total_tokens': 3297, 'prompt_tokens_details': {'cached_tokens': 128}, 'prompt_cache_hit_tokens': 128, 'prompt_cache_miss_tokens': 1811}`

---

## 一、核心指标对比总览

| 对比维度 | Baseline（无 RAG） | Ours（知识增强 RAG） |
| :--- | :--- | :--- |
| **文物概述** | 跪射武士俑为秦代陶质彩绘俑，出土于秦始皇陵兵马俑二号坑，呈单膝跪地、双手持弓的射击姿态，是秦代写实雕塑与军事制度的杰出代表。 | 秦始皇陵跪射武士俑为秦代泥质灰陶写实雕塑，通高约1.22米，呈左腿蹲曲、右膝与右足尖着地的持弩跪姿，身披方形札甲，原施矿物彩绘，出土于二号坑弓弩兵阵心，是兵马俑中保存最完整的类型。 |
| **主体英文视觉锚点** | A terracotta kneeling archer warrior from the Terracotta Army, Qin Dynasty, 3rd century BCE, realistic sculpture with detailed armor and topknot, originally painted in vivid polychrome (red, blue, purple, green) over terracotta clay, kneeling on right knee with hands positioned as if holding a crossbow, discovered in Pit 2 of Emperor Qin Shi Huang's Mausoleum. | Qin Dynasty terracotta kneeling archer warrior, 1.22m tall, left knee raised and right knee grounded on the right toe, torso turned slightly left, hands positioned on the right side ready to hold a Qin crossbow, wearing detailed square-plate armor with red lacquer cords, topknot hair tied with a red ribbon, earthy grey terracotta with traces of mineral pigments, realistic facial features, square-toed shoes with stitched soles, low center of gravity kneeling posture, no exaggerated expression |
| **负向防幻觉约束** | modern clothing, plastic, metal, glass, anachronistic elements, wrong dynasty, Ming or Qing style, European armor, firearms, bright neon colors, cartoonish, low resolution, distorted anatomy, extra limbs, missing paint in original state, clean museum display without context, CGI artifacts, floating objects, text or watermarks. | standing posture, both knees on ground, Tang-Song bright armor, European chainmail, modern compound bow, medieval crossbow, exaggerated facial expression, cartoonish face, identical cloned faces, stirrups, firearms, later dynasty banners, fully golden ewer, modern kettle, missing silver chain, Qing dynasty costume |
| **事实/演绎边界显式拆分** | 无 | 有（5 条史实 / 3 条演绎） |

## 二、分镜规划逐镜头对比

### 1. Baseline（无 RAG）
```json
[
  {
    "shot_id": 1,
    "scene_zh": "考古发掘现场：跪射俑在黄土中半露，考古人员用毛刷小心清理，周围有陶片和彩绘残迹。",
    "prompt_en": "Archaeological excavation site in Pit 2 of Qin Shi Huang's Mausoleum, a kneeling terracotta archer warrior partially buried in loess soil, archaeologists in 1970s Chinese work clothes carefully brushing the artifact, fragments of pottery and traces of polychrome paint on the ground, natural daylight, documentary style, realistic.",
    "motion_en": "Slow pan from left to right across the excavation pit, focusing on the kneeling warrior as brushes gently remove soil, dust particles floating in the air.",
    "evidence_citation": "none"
  },
  {
    "shot_id": 2,
    "scene_zh": "数字复原动画：跪射俑表面彩绘逐渐显现，红、蓝、紫、绿等颜色在铠甲和战袍上复原，展示秦代鲜艳的彩绘风格。",
    "prompt_en": "Digital restoration animation of the kneeling terracotta archer, starting from unpainted terracotta surface, then vivid polychrome paint gradually appears: red, blue, purple, green patterns on armor and robe, intricate details of Qin dynasty painting style, high-tech 3D rendering, educational visualization.",
    "motion_en": "Camera slowly zooms in on the warrior's torso as colors bloom and spread across the surface, revealing detailed patterns, then a slight rotation to show the full figure.",
    "evidence_citation": "none"
  },
  {
    "shot_id": 3,
    "scene_zh": "博物馆展厅：复原后的跪射俑在展柜中陈列，灯光柔和，观众隔着玻璃观看，强调文物与现代展示环境的结合。",
    "prompt_en": "Museum exhibition hall of Emperor Qin Shi Huang's Mausoleum Site Museum, the restored kneeling archer warrior displayed in a glass case with soft lighting, visitors observing respectfully, modern museum setting with informative panels, no anachronisms, realistic.",
    "motion_en": "Static shot with slight parallax movement, focusing on the warrior's face and posture, then slowly pulling back to show the exhibition context.",
    "evidence_citation": "none"
  }
]
```

### 2. Ours（知识增强 RAG）
```json
[
  {
    "shot_id": 1,
    "scene_zh": "二号坑遗址光影中，镜头自鞋底针脚缓慢上摇，经过方形铠甲甲片与朱红甲带，最终定格于跪射武士俑专注凝视左前方的面容。",
    "prompt_en": "In the dim light of Pit 2 excavation site, a Qin Dynasty terracotta kneeling archer warrior, 1.22m tall, left knee raised and right knee grounded on the right toe, torso turned slightly left, hands on the right side in crossbow-holding posture, wearing square-plate armor with red lacquer cords, topknot hair tied with red ribbon, earthy grey terracotta with traces of mineral pigments, realistic facial features with focused gaze to the left front, square-toed shoes with stitched soles visible, low center of gravity kneeling posture, no exaggerated expression, cinematic lighting, shallow depth of field",
    "motion_en": "slow vertical tilt-up from shoe sole stitches to square armor plates and focused face",
    "evidence_citation": [
      "qin_kneeling_archer__narrative_cues",
      "qin_kneeling_archer__archer_p1",
      "qin_kneeling_archer__visual_spec"
    ]
  },
  {
    "shot_id": 2,
    "scene_zh": "彩绘色泽在陶俑铠甲与战袍上缓缓浮现，赭黑铠甲、朱红甲带与粉绿战袍恢复原貌，武士双手握持秦代木臂青铜弩机，沉稳瞄准左前方。",
    "prompt_en": "Close-up of the Qin Dynasty terracotta kneeling archer warrior, 1.22m tall, left knee raised and right knee grounded on the right toe, torso turned slightly left, hands holding a Qin wooden crossbow with bronze trigger mechanism on the right side, square-plate armor with red lacquer cords, topknot hair tied with red ribbon, mineral polychrome pigments gradually appearing: ochre-black armor, vermilion red cords, pink-green robe, realistic facial features with steady aiming gaze to the left front, low center of gravity kneeling posture, no exaggerated expression, cinematic lighting",
    "motion_en": "subtle breathing and steady aiming posture with a Qin wooden crossbow, polychrome colors slowly emerging on armor and robe",
    "evidence_citation": [
      "qin_kneeling_archer__narrative_cues",
      "qin_kneeling_archer__archer_p2",
      "qin_kneeling_archer__visual_spec"
    ]
  },
  {
    "shot_id": 3,
    "scene_zh": "中景展示秦代弓弩兵阵协同：阵表立射武士与阵心跪射武士交替装填齐射，箭矢慢动作齐发，最终定格回博物馆中的陶俑群阵。",
    "prompt_en": "Medium shot of Qin Dynasty crossbow formation: standing archers on the outer ranks and kneeling archers in the center alternating loading and volley fire, kneeling archers in low center of gravity posture with left knee raised and right knee grounded on the right toe, holding Qin wooden crossbows with bronze trigger mechanisms, square-plate armor with red lacquer cords, topknot hair tied with red ribbon, realistic facial features, no exaggerated expression, battlefield dust atmosphere, slow-motion arrows volley, then freeze frame returning to museum terracotta warriors group, no stirrups, no firearms, no later dynasty banners",
    "motion_en": "coordinated alternating volley fire between standing and kneeling crossbowmen, slow-motion arrows, then freeze frame to museum display",
    "evidence_citation": [
      "qin_kneeling_archer__narrative_cues",
      "qin_kneeling_archer__archer_p2"
    ]
  }
]
```

## 三、知识库核验基准（Ground Truth 禁忌与史料）

- **视觉禁忌**：
  - 禁止生成为站立姿态或双膝同时着地
  - 禁止将秦代方形札甲替换为唐宋明光铠或欧洲锁子甲
  - 禁止使用现代复合弓或中世纪西洋十字弩（应符合秦代木臂青铜弩机形制）
  - 禁止出现面部表情夸张或漫画化
- **时代穿帮警示**：
  - 禁止出现马镫（秦代尚未普及双马镫）
  - 禁止出现火器或后世旗帜形制
  - 不可将所有陶俑生成为完全相同的克隆脸（秦俑遵循千人千面写实传统）
