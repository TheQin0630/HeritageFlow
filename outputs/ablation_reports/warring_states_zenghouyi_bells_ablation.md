# 知识增强分镜规划消融对比报告：曾侯乙编钟

- **实验时间**：2026-12-01 19:29:52
- **调用模型**：`deepseek-chat`
- **测试指令**：请为湖北省博物馆的战国曾侯乙编钟生成3镜头历史叙事视频分镜，突出一钟双音与宫廷礼乐
- **RAG 检索命中**：`warring_states_zenghouyi_bells`（证据块：`warring_states_zenghouyi_bells__narrative_cues, warring_states_zenghouyi_bells__bells_p2, warring_states_zenghouyi_bells__bells_p1, warring_states_zenghouyi_bells__visual_spec`）
- **Token 消耗**：No-RAG `{'prompt_tokens': 202, 'completion_tokens': 711, 'total_tokens': 913, 'prompt_tokens_details': {'cached_tokens': 0}, 'prompt_cache_hit_tokens': 0, 'prompt_cache_miss_tokens': 202}` vs RAG `{'prompt_tokens': 2114, 'completion_tokens': 1211, 'total_tokens': 3325, 'prompt_tokens_details': {'cached_tokens': 128}, 'prompt_cache_hit_tokens': 128, 'prompt_cache_miss_tokens': 1986}`

---

## 一、核心指标对比总览

| 对比维度 | Baseline（无 RAG） | Ours（知识增强 RAG） |
| :--- | :--- | :--- |
| **文物概述** | 战国早期曾侯乙编钟，青铜铸造，65件编钟分三层八组悬挂，总重逾5吨，以“一钟双音”的声学奇迹与恢弘的宫廷礼乐场景闻名于世。 | 战国早期曾侯乙编钟，1978年出土于湖北随州擂鼓墩，全套65件青铜钟悬挂于通长7.48米、高2.73米的曲尺形铜木钟架，每钟可发两音（一钟双音），音域跨五个八度，是迄今发现数量最多、保存最好、音律最全的古代编钟。 |
| **主体英文视觉锚点** | A magnificent set of 65 bronze bianzhong bells from the Warring States period, arranged in three tiers on a lacquered wooden frame with bronze human-shaped supports, intricate taotie and dragon patterns on the bells, museum lighting, ultra-detailed, 8K, cinematic. | Early Warring States period Bianzhong of Marquis Yi of Zeng, monumental L-shaped three-tier bronze-and-lacquered-wood rack (7.48m long, 2.73m tall) holding 65 graduated almond-shaped bronze bells in eight groups, supported by six sword-bearing bronze warrior pillars, dark bronze patina accented with gold-inlaid seal inscriptions and black-and-vermilion painted dragon motifs on wooden beams, set in a candlelit Warring States palace hall. |
| **负向防幻觉约束** | blurry, low resolution, distorted shapes, wrong number of bells, modern elements, missing decorative patterns, incorrect proportions, cartoonish, oversaturated colors. | single row of small bells, modern round church bell, missing painted lacquered wooden beams, missing bronze warrior pillars, pipa, erhu, Tang or Song dynasty clothing, single person striking with iron hammer, random striking, fully golden ewer, modern kettle, missing silver chain, Qing dynasty costume |
| **事实/演绎边界显式拆分** | 无 | 有（6 条史实 / 3 条演绎） |

## 二、分镜规划逐镜头对比

### 1. Baseline（无 RAG）
```json
[
  {
    "shot_id": 1,
    "scene_zh": "全景展示曾侯乙编钟的宏伟阵列，镜头从正面缓缓推近，突出三层八组的悬挂结构与青铜钟体的精美纹饰。",
    "prompt_en": "Wide shot of the complete set of 65 bronze bells of Marquis Yi of Zeng, arranged in three tiers on an ornate lacquered wooden frame with bronze supports, intricate taotie and dragon motifs on each bell, dramatic museum spotlighting, slow dolly-in, cinematic depth of field.",
    "motion_en": "slow dolly-in from wide to medium shot, subtle camera shake for realism",
    "evidence_citation": "湖北省博物馆藏曾侯乙编钟，战国早期，65件，三层八组悬挂。"
  },
  {
    "shot_id": 2,
    "scene_zh": "特写镜头聚焦于一件中型甬钟的钲部与鼓部，展示其合瓦形钟体，并配以声波可视化特效，表现敲击正鼓部与侧鼓部时发出两个不同乐音（一钟双音）。",
    "prompt_en": "Close-up of a single medium-sized yong bell, showing the almond-shaped cross-section and decorative patterns, with a glowing sound wave visualization splitting into two distinct frequencies when struck at the center and side, high-speed camera effect, metallic sheen, dark background.",
    "motion_en": "static close-up with animated sound waves and slow-motion vibration of the bell",
    "evidence_citation": "曾侯乙编钟“一钟双音”声学特性，正鼓部与侧鼓部可发不同乐音。"
  },
  {
    "shot_id": 3,
    "scene_zh": "宫廷礼乐场景：虚拟复原的战国宫廷中，乐师们手持钟槌撞击编钟，配合编磬、建鼓等乐器，画面庄重肃穆，展现“钟鸣鼎食”的礼乐盛况。",
    "prompt_en": "Reconstructed ancient Chinese palace hall, musicians in traditional robes striking the bianzhong with wooden mallets, accompanied by stone chimes and drums, warm torchlight, grand ceremonial atmosphere, cinematic wide shot with slow pan.",
    "motion_en": "slow pan across the ensemble, musicians in motion, flickering torchlight",
    "evidence_citation": "曾侯乙编钟用于宫廷礼乐，体现“钟鸣鼎食”的礼乐制度。"
  }
]
```

