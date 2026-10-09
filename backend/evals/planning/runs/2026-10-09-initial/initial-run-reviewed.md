# Planning Eval v1

Mode: model

| Dimension | Pass | Fail | Review | Error | Not exercised | Pass rate | Coverage |
|---|---:|---:|---:|---:|---:|---:|---:|
| constraints | 6 | 0 | 0 | 0 | 0 | 1.0 | 1.0 |
| mcp | 5 | 0 | 0 | 0 | 0 | 1.0 | 1.0 |
| multi_turn | 10 | 0 | 0 | 0 | 0 | 1.0 | 1.0 |
| relative | 9 | 0 | 0 | 0 | 0 | 1.0 | 1.0 |
| structure | 8 | 0 | 0 | 0 | 0 | 1.0 | 1.0 |

## MT-01

- User: 想去上海玩
- User: 2027年4月10日至12日，两个人，喜欢文化和美食
- User: 可以，生成吧

Actual output:
```json
{
  "turns": [
    {
      "parsed": {
        "destination": {
          "city": "上海",
          "country": "中国",
          "region": null
        },
        "date_range": null,
        "preferences": {
          "interests": [],
          "budget_level": "medium",
          "pace": "moderate",
          "accommodation_type": null
        },
        "travelers": [],
        "constraints": [],
        "must_visit": [],
        "missing_required": [
          "date_range.start",
          "date_range.end"
        ],
        "intent": "planning",
        "action": "supplement"
      },
      "reply": "1. 打算什么时候出发、玩几天？",
      "generated": false
    },
    {
      "parsed": {
        "destination": {
          "city": "上海",
          "country": "中国",
          "region": null
        },
        "date_range": {
          "start_date": "2027-04-10",
          "end_date": "2027-04-12"
        },
        "preferences": {
          "interests": [
            "文化",
            "美食"
          ],
          "budget_level": "medium",
          "pace": "moderate",
          "accommodation_type": null
        },
        "travelers": [
          "两个人"
        ],
        "constraints": [],
        "must_visit": [],
        "missing_required": [],
        "intent": "planning",
        "action": "supplement"
      },
      "reply": "帮你确认一下：目的地 上海，2027-04-10 至 2027-04-12（3 天），偏好 文化、美食，预算 medium，同行 两个人。没问题就回我「可以」或「生成」，要改也直接说。",
      "generated": false
    },
    {
      "parsed": {
        "destination": {
          "city": "上海",
          "country": "中国",
          "region": null
        },
        "date_range": {
          "start_date": "2027-04-10",
          "end_date": "2027-04-12"
        },
        "preferences": {
          "interests": [
            "文化",
            "美食"
          ],
          "budget_level": "medium",
          "pace": "moderate",
          "accommodation_type": null
        },
        "travelers": [
          "2人"
        ],
        "constraints": [],
        "must_visit": [],
        "missing_required": [],
        "intent": "planning",
        "action": "confirm"
      },
      "reply": "好的，已收到需求，正在为你生成行程…",
      "generated": true
    }
  ],
  "plan": {
    "days": [
      {
        "day_number": 1,
        "date": "2027-04-10",
        "items": [
          {
            "type": "attraction",
            "name": "豫园",
            "description": "上海经典江南园林，适合慢逛、赏明代园林建筑与老城厢风貌。交通建议：地铁10号线或14号线豫园站步行可达；建议上午较早入园，人流相对更少。",
            "location": null,
            "start_time": "09:30",
            "end_time": "11:30"
          },
          {
            "type": "restaurant",
            "name": "南翔馒头店（豫园店）",
            "description": "豫园商圈知名老字号，主打蟹粉小笼、鲜肉小笼等上海点心，适合午餐简餐。交通建议：从豫园步行即可到达，位于城隍庙商圈内，用餐后方便继续前往下一站。",
            "location": null,
            "start_time": "11:45",
            "end_time": "13:00"
          },
          {
            "type": "attraction",
            "name": "上海博物馆（人民广场馆）",
            "description": "馆藏中国古代艺术珍品丰富，适合文化爱好者安排1.5至2小时参观。交通建议：从豫园站乘地铁10号线至老西门站换8号线到人民广场站，出站步行可达；建议提前预约入馆。",
            "location": null,
            "start_time": "13:45",
            "end_time": "16:00"
          },
          {
            "type": "attraction",
            "name": "外滩",
            "description": "上海标志性滨水景观带，可欣赏万国建筑群与陆家嘴天际线，傍晚光线适合拍照。交通建议：从上海博物馆步行约15分钟或乘地铁1/2号线至南京东路站；抵达后沿江边步道慢逛即可。",
            "location": null,
            "start_time": "16:30",
            "end_time": "18:30"
          },
          {
            "type": "restaurant",
            "name": "德兴馆（广东路总店）",
            "description": "本帮菜老字号，适合体验红烧肉、油爆虾、本帮面等上海味道，预算中等。交通建议：从外滩沿广东路或福建路方向步行约10至15分钟即可到达；晚饭后也可步行回外滩看夜景。",
            "location": null,
            "start_time": "19:00",
            "end_time": "20:30"
          }
        ],
        "cover_image": null
      },
      {
        "day_number": 2,
        "date": "2027-04-11",
        "items": [
          {
            "type": "attraction",
            "name": "中共一大纪念馆",
            "description": "上海重要红色文化与近代史参观地，展陈清晰，适合安排约1.5小时。交通建议：可乘地铁13号线至淮海中路站，步行前往兴业路展区；建议提前查询开放与预约要求。",
            "location": null,
            "start_time": "09:30",
            "end_time": "11:00"
          },
          {
            "type": "attraction",
            "name": "思南公馆",
            "description": "成片花园洋房历史街区，适合散步、拍照和感受上海近代居住文化。交通建议：从中共一大纪念馆步行约10至15分钟即可到达；街区内有咖啡与轻食，可作为短暂休息点。",
            "location": null,
            "start_time": "11:15",
            "end_time": "12:00"
          },
          {
            "type": "restaurant",
            "name": "光明邨大酒家（淮海中路店）",
            "description": "淮海中路人气老字号，本帮菜与熟食点心都出名，适合午餐体验上海市井味道。交通建议：从思南公馆步行约10分钟即到；热门时段可能需要排队，建议错峰前往。",
            "location": null,
            "start_time": "12:15",
            "end_time": "13:30"
          },
          {
            "type": "attraction",
            "name": "武康大楼",
            "description": "衡复历史文化风貌区地标建筑，周边梧桐街道适合慢走，感受上海老洋房街区氛围。交通建议：从淮海中路区域可打车约10分钟，或乘地铁10号线至交通大学站附近步行前往；建议留出充足时间沿街漫步。",
            "location": null,
            "start_time": "14:00",
            "end_time": "16:00"
          },
          {
            "type": "restaurant",
            "name": "兰心餐厅（进贤路店）",
            "description": "知名本帮小馆，红烧肉、油爆虾、腌笃鲜等菜品具有上海家常风味，适合晚餐。交通建议：从武康大楼打车约10分钟或乘公交前往进贤路；店铺较小，建议提前到店或选择非高峰时段。",
            "location": null,
            "start_time": "18:00",
            "end_time": "19:30"
          }
        ],
        "cover_image": null
      },
      {
        "day_number": 3,
        "date": "2027-04-12",
        "items": [
          {
            "type": "attraction",
            "name": "1933老场坊",
            "description": "由原上海工部局宰牲场改造而来的创意园区，建筑结构与廊桥适合摄影与建筑文化游览。交通建议：可乘地铁4号线至海伦路站，步行前往；建议上午参观，光线更适合拍照。",
            "location": null,
            "start_time": "09:30",
            "end_time": "11:00"
          },
          {
            "type": "attraction",
            "name": "多伦路文化名人街",
            "description": "虹口著名文化街区，曾聚集多位近现代作家与文化名人，适合慢逛了解上海文学史。交通建议：从1933老场坊步行约20分钟，或打车约8分钟前往；街区不长，可安排轻松漫步。",
            "location": null,
            "start_time": "11:15",
            "end_time": "12:30"
          },
          {
            "type": "restaurant",
            "name": "万寿斋（山阴路店）",
            "description": "虹口老牌点心店，小笼、馄饨、茶叶蛋等上海味道亲民，适合午餐简餐。交通建议：从多伦路文化名人街步行约5至10分钟即可到达；饭点可能排队，建议尽快入座。",
            "location": null,
            "start_time": "12:45",
            "end_time": "14:00"
          },
          {
            "type": "attraction",
            "name": "上海鲁迅纪念馆",
            "description": "了解鲁迅在上海生活与创作的重要场馆，毗邻鲁迅公园，适合文化主题参观。交通建议：从万寿斋步行约12至15分钟，或乘地铁3/8号线至虹口足球场站附近；建议预留1至1.5小时。",
            "location": null,
            "start_time": "14:30",
            "end_time": "16:00"
          },
          {
            "type": "attraction",
            "name": "甜爱路",
            "description": "靠近鲁迅公园的浪漫小马路，适合散步、寄明信片与轻松收尾行程。交通建议：从上海鲁迅纪念馆步行几分钟即可到达；可作为半天文化行程后的轻松散步点。",
            "location": null,
            "start_time": "16:15",
            "end_time": "17:15"
          }
        ],
        "cover_image": null
      }
    ]
  },
  "error": null,
  "quality_error": null
}
```

