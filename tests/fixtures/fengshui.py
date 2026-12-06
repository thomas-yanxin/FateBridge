"""Fixed residential examples shared by transport and golden coverage."""

from copy import deepcopy

LEGACY_PAYLOADS = {
    "bazhai": {
        "house": {
            "object_id": "home",
            "facing_degrees": 180,
            "north_reference": "magnetic",
        },
        "occupants": [
            {
                "subject_id": "a",
                "effective_birth_year": 1990,
                "gender": "male",
            },
            {
                "subject_id": "b",
                "effective_birth_year": 1990,
                "gender": "female",
            },
        ],
        "placements": [
            {
                "object_id": "stove",
                "purpose": "stove",
                "location_direction": "northeast",
                "facing_direction": "south",
                "facing_role": "fire_mouth",
                "subject_id": "a",
            },
            {
                "object_id": "bed",
                "purpose": "bed",
                "location_direction": "north",
                "facing_direction": "east",
                "facing_role": "headboard",
                "subject_id": "a",
            },
        ],
    },
    "jinsuo": {
        "features": [
            {
                "object_id": "pond",
                "direction": "south",
                "classification": "water",
                "classification_basis": "user_confirmed",
                "evidence": "确认南方水体",
            },
            {
                "object_id": "hill",
                "direction": "north",
                "classification": "sand",
                "classification_basis": "measured",
                "evidence": "北方高于宅基的实体，已测量确认",
            },
        ]
    },
    "annual_stars": {"effective_year": 2026},
    "monthly_stars": {"analysis_datetime": "2027-01-10T12:00:00+08:00"},
    "xuankong_house_chart": {
        "house": {
            "object_id": "home",
            "facing_degrees": 255,
            "north_reference": "magnetic",
        },
        "period": {
            "basis": "construction_completion",
            "event_year": 2004,
            "evidence": "示例：立春后竣工，按竣工事件定运",
        },
    },
}
LEGACY_PAYLOADS["assess"] = {
    **LEGACY_PAYLOADS["bazhai"],
    **LEGACY_PAYLOADS["jinsuo"],
    **LEGACY_PAYLOADS["annual_stars"],
}

PAYLOADS = {
    "directions": {"bearing_degrees": 360, "north_reference": "magnetic"},
    "minggua": {"effective_birth_year": 1990, "gender": "female"},
    "school_analysis": {"school": "bazhai", **LEGACY_PAYLOADS["bazhai"]},
    "flying_stars": {"scope": "annual", **LEGACY_PAYLOADS["annual_stars"]},
    "assess": LEGACY_PAYLOADS["assess"],
}


def payload(name):
    return deepcopy(PAYLOADS[name] if name in PAYLOADS else LEGACY_PAYLOADS[name])
