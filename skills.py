"""技能表与优先级配置（移植自原版 game_bot.py SKILL_LIST）。

每个技能可配多个模板图，匹配时按列表顺序尝试。
模板图需在浏览器固定分辨率下重新截取（见 capture_templates.py）。
"""

SKILL_LIST = [
    {"name": "枪械", "template": ["skill.png", "skill-1.png"]},
    {"name": "温压弹", "template": ["skill-wyd.png", "skill-wyd-1.png"]},
    {"name": "干冰弹", "template": ["skill-gbd.png", "skill-gbd-1.png"]},
    {"name": "冰雹发生器", "template": ["skill-bb.png", "skill-bb-1.png"]},
    {"name": "装甲车", "template": ["skill-c.png", "skill-c-1.png"]},
    {"name": "电磁穿刺", "template": ["skill-d.png", "skill-d-1.png"]},
    {"name": "压缩气刃", "template": ["skill-fr.png", "skill-fr-1.png"]},
    {"name": "制导激光", "template": ["skill-jg.png", "skill-jg-1.png"]},
    {"name": "旋风加农", "template": ["skill-ljf.png", "skill-ljf-1.png"]},
    {"name": "燃油弹", "template": ["skill-ry.png", "skill-ry-1.png"]},
    {"name": "高能射线", "template": ["skill-sx.png", "skill-sx-1.png"]},
    {"name": "无人机冲击", "template": ["skill-wrj.png", "skill-wrj-1.png"]},
    {"name": "跃迁电子", "template": ["skill-yq.png", "skill-yq-1.png"]},
    {"name": "空投轰炸", "template": ["skill-kt.png", "skill-kt-1.png"]},
]

SKILL_NAMES = [s["name"] for s in SKILL_LIST]


def get_skill_templates(name):
    for s in SKILL_LIST:
        if s["name"] == name:
            return s["template"]
    return []