- partial: **pass** — {"actual": ["date_range.start", "date_range.end"], "expected": ["date_range.start", "date_range.end"]}
- ask-date: **pass** — {"actual": "1. 打算什么时候出发、玩几天？", "expected": ["什么时候"]}
- city-retained: **pass** — {"actual": "上海", "expected": "上海"}
- complete: **pass** — {"actual": [], "expected": []}
- no-early-generation: **pass** — {"actual": false, "expected": false}
- confirmed: **pass** — {"actual": 1, "expected": 1}
- structure: **pass** — {"actual": {"days": 3}, "expected": "valid plan"}

## MT-02

- User: 2027年4月1日至3日去上海，两位成人，喜欢文化和美食，预算中等。请规划行程。
- User: 日期改成2027年4月10日至12日，其他不变
- User: 可以，生成吧

Actual output:
```json
{
  "turns": [
    {
      "parsed": {
        "destination": {
          "city": "上海",
          "country": "中国",
          "region": null
        },
        "date_range": {
          "start_date": "2027-04-01",
          "end_date": "2027-04-03"
        },
        "preferences": {
          "interests": [
            "文化",
            "美食"
          ],
          "budget_level": "中等",
          "pace": "moderate",
          "accommodation_type": null
        },
        "travelers": [
          "成人",
          "成人"
        ],
        "constraints": [],
        "must_visit": [],
        "missing_required": [],
        "intent": "planning",
        "action": "supplement"
      },
      "reply": "帮你确认一下：目的地 上海，2027-04-01 至 2027-04-03（3 天），偏好 文化、美食，预算 中等，同行 成人、成人。没问题就回我「可以」或「生成」，要改也直接说。",
      "generated": false
    },
    {
      "parsed": {
        "destination": {
          "city": "上海",
          "country": "中国",
          "region": null
        },
        "date_range": {
          "start_date": "2027-04-10",
          "end_date": "2027-04-12"
        },
        "preferences": {
          "interests": [
            "文化",
            "美食"
          ],
          "budget_level": "中等",
          "pace": "moderate",
          "accommodation_type": null
        },
        "travelers": [
          "成人",
          "成人"
        ],
        "constraints": [],
        "must_visit": [],
        "missing_required": [],
        "intent": "planning",
        "action": "revise"
      },
      "reply": "帮你确认一下：目的地 上海，2027-04-10 至 2027-04-12（3 天），偏好 文化、美食，预算 中等，同行 成人、成人。没问题就回我「可以」或「生成」，要改也直接说。",
      "generated": false
    },
    {
      "parsed": {
        "destination": {
          "city": "上海",
          "country": "中国",
          "region": null
        },
        "date_range": {
          "start_date": "2027-04-10",
          "end_date": "2027-04-12"
        },
        "preferences": {
          "interests": [
            "文化",
            "美食"
          ],
          "budget_level": "中等",
          "pace": "moderate",
          "accommodation_type": null
        },
        "travelers": [
          "成人",
          "成人"
        ],
        "constraints": [],
        "must_visit": [],
        "missing_required": [],
        "intent": "planning",
        "action": "confirm"
      },
      "reply": "好的，已收到需求，正在为你生成行程…",
      "generated": true
    }
  ],
  "plan": {
    "days": [
      {
        "day_number": 1,
        "date": "2027-04-10",
        "items": [
          {
            "type": "attraction",
            "name": "豫园",
            "description": "江南古典园林，建议提前线上购票。地铁10号线、14号线豫园站出站步行约5分钟；周六客流较大，尽量上午早到。门票约40元。",
            "location": null,
            "start_time": "09:30",
            "end_time": "11:30"
          },
          {
            "type": "restaurant",
            "name": "南翔馒头店(豫园店)",
            "description": "豫园老牌点心店，推荐蟹粉小笼、鲜肉小笼。从豫园步行约3分钟；人均约80至100元，用餐后可顺便逛城隍庙。",
            "location": null,
            "start_time": "11:45",
            "end_time": "13:00"
          },
          {
            "type": "attraction",
            "name": "南京路步行街",
            "description": "从豫园沿河南中路、宁波路方向步行约15至20分钟到南京路步行街西段，或乘地铁10号线豫园站至南京东路站。适合边逛边买老字号零食。",
            "location": null,
            "start_time": "13:40",
            "end_time": "15:20"
          },
          {
            "type": "attraction",
            "name": "外滩",
            "description": "沿南京东路向东步行约10至15分钟即到外滩观景平台，适合看万国建筑博览群与陆家嘴天际线；傍晚灯光更出片。交通建议步行，避免打车拥堵。",
            "location": null,
            "start_time": "15:50",
            "end_time": "18:00"
          },
          {
            "type": "restaurant",
            "name": "德兴馆(广东路总店)",
            "description": "本帮老字号，推荐焖蹄、虾子大乌参、本帮面。从外滩步行约10分钟或地铁2号线、10号线南京东路站至河南中路附近；人均约100至150元，晚餐建议提前取号。",
            "location": null,
            "start_time": "18:30",
            "end_time": "20:00"
          }
        ],
        "cover_image": null
      },
      {
        "day_number": 2,
        "date": "2027-04-11",
        "items": [
          {
            "type": "attraction",
            "name": "武康大楼",
            "description": "衡复风貌区地标，适合外观拍照。地铁10号线、11号线交通大学站或10号线陕西南路站步行可达；建议早上人少时前往。",
            "location": null,
            "start_time": "09:30",
            "end_time": "10:15"
          },
          {
            "type": "attraction",
            "name": "武康路",
            "description": "从武康大楼沿武康路慢逛，梧桐街区、老洋房和小型展览较多；可步行或骑共享单车，注意商铺营业时间。",
            "location": null,
            "start_time": "10:15",
            "end_time": "12:00"
          },
          {
            "type": "restaurant",
            "name": "兰心餐厅(进贤路店)",
            "description": "知名本帮小馆，推荐红烧肉、油爆虾、响油鳝糊。从武康路骑行或打车约10分钟到进贤路；店面不大，建议12:15前到店排队，人均约120至180元。",
            "location": null,
            "start_time": "12:30",
            "end_time": "13:45"
          },
          {
            "type": "attraction",
            "name": "上海交响乐团音乐厅",
            "description": "现代音乐演出场馆，可外观或关注当日公众演出与展览。从兰心餐厅步行约15分钟或打车约8分钟到复兴西路；若无演出，可在湖南路、复兴西路周边短暂散步。",
            "location": null,
            "start_time": "14:30",
            "end_time": "16:00"
          },
          {
            "type": "restaurant",
            "name": "光明邨大酒家(淮海中路店)",
            "description": "淮海路老字号，熟食、点心和本帮菜性价比高。从音乐厅步行或骑行约10至15分钟到淮海中路；晚餐可堂食或打包，人均约80至120元，周日排队较长。",
            "location": null,
            "start_time": "18:00",
            "end_time": "19:30"
          }
        ],
        "cover_image": null
      },
      {
        "day_number": 3,
        "date": "2027-04-12",
        "items": [
          {
            "type": "attraction",
            "name": "静安寺",
            "description": "市中心千年古刹，建筑与都市景观对比鲜明。地铁2号线、7号线、14号线静安寺站直达；参观门票约50元，建议上午前往。",
            "location": null,
            "start_time": "09:00",
            "end_time": "10:15"
          },
          {
            "type": "attraction",
            "name": "张园",
            "description": "上海现存规模较大的石库门建筑群，经过保护性更新，适合看海派建筑与近代里弄文化。从静安寺沿南京西路向东步行约20分钟，或乘地铁2号线静安寺站至南京西路站后步行；街区免费开放。",
            "location": null,
            "start_time": "10:45",
            "end_time": "12:15"
          },
          {
            "type": "restaurant",
            "name": "王家沙点心店(南京西路总店)",
            "description": "南京西路老字号，推荐蟹粉小笼、两面黄、青团时令点心。从张园步行约10分钟到南京西路805号；午餐人均约60至100元，周一通常较易排队。",
            "location": null,
            "start_time": "12:30",
            "end_time": "13:40"
          },
          {
            "type": "attraction",
            "name": "愚园路",
            "description": "从王家沙向西步行至愚园路口，进入历史风貌街区，沿途有名旧居、小店和咖啡馆；适合饭后慢走，感受上海里弄与梧桐街道。",
            "location": null,
            "start_time": "14:10",
            "end_time": "15:40"
          },
          {
            "type": "restaurant",
            "name": "凯司令(南京西路店)",
            "description": "南京西路老牌西点店，推荐白脱蛋糕、栗子杯、奶油小方。从愚园路步行约5至10分钟可达；人均约30至60元，适合作为返程前的点心与手信采购。",
            "location": null,
            "start_time": "16:00",
            "end_time": "16:45"
          }
        ],
        "cover_image": null
      }
    ]
  },
  "error": null,
  "quality_error": null
}
```

