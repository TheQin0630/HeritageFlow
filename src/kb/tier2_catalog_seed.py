#!/usr/bin/env python3
"""Curated 48-artifact Tier-2 expansion seed catalog (total 12 + 48 = 60 Silver/Gold artifacts).

Design principles:
1. Balanced across all major Chinese dynasties (Neolithic -> Qing) and 8 canonical categories.
2. Intentionally includes hard-negative clusters (e.g., Hejiacun Tang gold/silver wares, Song Five Kilns,
   Yuan blue-and-white vs underglaze-red porcelain) to stress-test hybrid RAG disambiguation and visual guards.
3. Strictly excludes the 8 holdout artifacts in data/eval/out_of_kb_queries.json to preserve OOK evaluation integrity.
"""

from __future__ import annotations

TIER2_CANDIDATES_48: list[dict] = [
    # ==================== 陶瓷器 (12件：补齐最大品类 + 釉色/窑口易混淆簇) ====================
    {
        "artifact_id": "northern_song_ru_celadon_zun",
        "name_zh": "汝窑天青釉弦纹樽",
        "dynasty": "北宋",
        "category": "陶瓷器",
        "collection_museum": "故宫博物院",
        "kb_tier": "silver",
        "source_title": "故宫博物院数字文物库：汝窑天青釉弦纹樽",
        "source_institution": "故宫博物院",
        "source_url": "https://digicol.dpm.org.cn/",
        "source_text": (
            "北宋汝窑天青釉弦纹樽，现藏故宫博物院，高12.9厘米，口径18厘米，底径17.8厘米。"
            "仿汉代青铜樽形制，直口，直壁深腹，平底，下承三云头形矮足。外壁口沿、腹部及近足处共饰七道凸起弦纹。"
            "通体施淡天青色釉，釉面温润如玉，布满细密开片，外底有五个细小芝麻状支钉痕，露香灰色胎。"
            "汝窑位列宋代五大名窑之首，烧造时间极短，传世品不足百件，传世弦纹樽仅见故宫博物院与大维德基金会所藏。"
        ),
    },
    {
        "artifact_id": "southern_song_guan_celadon_vase",
        "name_zh": "南宋官窑青釉弦纹瓶",
        "dynasty": "南宋",
        "category": "陶瓷器",
        "collection_museum": "故宫博物院",
        "kb_tier": "silver",
        "source_title": "故宫博物院数字文物库：南宋官窑青釉弦纹瓶",
        "source_institution": "故宫博物院",
        "source_url": "https://digicol.dpm.org.cn/",
        "source_text": (
            "南宋官窑青釉弦纹瓶，现藏故宫博物院，高33.6厘米，口径9.9厘米，足径14.2厘米。"
            "仿汉代青铜壶造型，盘口，长颈，溜肩，垂鼓腹，高圈足外撇，足墙两侧各开一长方形镂孔用于穿系。"
            "颈部至腹部饰多道凸起弦纹。通体施粉青色厚釉，釉层肥润失透，满布自然冰裂开片，口沿与足端呈‘紫口铁足’特征。"
            "体现南宋皇室南渡临安后因铜料匮乏以瓷代铜行礼祭的礼制背景。"
        ),
    },
    {
        "artifact_id": "song_ge_celadon_tubular_ear_vase",
        "name_zh": "哥窑青釉贯耳瓶",
        "dynasty": "宋代",
        "category": "陶瓷器",
        "collection_museum": "故宫博物院",
        "kb_tier": "silver",
        "source_title": "故宫博物院数字文物库：哥窑青釉贯耳瓶",
        "source_institution": "故宫博物院",
        "source_url": "https://digicol.dpm.org.cn/",
        "source_text": (
            "宋代哥窑青釉贯耳瓶，现藏故宫博物院，仿古代投壶与青铜贯耳壶形制，直口，长颈两侧置对称圆管状贯耳，扁圆腹，圈足外撇。"
            "通体施米黄偏灰青色失透厚釉，釉面布满标志性的‘金丝铁线’双色开片——大纹呈黑褐色铁线，小纹呈浅黄色金丝。"
            "足端无釉露深黑褐色铁足。哥窑与汝、官、定、钧并称宋代五大名窑，以自然纹片审美著称。"
        ),
    },
    {
        "artifact_id": "northern_song_ding_boy_pillow",
        "name_zh": "定窑白釉孩儿枕",
        "dynasty": "北宋",
        "category": "陶瓷器",
        "collection_museum": "故宫博物院",
        "kb_tier": "silver",
        "source_title": "故宫博物院数字文物库：定窑白釉孩儿枕",
        "source_institution": "故宫博物院",
        "source_url": "https://digicol.dpm.org.cn/",
        "source_text": (
            "北宋定窑白釉孩儿枕，现藏故宫博物院，高18.3厘米，长30厘米，宽11.8厘米。"
            "以模印与手工雕塑结合制成伏卧榻上的男童形象：男童双臂交叠垫于颊下，头微右偏，神态天真恬静，身着长袍与印花坎肩，下穿长裤，双足交叉上翘，背部平缓微凹作为枕面。"
            "通体施温润牙白色釉，釉层薄而均匀，榻座底面有通风小孔。为宋代河北曲阳定窑白瓷雕塑艺术巅峰之作。"
        ),
    },
    {
        "artifact_id": "song_jun_rose_purple_flowerpot",
        "name_zh": "钧窑玫瑰紫釉菱花式花盆",
        "dynasty": "北宋",
        "category": "陶瓷器",
        "collection_museum": "故宫博物院",
        "kb_tier": "silver",
        "source_title": "故宫博物院数字文物库：钧窑玫瑰紫釉菱花式花盆",
        "source_institution": "故宫博物院",
        "source_url": "https://digicol.dpm.org.cn/",
        "source_text": (
            "北宋钧窑玫瑰紫釉菱花式花盆，现藏故宫博物院，花口呈六瓣菱花形，折沿，深腹下敛，下承三如意云头足，底有五个渗水圆孔并刻‘七’字编号款。"
            "外壁施绚丽窑变玫瑰紫与海棠红釉，内壁呈天青与月白色，釉面可见如蚯蚓走泥般的流动纹路，体现铜红高温还原窑变工艺。"
            "宫廷陈设钧瓷编号由一至十代表尺寸递减，专为北宋皇家园林与宫殿案头陈设烧造。"
        ),
    },
    {
        "artifact_id": "tang_mise_octagonal_bottle",
        "name_zh": "唐越窑秘色瓷八棱净水瓶",
        "dynasty": "唐代",
        "category": "陶瓷器",
        "collection_museum": "法门寺博物馆",
        "kb_tier": "silver",
        "source_title": "法门寺唐代地宫出土秘色瓷档案",
        "source_institution": "法门寺博物馆",
        "source_url": "https://www.famensi.com/",
        "source_text": (
            "唐代越窑秘色瓷八棱净水瓶，1987年陕西扶风法门寺唐代地宫出土，现藏法门寺博物馆，高21.5厘米。"
            "直口，细长颈呈八棱柱形，圆肩，深腹，圈足。通体施青绿色秘色釉，釉质晶莹滋润，如冰似玉，无明显纹饰却光洁如水。"
            "法门寺地宫同时出土《衣物账》碑文，首次以实证确认唐代文献中‘秘色瓷’真容，系皇室供奉佛指舍利的最高等级越窑青瓷。"
        ),
    },
    {
        "artifact_id": "yuan_blue_white_guiguzi_jar",
        "name_zh": "元青花鬼谷子下山图罐",
        "dynasty": "元代",
        "category": "陶瓷器",
        "collection_museum": "私人收藏（学术标准器）",
        "kb_tier": "silver",
        "source_title": "景德镇元代青花人物故事瓷研究档案",
        "source_institution": "中国陶瓷学会 / 景德镇御窑博物院学术资料",
        "source_url": "https://www.chnmuseum.cn/",
        "source_text": (
            "元代青花鬼谷子下山图罐，高27.5厘米，口径21厘米，腹径33厘米，景德镇窑烧造。"
            "直口短颈，丰肩圆腹，下腹内收，平砂底无釉。采用进口苏麻离青料绘釉下青花，发色浓艳翠蓝并带铁锈斑晕散。"
            "腹部主体绘战国纵横家鬼谷子坐于一虎一豹所拉二轮木车上，在武将苏代护送下出山营救孙膑的历史故事，肩部饰缠枝牡丹，胫部饰仰莲瓣纹。"
            "为元代青花人物故事叙事瓷器的巅峰代表。"
        ),
    },
    {
        "artifact_id": "yuan_underglaze_red_yuhuchun_vase",
        "name_zh": "元釉里红缠枝牡丹纹玉壶春瓶",
        "dynasty": "元代",
        "category": "陶瓷器",
        "collection_museum": "故宫博物院",
        "kb_tier": "silver",
        "source_title": "故宫博物院数字文物库：釉里红缠枝牡丹纹玉壶春瓶",
        "source_institution": "故宫博物院",
        "source_url": "https://digicol.dpm.org.cn/",
        "source_text": (
            "元代釉里红缠枝牡丹纹玉壶春瓶，现藏故宫博物院，撇口，细颈，溜肩，垂鼓腹，圈足。"
            "景德镇窑以氧化铜为着色剂在瓷胎上绘画后罩透明釉高温还原烧成，通体白地红花，绝非蓝白青花。"
            "颈部绘蕉叶纹与回纹，腹部主体绘缠枝牡丹花叶，红彩沉着柔和微有晕散。釉里红烧成温度区间极窄，成品率极低，是元代景德镇独创的高温釉下红彩名品。"
        ),
    },
    {
        "artifact_id": "ming_yongle_sweet_white_ewer",
        "name_zh": "明永乐甜白釉僧帽壶",
        "dynasty": "明代",
        "category": "陶瓷器",
        "collection_museum": "故宫博物院",
        "kb_tier": "silver",
        "source_title": "故宫博物院数字文物库：永乐甜白釉僧帽壶",
        "source_institution": "故宫博物院",
        "source_url": "https://digicol.dpm.org.cn/",
        "source_text": (
            "明永乐景德镇御窑甜白釉僧帽壶，现藏故宫博物院，高19.2厘米。"
            "壶口边缘呈三阶渐高状形似藏传佛教僧帽，长鸭嘴形直流，扁带状曲柄，丰肩鼓腹，圈足，附覆莲形宝珠钮盖。"
            "通体施永乐朝独创的‘甜白釉’，胎体洁白轻薄，迎光可隐见胎内暗刻藏文吉祥经句与莲瓣纹，釉色如凝脂白糖温润洁净。"
            "反映明永乐皇帝与西藏宗教文化密切往来的宫廷赏赐礼俗。"
        ),
    },
    {
        "artifact_id": "ming_chenghua_doucai_chicken_cup",
        "name_zh": "明成化斗彩鸡缸杯",
        "dynasty": "明代",
        "category": "陶瓷器",
        "collection_museum": "故宫博物院",
        "kb_tier": "silver",
        "source_title": "故宫博物院数字文物库：成化斗彩鸡缸杯",
        "source_institution": "故宫博物院",
        "source_url": "https://digicol.dpm.org.cn/",
        "source_text": (
            "明成化景德镇御窑斗彩鸡缸杯，现藏故宫博物院，高4厘米，口径8.3厘米，形似浅腹小缸，撇口卧足。"
            "先以釉下青花淡描轮廓线入窑高温烧制，再填施红、黄、绿、赭等釉上彩低温复烧，形成‘釉下青花与釉上五彩争奇斗艳’的斗彩工艺。"
            "外壁绘两组庭院湖石、牡丹、兰草与公鸡、母鸡带领雏鸡觅食的天伦之乐画面，底书青花双方框‘大明成化年制’六字楷书款。"
        ),
    },
    {
        "artifact_id": "qing_yongzheng_fencai_peach_vase",
        "name_zh": "清雍正粉彩蝠桃纹橄榄瓶",
        "dynasty": "清代",
        "category": "陶瓷器",
        "collection_museum": "上海博物馆",
        "kb_tier": "silver",
        "source_title": "上海博物馆馆藏档案：清景德镇窑粉彩蝠桃纹橄榄瓶",
        "source_institution": "上海博物馆",
        "source_url": "https://www.shanghaimuseum.net/",
        "source_text": (
            "清雍正粉彩蝠桃纹橄榄瓶，现藏上海博物馆，高39.5厘米，口径10厘米，足径11.9厘米。"
            "器身修长俊秀如橄榄，撇口，短颈，溜肩，弧腹渐收，圈足，底署青花‘大清雍正年制’六字双行楷书款。"
            "外壁以玻璃白打底渲染粉彩，绘苍劲桃枝自瓶腹蜿蜒至颈部，结八颗由绿转粉红的饱满寿桃，桃花盛开，两只珊瑚红蝙蝠飞舞其间，寓意‘福寿双全’。"
            "代表清代雍正御窑粉彩设色柔和淡雅的最高水平。"
        ),
    },
    {
        "artifact_id": "qing_qianlong_variegated_glaze_vase",
        "name_zh": "清乾隆各种釉彩大瓶",
        "dynasty": "清代",
        "category": "陶瓷器",
        "collection_museum": "故宫博物院",
        "kb_tier": "silver",
        "source_title": "故宫博物院数字文物库：乾隆各种釉彩大瓶（瓷母）",
        "source_institution": "故宫博物院",
        "source_url": "https://digicol.dpm.org.cn/",
        "source_text": (
            "清乾隆各种釉彩大瓶，俗称‘瓷母’，现藏故宫博物院，高86.4厘米，口径27.4厘米，足径33厘米。"
            "洗口长颈，颈部置对称鎏金镂空夔凤耳，圆腹圈足。自上而下分层集萃宋至清历代名釉与彩绘工艺达17种，涵盖仿汝、官、哥、钧、青花、斗彩、粉彩、珐琅彩、窑变釉、酱釉描金等。"
            "腹部主体开光绘吉庆有余、三阳开泰等祥瑞画面。体现清代乾隆盛世景德镇督陶官唐英统筹下的制瓷工艺集大成。"
        ),
    },
    # ==================== 玉器 (6件：补齐中华玉文化脉络) ====================
    {
        "artifact_id": "neolithic_liangzhu_jade_cong_king",
        "name_zh": "良渚文化神人兽面纹玉琮王",
        "dynasty": "新石器时代",
        "category": "玉器",
        "collection_museum": "浙江省博物馆",
        "kb_tier": "silver",
        "source_title": "浙江省博物馆馆藏档案：反山12号墓玉琮王",
        "source_institution": "浙江省博物馆",
        "source_url": "https://www.zhejiangmuseum.com/",
        "source_text": (
            "新石器时代良渚文化玉琮王，1986年浙江余杭反山12号墓出土，现藏浙江省博物馆，高8.8厘米，射径17.1-17.6厘米，重约6.5公斤，为已知良渚玉琮中体量最重者。"
            "器型外方内圆，象征古人‘天圆地方’宇宙观。四面直槽与四角微雕完整的良渚‘神人兽面纹’（头戴羽冠的神人与重圈大眼兽面结合）及神鸟纹，阴刻线细如发丝，1毫米内可刻数条。"
            "既是良渚古国最高神权与王权礼器，也是中国五千年文明史实证代表。"
        ),
    },
    {
        "artifact_id": "neolithic_hongshan_jade_dragon",
        "name_zh": "红山文化碧玉C形龙",
        "dynasty": "新石器时代",
        "category": "玉器",
        "collection_museum": "中国国家博物馆",
        "kb_tier": "silver",
        "source_title": "中国国家博物馆馆藏档案：红山文化玉龙",
        "source_institution": "中国国家博物馆",
        "source_url": "https://www.chnmuseum.cn/",
        "source_text": (
            "新石器时代红山文化碧玉C形龙，1971年内蒙古翁牛特旗三星他拉村出土，现藏中国国家博物馆，高26厘米，通体由一整块墨绿色岫岩玉圆雕抛光而成。"
            "龙体蜷曲如英文字母C形，吻部前伸略微上翘，梭形双目微凸，无角无足无鳞，颈背有一条飘逸长鬣向后上方卷起，背部中央钻有一小圆孔用于穿绳悬挂。"
            "被誉为‘中华第一龙’，反映距今约五千至六千年前北方红山先民的图腾崇拜与祈雨祭祀。"
        ),
    },
    {
        "artifact_id": "western_han_liu_sheng_jade_suit",
        "name_zh": "西汉刘胜金缕玉衣",
        "dynasty": "西汉",
        "category": "玉器",
        "collection_museum": "河北博物院",
        "kb_tier": "silver",
        "source_title": "河北博物院馆藏档案：满城汉墓刘胜金缕玉衣",
        "source_institution": "河北博物院",
        "source_url": "https://www.hebeimuseum.org.cn/",
        "source_text": (
            "西汉中山靖王刘胜金缕玉衣，1968年河北满城陵山一号汉墓出土，现藏河北博物院，全长1.88米。"
            "按人体结构分为头罩、上衣、袖筒、手套、裤筒和鞋六大部分，共用2498片经过精细抛光打孔的青白玉与碧玉片，以约1100克纯金丝编缀而成。"
            "这是中国考古首次发现保存完整的西汉诸侯王最高规格敛服，体现汉代‘以玉敛尸可使肉身不朽’的升仙丧葬观念。"
        ),
    },
    {
        "artifact_id": "western_han_empress_jade_seal",
        "name_zh": "西汉皇后之玺玉印",
        "dynasty": "西汉",
        "category": "玉器",
        "collection_museum": "陕西历史博物馆",
        "kb_tier": "silver",
        "source_title": "陕西历史博物馆馆藏档案：皇后之玺",
        "source_institution": "陕西历史博物馆",
        "source_url": "https://www.sxhm.com/",
        "source_text": (
            "西汉‘皇后之玺’玉印，1968年陕西咸阳韩家湾狼家沟出土（毗邻汉高祖刘邦与吕后合葬的长陵），现藏陕西历史博物馆，高2厘米，边长2.8厘米，重33克。"
            "选用上等新疆和田羊脂白玉雕琢，印台呈正方形，印钮高浮雕一只匍匐回首、肌肉劲健的螭虎，印面阴刻小篆‘皇后之玺’四字，笔法端庄刚劲。"
            "为迄今发现唯一一枚西汉皇后玉玺，学界多考证为汉高祖皇后吕雉之印。"
        ),
    },
    {
        "artifact_id": "tang_agate_beast_head_rhyton",
        "name_zh": "唐镶金兽首玛瑙杯",
        "dynasty": "唐代",
        "category": "玉器",
        "collection_museum": "陕西历史博物馆",
        "kb_tier": "silver",
        "source_title": "陕西历史博物馆馆藏档案：镶金兽首玛瑙杯（何家村窖藏）",
        "source_institution": "陕西历史博物馆",
        "source_url": "https://www.sxhm.com/",
        "source_text": (
            "唐代镶金兽首玛瑙杯，1970年西安南郊何家村唐代窖藏出土，现藏陕西历史博物馆，高6.5厘米，长15.6厘米，口径5.9厘米，首批禁止出境展览文物。"
            "选用罕见红白缠丝缟玛瑙俏色圆雕为角状来通杯（Rhyton），杯口宽大微斜，底部雕作羚羊角牛首形神兽，双耳高耸，嘴部镶嵌可拆卸纯金兽嘴塞，拔塞后酒液可从兽口流出。"
            "融合中亚粟特、波斯萨珊来通杯形制与盛唐宫廷酒文化，是丝绸之路中西交流的绝世珍品。"
        ),
    },
    {
        "artifact_id": "qing_dayu_flood_control_jade_mountain",
        "name_zh": "清大禹治水图玉山",
        "dynasty": "清代",
        "category": "玉器",
        "collection_museum": "故宫博物院",
        "kb_tier": "silver",
        "source_title": "故宫博物院数字文物库：青玉大禹治水图山子",
        "source_institution": "故宫博物院",
        "source_url": "https://digicol.dpm.org.cn/",
        "source_text": (
            "清乾隆青玉大禹治水图玉山，现藏故宫博物院，高224厘米，宽96厘米，重达5350公斤，是中国古代体量最大的整玉山子雕刻。"
            "原石产自新疆和田密勒塔山，历时三年运抵北京，由清宫画师按宋代《大禹治水图》画样定稿，再发往扬州玉工耗时六年精雕而成。"
            "山体随形雕琢崇山峻岭、瀑布飞泉、苍松古木及数十位开山凿石、疏导洪水的工匠与指挥治水的大禹，背面刻乾隆御题诗与‘五福五代堂古稀天子宝’印文。"
        ),
    },
    # ==================== 金银器 (6件：含何家村唐代金银器易混淆簇) ====================
    {
        "artifact_id": "tang_gold_mandarin_duck_lotus_bowl",
        "name_zh": "唐鸳鸯莲瓣纹金碗",
        "dynasty": "唐代",
        "category": "金银器",
        "collection_museum": "陕西历史博物馆",
        "kb_tier": "silver",
        "source_title": "陕西历史博物馆馆藏档案：鸳鸯莲瓣纹金碗（何家村窖藏）",
        "source_institution": "陕西历史博物馆",
        "source_url": "https://www.sxhm.com/",
        "source_text": (
            "唐代鸳鸯莲瓣纹金碗，1970年西安何家村窖藏出土（共两件），现藏陕西历史博物馆，高5.5厘米，口径13.7厘米，重392克。"
            "纯金锤揲成型，敞口，深弧腹，喇叭形圈足。外壁锤出上下两层共二十枚饱满仰莲瓣，上层莲瓣内錾刻珍禽异兽（鸳鸯、鸿雁、狐狸、立鹿等），下层饰忍冬云草纹，内壁鱼子纹地衬托宝相花，底内刻‘九两半’墨书重量。"
            "与同窖藏纯银局部鎏金的舞马衔杯纹银壶不同，此碗通体纯金锻造、富丽堂皇。"
        ),
    },
    {
        "artifact_id": "tang_gilt_silver_parrot_jar",
        "name_zh": "唐鎏金鹦鹉纹提梁银罐",
        "dynasty": "唐代",
        "category": "金银器",
        "collection_museum": "陕西历史博物馆",
        "kb_tier": "silver",
        "source_title": "陕西历史博物馆馆藏档案：鎏金鹦鹉纹提梁银罐（何家村窖藏）",
        "source_institution": "陕西历史博物馆",
        "source_url": "https://www.sxhm.com/",
        "source_text": (
            "唐代鎏金鹦鹉纹提梁银罐，1970年西安何家村窖藏出土，现藏陕西历史博物馆，通高24.2厘米，口径12.4厘米，重1789克，为目前出土体量最大的唐代银罐。"
            "宽沿直口，丰肩圆鼓腹，平底圈足，肩部双耳连弓形提梁，覆盆式盒盖。纯银胎体，局部鎏金，罐腹两侧正中各錾刻一只展翅回首的鎏金鹦鹉，周身环绕繁密折枝团花与鱼子纹。"
            "与同窖藏扁圆形皮囊壶造型的舞马衔杯纹银壶形成同材质、不同器型与纹饰的典型对照。"
        ),
    },
    {
        "artifact_id": "tang_silver_grape_sachet",
        "name_zh": "唐葡萄花鸟纹银香囊",
        "dynasty": "唐代",
        "category": "金银器",
        "collection_museum": "陕西历史博物馆",
        "kb_tier": "silver",
        "source_title": "陕西历史博物馆馆藏档案：葡萄花鸟纹银香囊（何家村窖藏）",
        "source_institution": "陕西历史博物馆",
        "source_url": "https://www.sxhm.com/",
        "source_text": (
            "唐代葡萄花鸟纹银香囊，1970年西安何家村窖藏出土，现藏陕西历史博物馆，外径4.6厘米，链长7.5厘米，重54.7克。"
            "银质空心圆球体由上下两半球铰链扣合，外壁镂空錾刻缠枝葡萄与飞鸟纹并局部鎏金，便于香气逸出。"
            "最精妙之处在于球内藏有两层相互垂直的同心持平机环与最内层焚香金盂，运用陀螺仪等距平衡原理，无论香囊如何翻转晃动，香盂始终保持水平不倾洒香灰。"
            "《旧唐书》载杨贵妃马嵬驿遇难后衣襟仍存锦香囊，此器即为盛唐贵族随身佩香实证。"
        ),
    },
    {
        "artifact_id": "tang_gilt_bronze_walking_dragon",
        "name_zh": "唐鎏金铁芯铜龙",
        "dynasty": "唐代",
        "category": "金银器",
        "collection_museum": "陕西历史博物馆",
        "kb_tier": "silver",
        "source_title": "陕西历史博物馆馆藏档案：鎏金铁芯铜龙",
        "source_institution": "陕西历史博物馆",
        "source_url": "https://www.sxhm.com/",
        "source_text": (
            "唐代鎏金铁芯铜龙，1975年西安南郊草场坡出土，现藏陕西历史博物馆，高34厘米，重2.8公斤。"
            "内部铸铁芯，外包铜铸并通体鎏金。龙体呈S形昂首疾走姿态，张口吐舌，双角后伸，细颈长尾，背生火焰状锯齿背脊，三趾长爪蹬地蓄势腾飞，充满盛唐雄浑矫健气象。"
            "与宋明清盘绕富态龙形截然不同，唐代走龙瘦劲有力，常用于道教投龙简祈福仪轨。"
        ),
    },
    {
        "artifact_id": "western_han_inlaid_bronze_rhinoceros_zun",
        "name_zh": "西汉错金银云纹铜犀尊",
        "dynasty": "西汉",
        "category": "金银器",
        "collection_museum": "中国国家博物馆",
        "kb_tier": "silver",
        "source_title": "中国国家博物馆馆藏档案：错金银云纹铜犀尊",
        "source_institution": "中国国家博物馆",
        "source_url": "https://www.chnmuseum.cn/",
        "source_text": (
            "西汉错金银云纹铜犀尊，1963年陕西兴平豆马村出土，现藏中国国家博物馆，高34.1厘米，长58.1厘米，重13.3公斤。"
            "写实塑造成一头昂首伫立的双角苏门答腊犀牛形象，体态雄健厚重，双眼镶嵌黑色料珠，嘴右侧伸出短流用于倒酒，背部开椭圆活盖可盛酒。"
            "通体以极精细的金丝与银丝错嵌流云纹，金银交辉与青铜深色肌理形成极强质感对比，证明西汉时期中原工匠对犀牛解剖形态有直接观察。"
        ),
    },
    {
        "artifact_id": "shang_jinsha_sun_birds_gold_foil",
        "name_zh": "商周太阳神鸟金饰",
        "dynasty": "商代",
        "category": "金银器",
        "collection_museum": "成都金沙遗址博物馆",
        "kb_tier": "silver",
        "source_title": "成都金沙遗址博物馆馆藏档案：太阳神鸟金饰",
        "source_institution": "成都金沙遗址博物馆",
        "source_url": "https://www.jinshasitemuseum.com/",
        "source_text": (
            "商周时期太阳神鸟金饰，2001年四川成都金沙遗址出土，现藏成都金沙遗址博物馆，外径12.5厘米，内径5.29厘米，厚仅0.02厘米，重20克，含金量高达94.2%。"
            "采用锤揲、剪切、镂空工艺制成极薄圆形金箔：内层镂空顺时针旋转的十二道弧形太阳光芒，外层四只首尾相接、逆时针展翅飞翔的神鸟环绕太阳。"
            "表达古蜀先民‘金乌负日’太阳崇拜，现已被国家文物局确立为中国文化遗产标志。"
        ),
    },
    # ==================== 青铜器 (7件：商周春秋战国礼器/铭文/兵器，避开后母戊鼎/四羊方尊/吴王夫差矛) ====================
    {
        "artifact_id": "western_zhou_dayu_ding",
        "name_zh": "西周大盂鼎",
        "dynasty": "西周",
        "category": "青铜器",
        "collection_museum": "中国国家博物馆",
        "kb_tier": "silver",
        "source_title": "中国国家博物馆馆藏档案：大盂鼎",
        "source_institution": "中国国家博物馆",
        "source_url": "https://www.chnmuseum.cn/",
        "source_text": (
            "西周康王时期大盂鼎，清道光年间陕西岐山礼村出土，现藏中国国家博物馆，高101.9厘米，口径77.8厘米，重153.5公斤，为西周青铜圆鼎巨制。"
            "立耳，折沿，深鼓腹，三柱足上粗下细。颈部饰雷纹衬底的饕餮纹，足上部饰浮雕兽面纹，造型庄重威严。"
            "腹内壁铸19行291字长篇金文，记载周康王二十三年策命贵族盂、总结商亡于酗酒而周兴于敬德的训诫，并赐予车马、邦司与人鬲，是研究西周分封制与礼乐思想的核心史料。"
        ),
    },
    {
        "artifact_id": "western_zhou_maogong_ding",
        "name_zh": "西周毛公鼎",
        "dynasty": "西周",
        "category": "青铜器",
        "collection_museum": "台北故宫博物院",
        "kb_tier": "silver",
        "source_title": "西周晚期毛公鼎铭文与器型研究档案",
        "source_institution": "台北故宫博物院 / 中国社科院考古所学术资料",
        "source_url": "https://www.npm.gov.tw/",
        "source_text": (
            "西周晚期宣王时期毛公鼎，清道光年间陕西岐山出土，通高53.8厘米，口径47.9厘米，重34.7公斤。"
            "半球形深腹，宽厚立耳，三蹄形足，口沿下仅饰一道简朴重环纹与弦纹，体现西周晚期质朴典雅风尚。"
            "内壁铸32行497字（一说499字）金文，为迄今出土青铜器中铭文最长者，完整记录周宣王恳切册命叔父毛公音辅佐中兴王朝的政令与赏赐，堪称‘抵得上一篇《尚书》’。"
        ),
    },
    {
        "artifact_id": "western_zhou_he_zun",
        "name_zh": "西周何尊",
        "dynasty": "西周",
        "category": "青铜器",
        "collection_museum": "宝鸡青铜器博物院",
        "kb_tier": "silver",
        "source_title": "宝鸡青铜器博物院馆藏档案：何尊（首批禁止出境展览文物）",
        "source_institution": "宝鸡青铜器博物院",
        "source_url": "https://www.bjqtbwy.com/",
        "source_text": (
            "西周早期成王时期何尊，1963年陕西宝鸡贾村出土，现藏宝鸡青铜器博物院，高38.8厘米，口径28.8厘米，重14.6公斤。"
            "圆口方腹，高圈足，通体设四道高耸镂空扉棱，腹部高浮雕双角卷曲的大型饕餮兽面纹，颈部饰蕉叶纹与蛇纹，气势雄奇。"
            "内底铸12行122字铭文，记载周成王营建东都成周洛邑并追述周武王克商后宣告‘余其宅兹中国，自之乂民’，这是‘中国’二字作为词组在中华传世与出土文献中的最早实物见证。"
        ),
    },
    {
        "artifact_id": "western_zhou_li_gui",
        "name_zh": "西周利簋",
        "dynasty": "西周",
        "category": "青铜器",
        "collection_museum": "中国国家博物馆",
        "kb_tier": "silver",
        "source_title": "中国国家博物馆馆藏档案：利簋（武王征商簋）",
        "source_institution": "中国国家博物馆",
        "source_url": "https://www.chnmuseum.cn/",
        "source_text": (
            "西周武王时期利簋，1976年陕西临潼零口出土，现藏中国国家博物馆，高28厘米，口径22厘米，重7.95公斤，首批禁止出境展览文物。"
            "侈口鼓腹，双兽首耳垂珥，圈足下接方座（方座簋早期标准器），腹与方座满饰云雷纹地饕餮兽面纹。"
            "器内底铸4行33字金文：‘武王征商，唯甲子朝，岁鼎，克昏夙有商……’，确凿印证《尚书·牧誓》记载的公元前1046年牧野之战甲子日清晨岁星当空克商的史实。"
        ),
    },
    {
        "artifact_id": "shang_yachang_ox_zun",
        "name_zh": "商亚长牛尊",
        "dynasty": "商代",
        "category": "青铜器",
        "collection_museum": "殷墟博物馆",
        "kb_tier": "silver",
        "source_title": "中国社科院考古所安阳工作队：殷墟花园庄东地M54亚长牛尊",
        "source_institution": "殷墟博物馆 / 中国社科院考古研究所",
        "source_url": "https://www.ayyx.com/",
        "source_text": (
            "商代晚期亚长牛尊，2000年河南安阳殷墟花园庄东地M54墓出土，现藏殷墟博物馆，高22.5厘米，长40厘米，重7.1公斤，系殷墟唯一发现的写实水牛形青铜酒尊。"
            "整体作体态肥硕的圣水牛站立状，双角向后弯曲，四蹄稳健，背开椭圆形活盖，盖钮亦作立牛形。周身精铸虎、龙、鸟、鱼、夔纹等二十余种动物纹饰，腹内及盖内铸‘亚长’族徽铭文。"
            "墓主‘亚长’为商王武丁时期身经百战的武将，与同为武丁时期女将的妇好鸮尊互为商代动物形酒尊双璧。"
        ),
    },
    {
        "artifact_id": "warring_states_zenghouyi_zun_pan",
        "name_zh": "战国曾侯乙尊盘",
        "dynasty": "战国",
        "category": "青铜器",
        "collection_museum": "湖北省博物馆",
        "kb_tier": "silver",
        "source_title": "湖北省博物馆馆藏档案：曾侯乙尊盘（首批禁止出境展览文物）",
        "source_institution": "湖北省博物馆",
        "source_url": "https://www.hbww.org.cn/",
        "source_text": (
            "战国早期曾侯乙尊盘，1978年湖北随州擂鼓墩曾侯乙墓出土，现藏湖北省博物馆，由尊（高30.1厘米）与盘（高23.5厘米、口径58厘米）两件礼器套合而成，重约30公斤。"
            "采用失蜡法与分铸焊接结合工艺铸造，尊口沿与盘沿遍布层层叠叠、玲珑剔透的多层镂空蟠螭纹附饰，全器共铸有数十条立体蟠龙与镂空铜梗，细如蛛网却互不粘连。"
            "代表中国先秦青铜失蜡法铸造技艺的巅峰，令现代工业精密铸造亦叹为观止。"
        ),
    },
    {
        "artifact_id": "warring_states_qin_du_tiger_tally",
        "name_zh": "战国秦杜虎符",
        "dynasty": "战国",
        "category": "青铜器",
        "collection_museum": "陕西历史博物馆",
        "kb_tier": "silver",
        "source_title": "陕西历史博物馆馆藏档案：战国杜虎符",
        "source_institution": "陕西历史博物馆",
        "source_url": "https://www.sxhm.com/",
        "source_text": (
            "战国秦惠文王时期杜虎符，1973年西安南郊北沈家桥村出土，现藏陕西历史博物馆，长9.5厘米，高4.4厘米，厚0.7厘米，现存左半符。"
            "青铜铸造作昂首疾走猛虎形，虎尾卷曲，背面中空有槽与榫卯可与右半符严丝合缝勘合。"
            "虎身错金小篆铭文9行40字：‘兵甲之符，右在君，左在杜。凡兴士被甲，用兵五十人以上，必会君符，乃敢行之。燔燧之事，虽毋会符，行殹。’"
            "完整展现战国秦国严密的兵权调遣与烽火应急军制。"
        ),
    },
    # ==================== 书画法帖 (7件：补齐东晋-唐-五代-元绘画长卷，避开清明上河图) ====================
    {
        "artifact_id": "eastern_jin_nymph_of_luo_river",
        "name_zh": "东晋顾恺之《洛神赋图》（宋摹本）",
        "dynasty": "魏晋南北朝",
        "category": "书画法帖",
        "collection_museum": "故宫博物院",
        "kb_tier": "silver",
        "source_title": "故宫博物院数字文物库：顾恺之洛神赋图卷（宋摹）",
        "source_institution": "故宫博物院",
        "source_url": "https://digicol.dpm.org.cn/",
        "source_text": (
            "东晋顾恺之《洛神赋图》宋代摹本，现藏故宫博物院，绢本设色长卷，纵27.1厘米，横572.8厘米。"
            "依据三国曹植名篇《洛神赋》创作，采用连续异时同图叙事构图：从曹植率随从驻马洛水之滨初遇洛神宓妃‘翩若惊鸿，婉若游龙’，到赠玉佩寄情、众神灵（文鱼、玉鸾、六龙云车）簇拥洛神升腾而去，再到曹植乘舟追寻怅然回首。"
            "人物线描如春蚕吐丝，山石树木保留‘人大于山、水不容泛’的六朝古拙风貌，是中国叙事长卷绘画开山之作。"
        ),
    },
    {
        "artifact_id": "eastern_jin_lanting_preface_feng",
        "name_zh": "东晋王羲之《兰亭集序》（神龙本）",
        "dynasty": "魏晋南北朝",
        "category": "书画法帖",
        "collection_museum": "故宫博物院",
        "kb_tier": "silver",
        "source_title": "故宫博物院数字文物库：冯承素摹兰亭序卷",
        "source_institution": "故宫博物院",
        "source_url": "https://digicol.dpm.org.cn/",
        "source_text": (
            "唐代冯承素双钩廓填摹东晋王羲之《兰亭集序》（因卷首钤唐中宗‘神龙’半印称‘神龙本’），现藏故宫博物院，纸本墨迹，纵24.5厘米，横69.9厘米，共28行324字。"
            "记录东晋永和九年（353年）三月初三上巳节，王羲之与谢安等41位名士雅集绍兴会稽山阴兰亭，曲水流觞、饮酒赋诗，抒发宇宙无穷而人生短暂的哲思。"
            "全篇行书潇洒飘逸、20个‘之’字无一雷同，被誉为‘天下第一行书’。"
        ),
    },
    {
        "artifact_id": "tang_yan_liben_sedan_chair",
        "name_zh": "唐阎立本《步辇图》",
        "dynasty": "唐代",
        "category": "书画法帖",
        "collection_museum": "故宫博物院",
        "kb_tier": "silver",
        "source_title": "故宫博物院数字文物库：阎立本步辇图卷",
        "source_institution": "故宫博物院",
        "source_url": "https://digicol.dpm.org.cn/",
        "source_text": (
            "唐代阎立本《步辇图》（宋摹本），现藏故宫博物院，绢本设色，纵38.5厘米，横129.6厘米。"
            "描绘贞观十五年（641年）吐蕃赞普松赞干布派大相禄东赞赴长安求婚、唐太宗李世民端坐宫女所抬步辇亲切接见的历史瞬间。"
            "右侧唐太宗身着便服神态威严安详，周围九名唐代宫女挽高髻、着襦裙抬辇执扇华盖；左侧鸿胪寺礼官（红袍）引见身着联珠花纹团锦窄袖袍的吐蕃使臣禄东赞与通译。"
            "是汉藏民族友好交往与文成公主入藏史实的珍贵图像实证。"
        ),
    },
    {
        "artifact_id": "tang_zhou_fang_court_ladies_flowers",
        "name_zh": "唐周昉《簪花仕女图》",
        "dynasty": "唐代",
        "category": "书画法帖",
        "collection_museum": "辽宁省博物馆",
        "kb_tier": "silver",
        "source_title": "辽宁省博物馆馆藏档案：唐周昉簪花仕女图卷",
        "source_institution": "辽宁省博物馆",
        "source_url": "https://www.lnmuseum.com.cn/",
        "source_text": (
            "传唐代周昉《簪花仕女图》，现藏辽宁省博物馆，绢本设色，纵46厘米，横180厘米。"
            "以无背景留白长卷描绘盛中唐时期五位贵族仕女与一名执扇侍女在春夏庭院中漫步、戏犬、赏花、扑蝶的闲适场景，间置白鹤与太湖石辛夷花。"
            "仕女皆丰腴圆润、峨眉高髻、簪插硕大牡丹/荷花/海棠花朵，身披透明薄纱大袖衫与低胸曳地彩绘长裙，完美呈现唐代贵族女性服饰与妆容风尚。"
        ),
    },
    {
        "artifact_id": "tang_han_huang_five_oxen",
        "name_zh": "唐韩滉《五牛图》",
        "dynasty": "唐代",
        "category": "书画法帖",
        "collection_museum": "故宫博物院",
        "kb_tier": "silver",
        "source_title": "故宫博物院数字文物库：韩滉五牛图卷",
        "source_institution": "故宫博物院",
        "source_url": "https://digicol.dpm.org.cn/",
        "source_text": (
            "唐代宰相韩滉《五牛图》，现藏故宫博物院，黄麻纸本设色，纵20.8厘米，横139.8厘米，是现存最早的中国古代纸本绘画真迹。"
            "全卷无山水背景，仅自右向左绘五头毛色与神态各异的耕牛：低头啃食荆棘、昂首徐行、正面凝视、回首舔舌、戴红络头缓步。"
            "线条粗犷沉稳、敷色浑厚写实，以耕牛喻指农本民生与大臣任重道远，历经赵孟頫、乾隆等历代名家题跋收藏。"
        ),
    },
    {
        "artifact_id": "five_dynasties_han_xizai_night_banquet",
        "name_zh": "五代顾闳中《韩熙载夜宴图》",
        "dynasty": "五代十国",
        "category": "书画法帖",
        "collection_museum": "故宫博物院",
        "kb_tier": "silver",
        "source_title": "故宫博物院数字文物库：顾闳中韩熙载夜宴图卷（宋摹）",
        "source_institution": "故宫博物院",
        "source_url": "https://digicol.dpm.org.cn/",
        "source_text": (
            "五代南唐顾闳中《韩熙载夜宴图》（宋摹本），现藏故宫博物院，绢本设色长卷，纵28.7厘米，横335.5厘米。"
            "南唐后主李煜因猜忌北方来的名臣韩熙载，派画院待诏顾闳中夜入韩府窥探后默绘成卷。全画以屏风、床榻巧妙分隔为五个连续时空场景：听乐（教坊副使妹妹弹琵琶）、观舞（韩熙载亲击羯鼓伴王屋山跳六幺舞）、暂歇（洗手小憩）、清吹（五乐伎合奏横笛箫管）、散宴送别。"
            "韩熙载虽身处丝竹声色之中却全程眉头深锁、神情落寞，堪称中国古代最具电影分镜感的工笔重彩叙事杰作。"
        ),
    },
    {
        "artifact_id": "yuan_huang_gongwang_fuchun_mountains",
        "name_zh": "元黄公望《富春山居图》（无用师卷）",
        "dynasty": "元代",
        "category": "书画法帖",
        "collection_museum": "台北故宫博物院 / 浙江省博物馆（剩山图）",
        "kb_tier": "silver",
        "source_title": "元代黄公望《富春山居图》艺术与流传档案",
        "source_institution": "浙江省博物馆 / 台北故宫博物院学术资料",
        "source_url": "https://www.zhejiangmuseum.com/",
        "source_text": (
            "元代画家黄公望晚年（79岁起耗时约三年）创作的水墨山水长卷，纸本纯水墨，描绘浙江富春江两岸初秋的平沙远岫、渔舟村舍、松林竹桥。"
            "明末遭藏家吴洪裕临终火殉抢救后断为两段：前段《剩山图》（纵31.8厘米，横51.4厘米）现藏浙江省博物馆，后段《无用师卷》（纵33厘米，横636.9厘米）现藏台北故宫博物院。"
            "以披麻皴与干湿浓淡纯水墨写意（严禁误画为浓艳青绿设色），被誉为‘画中之兰亭’，2011年两段曾在台北合璧展出。"
        ),
    },
    # ==================== 陶俑雕塑 / 漆木纺织 / 石刻杂项 (10件：丰富多材质与时代场景) ====================
    {
        "artifact_id": "neolithic_yangshao_stork_fish_axe_jar",
        "name_zh": "仰韶文化彩陶鹳鱼石斧图缸",
        "dynasty": "新石器时代",
        "category": "陶瓷器",
        "collection_museum": "中国国家博物馆",
        "kb_tier": "silver",
        "source_title": "中国国家博物馆馆藏档案：彩陶鹳鱼石斧图缸（首批禁止出境展览文物）",
        "source_institution": "中国国家博物馆",
        "source_url": "https://www.chnmuseum.cn/",
        "source_text": (
            "新石器时代仰韶文化彩陶鹳鱼石斧图缸，1978年河南临汝阎村出土，现藏中国国家博物馆，高47厘米，口径32.7厘米，原为成人瓮棺葬具。"
            "夹砂红陶质，深腹直口，外壁以黑白彩绘一幅高约37厘米的巨型图画：左侧一只白色长喙水鸟（鹳）衔着一条大鲢鱼，右侧竖立一把带木柄、绳索捆扎痕迹清晰的穿孔石斧。"
            "是中国目前发现面积最大、最具史前部落联盟与战争记忆寓意的彩陶绘画珍品。"
        ),
    },
    {
        "artifact_id": "neolithic_banpo_human_face_fish_basin",
        "name_zh": "仰韶文化半坡人面鱼纹彩陶盆",
        "dynasty": "新石器时代",
        "category": "陶瓷器",
        "collection_museum": "中国国家博物馆",
        "kb_tier": "silver",
        "source_title": "中国国家博物馆馆藏档案：人面鱼纹彩陶盆",
        "source_institution": "中国国家博物馆",
        "source_url": "https://www.chnmuseum.cn/",
        "source_text": (
            "新石器时代仰韶文化半坡类型人面鱼纹彩陶盆，1955年陕西西安半坡遗址出土，现藏中国国家博物馆，高16.5厘米，口径39.8厘米。"
            "细泥红陶卷唇平底盆，内壁以黑彩对称绘制两组人面鱼纹与两组游鱼纹：人面呈圆形，头顶梳尖顶发髻插鱼鳍状饰物，双眼细眯，口衔两条小鱼，双耳两侧各附一游鱼。"
            "原系儿童瓮棺葬具盖，蕴含距今约六千年前渭河流域先民祈愿生殖繁衍与灵魂沟通鱼图腾的巫术信仰。"
        ),
    },
    {
        "artifact_id": "warring_states_chu_lacquer_tiger_bird_drum",
        "name_zh": "战国楚彩绘漆木虎座鸟架鼓",
        "dynasty": "战国",
        "category": "漆木纺织",
        "collection_museum": "湖北省博物馆",
        "kb_tier": "silver",
        "source_title": "湖北省博物馆馆藏档案：战国彩绘虎座鸟架鼓",
        "source_institution": "湖北省博物馆",
        "source_url": "https://www.hbww.org.cn/",
        "source_text": (
            "战国中晚期楚国彩绘漆木虎座鸟架鼓，湖北荆州天星观及枣阳九连墩等多座楚国贵族墓葬出土，现藏湖北省博物馆，通高约135厘米。"
            "以两只昂首卷尾、背向卧伏的彩绘漆木猛虎为底座，虎背各挺立一只引颈高歌、长羽舒展的彩绘凤鸟，双凤背向而立，中悬一面漆木大建鼓。"
            "通体黑漆为地，以朱红、亮黄、银灰等彩绘卷云纹、虎斑与凤羽，体现楚人‘尚凤尊神、凤踩猛虎’的浪漫巫风与漆器美学巅峰。"
        ),
    },
    {
        "artifact_id": "han_five_stars_rise_east_brocade",
        "name_zh": "汉代“五星出东方利中国”锦护膊",
        "dynasty": "东汉",
        "category": "漆木纺织",
        "collection_museum": "新疆维吾尔自治区博物馆",
        "kb_tier": "silver",
        "source_title": "新疆博物馆馆藏档案：“五星出东方利中国”锦护膊（首批禁止出境展览文物）",
        "source_institution": "新疆维吾尔自治区博物馆",
        "source_url": "https://www.xjmuseum.com.cn/",
        "source_text": (
            "汉晋时期（东汉至魏晋）‘五星出东方利中国’锦护膊，1995年新疆民丰尼雅遗址（古精绝国）一号墓地出土，现藏新疆维吾尔自治区博物馆，长18.5厘米，宽12.5厘米，四角系绢带用于射箭护臂。"
            "为中原蜀地官营织坊以经重平纹五色提花工艺织就，宝蓝、绯红、绛紫、明黄、纯白五色丝线交织出云气、孔雀、仙鹤、辟邪、猛虎与汉隶吉语‘五星出东方利中国’。"
            "呼应《史记·天官书》五星聚会天象占辞，是丝绸之路中央王朝治理西域与蜀锦织造顶峰的实物见证。"
        ),
    },
    {
        "artifact_id": "eastern_han_drumming_storyteller_figurine",
        "name_zh": "东汉击鼓说唱陶俑",
        "dynasty": "东汉",
        "category": "陶俑雕塑",
        "collection_museum": "中国国家博物馆",
        "kb_tier": "silver",
        "source_title": "中国国家博物馆馆藏档案：击鼓说唱陶俑（首批禁止出境展览文物）",
        "source_institution": "中国国家博物馆",
        "source_url": "https://www.chnmuseum.cn/",
        "source_text": (
            "东汉击鼓说唱陶俑，1957年四川成都天回山汉墓出土，现藏中国国家博物馆，高56厘米，灰陶塑成，原施彩绘今残留少量朱白彩。"
            "塑一赤膊大腹、额头戴帻、下着长裤赤足的俳优艺人形象：席地而坐，左臂夹扁圆形大鼓，右手高举鼓槌，左腿屈蹲、右脚高高扬起，眉飞色舞、张口大笑，将说唱至高潮时手舞足蹈的瞬间定格得栩栩如生。"
            "生动呈现东汉巴蜀地区市井百戏与贵族宴饮说唱艺术。"
        ),
    },
    {
        "artifact_id": "northern_wei_yungang_cave20_buddha",
        "name_zh": "北魏云冈石窟第20窟露天大佛",
        "dynasty": "魏晋南北朝",
        "category": "石刻杂项",
        "collection_museum": "云冈研究院（山西大同）",
        "kb_tier": "silver",
        "source_title": "云冈研究院官方档案：昙曜五窟第20窟释迦坐像",
        "source_institution": "云冈研究院",
        "source_url": "https://www.yungang.org/",
        "source_text": (
            "北魏和平年间（约460—470年）开凿的云冈石窟第20窟露天大佛，位于山西大同武周山，高13.7米，因前壁早年崩塌而敞露于天际，为‘昙曜五窟’最具标志性造像。"
            "砂岩整山雕凿释迦牟尼禅定坐像：面相丰圆雄健，高鼻深目，双耳垂肩，唇上留八字胡须，身着袒右肩厚重贴体袈裟，衣纹深峻如阶梯，背光饰精美火焰与坐佛浮雕。"
            "融合古印度犍陀罗石雕风格与北魏鲜卑拓跋皇室雄浑气象，是佛教艺术中国化的里程碑。"
        ),
    },
    {
        "artifact_id": "tang_zhaoling_six_steeds_saluzi",
        "name_zh": "唐昭陵六骏之飒露紫石刻",
        "dynasty": "唐代",
        "category": "石刻杂项",
        "collection_museum": "西安碑林博物馆（拓本及四骏原石）/ 宾大博物馆（飒露紫原石）",
        "kb_tier": "silver",
        "source_title": "西安碑林博物馆馆藏档案：唐太宗昭陵六骏石刻",
        "source_institution": "西安碑林博物馆",
        "source_url": "https://www.beilin-museum.com/",
        "source_text": (
            "唐贞观十年（636年）由阎立本画样、阎立德监刻的唐太宗李世民昭陵北司马门六骏高浮雕青石屏风之一，高约1.73米，宽约2.06米。"
            "‘飒露紫’为李世民平定洛阳王世充时所乘紫色骏马，洛阳邙山激战中胸前中箭，武将丘行恭将自己的坐骑让与秦王并亲为飒露紫拔箭。"
            "浮雕唯一有人马同框画面：战马低首忍痛微立，披甲戴兜鍪的丘行恭躬身倾前双手小心拔箭，人物与骏马肌肉线条刚健凝练，浓缩初唐开国铁血情义。"
        ),
    },
    {
        "artifact_id": "northern_song_wood_water_moon_guanyin",
        "name_zh": "宋辽彩绘木雕水月观音坐像",
        "dynasty": "北宋",
        "category": "陶俑雕塑",
        "collection_museum": "纳尔逊-阿特金斯艺术博物馆 / 山西宋辽木雕标准器",
        "kb_tier": "silver",
        "source_title": "宋辽时期华北彩绘木雕观音造像研究档案",
        "source_institution": "中国古代雕塑学会 / 山西博物院学术资料",
        "source_url": "https://www.shanximuseum.com/",
        "source_text": (
            "宋辽时期彩绘贴金木雕水月观音坐像（通高约240厘米，代表11—12世纪山西及华北木雕巅峰），采用多块柳木/柏木拼接圆雕，表面施彩绘与泥金沥粉。"
            "观音头戴化佛高宝冠，面容端庄慈悲，颈佩华丽璎珞，披帛绕肩垂落，呈典雅的‘游戏坐’（自在坐）姿态坐于嶙峋崖石之上：右膝曲立、右臂轻搭膝头，左掌撑石，左足舒垂踏莲。"
            "摆脱唐代庄严威仪，呈现人间化、诗意化与超凡脱俗的宋代审美意境。"
        ),
    },
    {
        "artifact_id": "ming_jingtai_cloisonne_lotus_incense_burner",
        "name_zh": "明景泰掐丝珐琅缠枝莲纹象耳炉",
        "dynasty": "明代",
        "category": "金银器",
        "collection_museum": "故宫博物院",
        "kb_tier": "silver",
        "source_title": "故宫博物院数字文物库：掐丝珐琅缠枝莲纹鼎式炉",
        "source_institution": "故宫博物院",
        "source_url": "https://digicol.dpm.org.cn/",
        "source_text": (
            "明代景泰年间宫廷御用监制掐丝珐琅（景泰蓝）缠枝莲纹象耳炉，现藏故宫博物院。"
            "红铜作胎，表面以极细铜丝掐出缠枝宝相莲花与回纹骨架，填入宝石蓝、孔雀绿、宝石红、明黄、砗磲白等天然矿物珐琅釉料，经多次入窑烧结、打磨抛光并在露铜口沿、象首双耳及足部施厚重鎏金。"
            "主色调为标志性的明代沉稳天蓝色（景泰蓝）配金碧鎏金，融合波斯阿拉伯金属胎珐琅工艺与明代宫廷礼器审美。"
        ),
    },
    {
        "artifact_id": "qing_qianlong_gold_cup_eternal_stability",
        "name_zh": "清乾隆金瓯永固杯",
        "dynasty": "清代",
        "category": "金银器",
        "collection_museum": "故宫博物院",
        "kb_tier": "silver",
        "source_title": "故宫博物院数字文物库：金嵌宝金瓯永固杯",
        "source_institution": "故宫博物院",
        "source_url": "https://digicol.dpm.org.cn/",
        "source_text": (
            "清乾隆金嵌珍珠宝石‘金瓯永固’杯，现藏故宫博物院，高12.5厘米，口径8厘米，纯金铸造，清宫造办处奉乾隆皇帝亲审图样制成。"
            "直口深腹鼎式杯，两侧置夔龙形双耳，下承三只象鼻形卷足，象征‘太平有象’。杯口沿正面錾刻篆书‘金瓯永固’，背面刻‘乾隆年制’。"
            "外壁满饰点翠宝相花，镶嵌红宝石、蓝宝石、碧玺及大颗东珠共计36颗。为清代皇帝每年正月初一子时在养心殿举行‘明窗开笔’仪式专用御酒杯，祈愿江山永固、风调雨顺。"
        ),
    },
]