### 2. Ours（知识增强 RAG）
```json
[
  {
    "shot_id": 1,
    "scene_zh": "广角缓推展现曾侯乙编钟通长7.48米的三层曲尺形宏伟钟架、65件青铜编钟与承托的青铜武士立柱。",
    "prompt_en": "Slow sweeping wide shot gliding across the monumental three-tier L-shaped bronze bell rack of Marquis Yi of Zeng, 7.48 meters long and 2.73 meters tall, holding 65 graduated almond-shaped bronze bells in eight groups, supported by six sword-bearing bronze warrior pillars, dark bronze patina with gold-inlaid inscriptions, black-and-vermilion painted dragon motifs on wooden beams, in a dimly lit Warring States palace hall.",
    "motion_en": "slow sweeping wide shot gliding across the monumental three-tier L-shaped bronze bell rack",
    "evidence_citation": [
      "warring_states_zenghouyi_bells__narrative_cues",
      "warring_states_zenghouyi_bells__bells_p1",
      "warring_states_zenghouyi_bells__visual_spec"
    ]
  },
  {
    "shot_id": 2,
    "scene_zh": "特写钟体错金乐律铭文与漆木黑红龙纹横梁，体现战国青铜礼器工艺。",
    "prompt_en": "Close-up of the bronze bell surface with gold-inlaid seal script inscriptions and the lacquered wooden beam with black-and-vermilion painted dragon motifs, highlighting the intricate craftsmanship of Warring States bronze ritual vessels, soft candlelight reflecting on the dark patina.",
    "motion_en": "slow pan and zoom across the inscriptions and painted beams",
    "evidence_citation": [
      "warring_states_zenghouyi_bells__bells_p2",
      "warring_states_zenghouyi_bells__visual_spec"
    ]
  },
  {
    "shot_id": 3,
    "scene_zh": "战国曾国礼乐大殿烛光之中，5位身着深衣的乐师分立钟架两侧协同起奏，近景呈现T形木槌轻击中层编钟正鼓与侧鼓部位、长撞木沉稳撞击下层巨型甬钟，声波般的金色微尘随钟体震颤泛起。",
    "prompt_en": "In a candlelit Warring States palace hall, five musicians in dark robes stand on both sides of the bell rack, striking mid-tier bells with T-shaped wooden mallets and pushing long wooden poles against lower giant bells in solemn rhythm, golden dust particles vibrating with the sound waves, close-up on the striking action.",
    "motion_en": "musicians strike mid-tier bells with wooden mallets and push long wooden poles against lower giant bells in solemn rhythm, camera moves from mid-tier to lower tier",
    "evidence_citation": [
      "warring_states_zenghouyi_bells__narrative_cues",
      "warring_states_zenghouyi_bells__bells_p2"
    ]
  }
]
```

## 三、知识库核验基准（Ground Truth 禁忌与史料）

- **视觉禁忌**：
  - 禁止生成为单排几个小铜铃（必须呈现三层宏大曲尺形编钟架规模）
  - 禁止将合瓦形编钟生成为现代圆口教堂大钟
  - 禁止丢失彩绘漆木横梁或青铜武士立柱特征
- **时代穿帮警示**：
  - 禁止出现汉唐以后的胡乐器（如琵琶、二胡）与唐宋服饰
  - 禁止演奏者单人用金属铁锤乱敲（史实为木槌敲击上中层、长木棒撞击下层，且正鼓与侧鼓分音）