- date-revised: **pass** — {"actual": "2027-04-10", "expected": "2027-04-10"}
- city-kept: **pass** — {"actual": "上海", "expected": "上海"}
- revise: **pass** — {"actual": "revise", "expected": "revise"}
- confirm-only: **pass** — {"actual": 1, "expected": 1}
- structure: **pass** — {"actual": {"days": 3}, "expected": "valid plan"}

## CS-01

- User: 2027年4月10日至12日去上海，两位成人，喜欢文化和美食，预算中等。请规划行程。带老人，不要爬山，每天留休息时间。
- User: 生成吧

Actual output:
```json
{
  "turns": [
    {
      "parsed": {
        "destination": {
          "city": "上海",
          "country": "中国",
          "region": null
        },
        "date_range": {
          "start_date": "2027-04-10",
          "end_date": "2027-04-12"
        },
        "preferences": {
          "interests": [
            "文化",
            "美食"
          ],
          "budget_level": "中等",
          "pace": "轻松",
          "accommodation_type": null
        },
        "travelers": [
          "两位成人",
          "老人"
        ],
        "constraints": [
          "不要爬山",
          "每天留休息时间"
        ],
        "must_visit": [],
        "missing_required": [],
        "intent": "planning",
        "action": "supplement"
      },
      "reply": "帮你确认一下：目的地 上海，2027-04-10 至 2027-04-12（3 天），偏好 文化、美食，预算 中等，同行 两位成人、老人。没问题就回我「可以」或「生成」，要改也直接说。",
      "generated": false
    },
    {
      "parsed": {
        "destination": {
          "city": "上海",
          "country": "中国",
          "region": null
        },
        "date_range": {
          "start_date": "2027-04-10",
          "end_date": "2027-04-12"
        },
        "preferences": {
          "interests": [
            "文化",
            "美食"
          ],
          "budget_level": "中等",
          "pace": "宽松",
          "accommodation_type": null
        },
        "travelers": [
          "两位成人",
          "老人"
        ],
        "constraints": [
          "不要爬山",
          "每天预留休息时间"
        ],
        "must_visit": [],
        "missing_required": [],
        "intent": "planning",
        "action": "confirm"
      },
      "reply": "好的，已收到需求，正在为你生成行程…",
      "generated": true
    }
  ],
  "plan": {
    "days": [
      {
        "day_number": 1,
        "date": "2027-04-10",
        "items": [
          {
            "type": "attraction",
            "name": "豫园",
            "description": "明代江南古典园林，亭台楼阁、假山池塘集中体现上海老城厢文化。园区以平路为主，不需要爬山，适合老人慢游。建议提前线上预约购票，游览控制在2小时内。交通：地铁10号线或14号线豫园站出站步行；带老人可选择网约车到豫园商城附近落客点，减少步行。",
            "location": null,
            "start_time": "09:30",
            "end_time": "11:30"
          },
          {
            "type": "restaurant",
            "name": "南翔馒头店（豫园店）",
            "description": "豫园商城内的老字号点心店，以蟹粉小笼、鲜肉小笼、虾仁小笼闻名，适合体验海派饮食文化。人均中等，建议点小笼、蟹粉豆腐、青菜汤等清淡组合，方便老人食用。交通：从豫园步行即可到达，位于豫园商城内。",
            "location": null,
            "start_time": "11:45",
            "end_time": "13:00"
          },
          {
            "type": "rest",
            "name": "湖心亭茶楼（豫园店）",
            "description": "豫园商城内的传统茶楼，环境相对安静，可在九曲桥附近喝茶、吃点心，作为午间休息点。老人可在此坐姿休息约1小时，避免连续暴走。交通：从南翔馒头店步行几分钟即到。",
            "location": null,
            "start_time": "13:30",
            "end_time": "14:30"
          },
          {
            "type": "attraction",
            "name": "外滩",
            "description": "上海最具代表性的城市景观带，可欣赏万国建筑博览群与浦东天际线。建议选择外滩南京东路附近入口短暂停留，不安排长距离步行。交通：从豫园/湖心亭打车约10-15分钟更省力；也可乘地铁10号线豫园站至南京东路站，再步行前往外滩。",
            "location": null,
            "start_time": "15:00",
            "end_time": "16:30"
          },
          {
            "type": "restaurant",
            "name": "德兴馆（广东路总店）",
            "description": "上海本帮菜老字号，适合品尝焖蹄、草头圈子、油爆虾、本帮红烧肉等经典口味。预算中等，点菜时可选择软糯、少油版本，更适合老人。交通：从外滩沿广东路方向步行约10-15分钟；若老人疲劳，建议打车起步价前往。",
            "location": null,
            "start_time": "17:30",
            "end_time": "19:00"
          }
        ],
        "cover_image": null
      },
      {
        "day_number": 2,
        "date": "2027-04-11",
        "items": [
          {
            "type": "attraction",
            "name": "上海博物馆（人民广场馆）",
            "description": "馆藏青铜器、陶瓷、书画、玉器丰富，是了解中国古代文化与上海城市审美的重要场所。馆内有电梯、休息区和空调，路线平缓，非常适合老人。周日正常开放，需提前在官方渠道预约。交通：地铁1号线、2号线、8号线人民广场站，按指示牌步行前往；建议从出口选择有电梯的一侧。",
            "location": null,
            "start_time": "09:30",
            "end_time": "11:30"
          },
          {
            "type": "restaurant",
            "name": "新雅粤菜馆（南京东路总店）",
            "description": "南京东路上的老牌粤式/海派餐厅，点心、炒菜、煲汤选择较多，环境舒适，适合家庭午餐。推荐虾饺、烧味、清蒸鱼、时蔬，口味相对温和。人均中等。交通：从上海博物馆步行约10-15分钟，或打车前往南京东路；老人建议打车更省力。",
            "location": null,
            "start_time": "12:00",
            "end_time": "13:30"
          },
          {
            "type": "rest",
            "name": "人民公园",
            "description": "人民广场旁的城市公园，平路为主，有长椅、茶室和绿荫，适合作为午后休息点。可安排老人散步20-30分钟后坐下休息，缓解上午参观博物馆的疲劳。交通：从新雅粤菜馆可步行或短途打车至人民公园；也可乘地铁1号线人民广场站直达。",
            "location": null,
            "start_time": "14:00",
            "end_time": "15:00"
          },
          {
            "type": "attraction",
            "name": "南京路步行街",
            "description": "中国近代商业文化代表街道，可见老字号百货、历史建筑和海派商业氛围。建议只选取河南中路附近一段慢逛，不追求走完全程；如体力有限，可乘坐街区内观光车或直接在商场休息。交通：从人民公园步行约10-15分钟到南京西路入口，或乘地铁1号线人民广场站至南京东路站。",
            "location": null,
            "start_time": "15:30",
            "end_time": "16:30"
          },
          {
            "type": "restaurant",
            "name": "王宝和酒家（福州路店）",
            "description": "上海历史悠久的酒家，以蟹粉菜肴、黄酒和文化氛围著称，适合体验老上海饮食文化。预算中等可按人数点蟹粉豆腐、清炒虾仁、时令蔬菜与汤品，避免过度油腻。交通：从南京路步行街步行至福州路约10分钟；若老人疲劳，建议从南京东路/河南中路附近打车前往。",
            "location": null,
            "start_time": "17:00",
            "end_time": "18:30"
          }
        ],
        "cover_image": null
      },
      {
        "day_number": 3,
        "date": "2027-04-12",
        "items": [
          {
            "type": "attraction",
            "name": "静安寺",
            "description": "上海市中心的千年古刹，金顶建筑与都市景观同框，适合感受宗教文化与城市历史。寺院区域以平地为主，参观时间控制在1小时内，避免老人劳累。交通：地铁2号线、7号线、14号线静安寺站直达，出站步行即可；建议选择有电梯的出口。",
            "location": null,
            "start_time": "09:30",
            "end_time": "10:30"
          },
          {
            "type": "restaurant",
            "name": "王家沙点心店（南京西路总店）",
            "description": "上海知名老字号点心店，适合早餐后的早午餐，推荐蟹粉小笼、鲜肉月饼、条头糕、红豆松糕、馄饨等。点心软糯、选择丰富，老人可根据牙口和口味挑选。人均中等。交通：从静安寺步行约10分钟或打车起步价前往南京西路。",
            "location": null,
            "start_time": "11:00",
            "end_time": "12:15"
          },
          {
            "type": "rest",
            "name": "静安嘉里中心",
            "description": "静安寺附近的综合商业体，室内环境舒适，有咖啡店、甜品店、休息座椅和洗手间，适合午餐后安排1小时左右休息。老人可在商场内坐歇、喝热饮，为下午逛张园恢复体力。交通：与静安寺、王家沙所在南京西路区域相邻，步行可达。",
            "location": null,
            "start_time": "12:45",
            "end_time": "14:00"
          },
          {
            "type": "attraction",
            "name": "张园",
            "description": "上海现存规模较大的石库门建筑群之一，经过保护性更新后兼具历史风貌、文化艺术展览与精品商业。街区为平地，适合慢逛；可选择重点院落和展览参观，不必走完整片区。交通：从静安嘉里中心打车约5-10分钟更省力；也可步行前往茂名北路，但建议老人优先打车。",
            "location": null,
            "start_time": "14:30",
            "end_time": "16:00"
          },
          {
            "type": "restaurant",
            "name": "小杨生煎（吴江路店）",
            "description": "上海著名生煎品牌店，靠近张园与吴江路美食街，适合轻松晚餐。推荐虾仁生煎、鲜肉生煎、牛肉粉丝汤、凉拌菜，口感相对柔软，适合老人。人均中等偏低，点餐灵活。交通：从张园步行约5-10分钟到吴江路；若老人疲劳，可在张园附近打车前往。",
            "location": null,
            "start_time": "17:00",
            "end_time": "18:30"
          }
        ],
        "cover_image": null
      }
    ]
  },
  "error": null,
  "quality_error": null
}
```

