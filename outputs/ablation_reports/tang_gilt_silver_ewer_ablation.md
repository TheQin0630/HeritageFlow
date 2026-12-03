# 知识增强分镜规划消融对比报告：鎏金舞马衔杯纹银壶

- **实验时间**：2026-12-01 19:29:25
- **调用模型**：`deepseek-chat`
- **测试指令**：请为陕西历史博物馆的鎏金舞马衔杯纹银壶生成3镜头历史叙事视频分镜
- **RAG 检索命中**：`tang_gilt_silver_ewer`（证据块：`tang_gilt_silver_ewer__narrative_cues, tang_gilt_silver_ewer__ewer_p1, tang_gilt_silver_ewer__visual_spec, tang_gilt_silver_ewer__ewer_p2`）
- **Token 消耗**：No-RAG `{'prompt_tokens': 197, 'completion_tokens': 575, 'total_tokens': 772, 'prompt_tokens_details': {'cached_tokens': 0}, 'prompt_cache_hit_tokens': 0, 'prompt_cache_miss_tokens': 197}` vs RAG `{'prompt_tokens': 2136, 'completion_tokens': 1183, 'total_tokens': 3319, 'prompt_tokens_details': {'cached_tokens': 1920}, 'prompt_cache_hit_tokens': 1920, 'prompt_cache_miss_tokens': 216}`

---

## 一、核心指标对比总览

| 对比维度 | Baseline（无 RAG） | Ours（知识增强 RAG） |
| :--- | :--- | :--- |
| **文物概述** | 唐代鎏金舞马衔杯纹银壶，银质鎏金，壶身饰舞马衔杯纹，是唐玄宗时期宫廷舞马祝寿典故的珍贵实物见证。 | 唐代（盛唐）鎏金舞马衔杯纹银壶，1970年西安何家村窖藏出土，现藏陕西历史博物馆，通高14.8厘米、重549克，仿游牧民族皮囊壶造型，纯银胎体局部鎏金，壶腹捶揲舞马衔杯纹饰，是唐玄宗千秋节舞马祝寿史实的唯一实物见证。 |
| **主体英文视觉锚点** | A Tang Dynasty silver ewer with gilded horse-and-cup decoration, elegant curved spout, loop handle, and a domed lid, the body embossed with a dancing horse holding a wine cup in its mouth, fine gilded details, museum lighting, ultra-detailed, 8K, realistic texture. | Tang Dynasty gilt silver leather-pouch-shaped ewer (pinanghu), pure matte silver flat-oval body with minimal warm gold gilt accents strictly on the embossed dancing horse relief holding a wine cup, lotus-petal lid connected by a delicate silver chain to an arched handle, authentic museum artifact proportions, 14.8 cm height, 549 g weight, warm muted silver-grey tone with selective gold gilding on horse, handle and lid rim, fine hammered and repoussé texture, museum artifact photography style. |
| **负向防幻觉约束** | deformed, distorted, extra limbs, wrong proportions, blurry, low quality, cartoon, painting, modern elements, incorrect historical style, missing gilding, wrong animal pose. | fully golden ewer, brass material, modern kettle, slender tall vase, missing silver chain, over-saturated golden light sea, Qing dynasty red wall yellow tile palace, Qing dynasty costume, modern glass wine cup, western equestrian gear, war horse armor, battle armor on dancing horse, anachronistic modern elements |
| **事实/演绎边界显式拆分** | 无 | 有（5 条史实 / 3 条演绎） |

## 二、分镜规划逐镜头对比

