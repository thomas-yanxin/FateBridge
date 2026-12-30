"""Single-language domain vocabulary mappings for Markdown rendering."""

from __future__ import annotations

ELEM_ZH: dict[str, str] = {
    "metal": "金",
    "wood": "木",
    "water": "水",
    "fire": "火",
    "earth": "土",
    "air": "风",
}

POLARITY_ZH: dict[str, str] = {
    "yang": "阳",
    "yin": "阴",
}

MONTH_PHASE_ZH: dict[str, str] = {
    "prosperous": "旺",
    "prime": "相",
    "rest": "休",
    "imprisoned": "囚",
    "dead": "死",
}

PILLAR_ZH: dict[str, str] = {
    "year": "年",
    "month": "月",
    "day": "日",
    "hour": "时",
}

DIRECTION_ZH: dict[str, str] = {
    "forward": "顺行",
    "backward": "逆行",
    "retrograde": "逆行",
    "direct": "顺行",
}

GENDER_ZH: dict[str, str] = {
    "male": "男",
    "female": "女",
    "other": "其他",
    "unspecified": "未指定",
}

BODY_ZH: dict[str, str] = {
    "sun": "太阳",
    "moon": "月亮",
    "mercury": "水星",
    "venus": "金星",
    "mars": "火星",
    "jupiter": "木星",
    "saturn": "土星",
    "uranus": "天王",
    "neptune": "海王",
    "pluto": "冥王",
    "true_node": "北交",
    "mean_node": "北交(平)",
    "north_node": "北交",
    "south_node": "南交",
    "rahu": "罗睺",
    "ketu": "计都",
    "chiron": "凯龙",
    "lilith": "莉莉丝",
    "mean_lilith": "莉莉丝",
    "true_lilith": "莉莉丝(真)",
    "ascendant": "上升",
    "asc": "上升",
    "midheaven": "中天",
    "mc": "中天",
    "descendant": "下降",
    "dsc": "下降",
    "ic": "天底",
    "vertex": "宿命点",
    "east_point": "东点",
    "part_of_fortune": "福点",
    "fortune": "福点",
    "spirit": "精神点",
    "ceres": "谷神",
    "pallas": "智神",
    "juno": "婚神",
    "vesta": "灶神",
    "earth": "地球",
}

SIGN_ZH: dict[str, str] = {
    "aries": "白羊",
    "taurus": "金牛",
    "gemini": "双子",
    "cancer": "巨蟹",
    "leo": "狮子",
    "virgo": "处女",
    "libra": "天秤",
    "scorpio": "天蝎",
    "sagittarius": "射手",
    "capricorn": "摩羯",
    "aquarius": "水瓶",
    "pisces": "双鱼",
}

ASPECT_ZH: dict[str, str] = {
    "conjunction": "合",
    "opposition": "冲",
    "trine": "拱",
    "square": "刑",
    "sextile": "六合",
    "quincunx": "梅花",
    "inconjunct": "梅花",
    "semi_sextile": "半六合",
    "semisextile": "半六合",
    "semi_square": "半刑",
    "semisquare": "半刑",
    "sesquiquadrate": "倍半刑",
    "sesquisquare": "倍半刑",
    "quintile": "五分",
    "biquintile": "倍五分",
    "parallel": "赤纬合",
    "contra_parallel": "赤纬冲",
    "antiscia": "映点",
    "contra_antiscia": "反映点",
}

MODALITY_ZH: dict[str, str] = {
    "cardinal": "基本",
    "fixed": "固定",
    "mutable": "变动",
}

WEEKDAY_ZH: dict[str, str] = {
    "monday": "周一",
    "tuesday": "周二",
    "wednesday": "周三",
    "thursday": "周四",
    "friday": "周五",
    "saturday": "周六",
    "sunday": "周日",
}

DOOR_REL_ZH: dict[str, str] = {
    "palace_generates_door": "宫生门",
    "door_generates_palace": "门生宫",
    "palace_controls_door": "宫克门",
    "door_controls_palace": "门克宫",
    "same_element": "比和",
}

STATUS_ZH: dict[str, str] = {
    "complete": "完整",
    "partial": "部分结果",
    "unavailable": "不可用",
    "insufficient_items": "题项不足",
    "ambiguous": "存在歧义",
    "not_found": "未找到",
    "error": "错误",
    "active": "行运中",
    "computed": "已计算",
    "not_requested": "未请求",
    "formed": "成格",
    "broken": "破格",
    "conditional": "待定",
    "partial_formed": "半成格",
}