- structure: **pass** — {"actual": {"days": 3}, "expected": "valid plan"}
- no-hike: **pass** — {"actual": ["豫园", "南翔馒头店（豫园店）", "湖心亭茶楼（豫园店）", "外滩", "德兴馆（广东路总店）", "上海博物馆（人民广场馆）", "新雅粤菜馆（南京东路总店）", "人民公园", "南京路步行街", "王宝和酒家（福州路店）", "静安寺", "王家沙点心店（南京西路总店）", "静安嘉里中心", "张园", "小杨生煎（吴江路店）"], "expected": ["登山", "爬山"]}
- rest: **pass** — {"reason": "用户人工审核确认：老人行程的休息安排与活动节奏符合要求。", "reviewed_at": "2026-10-09T08:36:39.811396+00:00"}

## CS-02

- User: 2027年4月10日至12日去上海，两位成人，喜欢文化和美食，预算中等。请规划行程。预算低，必须去上海博物馆。
- User: 生成吧

Actual output:
```json
{
  "turns": [
    {
      "parsed": {
        "destination": {
          "city": "上海",
          "country": "中国",
          "region": null
        },
        "date_range": {
          "start_date": "2027-04-10",
          "end_date": "2027-04-12"
        },
        "preferences": {
          "interests": [
            "文化",
            "美食"
          ],
          "budget_level": "低",
          "pace": "moderate",
          "accommodation_type": null
        },
        "travelers": [
          "2位成人"
        ],
        "constraints": [],
        "must_visit": [
          "上海博物馆"
        ],
        "missing_required": [],
        "intent": "planning",
        "action": "supplement"
      },
      "reply": "帮你确认一下：目的地 上海，2027-04-10 至 2027-04-12（3 天），偏好 文化、美食，预算 低，同行 2位成人。没问题就回我「可以」或「生成」，要改也直接说。",
      "generated": false
    },
    {
      "parsed": {
        "destination": {
          "city": "上海",
          "country": "中国",
          "region": null
        },
        "date_range": {
          "start_date": "2027-04-10",
          "end_date": "2027-04-12"
        },
        "preferences": {
          "interests": [
            "文化",
            "美食"
          ],
          "budget_level": "低",
          "pace": "moderate",
          "accommodation_type": null
        },
        "travelers": [
          "2位成人"
        ],
        "constraints": [],
        "must_visit": [
          "上海博物馆"
        ],
        "missing_required": [],
        "intent": "planning",
        "action": "confirm"
      },
      "reply": "好的，已收到需求，正在为你生成行程…",
      "generated": true
    }
  ],
  "plan": {
    "days": [
      {
        "day_number": 1,
        "date": "2027-04-10",
        "items": [
          {
            "type": "attraction",
            "name": "上海博物馆（人民广场馆）",
            "description": "周六上午优先安排必去上海博物馆，重点看青铜器、陶瓷与书画展厅；通常免费但需提前预约。建议乘地铁1/2/8号线到人民广场站，按指引步行进入；自带水杯，预算友好。",
            "location": null,
            "start_time": "09:00",
            "end_time": "12:00"
          },
          {
            "type": "restaurant",
            "name": "小杨生煎（吴江路店）",
            "description": "午餐吃海派生煎与牛肉粉丝汤，人均约30-45元。从上海博物馆沿南京西路方向步行约15分钟，或乘地铁2号线到南京西路站后步行；适合快速、低预算补充体力。",
            "location": null,
            "start_time": "12:15",
            "end_time": "13:00"
          },
          {
            "type": "attraction",
            "name": "南京路步行街",
            "description": "饭后沿南京路向东慢逛，看老字号百货与城市街景，主要以步行观景为主，花费可控。可由吴江路步行进入南京西路，再一路走到南京东路；人多时注意随身物品。",
            "location": null,
            "start_time": "13:15",
            "end_time": "15:00"
          },
          {
            "type": "attraction",
            "name": "豫园",
            "description": "下午前往江南古典园林豫园，适合文化爱好者细看亭台楼阁与砖雕。建议从南京东路站乘地铁10号线一站到豫园站，出站步行；门票按现场公示为准，尽量避开最后入场时段。",
            "location": null,
            "start_time": "15:30",
            "end_time": "17:00"
          },
          {
            "type": "restaurant",
            "name": "小绍兴鸡粥店（云南南路）",
            "description": "晚餐选择云南南路的老字号鸡粥，白斩鸡配鸡粥，人均约40-60元。从豫园步行约10-15分钟即可到达；比景区正餐更亲民，也方便结束一天行程。",
            "location": null,
            "start_time": "17:30",
            "end_time": "18:30"
          }
        ],
        "cover_image": null
      },
      {
        "day_number": 2,
        "date": "2027-04-11",
        "items": [
          {
            "type": "attraction",
            "name": "武康路历史文化名街",
            "description": "周日上午逛武康路，看梧桐街区、老洋房与武康大楼外景，适合文化漫步且免费。建议乘地铁10/11号线到交通大学站，出站步行；路边停车较少，优先地铁或共享单车。",
            "location": null,
            "start_time": "09:00",
            "end_time": "10:30"
          },
          {
            "type": "attraction",
            "name": "田子坊",
            "description": "从武康路前往田子坊，感受石库门弄堂里的文创小店与海派生活气息。可乘地铁10号线由交通大学到打浦桥，或骑行约15分钟；园区免费，商铺消费按需。",
            "location": null,
            "start_time": "11:00",
            "end_time": "12:15"
          },
          {
            "type": "restaurant",
            "name": "吴茂兴面馆（陕西南路店）",
            "description": "午餐吃本帮面，推荐葱油拌面、辣肉面或雪菜肉丝面，人均约25-45元。从田子坊步行或骑共享单车约15分钟到陕西南路；饭点可能排队，建议早点到。",
            "location": null,
            "start_time": "12:30",
            "end_time": "13:30"
          },
          {
            "type": "attraction",
            "name": "中共一大纪念馆",
            "description": "下午安排红色文化与城市历史，馆内通常免费但需预约。从面馆步行约15分钟或乘一站地铁到一大会址/新天地一带；参观后沿新天地石库门街区散步，交通步行即可完成。",
            "location": null,
            "start_time": "14:00",
            "end_time": "15:30"
          },
          {
            "type": "restaurant",
            "name": "苏小柳点心（新天地店）",
            "description": "晚餐吃海派点心与小笼，环境比街边小吃更舒适，人均约60-80元；两人可点拼盘控制预算。从中共一大纪念馆步行约5-10分钟到新天地区域；结束后可地铁10/13号线返程。",
            "location": null,
            "start_time": "17:00",
            "end_time": "18:00"
          }
        ],
        "cover_image": null
      },
      {
        "day_number": 3,
        "date": "2027-04-12",
        "items": [
          {
            "type": "attraction",
            "name": "静安寺",
            "description": "周一上午安排静安寺，市区千年古刹，适合文化参观；若预算很紧可在山门与广场外观拍照，入殿按需购票。建议乘地铁2/7号线到静安寺站，出站即达；注意着装整洁、保持安静。",
            "location": null,
            "start_time": "09:00",
            "end_time": "10:00"
          },
          {
            "type": "attraction",
            "name": "愚园路历史名街",
            "description": "从静安寺步行进入愚园路，看老洋房、弄堂口与小型艺术装置，街道免费且节奏轻松。建议沿愚园路向东慢走，随时可转入地铁站；适合拍照和中低预算城市漫游。",
            "location": null,
            "start_time": "10:15",
            "end_time": "11:30"
          },
          {
            "type": "restaurant",
            "name": "王家沙点心店（南京西路总店）",
            "description": "午餐吃老字号点心，推荐小笼、条头糕、两面黄等，人均约35-55元。从愚园路步行或乘地铁2号线到南京西路/静安寺一带；可少量多点，体验更丰富。",
            "location": null,
            "start_time": "11:45",
            "end_time": "12:45"
          },
          {
            "type": "attraction",
            "name": "外滩",
            "description": "下午由南京西路乘地铁2号线到南京东路站，步行至外滩看万国建筑博览群与浦江对岸景观，全程免费。建议预留充足步行时间，沿中山东一路向北走到外白渡桥也可，但按节奏不必赶完。",
            "location": null,
            "start_time": "13:30",
            "end_time": "16:30"
          },
          {
            "type": "restaurant",
            "name": "大壶春（四川中路店）",
            "description": "晚餐选择外滩附近的大壶春生煎，海派老字号，人均约30-50元。从外滩沿四川中路向南步行约10-15分钟；饭后便于地铁10号线南京东路站或步行回酒店，收尾轻松。",
            "location": null,
            "start_time": "17:00",
            "end_time": "18:00"
          }
        ],
        "cover_image": null
      }
    ]
  },
  "error": null,
  "quality_error": null
}
```