### 1. Baseline（无 RAG）
```json
[
  {
    "shot_id": 1,
    "scene_zh": "博物馆展柜内，银壶静静陈列，灯光缓缓扫过壶身，鎏金舞马纹饰熠熠生辉。",
    "prompt_en": "Close-up of the silver ewer in a museum display case, soft spotlight moving across the surface, gilded dancing horse pattern gleaming, shallow depth of field, elegant and historical atmosphere.",
    "motion_en": "Slow pan from left to right, gentle zoom in on the horse pattern.",
    "evidence_citation": "陕西历史博物馆藏品资料"
  },
  {
    "shot_id": 2,
    "scene_zh": "幻境中，唐代宫廷宴会上，舞马身披锦绣，口衔酒杯，随音乐起舞，向皇帝祝寿。",
    "prompt_en": "A grand Tang Dynasty palace banquet, a richly decorated horse dancing on hind legs with a wine cup in its mouth, musicians playing, emperor and courtiers watching, warm candlelight, festive atmosphere, historical reconstruction.",
    "motion_en": "Dynamic camera movement following the dancing horse, slight slow motion to emphasize grace.",
    "evidence_citation": "《明皇杂录》记载舞马祝寿典故"
  },
  {
    "shot_id": 3,
    "scene_zh": "银壶特写，壶身舞马纹饰与幻境中的舞马影像叠化，古今交融，传承千年。",
    "prompt_en": "Close-up of the ewer's embossed dancing horse, cross-dissolve to the palace scene, then back to the artifact, symbolizing the passage of time, cinematic transition, emotional resonance.",
    "motion_en": "Cross-dissolve transition, slow zoom out from the artifact to reveal its full shape.",
    "evidence_citation": "none"
  }
]
```

### 2. Ours（知识增强 RAG）
```json
[
  {
    "shot_id": 1,
    "scene_zh": "古朴木案上静置唐代鎏金舞马衔杯纹银壶，侧逆光突出哑光纯银壶身、细银链与壶腹局部鎏金舞马浮雕。",
    "prompt_en": "A Tang Dynasty gilt silver leather-pouch-shaped ewer (pinanghu) resting on a rustic wooden table, pure matte silver flat-oval body with warm gold gilt accents only on the embossed dancing horse relief holding a wine cup, lotus-petal lid connected by a delicate silver chain to an arched handle, side-backlight highlighting the silver texture and the fine chain, museum artifact photography, shallow depth of field, warm muted lighting, no modern elements.",
    "motion_en": "slow dolly-in around the silver ewer highlighting the embossed gilt dancing horse and the delicate silver chain",
    "evidence_citation": [
      "sxhm_ewer",
      "hejiacun_report",
      "minghuang_zalu"
    ]
  },
  {
    "shot_id": 2,
    "scene_zh": "盛唐兴庆宫寿宴厅内，唐代乐师演奏《倾杯乐》，一匹披挂锦绣鞍鞯与飘带的唐代白马踏节步入殿中起舞。",
    "prompt_en": "Inside the celebration hall of Xingqing Palace in High Tang Dynasty, Tang Dynasty musicians playing the 'Qingbei Yue' music, a white horse adorned with brocade saddle and ribbons prancing rhythmically to the court music, warm candlelight and palace lanterns, Tang Dynasty architecture and costumes, no Qing dynasty elements, no modern glassware, no western equestrian gear.",
    "motion_en": "the decorated white horse prances and sways rhythmically to court music, musicians playing instruments in the background",
    "evidence_citation": [
      "minghuang_zalu",
      "tang_gilt_silver_ewer__narrative_cues"
    ]
  },
  {
    "shot_id": 3,
    "scene_zh": "舞马前膝弯曲蹲踞，低头稳稳衔起金杯致意祝寿，随后画面渐变为银壶壶腹上凝固的鎏金舞马纹饰。",
    "prompt_en": "The white horse kneels smoothly with front knees bent, lowers its head to lift a gold wine cup in its mouth in salute, Tang Dynasty banquet setting with warm lighting, then cross-fade to the static gilt dancing horse relief on the silver ewer's body, pure silver body with selective gold gilding, no war horse armor, no modern glass cup.",
    "motion_en": "horse kneels smoothly and lifts a wine cup in its mouth, cross-fading back to the relief on the silver ewer",
    "evidence_citation": [
      "minghuang_zalu",
      "sxhm_ewer",
      "tang_gilt_silver_ewer__narrative_cues"
    ]
  }
]
```

## 三、知识库核验基准（Ground Truth 禁忌与史料）

- **视觉禁忌**：
  - 禁止将整个银壶生成为全金色或黄铜材质（必须保持纯银胎体为主、局部鎏金）
  - 禁止改变皮囊壶的扁圆竖口器型为现代水壶或细长青花瓶
  - 禁止丢失壶盖与提梁之间的细银链结构
  - 禁止背景出现过度饱和的金黄色灯海掩盖银胎质感
- **时代穿帮警示**：
  - 禁止出现明清风格的红墙黄瓦琉璃宫殿或清代服饰
  - 禁止出现现代玻璃酒杯或西式马术装备
  - 舞马衔杯场景不可混入战马铠甲