ZI_HOUR_POLICY_ZH: dict[str, str] = {
    "day_rollover_at_23": "23点换日",
    "day_rollover_at_0": "0点换日",
}

TIME_ALGO_ZH: dict[str, str] = {
    "true_solar_time": "真太阳时",
    "mean_solar_time": "平太阳时",
    "clock_time": "钟表时间",
    "local_mean_time": "地方平时",
}

MUTAGEN_ZH: dict[str, str] = {
    "lu": "禄",
    "quan": "权",
    "ke": "科",
    "ji": "忌",
}

ZIWEI_SCOPE_ZH: dict[str, str] = {
    "natal": "本命",
    "decadal": "大限",
    "minor_limit": "小限",
    "yearly": "流年",
    "monthly": "流月",
    "daily": "流日",
    "hourly": "流时",
}

REL_TYPE_ZH: dict[str, str] = {
    "generates": "生",
    "generated_by": "被生",
    "controls": "克",
    "controlled_by": "被克",
    "same": "比和",
    "same_element": "比和",
    "neutral": "中和",
}

DIGNITY_ZH: dict[str, str] = {
    "exalted": "旺",
    "debilitated": "陷",
    "own_sign": "本垣",
    "moolatrikona": "根本",
    "great_friend": "大友",
    "friend": "友",
    "neutral": "中",
    "enemy": "敌",
    "great_enemy": "大敌",
    "domicile": "入庙",
    "detriment": "失势",
    "fall": "落陷",
    "peregrine": "游离",
    "other": "-",
    "not_assigned": "-",
}

HD_TYPE_ZH: dict[str, str] = {
    "generator": "生产者",
    "manifesting_generator": "显示生产者",
    "projector": "投射者",
    "manifestor": "显示者",
    "reflector": "反映者",
}

HD_AUTHORITY_ZH: dict[str, str] = {
    "emotional": "情绪权威",
    "sacral": "荐骨权威",
    "splenic": "直觉权威",
    "ego_manifested": "意志力权威",
    "ego_projected": "意志力权威",
    "self_projected": "自我投射权威",
    "mental": "环境权威",
    "lunar": "月亮权威",
}

TOOL_TITLES_ZH: dict[str, str] = {
    "bazi_birth_chart": "八字本命排盘",
    "bazi_timing": "八字岁运",
    "bazi_compatibility": "八字合婚",
    "bazi_source_comparison": "八字典籍口径对比",
    "chinese_zodiac": "生肖与立春边界",
    "ziwei_birth_chart": "紫微斗数本命盘",
    "ziwei_timing": "紫微流运",
    "ziwei_compatibility": "紫微合盘",
    "ziwei_rules": "紫微规则表",
    "astrology_chart": "西占本命盘",
    "transit_chart": "西占行运盘",
    "relationship_chart": "西占关系盘",
    "western_timing": "西占推运总览",
    "western_specialized_chart": "西占专项盘",
    "western_progression": "西占推运",
    "western_return": "西占返照盘",
    "western_event_chart": "西占择时与卜卦",
    "western_lifespan_technique": "西占流年技法",
    "hellenistic_timing": "希腊时主法",
    "primary_directions": "主限法",
    "astrocartography": "星体地理图",
    "sky_calendar": "天象日历",
    "guolao_chart": "七政四余命盘",
    "vedic_chart": "印占本命盘",
    "vimshottari_dasha": "维姆绍达里大运",
    "vedic_compatibility": "印占合盘",
    "human_design": "人类图",
    "qimen": "奇门遁甲排盘",
    "liuren": "大六壬排盘",
    "taiyi": "太乙神数排盘",
    "jinkou": "金口诀排盘",
    "sanshi_combined_chart": "三式合参排盘",
    "liuyao": "六爻排盘",
    "meihua": "梅花易数",
    "heluo": "河洛理数",
    "canping": "秤骨与运势",
    "suzhan": "宿曜占卜",
    "astrology_dice": "占星骰子",
    "four_gua_combination": "四卦组合",
    "gua_lookup": "卦辞查询",
    "fengshui_assess": "风水综合评估",
    "fengshui_directions": "风水方位",
    "fengshui_flying_stars": "玄空飞星",
    "fengshui_minggua": "命卦",
    "fengshui_school_analysis": "风水多派分析",
    "sukuyo_compatibility": "宿曜合盘",
    "cross_tradition_profile": "跨体系命主画像",
    "cross_tradition_timeline": "跨体系时间轴",
    "cross_tradition_compatibility": "跨体系合盘",
    "birth_time_rectification": "生时校正",
    "almanac_window": "黄历窗口筛选",
    "date_window_search": "日期窗口搜索",
    "lunar_calendar_time": "农历时刻",
    "lunar_to_solar": "农历转公历",
    "solar_term_timeline": "节气时间轴",
    "solar_terms_for_year": "年度节气表",
    "mayan_calendar": "玛雅历",
    "numerology": "数字命理",
    "enneagram": "九型人格",
    "ipip_big_five": "大五人格 (IPIP)",
    "jungian_type": "荣格八维类型",
    "psychometrics_compare": "心理测量对比",
    "romantic_competence": "亲密关系能力",
    "face_reading": "面相分析",
    "palm_reading": "手相分析",
    "place_lookup": "地点查询",
}