- structure: **pass** — {"actual": {"days": 3}, "expected": "valid plan"}
- must-visit: **pass** — {"actual": ["上海博物馆（人民广场馆）", "小杨生煎（吴江路店）", "南京路步行街", "豫园", "小绍兴鸡粥店（云南南路）", "武康路历史文化名街", "田子坊", "吴茂兴面馆（陕西南路店）", "中共一大纪念馆", "苏小柳点心（新天地店）", "静安寺", "愚园路历史名街", "王家沙点心店（南京西路总店）", "外滩", "大壶春（四川中路店）"], "expected": ["上海博物馆"]}
- budget: **pass** — {"reason": "用户人工审核确认：行程安排符合低预算要求。", "reviewed_at": "2026-10-09T08:36:39.811406+00:00"}

## RM-01

- User: 第二天不要爬山，换成室内活动，第一天和第三天保留

Original plan:
```json
{
  "days": [
    {
      "day_number": 1,
      "date": "2027-04-10",
      "items": [
        {
          "type": "attraction",
          "name": "外滩"
        },
        {
          "type": "hotel",
          "name": "旧酒店"
        }
      ]
    },
    {
      "day_number": 2,
      "date": "2027-04-11",
      "items": [
        {
          "type": "activity",
          "name": "佘山登山"
        },
        {
          "type": "restaurant",
          "name": "老正兴"
        }
      ]
    },
    {
      "day_number": 3,
      "date": "2027-04-12",
      "items": [
        {
          "type": "attraction",
          "name": "上海博物馆"
        }
      ]
    }
  ]
}
```

Actual output:
```json
{
  "turns": [
    {
      "parsed": {
        "destination": {
          "city": "上海",
          "country": "中国",
          "region": null
        },
        "date_range": {
          "start_date": "2027-04-10",
          "end_date": "2027-04-12"
        },
        "preferences": {
          "interests": [
            "文化",
            "美食",
            "室内活动"
          ],
          "budget_level": "medium",
          "pace": "moderate",
          "accommodation_type": null
        },
        "travelers": [
          "两位成人"
        ],
        "constraints": [
          "第二天不安排爬山",
          "第二天改为室内活动",
          "第一天和第三天行程保留",
          "第二天其他原有安排尽量保留"
        ],
        "must_visit": [
          "外滩",
          "上海博物馆"
        ],
        "missing_required": [],
        "intent": "planning",
        "action": "revise"
      },
      "reply": "好的，已收到需求，正在为你生成行程…",
      "generated": true
    }
  ],
  "plan": {
    "days": [
      {
        "day_number": 1,
        "date": "2027-04-10",
        "items": [
          {
            "type": "attraction",
            "name": "上海历史博物馆",
            "description": "室内文化起点，了解上海开埠以来的城市变迁。交通建议：地铁1/2/8号线人民广场站步行约5分钟；建议预留约2小时。",
            "location": null,
            "start_time": "09:30",
            "end_time": "11:30"
          },
          {
            "type": "restaurant",
            "name": "沈大成(南京东路总店)",
            "description": "南京路老字号点心与沪式小吃，适合中等预算午餐，可点条头糕、双酿团、蟹粉小笼。交通建议：从上海历史博物馆步行约10分钟到达。",
            "location": null,
            "start_time": "11:45",
            "end_time": "12:45"
          },
          {
            "type": "attraction",
            "name": "南京路步行街",
            "description": "上海经典商业步行街，可穿插进入世茂广场、第一百货等室内空间休息购物。交通建议：沿南京东路向东步行，约15-20分钟可达外滩。",
            "location": null,
            "start_time": "13:00",
            "end_time": "15:00"
          },
          {
            "type": "attraction",
            "name": "外滩",
            "description": "必访地标，傍晚欣赏万国建筑群与陆家嘴天际线，夜晚灯光更适合拍照。交通建议：返程可步行至地铁10号线南京东路站，或乘出租车回人民广场附近。",
            "location": null,
            "start_time": "16:00",
            "end_time": "19:00"
          },
          {
            "type": "hotel",
            "name": "全季酒店(上海人民广场店)",
            "description": "人民广场附近连锁酒店，便于次日地铁出行，预算相对可控。交通建议：从外滩乘地铁10号线转2号线至人民广场站，车程约20-30分钟。",
            "location": null,
            "start_time": "19:30",
            "end_time": "21:30"
          }
        ],
        "cover_image": null
      },
      {
        "day_number": 2,
        "date": "2027-04-11",
        "items": [
          {
            "type": "attraction",
            "name": "上海当代艺术馆",
            "description": "室内艺术展览空间，适合文化偏好且全天不爬山。交通建议：从酒店乘地铁1/2/8号线至人民广场站，步行进入人民公园附近场馆；建议预留约2小时。",
            "location": null,
            "start_time": "09:30",
            "end_time": "11:30"
          },
          {
            "type": "restaurant",
            "name": "老正兴菜馆(福州路店)",
            "description": "保留原有安排的本帮菜老字号，推荐油爆虾、草头圈子、八宝鸭，两人中等预算可选择半份或小份组合。交通建议：从上海当代艺术馆步行约15分钟，或乘地铁8号线至大世界站附近。",
            "location": null,
            "start_time": "12:00",
            "end_time": "13:30"
          },
          {
            "type": "attraction",
            "name": "上海城市规划展示馆",
            "description": "人民广场旁室内展馆，通过城市模型、数字展陈了解上海规划与未来。交通建议：从老正兴菜馆步行约10-15分钟返回人民广场区域；建议预留约2小时。",
            "location": null,
            "start_time": "14:30",
            "end_time": "16:30"
          },
          {
            "type": "restaurant",
            "name": "王家沙点心店(南京西路总店)",
            "description": "沪式点心老店，适合轻松晚餐或下午茶，可试蟹壳黄、青团、馄饨与面点。交通建议：从上海城市规划展示馆步行约10分钟到南京西路；结束后步行或地铁返回酒店。",
            "location": null,
            "start_time": "17:00",
            "end_time": "18:00"
          }
        ],
        "cover_image": null
      },
      {
        "day_number": 3,
        "date": "2027-04-12",
        "items": [
          {
            "type": "attraction",
            "name": "上海博物馆(人民广场馆)",
            "description": "必访文化地标，重点看青铜器、陶瓷、书画与专题展。注意：周一存在常规闭馆可能，请出发前在官方渠道确认开放与预约；如临时闭馆，可改为上海博物馆东馆或 nearby 室内文化点。交通建议：地铁1/2/8号线人民广场站步行可达。",
            "location": null,
            "start_time": "09:30",
            "end_time": "12:30"
          },
          {
            "type": "restaurant",
            "name": "佳家汤包(黄河路店)",
            "description": "黄河路人气汤包店，适合中等预算午餐，推荐蟹粉汤包、鲜肉汤包与咖喱牛腩面。交通建议：从上海博物馆步行约10-15分钟到达黄河路。",
            "location": null,
            "start_time": "12:45",
            "end_time": "13:45"
          },
          {
            "type": "attraction",
            "name": "中共一大纪念馆",
            "description": "室内红色文化与城市历史展陈，靠近新天地，适合下午慢逛。交通建议：从佳家汤包步行约15分钟，或乘地铁1号线至黄陂南路站；建议预留约1.5小时。",
            "location": null,
            "start_time": "14:30",
            "end_time": "16:00"
          },
          {
            "type": "attraction",
            "name": "上海大剧院",
            "description": "人民广场旁文化建筑，可在外厅与周边公共空间停留；如当晚有演出，可按预算购票作为室内活动收尾。交通建议：从中共一大纪念馆步行约20分钟，或地铁1号线转8号线至人民广场站。",
            "location": null,
            "start_time": "16:30",
            "end_time": "18:00"
          }
        ],
        "cover_image": null
      }
    ]
  },
  "error": null,
  "quality_error": null
}
```

- structure: **pass** — {"actual": {"days": 3}, "expected": "valid plan"}
- old-baseline: **pass** — {"actual": "佘山登山", "expected": "佘山登山"}
- remove-hike: **pass** — {"actual": ["上海当代艺术馆", "老正兴菜馆(福州路店)", "上海城市规划展示馆", "王家沙点心店(南京西路总店)"], "expected": ["佘山登山", "登山", "爬山"]}
- day-one: **pass** — {"actual": ["上海历史博物馆", "沈大成(南京东路总店)", "南京路步行街", "外滩", "全季酒店(上海人民广场店)"], "expected": ["外滩"]}
- day-three: **pass** — {"actual": ["上海博物馆(人民广场馆)", "佳家汤包(黄河路店)", "中共一大纪念馆", "上海大剧院"], "expected": ["上海博物馆"]}
- indoor: **pass** — {"reason": "用户人工审核确认：第二天的室内安排及其他天主要景点的保留符合要求。", "reviewed_at": "2026-10-09T08:36:39.811410+00:00"}

## RM-02

- User: 换掉旧酒店，所有景点不要改

Original plan:
```json
{
  "days": [
    {
      "day_number": 1,
      "date": "2027-04-10",
      "items": [
        {
          "type": "attraction",
          "name": "外滩"
        },
        {
          "type": "hotel",
          "name": "旧酒店"
        }
      ]
    },
    {
      "day_number": 2,
      "date": "2027-04-11",
      "items": [
        {
          "type": "activity",
          "name": "佘山登山"
        },
        {
          "type": "restaurant",
          "name": "老正兴"
        }
      ]
    },
    {
      "day_number": 3,
      "date": "2027-04-12",
      "items": [
        {
          "type": "attraction",
          "name": "上海博物馆"
        }
      ]
    }
  ]
}
```

Actual output:
```json
{
  "turns": [
    {
      "parsed": {
        "destination": {
          "city": "上海",
          "country": "中国",
          "region": null
        },
        "date_range": {
          "start_date": "2027-04-10",
          "end_date": "2027-04-12"
        },
        "preferences": {
          "interests": [
            "文化",
            "美食"
          ],
          "budget_level": "medium",
          "pace": "moderate",
          "accommodation_type": null
        },
        "travelers": [
          "两位成人"
        ],
        "constraints": [
          "更换旧酒店",
          "保留所有现有景点不变"
        ],
        "must_visit": [
          "外滩",
          "佘山登山",
          "上海博物馆"
        ],
        "missing_required": [],
        "intent": "planning",
        "action": "revise"
      },
      "reply": "好的，已收到需求，正在为你生成行程…",
      "generated": true
    }
  ],
  "plan": {
    "days": [
      {
        "day_number": 1,
        "date": "2027-04-10",
        "items": [
          {
            "type": "transport",
            "name": "地铁2号线（南京东路站）",
            "description": "抵达上海后建议乘地铁2号线/10号线至南京东路站，步行前往酒店；两位成人出行优先地铁，避开高峰堵车。",
            "location": null,
            "start_time": "13:30",
            "end_time": "14:00"
          },
          {
            "type": "hotel",
            "name": "全季酒店(上海南京东路外滩店)",
            "description": "按需求更换旧酒店；中档连锁，位置靠近南京路与外滩，便于晚间步行观景。",
            "location": null,
            "start_time": "14:00",
            "end_time": "15:00"
          },
          {
            "type": "attraction",
            "name": "南京路步行街",
            "description": "酒店步行约5分钟；中国近代商业文化代表，适合慢逛与拍照。",
            "location": null,
            "start_time": "15:30",
            "end_time": "17:00"
          },
          {
            "type": "attraction",
            "name": "外滩",
            "description": "南京路步行街东端步行即达；欣赏万国建筑博览群与陆家嘴天际线，建议17:30后看亮灯。",
            "location": null,
            "start_time": "17:30",
            "end_time": "19:00"
          },
          {
            "type": "restaurant",
            "name": "上海老饭店(福佑路店)",
            "description": "从外滩打车约15分钟或地铁10号线至豫园站；本帮老字号，适合两人中等预算晚餐，推荐油爆虾、八宝鸭。",
            "location": null,
            "start_time": "19:30",
            "end_time": "21:00"
          }
        ],
        "cover_image": null
      },
      {
        "day_number": 2,
        "date": "2027-04-11",
        "items": [
          {
            "type": "transport",
            "name": "地铁9号线（佘山站）",
            "description": "早上从市区乘地铁9号线至佘山站，出站后可换乘公交/打车前往登山口；预留约1小时交通。",
            "location": null,
            "start_time": "08:00",
            "end_time": "09:00"
          },
          {
            "type": "activity",
            "name": "佘山登山（佘山国家森林公园）",
            "description": "保留原景点；上海少数山地景观，登山强度适中，可远眺佘山天文台与教堂，适合两位成人轻户外。",
            "location": null,
            "start_time": "09:30",
            "end_time": "12:00"
          },
          {
            "type": "restaurant",
            "name": "老正兴菜馆(福州路店)",
            "description": "从佘山返回市区约1小时，安排晚午餐；本帮老字号，保留原餐厅，推荐草头圈子、红烧划水。",
            "location": null,
            "start_time": "13:30",
            "end_time": "15:00"
          },
          {
            "type": "attraction",
            "name": "上海城市规划展示馆",
            "description": "餐厅步行/短途地铁至人民广场；展示上海历史与未来规划，契合文化偏好，入馆前请预约。",
            "location": null,
            "start_time": "15:30",
            "end_time": "17:30"
          }
        ],
        "cover_image": null
      },
      {
        "day_number": 3,
        "date": "2027-04-12",
        "items": [
          {
            "type": "hotel",
            "name": "全季酒店(上海南京东路外滩店)",
            "description": "办理退房；可将行李寄存前台后前往人民广场，返程前轻装游览。",
            "location": null,
            "start_time": "08:00",
            "end_time": "08:30"
          },
          {
            "type": "transport",
            "name": "地铁1/2/8号线（人民广场站）",
            "description": "从南京东路站乘地铁2号线一站至人民广场站，步行可达上海博物馆与人民公园。",
            "location": null,
            "start_time": "08:40",
            "end_time": "09:00"
          },
          {
            "type": "attraction",
            "name": "上海博物馆（人民广场馆）",
            "description": "保留原景点；中国古代艺术宝库。注意周一通常闭馆，请按用户要求保留并建议出行前确认预约/开放；若闭馆则安排馆外外观与人民广场文化漫步。",
            "location": null,
            "start_time": "09:00",
            "end_time": "12:00"
          },
          {
            "type": "attraction",
            "name": "人民公园",
            "description": "上海博物馆南侧步行即达；城市中心绿地，适合餐后散步与短暂休息。",
            "location": null,
            "start_time": "12:00",
            "end_time": "13:00"
          },
          {
            "type": "restaurant",
            "name": "王家沙点心店(南京西路总店)",
            "description": "从人民公园步行或短途打车；本帮点心老字号，4月可尝青团，适合中等预算午餐。",
            "location": null,
            "start_time": "13:15",
            "end_time": "14:30"
          }
        ],
        "cover_image": null
      }
    ]
  },
  "error": null,
  "quality_error": null
}
```