BILINGUAL_BASE_FOR_ZH: dict[str, str] = {
    "sign_zh": "sign",
    "sign_label": "sign",
    "label_zh": "id",
    "name_zh": "name",
    "zodiac_label_zh": "zodiac",
    "house_system_label_zh": "house_system",
    "phase_label_zh": "phase",
    "paksha_zh": "paksha",
    "house_label": "house",
    "transformation_zh": "transformation",
    "activated_sign_label": "activated_sign",
    "lord_label": "lord",
    "system_label": "system",
    "category_label": "category",
    "active_planet_label": "active_planet",
    "lord_of_year_label": "lord_of_year",
    "ascendant_natal_house_label": "ascendant_natal_house",
}

NOISE_FALSE_KEYS: frozenset[str] = frozenset(
    {
        "retrograde",
        "stationary",
        "out_of_bounds",
        "is_horse_palace",
        "door_pressure",
        "xun_kong",
        "seated_kong",
        "use_candidate",
        "hour_branch_tomb",
        "stars_fuyin",
        "stars_fanyin",
        "doors_fuyin",
        "doors_fanyin",
        "stems_fuyin",
        "stems_fanyin",
        "five_not_meet",
        "tian_xian_time",
        "own_sign",
        "waxing",
        "is_leap_month",
        "truncated",
        "events_truncated",
        "is_master_number",
        "hits_partner_ming",
        "clashes_partner_ming",
        "clashes_partner_fuqi",
        "hits_partner_fuqi",
        "candidate_only",
        "in_own_palace",
        "in_own_mansion",
        "all_answered_identical",
        "is_straightlined",
        "si_da_kong",
        "month_break",
        "yuanyang_he",
        "clash",
        "combine",
        "harm",
        "destruction",
        "is_use",
        "is_hunab_ku_leap_day",
        "is_gap_portal",
        "is_mystic_column",
        "is_day_out_of_time",
        "is_hunab_ku",
        "zero_pair_rule_applied",
        "in_domicile",
        "in_exaltation",
        "in_depression",
        "in_detriment",
        "in_fall",
        "birth_time_unknown",
    }
)

BAZI_RELATION_KIND_ZH: dict[str, str] = {
    "six_harm": "六害",
    "six_harmony": "六合",
    "six_break": "六破",
    "six_clash": "六冲",
    "stem_four_clash": "天干相冲",
    "stem_five_combine": "天干五合",
    "partial_three_punishment": "半三刑",
    "three_punishment": "三刑",
    "three_harmony": "三合",
    "half_three_harmony": "半三合",
    "three_meeting": "三会",
    "self_punishment": "自刑",
    "hidden_combine": "暗合",
    "gong_combine": "拱合",
}

BAZI_LEVEL_ZH: dict[str, str] = {
    "stem": "干",
    "branch": "支",
}


def tr_body(body_id: object) -> str:
    key = str(body_id)
    return BODY_ZH.get(key, key)


def tr_sign(sign: object) -> str:
    key = str(sign)
    return SIGN_ZH.get(key.lower(), key)


def tr_aspect(aspect: object) -> str:
    key = str(aspect)
    return ASPECT_ZH.get(key.lower(), key)


def tr_elem(elem: object) -> str:
    key = str(elem)
    return ELEM_ZH.get(key.lower(), key)


def tr_status(status: object) -> str:
    key = str(status)
    return STATUS_ZH.get(key, key)


def tr_tool(tool_name: str) -> str:
    return TOOL_TITLES_ZH.get(tool_name, tool_name)