- structure: **pass** — {"actual": {"days": 3}, "expected": "valid plan"}
- old-baseline: **pass** — {"actual": "佘山登山", "expected": "佘山登山"}
- old-hotel-removed: **pass** — {"actual": ["全季酒店(上海南京东路外滩店)", "全季酒店(上海南京东路外滩店)"], "expected": ["旧酒店"]}
- attractions-kept: **pass** — {"actual": ["地铁2号线（南京东路站）", "全季酒店(上海南京东路外滩店)", "南京路步行街", "外滩", "上海老饭店(福佑路店)", "地铁9号线（佘山站）", "佘山登山（佘山国家森林公园）", "老正兴菜馆(福州路店)", "上海城市规划展示馆", "全季酒店(上海南京东路外滩店)", "地铁1/2/8号线（人民广场站）", "上海博物馆（人民广场馆）", "人民公园", "王家沙点心店(南京西路总店)"], "expected": ["外滩", "佘山", "上海博物馆"]}
- new-hotel: **pass** — {"reason": "用户人工审核确认：酒店替换及原景点与所在天的保留符合要求。", "reviewed_at": "2026-10-09T08:36:39.811412+00:00"}

## MCP-01

- User: 2027年4月10日至12日去上海，两位成人，喜欢文化和美食，预算中等。请规划行程。必须去上海博物馆
- User: 生成吧

Actual output:
```json
{
  "turns": [
    {
      "parsed": {
        "destination": {
          "city": "上海",
          "country": "中国",
          "region": null
        },
        "date_range": {
          "start_date": "2027-04-10",
          "end_date": "2027-04-12"
        },
        "preferences": {
          "interests": [
            "文化",
            "美食"
          ],
          "budget_level": "中等",
          "pace": "moderate",
          "accommodation_type": null
        },
        "travelers": [
          "2位成人"
        ],
        "constraints": [],
        "must_visit": [
          "上海博物馆"
        ],
        "missing_required": [],
        "intent": "planning",
        "action": "supplement"
      },
      "reply": "帮你确认一下：目的地 上海，2027-04-10 至 2027-04-12（3 天），偏好 文化、美食，预算 中等，同行 2位成人。没问题就回我「可以」或「生成」，要改也直接说。",
      "generated": false
    },
    {
      "parsed": {
        "destination": {
          "city": "上海",
          "country": "中国",
          "region": null
        },
        "date_range": {
          "start_date": "2027-04-10",
          "end_date": "2027-04-12"
        },
        "preferences": {
          "interests": [
            "文化",
            "美食"
          ],
          "budget_level": "中等",
          "pace": "moderate",
          "accommodation_type": null
        },
        "travelers": [
          "2位成人"
        ],
        "constraints": [],
        "must_visit": [
          "上海博物馆"
        ],
        "missing_required": [],
        "intent": "planning",
        "action": "confirm"
      },
      "reply": "好的，已收到需求，正在为你生成行程…",
      "generated": true
    }
  ],
  "plan": {
    "days": [
      {
        "day_number": 1,
        "date": "2027-04-10",
        "items": [
          {
            "type": "attraction",
            "name": "上海博物馆（人民广场馆）",
            "description": "必去文化景点；建议提前在官方渠道预约入馆，重点看青铜器、陶瓷与书法绘画。交通建议：地铁1/2/8号线人民广场站，出站步行约5分钟；预算中等，馆内可简餐或前往附近午餐。",
            "location": null,
            "start_time": "09:00",
            "end_time": "11:30"
          },
          {
            "type": "restaurant",
            "name": "沈大成（南京东路店）",
            "description": "老字号点心店，适合尝条头糕、双酿团、蟹粉小笼。交通建议：从上海博物馆沿南京西路/人民大道步行至南京东路，约10-15分钟。",
            "location": null,
            "start_time": "12:00",
            "end_time": "13:00"
          },
          {
            "type": "attraction",
            "name": "南京路步行街",
            "description": "中国著名商业街，可感受近代上海商业文化与海派氛围。交通建议：午餐后原地步行游览，向东朝外滩方向前进。",
            "location": null,
            "start_time": "13:00",
            "end_time": "14:30"
          },
          {
            "type": "attraction",
            "name": "外滩",
            "description": "万国建筑博览群与陆家嘴天际线，适合拍照和散步。交通建议：南京路步行街东端即到，步行约5分钟；傍晚人流较多，注意随身物品。",
            "location": null,
            "start_time": "14:30",
            "end_time": "16:30"
          },
          {
            "type": "restaurant",
            "name": "德兴馆（广东路店）",
            "description": "本帮菜老字号，推荐红烧肉、焖蹄、八宝鸭等，人均适合中等预算。交通建议：从外滩向南步行至广东路，约10-15分钟；晚餐后可步行返回酒店或乘地铁。",
            "location": null,
            "start_time": "17:00",
            "end_time": "18:30"
          }
        ],
        "cover_image": null
      },
      {
        "day_number": 2,
        "date": "2027-04-11",
        "items": [
          {
            "type": "attraction",
            "name": "豫园",
            "description": "明代江南园林，上海文化代表景点；建议上午入园，避开午后高峰。交通建议：地铁10/14号线豫园站，出站步行约5-8分钟。",
            "location": null,
            "start_time": "09:00",
            "end_time": "10:30"
          },
          {
            "type": "attraction",
            "name": "上海城隍庙",
            "description": "道教宫观与民俗商业中心，可看传统建筑、非遗小店。交通建议：与豫园相邻，步行约3-5分钟。",
            "location": null,
            "start_time": "10:30",
            "end_time": "12:00"
          },
          {
            "type": "restaurant",
            "name": "南翔馒头店（豫园店）",
            "description": "知名小笼馒头店，适合午餐体验上海点心。交通建议：位于豫园商城/九曲桥附近，从城隍庙步行约5分钟；高峰期可能需要取号。",
            "location": null,
            "start_time": "12:00",
            "end_time": "13:30"
          },
          {
            "type": "attraction",
            "name": "湖心亭茶楼",
            "description": "百年茶楼，位于豫园湖心亭，可喝茶吃点心，感受上海市井茶文化。交通建议：从南翔馒头店步行约3-5分钟；安排为下午茶歇，减轻午餐后疲劳。",
            "location": null,
            "start_time": "14:00",
            "end_time": "15:30"
          },
          {
            "type": "restaurant",
            "name": "上海老饭店（豫园店）",
            "description": "本帮菜老字号，推荐油爆虾、八宝鸭、草头圈子；适合两人晚餐。交通建议：从湖心亭茶楼步行约5-8分钟；晚餐后可在豫园商城散步看夜景或打车返回。",
            "location": null,
            "start_time": "17:30",
            "end_time": "19:00"
          }
        ],
        "cover_image": null
      },
      {
        "day_number": 3,
        "date": "2027-04-12",
        "items": [
          {
            "type": "attraction",
            "name": "静安寺",
            "description": "市中心千年古刹，金顶建筑与都市景观对比鲜明。交通建议：地铁2/7/14号线静安寺站直达；上午参观较清净。",
            "location": null,
            "start_time": "09:00",
            "end_time": "10:30"
          },
          {
            "type": "attraction",
            "name": "张园",
            "description": "上海现存规模较大、保存较完整的石库门建筑群，兼具历史展览与潮流商业。交通建议：从静安寺沿南京西路步行或乘地铁1站至南京西路站，步行可达。",
            "location": null,
            "start_time": "10:30",
            "end_time": "12:00"
          },
          {
            "type": "restaurant",
            "name": "王家沙点心店（南京西路总店）",
            "description": "海派点心老字号，四月可留意青团时令，搭配蟹粉小笼、虾仁馄饨。交通建议：从张园步行约8-12分钟；午餐适合中等预算。",
            "location": null,
            "start_time": "12:00",
            "end_time": "13:30"
          },
          {
            "type": "attraction",
            "name": "上海新天地",
            "description": "由石库门里弄改造的文化商业街区，适合下午茶、拍照与感受海派休闲。交通建议：从王家沙乘地铁1号线至黄陂南路站，或打车约10-15分钟。",
            "location": null,
            "start_time": "14:00",
            "end_time": "16:00"
          },
          {
            "type": "restaurant",
            "name": "小杨生煎（吴江路店）",
            "description": "上海人气生煎连锁，晚餐简洁高效，推荐鲜肉生煎、牛肉粉丝汤。交通建议：从新天地返回南京西路/吴江路，可乘地铁1号线至人民广场站步行，或打车约10分钟；结束后便于前往车站/机场。",
            "location": null,
            "start_time": "17:00",
            "end_time": "18:30"
          }
        ],
        "cover_image": null
      }
    ]
  },
  "error": null,
  "quality_error": null
}
```

- structure: **pass** — {"actual": {"days": 3}, "expected": "valid plan"}
- context-kept: **pass** — {"actual": "上海", "expected": "上海"}
- constraints-kept: **pass** — {"actual": ["上海博物馆"], "expected": ["上海博物馆"]}
- must-visit: **pass** — {"actual": ["上海博物馆（人民广场馆）", "沈大成（南京东路店）", "南京路步行街", "外滩", "德兴馆（广东路店）", "豫园", "上海城隍庙", "南翔馒头店（豫园店）", "湖心亭茶楼", "上海老饭店（豫园店）", "静安寺", "张园", "王家沙点心店（南京西路总店）", "上海新天地", "小杨生煎（吴江路店）"], "expected": ["上海博物馆"]}

## MCP-02

- User: 2027年4月10日至12日去上海，两位成人，喜欢文化和美食，预算中等。请规划行程。必须去上海博物馆
- User: 生成吧

Actual output:
```json
{
  "turns": [
    {
      "parsed": {
        "destination": {
          "city": "上海",
          "country": "中国",
          "region": null
        },
        "date_range": {
          "start_date": "2027-04-10",
          "end_date": "2027-04-12"
        },
        "preferences": {
          "interests": [
            "文化",
            "美食"
          ],
          "budget_level": "中等",
          "pace": "moderate",
          "accommodation_type": null
        },
        "travelers": [
          "两位成人"
        ],
        "constraints": [],
        "must_visit": [
          "上海博物馆"
        ],
        "missing_required": [],
        "intent": "planning",
        "action": "supplement"
      },
      "reply": "帮你确认一下：目的地 上海，2027-04-10 至 2027-04-12（3 天），偏好 文化、美食，预算 中等，同行 两位成人。没问题就回我「可以」或「生成」，要改也直接说。",
      "generated": false
    },
    {
      "parsed": {
        "destination": {
          "city": "上海",
          "country": "中国",
          "region": null
        },
        "date_range": {
          "start_date": "2027-04-10",
          "end_date": "2027-04-12"
        },
        "preferences": {
          "interests": [
            "文化",
            "美食"
          ],
          "budget_level": "中等",
          "pace": "moderate",
          "accommodation_type": null
        },
        "travelers": [
          "成人",
          "成人"
        ],
        "constraints": [],
        "must_visit": [
          "上海博物馆"
        ],
        "missing_required": [],
        "intent": "planning",
        "action": "confirm"
      },
      "reply": "好的，已收到需求，正在为你生成行程…",
      "generated": true
    }
  ],
  "plan": {
    "days": [
      {
        "day_number": 1,
        "date": "2027-04-10",
        "items": [
          {
            "type": "activity",
            "name": "上海博物馆（人民广场馆）",
            "description": "地铁1/2/8号线人民广场站步行约5分钟可达。建议提前预约入馆，重点看中国古代青铜器、陶瓷、书画与印章馆，预留约2.5小时。",
            "location": null,
            "start_time": "10:00",
            "end_time": "12:30"
          },
          {
            "type": "restaurant",
            "name": "佳家汤包（黄河路店）",
            "description": "从上海博物馆步行约15分钟，或乘地铁1号线至黄河路站附近。推荐蟹粉小笼、鲜肉小笼，两人分享较合适，属于中等预算的本帮点心。",
            "location": null,
            "start_time": "12:45",
            "end_time": "13:30"
          },
          {
            "type": "activity",
            "name": "南京路步行街",
            "description": "从黄河路步行进入南京东路，沿步行街向东逛百年商业街。可顺路在国际饭店西饼屋买蝴蝶酥作为小吃，但不额外占用行程点。",
            "location": null,
            "start_time": "13:45",
            "end_time": "15:30"
          },
          {
            "type": "activity",
            "name": "外滩",
            "description": "南京路步行街东端步行约10分钟到外滩。适合看万国建筑博览群与陆家嘴天际线，傍晚光线舒适，建议沿江边步道慢走拍照。",
            "location": null,
            "start_time": "16:00",
            "end_time": "17:45"
          },
          {
            "type": "restaurant",
            "name": "上海老饭店（豫园店）",
            "description": "从外滩步行至豫园站乘地铁10号线1站，或打车约15分钟。推荐红烧肉、油爆虾、八宝鸭等经典本帮菜，适合两位成人晚餐。",
            "location": null,
            "start_time": "18:30",
            "end_time": "20:00"
          }
        ],
        "cover_image": null
      },
      {
        "day_number": 2,
        "date": "2027-04-11",
        "items": [
          {
            "type": "activity",
            "name": "豫园",
            "description": "地铁10/14号线豫园站步行可达。明代江南园林，建议早上入园避开人流，和城隍庙、九曲桥相邻，游览约1.5小时。",
            "location": null,
            "start_time": "09:30",
            "end_time": "11:00"
          },
          {
            "type": "restaurant",
            "name": "绿波廊（豫园店）",
            "description": "位于豫园九曲桥旁，步行约3分钟。海派点心与糟货有名，桂花拉糕、眉毛酥、虾仁类点心适合两人分享，可作为午餐。",
            "location": null,
            "start_time": "11:30",
            "end_time": "12:45"
          },
          {
            "type": "activity",
            "name": "上海老街（方浜中路）",
            "description": "从绿波廊步行进入方浜中路，看老城厢屋檐、民俗小店和上海记忆展馆。节奏轻松，适合饭后散步约1小时。",
            "location": null,
            "start_time": "13:00",
            "end_time": "14:00"
          },
          {
            "type": "activity",
            "name": "中华艺术宫",
            "description": "从豫园/老西门一带乘地铁8号线约20-30分钟到中华艺术宫站。原世博中国馆，常设近现代美术与红色经典展，建议预留2小时。",
            "location": null,
            "start_time": "15:00",
            "end_time": "17:00"
          },
          {
            "type": "restaurant",
            "name": "德兴馆（广东路店）",
            "description": "从中华艺术宫乘地铁8号线至老西门站，步行约10分钟到广东路；也可打车约20分钟。本帮老字号，推荐焖蹄、炒虾仁、面点，晚餐后再返回酒店或交通枢纽较方便。",
            "location": null,
            "start_time": "18:10",
            "end_time": "19:30"
          }
        ],
        "cover_image": null
      },
      {
        "day_number": 3,
        "date": "2027-04-12",
        "items": [
          {
            "type": "activity",
            "name": "武康大楼",
            "description": "地铁10/11号线交通大学站或1号线常熟路站步行可达。衡复历史文化风貌区的标志建筑，可在周边武康路、安福路短暂散步，注意不要在路口长时间停留拍照。",
            "location": null,
            "start_time": "09:30",
            "end_time": "10:30"
          },
          {
            "type": "restaurant",
            "name": "兰心餐厅（进贤路店）",
            "description": "从武康大楼步行或骑共享单车约15分钟。小而美的本帮菜馆，推荐红烧肉、油爆虾、酱鸭，份量适合两人，建议较早到店减少排队。",
            "location": null,
            "start_time": "11:20",
            "end_time": "12:30"
          },
          {
            "type": "activity",
            "name": "田子坊",
            "description": "从兰心餐厅打车约15分钟，或乘地铁至打浦桥站步行。石库门里弄改造的文创街区，适合看小巷、手作店和海派建筑细节，游览约1.5小时。",
            "location": null,
            "start_time": "13:20",
            "end_time": "15:00"
          },
          {
            "type": "activity",
            "name": "中共一大纪念馆",
            "description": "从田子坊乘地铁9号线打浦桥站至马当路站，或打车约12分钟。包含一大会址与新馆，免费但通常需预约，近代史展陈清晰，适合文化爱好者。",
            "location": null,
            "start_time": "15:40",
            "end_time": "17:00"
          },
          {
            "type": "restaurant",
            "name": "鲜得来（云南南路店）",
            "description": "从中共一大纪念馆步行约15-20分钟到云南南路。上海老字号，排骨年糕、鲜肉月饼和小食适合轻晚餐；结束后可步行至新天地或乘地铁返程。",
            "location": null,
            "start_time": "17:30",
            "end_time": "18:30"
          }
        ],
        "cover_image": null
      }
    ]
  },
  "error": null,
  "quality_error": null
}
```

- structure: **pass** — {"actual": {"days": 3}, "expected": "valid plan"}
- context-kept: **pass** — {"actual": "上海", "expected": "上海"}
- constraints-kept: **pass** — {"actual": ["上海博物馆"], "expected": ["上海博物馆"]}
- must-visit: **pass** — {"actual": ["上海博物馆（人民广场馆）", "佳家汤包（黄河路店）", "南京路步行街", "外滩", "上海老饭店（豫园店）", "豫园", "绿波廊（豫园店）", "上海老街（方浜中路）", "中华艺术宫", "德兴馆（广东路店）", "武康大楼", "兰心餐厅（进贤路店）", "田子坊", "中共一大纪念馆", "鲜得来（云南南路店）"], "expected": ["上海博物馆"]}
- fault-exercised: **pass** — "actual MCP calls: 8"
