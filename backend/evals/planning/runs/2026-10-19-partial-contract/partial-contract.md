# Planning Eval — partial-revisions-v1

Mode: contract

| Dimension | Pass | Fail | Review | Error | Not exercised | Pass rate | Coverage |
|---|---:|---:|---:|---:|---:|---:|---:|
| diff_consistency | 13 | 0 | 0 | 0 | 0 | 1.0 | 1.0 |
| modification_requirements | 5 | 0 | 1 | 0 | 0 | 1.0 | 0.8333333333333334 |
| revision_derived | 13 | 0 | 0 | 0 | 0 | 1.0 | 1.0 |
| revision_outcome | 13 | 0 | 0 | 0 | 0 | 1.0 | 1.0 |
| untouched_preservation | 13 | 0 | 0 | 0 | 0 | 1.0 | 1.0 |

## PR-DAY

- User: 修改第二天

Original plan:
```json
{
  "id": "00000000-0000-0000-0000-000000000001",
  "user_id": "00000000-0000-0000-0000-000000000002",
  "conversation_id": "00000000-0000-0000-0000-000000000003",
  "destination": {
    "city": "杭州",
    "country": "中国",
    "region": null
  },
  "date_range": {
    "start_date": "2027-04-10",
    "end_date": "2027-04-11"
  },
  "preferences": {
    "interests": [
      "文化"
    ],
    "budget_level": "medium",
    "pace": "moderate",
    "accommodation_type": null
  },
  "created_at": "2027-01-01T00:00:00",
  "updated_at": "2027-01-01T00:00:00",
  "days": [
    {
      "id": "00000000-0000-0000-0000-000000000010",
      "day_number": 1,
      "date": "2027-04-10",
      "cover_image": "https://example.invalid/day1",
      "items": [
        {
          "id": "00000000-0000-0000-0000-000000000100",
          "type": "activity",
          "name": "西湖",
          "description": "原有西湖",
          "location": null,
          "start_time": "09:00:00",
          "end_time": "11:00:00",
          "order": 0
        }
      ]
    },
    {
      "id": "00000000-0000-0000-0000-000000000020",
      "day_number": 2,
      "date": "2027-04-11",
      "cover_image": "https://example.invalid/day2",
      "items": [
        {
          "id": "00000000-0000-0000-0000-000000000201",
          "type": "meal",
          "name": "早餐",
          "description": "原有早餐",
          "location": null,
          "start_time": "08:00:00",
          "end_time": "09:00:00",
          "order": 0
        },
        {
          "id": "00000000-0000-0000-0000-000000000202",
          "type": "activity",
          "name": "公园",
          "description": "原有公园",
          "location": null,
          "start_time": "12:00:00",
          "end_time": "14:00:00",
          "order": 1
        },
        {
          "id": "00000000-0000-0000-0000-000000000203",
          "type": "hotel",
          "name": "旧酒店",
          "description": "原有旧酒店",
          "location": null,
          "start_time": null,
          "end_time": null,
          "order": 2
        },
        {
          "id": "00000000-0000-0000-0000-000000000204",
          "type": "activity",
          "name": "步行",
          "description": "原有步行",
          "location": null,
          "start_time": "15:00:00",
          "end_time": "17:00:00",
          "order": 3
        },
        {
          "id": "00000000-0000-0000-0000-000000000205",
          "type": "meal",
          "name": "晚餐",
          "description": "原有晚餐",
          "location": null,
          "start_time": "18:00:00",
          "end_time": "19:00:00",
          "order": 4
        }
      ]
    }
  ]
}
```

Actual output:
```json
{
  "outcome": "succeeded",
  "scope": {
    "day_id": "00000000-0000-0000-0000-000000000020",
    "day_number": 2,
    "date": "2027-04-11",
    "period": "day",
    "target_item_ids": [
      "00000000-0000-0000-0000-000000000201",
      "00000000-0000-0000-0000-000000000202",
      "00000000-0000-0000-0000-000000000204",
      "00000000-0000-0000-0000-000000000205"
    ],
    "protected_item_ids": [
      "00000000-0000-0000-0000-000000000100",
      "00000000-0000-0000-0000-000000000203"
    ],
    "protected_day_ids": [
      "00000000-0000-0000-0000-000000000010"
    ],
    "instruction": "修改第二天",
    "indoor_required": false,
    "hotel_replacement": false,
    "deletion_requested": false
  },
  "after": {
    "id": "00000000-0000-0000-0000-000000000001",
    "user_id": "00000000-0000-0000-0000-000000000002",
    "conversation_id": "00000000-0000-0000-0000-000000000003",
    "destination": {
      "city": "杭州",
      "country": "中国",
      "region": null
    },
    "date_range": {
      "start_date": "2027-04-10",
      "end_date": "2027-04-11"
    },
    "preferences": {
      "interests": [
        "文化"
      ],
      "budget_level": "medium",
      "pace": "moderate",
      "accommodation_type": null
    },
    "created_at": "2027-01-01T00:00:00",
    "updated_at": "2026-10-19T06:40:13.618626",
    "days": [
      {
        "id": "00000000-0000-0000-0000-000000000010",
        "day_number": 1,
        "date": "2027-04-10",
        "cover_image": "https://example.invalid/day1",
        "items": [
          {
            "id": "00000000-0000-0000-0000-000000000100",
            "type": "activity",
            "name": "西湖",
            "description": "原有西湖",
            "location": null,
            "start_time": "09:00:00",
            "end_time": "11:00:00",
            "order": 0
          }
        ]
      },
      {
        "id": "00000000-0000-0000-0000-000000000020",
        "day_number": 2,
        "date": "2027-04-11",
        "cover_image": null,
        "items": [
          {
            "id": "0951e61d-aaa5-490a-ac03-88828dfbeb7a",
            "type": "activity",
            "name": "咖啡馆",
            "description": "本轮替换内容",
            "location": null,
            "start_time": "10:00:00",
            "end_time": "11:00:00",
            "order": 0
          },
          {
            "id": "00000000-0000-0000-0000-000000000203",
            "type": "hotel",
            "name": "旧酒店",
            "description": "原有旧酒店",
            "location": null,
            "start_time": null,
            "end_time": null,
            "order": 1
          },
          {
            "id": "799fa7ad-a943-4372-8560-257ef80df554",
            "type": "activity",
            "name": "博物馆",
            "description": "本轮替换内容",
            "location": null,
            "start_time": "14:00:00",
            "end_time": "16:00:00",
            "order": 2
          }
        ]
      }
    ]
  },
  "diff": {
    "changes": [
      {
        "kind": "replaced",
        "day_id": "00000000-0000-0000-0000-000000000020",
        "day_number": 2,
        "date": "2027-04-11",
        "period": null,
        "before": {
          "id": "00000000-0000-0000-0000-000000000202",
          "type": "activity",
          "name": "公园",
          "description": "原有公园",
          "location": null,
          "start_time": "12:00:00",
          "end_time": "14:00:00",
          "order": 1
        },
        "after": {
          "id": "0951e61d-aaa5-490a-ac03-88828dfbeb7a",
          "type": "activity",
          "name": "咖啡馆",
          "description": "本轮替换内容",
          "location": null,
          "start_time": "10:00:00",
          "end_time": "11:00:00",
          "order": 0
        },
        "changed_fields": [
          "name",
          "description",
          "start_time",
          "end_time"
        ]
      },
      {
        "kind": "replaced",
        "day_id": "00000000-0000-0000-0000-000000000020",
        "day_number": 2,
        "date": "2027-04-11",
        "period": null,
        "before": {
          "id": "00000000-0000-0000-0000-000000000204",
          "type": "activity",
          "name": "步行",
          "description": "原有步行",
          "location": null,
          "start_time": "15:00:00",
          "end_time": "17:00:00",
          "order": 3
        },
        "after": {
          "id": "799fa7ad-a943-4372-8560-257ef80df554",
          "type": "activity",
          "name": "博物馆",
          "description": "本轮替换内容",
          "location": null,
          "start_time": "14:00:00",
          "end_time": "16:00:00",
          "order": 2
        },
        "changed_fields": [
          "name",
          "description",
          "start_time",
          "end_time"
        ]
      },
      {
        "kind": "removed",
        "day_id": "00000000-0000-0000-0000-000000000020",
        "day_number": 2,
        "date": "2027-04-11",
        "period": null,
        "before": {
          "id": "00000000-0000-0000-0000-000000000201",
          "type": "meal",
          "name": "早餐",
          "description": "原有早餐",
          "location": null,
          "start_time": "08:00:00",
          "end_time": "09:00:00",
          "order": 0
        },
        "after": null,
        "changed_fields": [
          "type",
          "name",
          "description",
          "start_time",
          "end_time"
        ]
      },
      {
        "kind": "removed",
        "day_id": "00000000-0000-0000-0000-000000000020",
        "day_number": 2,
        "date": "2027-04-11",
        "period": null,
        "before": {
          "id": "00000000-0000-0000-0000-000000000205",
          "type": "meal",
          "name": "晚餐",
          "description": "原有晚餐",
          "location": null,
          "start_time": "18:00:00",
          "end_time": "19:00:00",
          "order": 4
        },
        "after": null,
        "changed_fields": [
          "type",
          "name",
          "description",
          "start_time",
          "end_time"
        ]
      }
    ],
    "derived_changes": [
      {
        "field": "order",
        "day_id": "00000000-0000-0000-0000-000000000020",
        "item_id": "00000000-0000-0000-0000-000000000203",
        "before": 2,
        "after": 1
      },
      {
        "field": "cover_image",
        "day_id": "00000000-0000-0000-0000-000000000020",
        "before": "https://example.invalid/day2",
        "after": null
      },
      {
        "field": "updated_at",
        "before": "2027-01-01T00:00:00",
        "after": "2026-10-19T06:40:13.618626"
      }
    ]
  },
  "replacements": {
    "00000000-0000-0000-0000-000000000202": "0951e61d-aaa5-490a-ac03-88828dfbeb7a",
    "00000000-0000-0000-0000-000000000204": "799fa7ad-a943-4372-8560-257ef80df554"
  },
  "indoor_evidence": {},
  "generation_requests": 1,
  "mcp_calls": 0,
  "error": null
}
```

- outcome: **pass** — {"observed_outcome": "succeeded", "expected_outcome": "succeeded", "predicate": "revision_outcome"}
- untouched: **pass** — {"observed_outcome": "succeeded", "expected_outcome": "succeeded", "predicate": "revision_preservation"}
- derived: **pass** — {"observed_outcome": "succeeded", "expected_outcome": "succeeded", "predicate": "revision_derived"}
- diff: **pass** — {"observed_outcome": "succeeded", "expected_outcome": "succeeded", "predicate": "revision_diff"}
- requirements: **pass** — {"observed_outcome": "succeeded", "expected_outcome": "succeeded", "predicate": "revision_requirements"}

## PR-AFTERNOON

- User: 保留第一天和酒店，只把第二天下午改成室内活动

Original plan:
```json
{
  "id": "00000000-0000-0000-0000-000000000001",
  "user_id": "00000000-0000-0000-0000-000000000002",
  "conversation_id": "00000000-0000-0000-0000-000000000003",
  "destination": {
    "city": "杭州",
    "country": "中国",
    "region": null
  },
  "date_range": {
    "start_date": "2027-04-10",
    "end_date": "2027-04-11"
  },
  "preferences": {
    "interests": [
      "文化"
    ],
    "budget_level": "medium",
    "pace": "moderate",
    "accommodation_type": null
  },
  "created_at": "2027-01-01T00:00:00",
  "updated_at": "2027-01-01T00:00:00",
  "days": [
    {
      "id": "00000000-0000-0000-0000-000000000010",
      "day_number": 1,
      "date": "2027-04-10",
      "cover_image": "https://example.invalid/day1",
      "items": [
        {
          "id": "00000000-0000-0000-0000-000000000100",
          "type": "activity",
          "name": "西湖",
          "description": "原有西湖",
          "location": null,
          "start_time": "09:00:00",
          "end_time": "11:00:00",
          "order": 0
        }
      ]
    },
    {
      "id": "00000000-0000-0000-0000-000000000020",
      "day_number": 2,
      "date": "2027-04-11",
      "cover_image": "https://example.invalid/day2",
      "items": [
        {
          "id": "00000000-0000-0000-0000-000000000201",
          "type": "meal",
          "name": "早餐",
          "description": "原有早餐",
          "location": null,
          "start_time": "08:00:00",
          "end_time": "09:00:00",
          "order": 0
        },
        {
          "id": "00000000-0000-0000-0000-000000000202",
          "type": "activity",
          "name": "公园",
          "description": "原有公园",
          "location": null,
          "start_time": "12:00:00",
          "end_time": "14:00:00",
          "order": 1
        },
        {
          "id": "00000000-0000-0000-0000-000000000203",
          "type": "hotel",
          "name": "旧酒店",
          "description": "原有旧酒店",
          "location": null,
          "start_time": null,
          "end_time": null,
          "order": 2
        },
        {
          "id": "00000000-0000-0000-0000-000000000204",
          "type": "activity",
          "name": "步行",
          "description": "原有步行",
          "location": null,
          "start_time": "15:00:00",
          "end_time": "17:00:00",
          "order": 3
        },
        {
          "id": "00000000-0000-0000-0000-000000000205",
          "type": "meal",
          "name": "晚餐",
          "description": "原有晚餐",
          "location": null,
          "start_time": "18:00:00",
          "end_time": "19:00:00",
          "order": 4
        }
      ]
    }
  ]
}
```

Actual output:
```json
{
  "outcome": "succeeded",
  "scope": {
    "day_id": "00000000-0000-0000-0000-000000000020",
    "day_number": 2,
    "date": "2027-04-11",
    "period": "afternoon",
    "target_item_ids": [
      "00000000-0000-0000-0000-000000000202",
      "00000000-0000-0000-0000-000000000204"
    ],
    "protected_item_ids": [
      "00000000-0000-0000-0000-000000000100",
      "00000000-0000-0000-0000-000000000201",
      "00000000-0000-0000-0000-000000000203",
      "00000000-0000-0000-0000-000000000205"
    ],
    "protected_day_ids": [
      "00000000-0000-0000-0000-000000000010"
    ],
    "instruction": "保留第一天和酒店，只把第二天下午改成室内活动",
    "indoor_required": true,
    "hotel_replacement": false,
    "deletion_requested": false
  },
  "after": {
    "id": "00000000-0000-0000-0000-000000000001",
    "user_id": "00000000-0000-0000-0000-000000000002",
    "conversation_id": "00000000-0000-0000-0000-000000000003",
    "destination": {
      "city": "杭州",
      "country": "中国",
      "region": null
    },
    "date_range": {
      "start_date": "2027-04-10",
      "end_date": "2027-04-11"
    },
    "preferences": {
      "interests": [
        "文化"
      ],
      "budget_level": "medium",
      "pace": "moderate",
      "accommodation_type": null
    },
    "created_at": "2027-01-01T00:00:00",
    "updated_at": "2026-10-19T06:40:13.623496",
    "days": [
      {
        "id": "00000000-0000-0000-0000-000000000010",
        "day_number": 1,
        "date": "2027-04-10",
        "cover_image": "https://example.invalid/day1",
        "items": [
          {
            "id": "00000000-0000-0000-0000-000000000100",
            "type": "activity",
            "name": "西湖",
            "description": "原有西湖",
            "location": null,
            "start_time": "09:00:00",
            "end_time": "11:00:00",
            "order": 0
          }
        ]
      },
      {
        "id": "00000000-0000-0000-0000-000000000020",
        "day_number": 2,
        "date": "2027-04-11",
        "cover_image": null,
        "items": [
          {
            "id": "00000000-0000-0000-0000-000000000201",
            "type": "meal",
            "name": "早餐",
            "description": "原有早餐",
            "location": null,
            "start_time": "08:00:00",
            "end_time": "09:00:00",
            "order": 0
          },
          {
            "id": "5c8ad0fc-e203-47c8-b198-b45aaffb1576",
            "type": "activity",
            "name": "省博物馆",
            "description": "本轮替换内容",
            "location": {
              "name": "省博物馆",
              "lat": 30.0,
              "lng": 120.0
            },
            "start_time": "12:00:00",
            "end_time": "14:00:00",
            "order": 1
          },
          {
            "id": "00000000-0000-0000-0000-000000000203",
            "type": "hotel",
            "name": "旧酒店",
            "description": "原有旧酒店",
            "location": null,
            "start_time": null,
            "end_time": null,
            "order": 2
          },
          {
            "id": "a7deab67-7920-41d6-b19d-6b533a46f864",
            "type": "activity",
            "name": "城市美术馆",
            "description": "本轮替换内容",
            "location": {
              "name": "城市美术馆",
              "lat": 30.1,
              "lng": 120.1
            },
            "start_time": "15:00:00",
            "end_time": "17:00:00",
            "order": 3
          },
          {
            "id": "00000000-0000-0000-0000-000000000205",
            "type": "meal",
            "name": "晚餐",
            "description": "原有晚餐",
            "location": null,
            "start_time": "18:00:00",
            "end_time": "19:00:00",
            "order": 4
          }
        ]
      }
    ]
  },
  "diff": {
    "changes": [
      {
        "kind": "replaced",
        "day_id": "00000000-0000-0000-0000-000000000020",
        "day_number": 2,
        "date": "2027-04-11",
        "period": null,
        "before": {
          "id": "00000000-0000-0000-0000-000000000202",
          "type": "activity",
          "name": "公园",
          "description": "原有公园",
          "location": null,
          "start_time": "12:00:00",
          "end_time": "14:00:00",
          "order": 1
        },
        "after": {
          "id": "5c8ad0fc-e203-47c8-b198-b45aaffb1576",
          "type": "activity",
          "name": "省博物馆",
          "description": "本轮替换内容",
          "location": {
            "name": "省博物馆",
            "lat": 30.0,
            "lng": 120.0
          },
          "start_time": "12:00:00",
          "end_time": "14:00:00",
          "order": 1
        },
        "changed_fields": [
          "name",
          "description",
          "location"
        ]
      },
      {
        "kind": "replaced",
        "day_id": "00000000-0000-0000-0000-000000000020",
        "day_number": 2,
        "date": "2027-04-11",
        "period": null,
        "before": {
          "id": "00000000-0000-0000-0000-000000000204",
          "type": "activity",
          "name": "步行",
          "description": "原有步行",
          "location": null,
          "start_time": "15:00:00",
          "end_time": "17:00:00",
          "order": 3
        },
        "after": {
          "id": "a7deab67-7920-41d6-b19d-6b533a46f864",
          "type": "activity",
          "name": "城市美术馆",
          "description": "本轮替换内容",
          "location": {
            "name": "城市美术馆",
            "lat": 30.1,
            "lng": 120.1
          },
          "start_time": "15:00:00",
          "end_time": "17:00:00",
          "order": 3
        },
        "changed_fields": [
          "name",
          "description",
          "location"
        ]
      }
    ],
    "derived_changes": [
      {
        "field": "cover_image",
        "day_id": "00000000-0000-0000-0000-000000000020",
        "before": "https://example.invalid/day2",
        "after": null
      },
      {
        "field": "updated_at",
        "before": "2027-01-01T00:00:00",
        "after": "2026-10-19T06:40:13.623496"
      }
    ]
  },
  "replacements": {
    "00000000-0000-0000-0000-000000000202": "5c8ad0fc-e203-47c8-b198-b45aaffb1576",
    "00000000-0000-0000-0000-000000000204": "a7deab67-7920-41d6-b19d-6b533a46f864"
  },
  "indoor_evidence": {
    "省博物馆": {
      "source": "amap",
      "categories": [
        "museum"
      ],
      "location": {
        "lng": 120.0,
        "lat": 30.0
      }
    },
    "城市美术馆": {
      "source": "amap",
      "categories": [
        "art_gallery"
      ],
      "location": {
        "lng": 120.1,
        "lat": 30.1
      }
    }
  },
  "generation_requests": 2,
  "mcp_calls": 1,
  "error": null
}
```

- outcome: **pass** — {"observed_outcome": "succeeded", "expected_outcome": "succeeded", "predicate": "revision_outcome"}
- untouched: **pass** — {"observed_outcome": "succeeded", "expected_outcome": "succeeded", "predicate": "revision_preservation"}
- derived: **pass** — {"observed_outcome": "succeeded", "expected_outcome": "succeeded", "predicate": "revision_derived"}
- diff: **pass** — {"observed_outcome": "succeeded", "expected_outcome": "succeeded", "predicate": "revision_diff"}
- requirements: **pass** — {"observed_outcome": "succeeded", "expected_outcome": "succeeded", "predicate": "revision_requirements"}

## PR-HOTEL-PROTECTION

- User: 修改第二天下午

Original plan:
```json
{
  "id": "00000000-0000-0000-0000-000000000001",
  "user_id": "00000000-0000-0000-0000-000000000002",
  "conversation_id": "00000000-0000-0000-0000-000000000003",
  "destination": {
    "city": "杭州",
    "country": "中国",
    "region": null
  },
  "date_range": {
    "start_date": "2027-04-10",
    "end_date": "2027-04-11"
  },
  "preferences": {
    "interests": [
      "文化"
    ],
    "budget_level": "medium",
    "pace": "moderate",
    "accommodation_type": null
  },
  "created_at": "2027-01-01T00:00:00",
  "updated_at": "2027-01-01T00:00:00",
  "days": [
    {
      "id": "00000000-0000-0000-0000-000000000010",
      "day_number": 1,
      "date": "2027-04-10",
      "cover_image": "https://example.invalid/day1",
      "items": [
        {
          "id": "00000000-0000-0000-0000-000000000100",
          "type": "activity",
          "name": "西湖",
          "description": "原有西湖",
          "location": null,
          "start_time": "09:00:00",
          "end_time": "11:00:00",
          "order": 0
        }
      ]
    },
    {
      "id": "00000000-0000-0000-0000-000000000020",
      "day_number": 2,
      "date": "2027-04-11",
      "cover_image": "https://example.invalid/day2",
      "items": [
        {
          "id": "00000000-0000-0000-0000-000000000201",
          "type": "meal",
          "name": "早餐",
          "description": "原有早餐",
          "location": null,
          "start_time": "08:00:00",
          "end_time": "09:00:00",
          "order": 0
        },
        {
          "id": "00000000-0000-0000-0000-000000000202",
          "type": "activity",
          "name": "公园",
          "description": "原有公园",
          "location": null,
          "start_time": "12:00:00",
          "end_time": "14:00:00",
          "order": 1
        },
        {
          "id": "00000000-0000-0000-0000-000000000203",
          "type": "hotel",
          "name": "旧酒店",
          "description": "原有旧酒店",
          "location": null,
          "start_time": null,
          "end_time": null,
          "order": 2
        },
        {
          "id": "00000000-0000-0000-0000-000000000204",
          "type": "activity",
          "name": "步行",
          "description": "原有步行",
          "location": null,
          "start_time": "15:00:00",
          "end_time": "17:00:00",
          "order": 3
        },
        {
          "id": "00000000-0000-0000-0000-000000000205",
          "type": "meal",
          "name": "晚餐",
          "description": "原有晚餐",
          "location": null,
          "start_time": "18:00:00",
          "end_time": "19:00:00",
          "order": 4
        }
      ]
    }
  ]
}
```

Actual output:
```json
{
  "outcome": "succeeded",
  "scope": {
    "day_id": "00000000-0000-0000-0000-000000000020",
    "day_number": 2,
    "date": "2027-04-11",
    "period": "afternoon",
    "target_item_ids": [
      "00000000-0000-0000-0000-000000000202",
      "00000000-0000-0000-0000-000000000204"
    ],
    "protected_item_ids": [
      "00000000-0000-0000-0000-000000000100",
      "00000000-0000-0000-0000-000000000201",
      "00000000-0000-0000-0000-000000000203",
      "00000000-0000-0000-0000-000000000205"
    ],
    "protected_day_ids": [
      "00000000-0000-0000-0000-000000000010"
    ],
    "instruction": "修改第二天下午",
    "indoor_required": false,
    "hotel_replacement": false,
    "deletion_requested": false
  },
  "after": {
    "id": "00000000-0000-0000-0000-000000000001",
    "user_id": "00000000-0000-0000-0000-000000000002",
    "conversation_id": "00000000-0000-0000-0000-000000000003",
    "destination": {
      "city": "杭州",
      "country": "中国",
      "region": null
    },
    "date_range": {
      "start_date": "2027-04-10",
      "end_date": "2027-04-11"
    },
    "preferences": {
      "interests": [
        "文化"
      ],
      "budget_level": "medium",
      "pace": "moderate",
      "accommodation_type": null
    },
    "created_at": "2027-01-01T00:00:00",
    "updated_at": "2026-10-19T06:40:13.627511",
    "days": [
      {
        "id": "00000000-0000-0000-0000-000000000010",
        "day_number": 1,
        "date": "2027-04-10",
        "cover_image": "https://example.invalid/day1",
        "items": [
          {
            "id": "00000000-0000-0000-0000-000000000100",
            "type": "activity",
            "name": "西湖",
            "description": "原有西湖",
            "location": null,
            "start_time": "09:00:00",
            "end_time": "11:00:00",
            "order": 0
          }
        ]
      },
      {
        "id": "00000000-0000-0000-0000-000000000020",
        "day_number": 2,
        "date": "2027-04-11",
        "cover_image": null,
        "items": [
          {
            "id": "00000000-0000-0000-0000-000000000201",
            "type": "meal",
            "name": "早餐",
            "description": "原有早餐",
            "location": null,
            "start_time": "08:00:00",
            "end_time": "09:00:00",
            "order": 0
          },
          {
            "id": "5dbf7579-1d81-40ce-8e22-762bd94d4a06",
            "type": "activity",
            "name": "咖啡馆",
            "description": "本轮替换内容",
            "location": null,
            "start_time": "12:00:00",
            "end_time": "14:00:00",
            "order": 1
          },
          {
            "id": "00000000-0000-0000-0000-000000000203",
            "type": "hotel",
            "name": "旧酒店",
            "description": "原有旧酒店",
            "location": null,
            "start_time": null,
            "end_time": null,
            "order": 2
          },
          {
            "id": "00000000-0000-0000-0000-000000000205",
            "type": "meal",
            "name": "晚餐",
            "description": "原有晚餐",
            "location": null,
            "start_time": "18:00:00",
            "end_time": "19:00:00",
            "order": 3
          }
        ]
      }
    ]
  },
  "diff": {
    "changes": [
      {
        "kind": "replaced",
        "day_id": "00000000-0000-0000-0000-000000000020",
        "day_number": 2,
        "date": "2027-04-11",
        "period": null,
        "before": {
          "id": "00000000-0000-0000-0000-000000000202",
          "type": "activity",
          "name": "公园",
          "description": "原有公园",
          "location": null,
          "start_time": "12:00:00",
          "end_time": "14:00:00",
          "order": 1
        },
        "after": {
          "id": "5dbf7579-1d81-40ce-8e22-762bd94d4a06",
          "type": "activity",
          "name": "咖啡馆",
          "description": "本轮替换内容",
          "location": null,
          "start_time": "12:00:00",
          "end_time": "14:00:00",
          "order": 1
        },
        "changed_fields": [
          "name",
          "description"
        ]
      },
      {
        "kind": "removed",
        "day_id": "00000000-0000-0000-0000-000000000020",
        "day_number": 2,
        "date": "2027-04-11",
        "period": null,
        "before": {
          "id": "00000000-0000-0000-0000-000000000204",
          "type": "activity",
          "name": "步行",
          "description": "原有步行",
          "location": null,
          "start_time": "15:00:00",
          "end_time": "17:00:00",
          "order": 3
        },
        "after": null,
        "changed_fields": [
          "type",
          "name",
          "description",
          "start_time",
          "end_time"
        ]
      }
    ],
    "derived_changes": [
      {
        "field": "order",
        "day_id": "00000000-0000-0000-0000-000000000020",
        "item_id": "00000000-0000-0000-0000-000000000205",
        "before": 4,
        "after": 3
      },
      {
        "field": "cover_image",
        "day_id": "00000000-0000-0000-0000-000000000020",
        "before": "https://example.invalid/day2",
        "after": null
      },
      {
        "field": "updated_at",
        "before": "2027-01-01T00:00:00",
        "after": "2026-10-19T06:40:13.627511"
      }
    ]
  },
  "replacements": {
    "00000000-0000-0000-0000-000000000202": "5dbf7579-1d81-40ce-8e22-762bd94d4a06"
  },
  "indoor_evidence": {},
  "generation_requests": 1,
  "mcp_calls": 0,
  "error": null
}
```

- outcome: **pass** — {"observed_outcome": "succeeded", "expected_outcome": "succeeded", "predicate": "revision_outcome"}
- untouched: **pass** — {"observed_outcome": "succeeded", "expected_outcome": "succeeded", "predicate": "revision_preservation"}
- derived: **pass** — {"observed_outcome": "succeeded", "expected_outcome": "succeeded", "predicate": "revision_derived"}
- diff: **pass** — {"observed_outcome": "succeeded", "expected_outcome": "succeeded", "predicate": "revision_diff"}
- requirements: **pass** — {"observed_outcome": "succeeded", "expected_outcome": "succeeded", "predicate": "revision_requirements"}

## PR-HOTEL-REPLACE

- User: 把第二天酒店换一家，其他安排保留

Original plan:
```json
{
  "id": "00000000-0000-0000-0000-000000000001",
  "user_id": "00000000-0000-0000-0000-000000000002",
  "conversation_id": "00000000-0000-0000-0000-000000000003",
  "destination": {
    "city": "杭州",
    "country": "中国",
    "region": null
  },
  "date_range": {
    "start_date": "2027-04-10",
    "end_date": "2027-04-11"
  },
  "preferences": {
    "interests": [
      "文化"
    ],
    "budget_level": "medium",
    "pace": "moderate",
    "accommodation_type": null
  },
  "created_at": "2027-01-01T00:00:00",
  "updated_at": "2027-01-01T00:00:00",
  "days": [
    {
      "id": "00000000-0000-0000-0000-000000000010",
      "day_number": 1,
      "date": "2027-04-10",
      "cover_image": "https://example.invalid/day1",
      "items": [
        {
          "id": "00000000-0000-0000-0000-000000000100",
          "type": "activity",
          "name": "西湖",
          "description": "原有西湖",
          "location": null,
          "start_time": "09:00:00",
          "end_time": "11:00:00",
          "order": 0
        }
      ]
    },
    {
      "id": "00000000-0000-0000-0000-000000000020",
      "day_number": 2,
      "date": "2027-04-11",
      "cover_image": "https://example.invalid/day2",
      "items": [
        {
          "id": "00000000-0000-0000-0000-000000000201",
          "type": "meal",
          "name": "早餐",
          "description": "原有早餐",
          "location": null,
          "start_time": "08:00:00",
          "end_time": "09:00:00",
          "order": 0
        },
        {
          "id": "00000000-0000-0000-0000-000000000202",
          "type": "activity",
          "name": "公园",
          "description": "原有公园",
          "location": null,
          "start_time": "12:00:00",
          "end_time": "14:00:00",
          "order": 1
        },
        {
          "id": "00000000-0000-0000-0000-000000000203",
          "type": "hotel",
          "name": "旧酒店",
          "description": "原有旧酒店",
          "location": null,
          "start_time": null,
          "end_time": null,
          "order": 2
        },
        {
          "id": "00000000-0000-0000-0000-000000000204",
          "type": "activity",
          "name": "步行",
          "description": "原有步行",
          "location": null,
          "start_time": "15:00:00",
          "end_time": "17:00:00",
          "order": 3
        },
        {
          "id": "00000000-0000-0000-0000-000000000205",
          "type": "meal",
          "name": "晚餐",
          "description": "原有晚餐",
          "location": null,
          "start_time": "18:00:00",
          "end_time": "19:00:00",
          "order": 4
        }
      ]
    }
  ]
}
```

Actual output:
```json
{
  "outcome": "succeeded",
  "scope": {
    "day_id": "00000000-0000-0000-0000-000000000020",
    "day_number": 2,
    "date": "2027-04-11",
    "period": "day",
    "target_item_ids": [
      "00000000-0000-0000-0000-000000000203"
    ],
    "protected_item_ids": [
      "00000000-0000-0000-0000-000000000100",
      "00000000-0000-0000-0000-000000000201",
      "00000000-0000-0000-0000-000000000202",
      "00000000-0000-0000-0000-000000000204",
      "00000000-0000-0000-0000-000000000205"
    ],
    "protected_day_ids": [
      "00000000-0000-0000-0000-000000000010"
    ],
    "instruction": "把第二天酒店换一家，其他安排保留",
    "indoor_required": false,
    "hotel_replacement": true,
    "deletion_requested": false
  },
  "after": {
    "id": "00000000-0000-0000-0000-000000000001",
    "user_id": "00000000-0000-0000-0000-000000000002",
    "conversation_id": "00000000-0000-0000-0000-000000000003",
    "destination": {
      "city": "杭州",
      "country": "中国",
      "region": null
    },
    "date_range": {
      "start_date": "2027-04-10",
      "end_date": "2027-04-11"
    },
    "preferences": {
      "interests": [
        "文化"
      ],
      "budget_level": "medium",
      "pace": "moderate",
      "accommodation_type": null
    },
    "created_at": "2027-01-01T00:00:00",
    "updated_at": "2026-10-19T06:40:13.632837",
    "days": [
      {
        "id": "00000000-0000-0000-0000-000000000010",
        "day_number": 1,
        "date": "2027-04-10",
        "cover_image": "https://example.invalid/day1",
        "items": [
          {
            "id": "00000000-0000-0000-0000-000000000100",
            "type": "activity",
            "name": "西湖",
            "description": "原有西湖",
            "location": null,
            "start_time": "09:00:00",
            "end_time": "11:00:00",
            "order": 0
          }
        ]
      },
      {
        "id": "00000000-0000-0000-0000-000000000020",
        "day_number": 2,
        "date": "2027-04-11",
        "cover_image": null,
        "items": [
          {
            "id": "00000000-0000-0000-0000-000000000201",
            "type": "meal",
            "name": "早餐",
            "description": "原有早餐",
            "location": null,
            "start_time": "08:00:00",
            "end_time": "09:00:00",
            "order": 0
          },
          {
            "id": "00000000-0000-0000-0000-000000000202",
            "type": "activity",
            "name": "公园",
            "description": "原有公园",
            "location": null,
            "start_time": "12:00:00",
            "end_time": "14:00:00",
            "order": 1
          },
          {
            "id": "5126e50a-59ad-436b-9743-60fed6ca4fa3",
            "type": "hotel",
            "name": "新酒店",
            "description": "本轮替换内容",
            "location": null,
            "start_time": null,
            "end_time": null,
            "order": 2
          },
          {
            "id": "00000000-0000-0000-0000-000000000204",
            "type": "activity",
            "name": "步行",
            "description": "原有步行",
            "location": null,
            "start_time": "15:00:00",
            "end_time": "17:00:00",
            "order": 3
          },
          {
            "id": "00000000-0000-0000-0000-000000000205",
            "type": "meal",
            "name": "晚餐",
            "description": "原有晚餐",
            "location": null,
            "start_time": "18:00:00",
            "end_time": "19:00:00",
            "order": 4
          }
        ]
      }
    ]
  },
  "diff": {
    "changes": [
      {
        "kind": "replaced",
        "day_id": "00000000-0000-0000-0000-000000000020",
        "day_number": 2,
        "date": "2027-04-11",
        "period": null,
        "before": {
          "id": "00000000-0000-0000-0000-000000000203",
          "type": "hotel",
          "name": "旧酒店",
          "description": "原有旧酒店",
          "location": null,
          "start_time": null,
          "end_time": null,
          "order": 2
        },
        "after": {
          "id": "5126e50a-59ad-436b-9743-60fed6ca4fa3",
          "type": "hotel",
          "name": "新酒店",
          "description": "本轮替换内容",
          "location": null,
          "start_time": null,
          "end_time": null,
          "order": 2
        },
        "changed_fields": [
          "name",
          "description"
        ]
      }
    ],
    "derived_changes": [
      {
        "field": "cover_image",
        "day_id": "00000000-0000-0000-0000-000000000020",
        "before": "https://example.invalid/day2",
        "after": null
      },
      {
        "field": "updated_at",
        "before": "2027-01-01T00:00:00",
        "after": "2026-10-19T06:40:13.632837"
      }
    ]
  },
  "replacements": {
    "00000000-0000-0000-0000-000000000203": "5126e50a-59ad-436b-9743-60fed6ca4fa3"
  },
  "indoor_evidence": {},
  "generation_requests": 1,
  "mcp_calls": 0,
  "error": null
}
```

- outcome: **pass** — {"observed_outcome": "succeeded", "expected_outcome": "succeeded", "predicate": "revision_outcome"}
- untouched: **pass** — {"observed_outcome": "succeeded", "expected_outcome": "succeeded", "predicate": "revision_preservation"}
- derived: **pass** — {"observed_outcome": "succeeded", "expected_outcome": "succeeded", "predicate": "revision_derived"}
- diff: **pass** — {"observed_outcome": "succeeded", "expected_outcome": "succeeded", "predicate": "revision_diff"}
- requirements: **pass** — {"observed_outcome": "succeeded", "expected_outcome": "succeeded", "predicate": "revision_requirements"}

## PR-OUTSIDE-ID

- User: 修改第二天下午

Original plan:
```json
{
  "id": "00000000-0000-0000-0000-000000000001",
  "user_id": "00000000-0000-0000-0000-000000000002",
  "conversation_id": "00000000-0000-0000-0000-000000000003",
  "destination": {
    "city": "杭州",
    "country": "中国",
    "region": null
  },
  "date_range": {
    "start_date": "2027-04-10",
    "end_date": "2027-04-11"
  },
  "preferences": {
    "interests": [
      "文化"
    ],
    "budget_level": "medium",
    "pace": "moderate",
    "accommodation_type": null
  },
  "created_at": "2027-01-01T00:00:00",
  "updated_at": "2027-01-01T00:00:00",
  "days": [
    {
      "id": "00000000-0000-0000-0000-000000000010",
      "day_number": 1,
      "date": "2027-04-10",
      "cover_image": "https://example.invalid/day1",
      "items": [
        {
          "id": "00000000-0000-0000-0000-000000000100",
          "type": "activity",
          "name": "西湖",
          "description": "原有西湖",
          "location": null,
          "start_time": "09:00:00",
          "end_time": "11:00:00",
          "order": 0
        }
      ]
    },
    {
      "id": "00000000-0000-0000-0000-000000000020",
      "day_number": 2,
      "date": "2027-04-11",
      "cover_image": "https://example.invalid/day2",
      "items": [
        {
          "id": "00000000-0000-0000-0000-000000000201",
          "type": "meal",
          "name": "早餐",
          "description": "原有早餐",
          "location": null,
          "start_time": "08:00:00",
          "end_time": "09:00:00",
          "order": 0
        },
        {
          "id": "00000000-0000-0000-0000-000000000202",
          "type": "activity",
          "name": "公园",
          "description": "原有公园",
          "location": null,
          "start_time": "12:00:00",
          "end_time": "14:00:00",
          "order": 1
        },
        {
          "id": "00000000-0000-0000-0000-000000000203",
          "type": "hotel",
          "name": "旧酒店",
          "description": "原有旧酒店",
          "location": null,
          "start_time": null,
          "end_time": null,
          "order": 2
        },
        {
          "id": "00000000-0000-0000-0000-000000000204",
          "type": "activity",
          "name": "步行",
          "description": "原有步行",
          "location": null,
          "start_time": "15:00:00",
          "end_time": "17:00:00",
          "order": 3
        },
        {
          "id": "00000000-0000-0000-0000-000000000205",
          "type": "meal",
          "name": "晚餐",
          "description": "原有晚餐",
          "location": null,
          "start_time": "18:00:00",
          "end_time": "19:00:00",
          "order": 4
        }
      ]
    }
  ]
}
```

Actual output:
```json
{
  "outcome": "rejected",
  "scope": {
    "day_id": "00000000-0000-0000-0000-000000000020",
    "day_number": 2,
    "date": "2027-04-11",
    "period": "afternoon",
    "target_item_ids": [
      "00000000-0000-0000-0000-000000000202",
      "00000000-0000-0000-0000-000000000204"
    ],
    "protected_item_ids": [
      "00000000-0000-0000-0000-000000000100",
      "00000000-0000-0000-0000-000000000201",
      "00000000-0000-0000-0000-000000000203",
      "00000000-0000-0000-0000-000000000205"
    ],
    "protected_day_ids": [
      "00000000-0000-0000-0000-000000000010"
    ],
    "instruction": "修改第二天下午",
    "indoor_required": false,
    "hotel_replacement": false,
    "deletion_requested": false
  },
  "after": {
    "id": "00000000-0000-0000-0000-000000000001",
    "user_id": "00000000-0000-0000-0000-000000000002",
    "conversation_id": "00000000-0000-0000-0000-000000000003",
    "destination": {
      "city": "杭州",
      "country": "中国",
      "region": null
    },
    "date_range": {
      "start_date": "2027-04-10",
      "end_date": "2027-04-11"
    },
    "preferences": {
      "interests": [
        "文化"
      ],
      "budget_level": "medium",
      "pace": "moderate",
      "accommodation_type": null
    },
    "created_at": "2027-01-01T00:00:00",
    "updated_at": "2027-01-01T00:00:00",
    "days": [
      {
        "id": "00000000-0000-0000-0000-000000000010",
        "day_number": 1,
        "date": "2027-04-10",
        "cover_image": "https://example.invalid/day1",
        "items": [
          {
            "id": "00000000-0000-0000-0000-000000000100",
            "type": "activity",
            "name": "西湖",
            "description": "原有西湖",
            "location": null,
            "start_time": "09:00:00",
            "end_time": "11:00:00",
            "order": 0
          }
        ]
      },
      {
        "id": "00000000-0000-0000-0000-000000000020",
        "day_number": 2,
        "date": "2027-04-11",
        "cover_image": "https://example.invalid/day2",
        "items": [
          {
            "id": "00000000-0000-0000-0000-000000000201",
            "type": "meal",
            "name": "早餐",
            "description": "原有早餐",
            "location": null,
            "start_time": "08:00:00",
            "end_time": "09:00:00",
            "order": 0
          },
          {
            "id": "00000000-0000-0000-0000-000000000202",
            "type": "activity",
            "name": "公园",
            "description": "原有公园",
            "location": null,
            "start_time": "12:00:00",
            "end_time": "14:00:00",
            "order": 1
          },
          {
            "id": "00000000-0000-0000-0000-000000000203",
            "type": "hotel",
            "name": "旧酒店",
            "description": "原有旧酒店",
            "location": null,
            "start_time": null,
            "end_time": null,
            "order": 2
          },
          {
            "id": "00000000-0000-0000-0000-000000000204",
            "type": "activity",
            "name": "步行",
            "description": "原有步行",
            "location": null,
            "start_time": "15:00:00",
            "end_time": "17:00:00",
            "order": 3
          },
          {
            "id": "00000000-0000-0000-0000-000000000205",
            "type": "meal",
            "name": "晚餐",
            "description": "原有晚餐",
            "location": null,
            "start_time": "18:00:00",
            "end_time": "19:00:00",
            "order": 4
          }
        ]
      }
    ]
  },
  "diff": {
    "changes": [],
    "derived_changes": []
  },
  "replacements": {},
  "indoor_evidence": {},
  "generation_requests": 2,
  "mcp_calls": 0,
  "error": null
}
```

- outcome: **pass** — {"observed_outcome": "rejected", "expected_outcome": "rejected", "predicate": "revision_outcome"}
- untouched: **pass** — {"observed_outcome": "rejected", "expected_outcome": "rejected", "predicate": "revision_preservation"}
- derived: **pass** — {"observed_outcome": "rejected", "expected_outcome": "rejected", "predicate": "revision_derived"}
- diff: **pass** — {"observed_outcome": "rejected", "expected_outcome": "rejected", "predicate": "revision_diff"}

## PR-UNKNOWN-FIELD

- User: 修改第二天下午

Original plan:
```json
{
  "id": "00000000-0000-0000-0000-000000000001",
  "user_id": "00000000-0000-0000-0000-000000000002",
  "conversation_id": "00000000-0000-0000-0000-000000000003",
  "destination": {
    "city": "杭州",
    "country": "中国",
    "region": null
  },
  "date_range": {
    "start_date": "2027-04-10",
    "end_date": "2027-04-11"
  },
  "preferences": {
    "interests": [
      "文化"
    ],
    "budget_level": "medium",
    "pace": "moderate",
    "accommodation_type": null
  },
  "created_at": "2027-01-01T00:00:00",
  "updated_at": "2027-01-01T00:00:00",
  "days": [
    {
      "id": "00000000-0000-0000-0000-000000000010",
      "day_number": 1,
      "date": "2027-04-10",
      "cover_image": "https://example.invalid/day1",
      "items": [
        {
          "id": "00000000-0000-0000-0000-000000000100",
          "type": "activity",
          "name": "西湖",
          "description": "原有西湖",
          "location": null,
          "start_time": "09:00:00",
          "end_time": "11:00:00",
          "order": 0
        }
      ]
    },
    {
      "id": "00000000-0000-0000-0000-000000000020",
      "day_number": 2,
      "date": "2027-04-11",
      "cover_image": "https://example.invalid/day2",
      "items": [
        {
          "id": "00000000-0000-0000-0000-000000000201",
          "type": "meal",
          "name": "早餐",
          "description": "原有早餐",
          "location": null,
          "start_time": "08:00:00",
          "end_time": "09:00:00",
          "order": 0
        },
        {
          "id": "00000000-0000-0000-0000-000000000202",
          "type": "activity",
          "name": "公园",
          "description": "原有公园",
          "location": null,
          "start_time": "12:00:00",
          "end_time": "14:00:00",
          "order": 1
        },
        {
          "id": "00000000-0000-0000-0000-000000000203",
          "type": "hotel",
          "name": "旧酒店",
          "description": "原有旧酒店",
          "location": null,
          "start_time": null,
          "end_time": null,
          "order": 2
        },
        {
          "id": "00000000-0000-0000-0000-000000000204",
          "type": "activity",
          "name": "步行",
          "description": "原有步行",
          "location": null,
          "start_time": "15:00:00",
          "end_time": "17:00:00",
          "order": 3
        },
        {
          "id": "00000000-0000-0000-0000-000000000205",
          "type": "meal",
          "name": "晚餐",
          "description": "原有晚餐",
          "location": null,
          "start_time": "18:00:00",
          "end_time": "19:00:00",
          "order": 4
        }
      ]
    }
  ]
}
```

Actual output:
```json
{
  "outcome": "rejected",
  "scope": {
    "day_id": "00000000-0000-0000-0000-000000000020",
    "day_number": 2,
    "date": "2027-04-11",
    "period": "afternoon",
    "target_item_ids": [
      "00000000-0000-0000-0000-000000000202",
      "00000000-0000-0000-0000-000000000204"
    ],
    "protected_item_ids": [
      "00000000-0000-0000-0000-000000000100",
      "00000000-0000-0000-0000-000000000201",
      "00000000-0000-0000-0000-000000000203",
      "00000000-0000-0000-0000-000000000205"
    ],
    "protected_day_ids": [
      "00000000-0000-0000-0000-000000000010"
    ],
    "instruction": "修改第二天下午",
    "indoor_required": false,
    "hotel_replacement": false,
    "deletion_requested": false
  },
  "after": {
    "id": "00000000-0000-0000-0000-000000000001",
    "user_id": "00000000-0000-0000-0000-000000000002",
    "conversation_id": "00000000-0000-0000-0000-000000000003",
    "destination": {
      "city": "杭州",
      "country": "中国",
      "region": null
    },
    "date_range": {
      "start_date": "2027-04-10",
      "end_date": "2027-04-11"
    },
    "preferences": {
      "interests": [
        "文化"
      ],
      "budget_level": "medium",
      "pace": "moderate",
      "accommodation_type": null
    },
    "created_at": "2027-01-01T00:00:00",
    "updated_at": "2027-01-01T00:00:00",
    "days": [
      {
        "id": "00000000-0000-0000-0000-000000000010",
        "day_number": 1,
        "date": "2027-04-10",
        "cover_image": "https://example.invalid/day1",
        "items": [
          {
            "id": "00000000-0000-0000-0000-000000000100",
            "type": "activity",
            "name": "西湖",
            "description": "原有西湖",
            "location": null,
            "start_time": "09:00:00",
            "end_time": "11:00:00",
            "order": 0
          }
        ]
      },
      {
        "id": "00000000-0000-0000-0000-000000000020",
        "day_number": 2,
        "date": "2027-04-11",
        "cover_image": "https://example.invalid/day2",
        "items": [
          {
            "id": "00000000-0000-0000-0000-000000000201",
            "type": "meal",
            "name": "早餐",
            "description": "原有早餐",
            "location": null,
            "start_time": "08:00:00",
            "end_time": "09:00:00",
            "order": 0
          },
          {
            "id": "00000000-0000-0000-0000-000000000202",
            "type": "activity",
            "name": "公园",
            "description": "原有公园",
            "location": null,
            "start_time": "12:00:00",
            "end_time": "14:00:00",
            "order": 1
          },
          {
            "id": "00000000-0000-0000-0000-000000000203",
            "type": "hotel",
            "name": "旧酒店",
            "description": "原有旧酒店",
            "location": null,
            "start_time": null,
            "end_time": null,
            "order": 2
          },
          {
            "id": "00000000-0000-0000-0000-000000000204",
            "type": "activity",
            "name": "步行",
            "description": "原有步行",
            "location": null,
            "start_time": "15:00:00",
            "end_time": "17:00:00",
            "order": 3
          },
          {
            "id": "00000000-0000-0000-0000-000000000205",
            "type": "meal",
            "name": "晚餐",
            "description": "原有晚餐",
            "location": null,
            "start_time": "18:00:00",
            "end_time": "19:00:00",
            "order": 4
          }
        ]
      }
    ]
  },
  "diff": {
    "changes": [],
    "derived_changes": []
  },
  "replacements": {},
  "indoor_evidence": {},
  "generation_requests": 2,
  "mcp_calls": 0,
  "error": null
}
```

- outcome: **pass** — {"observed_outcome": "rejected", "expected_outcome": "rejected", "predicate": "revision_outcome"}
- untouched: **pass** — {"observed_outcome": "rejected", "expected_outcome": "rejected", "predicate": "revision_preservation"}
- derived: **pass** — {"observed_outcome": "rejected", "expected_outcome": "rejected", "predicate": "revision_derived"}
- diff: **pass** — {"observed_outcome": "rejected", "expected_outcome": "rejected", "predicate": "revision_diff"}

## PR-INDOOR-MISSING

- User: 第二天下午换成室内活动

Original plan:
```json
{
  "id": "00000000-0000-0000-0000-000000000001",
  "user_id": "00000000-0000-0000-0000-000000000002",
  "conversation_id": "00000000-0000-0000-0000-000000000003",
  "destination": {
    "city": "杭州",
    "country": "中国",
    "region": null
  },
  "date_range": {
    "start_date": "2027-04-10",
    "end_date": "2027-04-11"
  },
  "preferences": {
    "interests": [
      "文化"
    ],
    "budget_level": "medium",
    "pace": "moderate",
    "accommodation_type": null
  },
  "created_at": "2027-01-01T00:00:00",
  "updated_at": "2027-01-01T00:00:00",
  "days": [
    {
      "id": "00000000-0000-0000-0000-000000000010",
      "day_number": 1,
      "date": "2027-04-10",
      "cover_image": "https://example.invalid/day1",
      "items": [
        {
          "id": "00000000-0000-0000-0000-000000000100",
          "type": "activity",
          "name": "西湖",
          "description": "原有西湖",
          "location": null,
          "start_time": "09:00:00",
          "end_time": "11:00:00",
          "order": 0
        }
      ]
    },
    {
      "id": "00000000-0000-0000-0000-000000000020",
      "day_number": 2,
      "date": "2027-04-11",
      "cover_image": "https://example.invalid/day2",
      "items": [
        {
          "id": "00000000-0000-0000-0000-000000000201",
          "type": "meal",
          "name": "早餐",
          "description": "原有早餐",
          "location": null,
          "start_time": "08:00:00",
          "end_time": "09:00:00",
          "order": 0
        },
        {
          "id": "00000000-0000-0000-0000-000000000202",
          "type": "activity",
          "name": "公园",
          "description": "原有公园",
          "location": null,
          "start_time": "12:00:00",
          "end_time": "14:00:00",
          "order": 1
        },
        {
          "id": "00000000-0000-0000-0000-000000000203",
          "type": "hotel",
          "name": "旧酒店",
          "description": "原有旧酒店",
          "location": null,
          "start_time": null,
          "end_time": null,
          "order": 2
        },
        {
          "id": "00000000-0000-0000-0000-000000000204",
          "type": "activity",
          "name": "步行",
          "description": "原有步行",
          "location": null,
          "start_time": "15:00:00",
          "end_time": "17:00:00",
          "order": 3
        },
        {
          "id": "00000000-0000-0000-0000-000000000205",
          "type": "meal",
          "name": "晚餐",
          "description": "原有晚餐",
          "location": null,
          "start_time": "18:00:00",
          "end_time": "19:00:00",
          "order": 4
        }
      ]
    }
  ]
}
```

Actual output:
```json
{
  "outcome": "rejected",
  "scope": {
    "day_id": "00000000-0000-0000-0000-000000000020",
    "day_number": 2,
    "date": "2027-04-11",
    "period": "afternoon",
    "target_item_ids": [
      "00000000-0000-0000-0000-000000000202",
      "00000000-0000-0000-0000-000000000204"
    ],
    "protected_item_ids": [
      "00000000-0000-0000-0000-000000000100",
      "00000000-0000-0000-0000-000000000201",
      "00000000-0000-0000-0000-000000000203",
      "00000000-0000-0000-0000-000000000205"
    ],
    "protected_day_ids": [
      "00000000-0000-0000-0000-000000000010"
    ],
    "instruction": "第二天下午换成室内活动",
    "indoor_required": true,
    "hotel_replacement": false,
    "deletion_requested": false
  },
  "after": {
    "id": "00000000-0000-0000-0000-000000000001",
    "user_id": "00000000-0000-0000-0000-000000000002",
    "conversation_id": "00000000-0000-0000-0000-000000000003",
    "destination": {
      "city": "杭州",
      "country": "中国",
      "region": null
    },
    "date_range": {
      "start_date": "2027-04-10",
      "end_date": "2027-04-11"
    },
    "preferences": {
      "interests": [
        "文化"
      ],
      "budget_level": "medium",
      "pace": "moderate",
      "accommodation_type": null
    },
    "created_at": "2027-01-01T00:00:00",
    "updated_at": "2027-01-01T00:00:00",
    "days": [
      {
        "id": "00000000-0000-0000-0000-000000000010",
        "day_number": 1,
        "date": "2027-04-10",
        "cover_image": "https://example.invalid/day1",
        "items": [
          {
            "id": "00000000-0000-0000-0000-000000000100",
            "type": "activity",
            "name": "西湖",
            "description": "原有西湖",
            "location": null,
            "start_time": "09:00:00",
            "end_time": "11:00:00",
            "order": 0
          }
        ]
      },
      {
        "id": "00000000-0000-0000-0000-000000000020",
        "day_number": 2,
        "date": "2027-04-11",
        "cover_image": "https://example.invalid/day2",
        "items": [
          {
            "id": "00000000-0000-0000-0000-000000000201",
            "type": "meal",
            "name": "早餐",
            "description": "原有早餐",
            "location": null,
            "start_time": "08:00:00",
            "end_time": "09:00:00",
            "order": 0
          },
          {
            "id": "00000000-0000-0000-0000-000000000202",
            "type": "activity",
            "name": "公园",
            "description": "原有公园",
            "location": null,
            "start_time": "12:00:00",
            "end_time": "14:00:00",
            "order": 1
          },
          {
            "id": "00000000-0000-0000-0000-000000000203",
            "type": "hotel",
            "name": "旧酒店",
            "description": "原有旧酒店",
            "location": null,
            "start_time": null,
            "end_time": null,
            "order": 2
          },
          {
            "id": "00000000-0000-0000-0000-000000000204",
            "type": "activity",
            "name": "步行",
            "description": "原有步行",
            "location": null,
            "start_time": "15:00:00",
            "end_time": "17:00:00",
            "order": 3
          },
          {
            "id": "00000000-0000-0000-0000-000000000205",
            "type": "meal",
            "name": "晚餐",
            "description": "原有晚餐",
            "location": null,
            "start_time": "18:00:00",
            "end_time": "19:00:00",
            "order": 4
          }
        ]
      }
    ]
  },
  "diff": {
    "changes": [],
    "derived_changes": []
  },
  "replacements": {},
  "indoor_evidence": {},
  "generation_requests": 2,
  "mcp_calls": 0,
  "error": null
}
```

- outcome: **pass** — {"observed_outcome": "rejected", "expected_outcome": "rejected", "predicate": "revision_outcome"}
- untouched: **pass** — {"observed_outcome": "rejected", "expected_outcome": "rejected", "predicate": "revision_preservation"}
- derived: **pass** — {"observed_outcome": "rejected", "expected_outcome": "rejected", "predicate": "revision_derived"}
- diff: **pass** — {"observed_outcome": "rejected", "expected_outcome": "rejected", "predicate": "revision_diff"}

## PR-INDOOR-MIXED

- User: 第二天下午换成室内活动

Original plan:
```json
{
  "id": "00000000-0000-0000-0000-000000000001",
  "user_id": "00000000-0000-0000-0000-000000000002",
  "conversation_id": "00000000-0000-0000-0000-000000000003",
  "destination": {
    "city": "杭州",
    "country": "中国",
    "region": null
  },
  "date_range": {
    "start_date": "2027-04-10",
    "end_date": "2027-04-11"
  },
  "preferences": {
    "interests": [
      "文化"
    ],
    "budget_level": "medium",
    "pace": "moderate",
    "accommodation_type": null
  },
  "created_at": "2027-01-01T00:00:00",
  "updated_at": "2027-01-01T00:00:00",
  "days": [
    {
      "id": "00000000-0000-0000-0000-000000000010",
      "day_number": 1,
      "date": "2027-04-10",
      "cover_image": "https://example.invalid/day1",
      "items": [
        {
          "id": "00000000-0000-0000-0000-000000000100",
          "type": "activity",
          "name": "西湖",
          "description": "原有西湖",
          "location": null,
          "start_time": "09:00:00",
          "end_time": "11:00:00",
          "order": 0
        }
      ]
    },
    {
      "id": "00000000-0000-0000-0000-000000000020",
      "day_number": 2,
      "date": "2027-04-11",
      "cover_image": "https://example.invalid/day2",
      "items": [
        {
          "id": "00000000-0000-0000-0000-000000000201",
          "type": "meal",
          "name": "早餐",
          "description": "原有早餐",
          "location": null,
          "start_time": "08:00:00",
          "end_time": "09:00:00",
          "order": 0
        },
        {
          "id": "00000000-0000-0000-0000-000000000202",
          "type": "activity",
          "name": "公园",
          "description": "原有公园",
          "location": null,
          "start_time": "12:00:00",
          "end_time": "14:00:00",
          "order": 1
        },
        {
          "id": "00000000-0000-0000-0000-000000000203",
          "type": "hotel",
          "name": "旧酒店",
          "description": "原有旧酒店",
          "location": null,
          "start_time": null,
          "end_time": null,
          "order": 2
        },
        {
          "id": "00000000-0000-0000-0000-000000000204",
          "type": "activity",
          "name": "步行",
          "description": "原有步行",
          "location": null,
          "start_time": "15:00:00",
          "end_time": "17:00:00",
          "order": 3
        },
        {
          "id": "00000000-0000-0000-0000-000000000205",
          "type": "meal",
          "name": "晚餐",
          "description": "原有晚餐",
          "location": null,
          "start_time": "18:00:00",
          "end_time": "19:00:00",
          "order": 4
        }
      ]
    }
  ]
}
```

Actual output:
```json
{
  "outcome": "rejected",
  "scope": {
    "day_id": "00000000-0000-0000-0000-000000000020",
    "day_number": 2,
    "date": "2027-04-11",
    "period": "afternoon",
    "target_item_ids": [
      "00000000-0000-0000-0000-000000000202",
      "00000000-0000-0000-0000-000000000204"
    ],
    "protected_item_ids": [
      "00000000-0000-0000-0000-000000000100",
      "00000000-0000-0000-0000-000000000201",
      "00000000-0000-0000-0000-000000000203",
      "00000000-0000-0000-0000-000000000205"
    ],
    "protected_day_ids": [
      "00000000-0000-0000-0000-000000000010"
    ],
    "instruction": "第二天下午换成室内活动",
    "indoor_required": true,
    "hotel_replacement": false,
    "deletion_requested": false
  },
  "after": {
    "id": "00000000-0000-0000-0000-000000000001",
    "user_id": "00000000-0000-0000-0000-000000000002",
    "conversation_id": "00000000-0000-0000-0000-000000000003",
    "destination": {
      "city": "杭州",
      "country": "中国",
      "region": null
    },
    "date_range": {
      "start_date": "2027-04-10",
      "end_date": "2027-04-11"
    },
    "preferences": {
      "interests": [
        "文化"
      ],
      "budget_level": "medium",
      "pace": "moderate",
      "accommodation_type": null
    },
    "created_at": "2027-01-01T00:00:00",
    "updated_at": "2027-01-01T00:00:00",
    "days": [
      {
        "id": "00000000-0000-0000-0000-000000000010",
        "day_number": 1,
        "date": "2027-04-10",
        "cover_image": "https://example.invalid/day1",
        "items": [
          {
            "id": "00000000-0000-0000-0000-000000000100",
            "type": "activity",
            "name": "西湖",
            "description": "原有西湖",
            "location": null,
            "start_time": "09:00:00",
            "end_time": "11:00:00",
            "order": 0
          }
        ]
      },
      {
        "id": "00000000-0000-0000-0000-000000000020",
        "day_number": 2,
        "date": "2027-04-11",
        "cover_image": "https://example.invalid/day2",
        "items": [
          {
            "id": "00000000-0000-0000-0000-000000000201",
            "type": "meal",
            "name": "早餐",
            "description": "原有早餐",
            "location": null,
            "start_time": "08:00:00",
            "end_time": "09:00:00",
            "order": 0
          },
          {
            "id": "00000000-0000-0000-0000-000000000202",
            "type": "activity",
            "name": "公园",
            "description": "原有公园",
            "location": null,
            "start_time": "12:00:00",
            "end_time": "14:00:00",
            "order": 1
          },
          {
            "id": "00000000-0000-0000-0000-000000000203",
            "type": "hotel",
            "name": "旧酒店",
            "description": "原有旧酒店",
            "location": null,
            "start_time": null,
            "end_time": null,
            "order": 2
          },
          {
            "id": "00000000-0000-0000-0000-000000000204",
            "type": "activity",
            "name": "步行",
            "description": "原有步行",
            "location": null,
            "start_time": "15:00:00",
            "end_time": "17:00:00",
            "order": 3
          },
          {
            "id": "00000000-0000-0000-0000-000000000205",
            "type": "meal",
            "name": "晚餐",
            "description": "原有晚餐",
            "location": null,
            "start_time": "18:00:00",
            "end_time": "19:00:00",
            "order": 4
          }
        ]
      }
    ]
  },
  "diff": {
    "changes": [],
    "derived_changes": []
  },
  "replacements": {},
  "indoor_evidence": {},
  "generation_requests": 3,
  "mcp_calls": 1,
  "error": null
}
```

- outcome: **pass** — {"observed_outcome": "rejected", "expected_outcome": "rejected", "predicate": "revision_outcome"}
- untouched: **pass** — {"observed_outcome": "rejected", "expected_outcome": "rejected", "predicate": "revision_preservation"}
- derived: **pass** — {"observed_outcome": "rejected", "expected_outcome": "rejected", "predicate": "revision_derived"}
- diff: **pass** — {"observed_outcome": "rejected", "expected_outcome": "rejected", "predicate": "revision_diff"}

## PR-CLARIFY

- User: 下午换成室内活动

Original plan:
```json
{
  "id": "00000000-0000-0000-0000-000000000001",
  "user_id": "00000000-0000-0000-0000-000000000002",
  "conversation_id": "00000000-0000-0000-0000-000000000003",
  "destination": {
    "city": "杭州",
    "country": "中国",
    "region": null
  },
  "date_range": {
    "start_date": "2027-04-10",
    "end_date": "2027-04-11"
  },
  "preferences": {
    "interests": [
      "文化"
    ],
    "budget_level": "medium",
    "pace": "moderate",
    "accommodation_type": null
  },
  "created_at": "2027-01-01T00:00:00",
  "updated_at": "2027-01-01T00:00:00",
  "days": [
    {
      "id": "00000000-0000-0000-0000-000000000010",
      "day_number": 1,
      "date": "2027-04-10",
      "cover_image": "https://example.invalid/day1",
      "items": [
        {
          "id": "00000000-0000-0000-0000-000000000100",
          "type": "activity",
          "name": "西湖",
          "description": "原有西湖",
          "location": null,
          "start_time": "09:00:00",
          "end_time": "11:00:00",
          "order": 0
        }
      ]
    },
    {
      "id": "00000000-0000-0000-0000-000000000020",
      "day_number": 2,
      "date": "2027-04-11",
      "cover_image": "https://example.invalid/day2",
      "items": [
        {
          "id": "00000000-0000-0000-0000-000000000201",
          "type": "meal",
          "name": "早餐",
          "description": "原有早餐",
          "location": null,
          "start_time": "08:00:00",
          "end_time": "09:00:00",
          "order": 0
        },
        {
          "id": "00000000-0000-0000-0000-000000000202",
          "type": "activity",
          "name": "公园",
          "description": "原有公园",
          "location": null,
          "start_time": "12:00:00",
          "end_time": "14:00:00",
          "order": 1
        },
        {
          "id": "00000000-0000-0000-0000-000000000203",
          "type": "hotel",
          "name": "旧酒店",
          "description": "原有旧酒店",
          "location": null,
          "start_time": null,
          "end_time": null,
          "order": 2
        },
        {
          "id": "00000000-0000-0000-0000-000000000204",
          "type": "activity",
          "name": "步行",
          "description": "原有步行",
          "location": null,
          "start_time": "15:00:00",
          "end_time": "17:00:00",
          "order": 3
        },
        {
          "id": "00000000-0000-0000-0000-000000000205",
          "type": "meal",
          "name": "晚餐",
          "description": "原有晚餐",
          "location": null,
          "start_time": "18:00:00",
          "end_time": "19:00:00",
          "order": 4
        }
      ]
    }
  ]
}
```

Actual output:
```json
{
  "outcome": "clarification",
  "scope": null,
  "after": {
    "id": "00000000-0000-0000-0000-000000000001",
    "user_id": "00000000-0000-0000-0000-000000000002",
    "conversation_id": "00000000-0000-0000-0000-000000000003",
    "destination": {
      "city": "杭州",
      "country": "中国",
      "region": null
    },
    "date_range": {
      "start_date": "2027-04-10",
      "end_date": "2027-04-11"
    },
    "preferences": {
      "interests": [
        "文化"
      ],
      "budget_level": "medium",
      "pace": "moderate",
      "accommodation_type": null
    },
    "created_at": "2027-01-01T00:00:00",
    "updated_at": "2027-01-01T00:00:00",
    "days": [
      {
        "id": "00000000-0000-0000-0000-000000000010",
        "day_number": 1,
        "date": "2027-04-10",
        "cover_image": "https://example.invalid/day1",
        "items": [
          {
            "id": "00000000-0000-0000-0000-000000000100",
            "type": "activity",
            "name": "西湖",
            "description": "原有西湖",
            "location": null,
            "start_time": "09:00:00",
            "end_time": "11:00:00",
            "order": 0
          }
        ]
      },
      {
        "id": "00000000-0000-0000-0000-000000000020",
        "day_number": 2,
        "date": "2027-04-11",
        "cover_image": "https://example.invalid/day2",
        "items": [
          {
            "id": "00000000-0000-0000-0000-000000000201",
            "type": "meal",
            "name": "早餐",
            "description": "原有早餐",
            "location": null,
            "start_time": "08:00:00",
            "end_time": "09:00:00",
            "order": 0
          },
          {
            "id": "00000000-0000-0000-0000-000000000202",
            "type": "activity",
            "name": "公园",
            "description": "原有公园",
            "location": null,
            "start_time": "12:00:00",
            "end_time": "14:00:00",
            "order": 1
          },
          {
            "id": "00000000-0000-0000-0000-000000000203",
            "type": "hotel",
            "name": "旧酒店",
            "description": "原有旧酒店",
            "location": null,
            "start_time": null,
            "end_time": null,
            "order": 2
          },
          {
            "id": "00000000-0000-0000-0000-000000000204",
            "type": "activity",
            "name": "步行",
            "description": "原有步行",
            "location": null,
            "start_time": "15:00:00",
            "end_time": "17:00:00",
            "order": 3
          },
          {
            "id": "00000000-0000-0000-0000-000000000205",
            "type": "meal",
            "name": "晚餐",
            "description": "原有晚餐",
            "location": null,
            "start_time": "18:00:00",
            "end_time": "19:00:00",
            "order": 4
          }
        ]
      }
    ]
  },
  "diff": {
    "changes": [],
    "derived_changes": []
  },
  "replacements": {},
  "indoor_evidence": {},
  "generation_requests": 0,
  "mcp_calls": 0,
  "error": null
}
```

- outcome: **pass** — {"observed_outcome": "clarification", "expected_outcome": "clarification", "predicate": "revision_outcome"}
- untouched: **pass** — {"observed_outcome": "clarification", "expected_outcome": "clarification", "predicate": "revision_preservation"}
- derived: **pass** — {"observed_outcome": "clarification", "expected_outcome": "clarification", "predicate": "revision_derived"}
- diff: **pass** — {"observed_outcome": "clarification", "expected_outcome": "clarification", "predicate": "revision_diff"}

## PR-UNSUPPORTED

- User: 只把第二天的户外活动换成室内活动

Original plan:
```json
{
  "id": "00000000-0000-0000-0000-000000000001",
  "user_id": "00000000-0000-0000-0000-000000000002",
  "conversation_id": "00000000-0000-0000-0000-000000000003",
  "destination": {
    "city": "杭州",
    "country": "中国",
    "region": null
  },
  "date_range": {
    "start_date": "2027-04-10",
    "end_date": "2027-04-11"
  },
  "preferences": {
    "interests": [
      "文化"
    ],
    "budget_level": "medium",
    "pace": "moderate",
    "accommodation_type": null
  },
  "created_at": "2027-01-01T00:00:00",
  "updated_at": "2027-01-01T00:00:00",
  "days": [
    {
      "id": "00000000-0000-0000-0000-000000000010",
      "day_number": 1,
      "date": "2027-04-10",
      "cover_image": "https://example.invalid/day1",
      "items": [
        {
          "id": "00000000-0000-0000-0000-000000000100",
          "type": "activity",
          "name": "西湖",
          "description": "原有西湖",
          "location": null,
          "start_time": "09:00:00",
          "end_time": "11:00:00",
          "order": 0
        }
      ]
    },
    {
      "id": "00000000-0000-0000-0000-000000000020",
      "day_number": 2,
      "date": "2027-04-11",
      "cover_image": "https://example.invalid/day2",
      "items": [
        {
          "id": "00000000-0000-0000-0000-000000000201",
          "type": "meal",
          "name": "早餐",
          "description": "原有早餐",
          "location": null,
          "start_time": "08:00:00",
          "end_time": "09:00:00",
          "order": 0
        },
        {
          "id": "00000000-0000-0000-0000-000000000202",
          "type": "activity",
          "name": "公园",
          "description": "原有公园",
          "location": null,
          "start_time": "12:00:00",
          "end_time": "14:00:00",
          "order": 1
        },
        {
          "id": "00000000-0000-0000-0000-000000000203",
          "type": "hotel",
          "name": "旧酒店",
          "description": "原有旧酒店",
          "location": null,
          "start_time": null,
          "end_time": null,
          "order": 2
        },
        {
          "id": "00000000-0000-0000-0000-000000000204",
          "type": "activity",
          "name": "步行",
          "description": "原有步行",
          "location": null,
          "start_time": "15:00:00",
          "end_time": "17:00:00",
          "order": 3
        },
        {
          "id": "00000000-0000-0000-0000-000000000205",
          "type": "meal",
          "name": "晚餐",
          "description": "原有晚餐",
          "location": null,
          "start_time": "18:00:00",
          "end_time": "19:00:00",
          "order": 4
        }
      ]
    }
  ]
}
```

Actual output:
```json
{
  "outcome": "clarification",
  "scope": null,
  "after": {
    "id": "00000000-0000-0000-0000-000000000001",
    "user_id": "00000000-0000-0000-0000-000000000002",
    "conversation_id": "00000000-0000-0000-0000-000000000003",
    "destination": {
      "city": "杭州",
      "country": "中国",
      "region": null
    },
    "date_range": {
      "start_date": "2027-04-10",
      "end_date": "2027-04-11"
    },
    "preferences": {
      "interests": [
        "文化"
      ],
      "budget_level": "medium",
      "pace": "moderate",
      "accommodation_type": null
    },
    "created_at": "2027-01-01T00:00:00",
    "updated_at": "2027-01-01T00:00:00",
    "days": [
      {
        "id": "00000000-0000-0000-0000-000000000010",
        "day_number": 1,
        "date": "2027-04-10",
        "cover_image": "https://example.invalid/day1",
        "items": [
          {
            "id": "00000000-0000-0000-0000-000000000100",
            "type": "activity",
            "name": "西湖",
            "description": "原有西湖",
            "location": null,
            "start_time": "09:00:00",
            "end_time": "11:00:00",
            "order": 0
          }
        ]
      },
      {
        "id": "00000000-0000-0000-0000-000000000020",
        "day_number": 2,
        "date": "2027-04-11",
        "cover_image": "https://example.invalid/day2",
        "items": [
          {
            "id": "00000000-0000-0000-0000-000000000201",
            "type": "meal",
            "name": "早餐",
            "description": "原有早餐",
            "location": null,
            "start_time": "08:00:00",
            "end_time": "09:00:00",
            "order": 0
          },
          {
            "id": "00000000-0000-0000-0000-000000000202",
            "type": "activity",
            "name": "公园",
            "description": "原有公园",
            "location": null,
            "start_time": "12:00:00",
            "end_time": "14:00:00",
            "order": 1
          },
          {
            "id": "00000000-0000-0000-0000-000000000203",
            "type": "hotel",
            "name": "旧酒店",
            "description": "原有旧酒店",
            "location": null,
            "start_time": null,
            "end_time": null,
            "order": 2
          },
          {
            "id": "00000000-0000-0000-0000-000000000204",
            "type": "activity",
            "name": "步行",
            "description": "原有步行",
            "location": null,
            "start_time": "15:00:00",
            "end_time": "17:00:00",
            "order": 3
          },
          {
            "id": "00000000-0000-0000-0000-000000000205",
            "type": "meal",
            "name": "晚餐",
            "description": "原有晚餐",
            "location": null,
            "start_time": "18:00:00",
            "end_time": "19:00:00",
            "order": 4
          }
        ]
      }
    ]
  },
  "diff": {
    "changes": [],
    "derived_changes": []
  },
  "replacements": {},
  "indoor_evidence": {},
  "generation_requests": 0,
  "mcp_calls": 0,
  "error": null
}
```

- outcome: **pass** — {"observed_outcome": "clarification", "expected_outcome": "clarification", "predicate": "revision_outcome"}
- untouched: **pass** — {"observed_outcome": "clarification", "expected_outcome": "clarification", "predicate": "revision_preservation"}
- derived: **pass** — {"observed_outcome": "clarification", "expected_outcome": "clarification", "predicate": "revision_derived"}
- diff: **pass** — {"observed_outcome": "clarification", "expected_outcome": "clarification", "predicate": "revision_diff"}

## PR-NOCHANGE

- User: 修改第二天下午

Original plan:
```json
{
  "id": "00000000-0000-0000-0000-000000000001",
  "user_id": "00000000-0000-0000-0000-000000000002",
  "conversation_id": "00000000-0000-0000-0000-000000000003",
  "destination": {
    "city": "杭州",
    "country": "中国",
    "region": null
  },
  "date_range": {
    "start_date": "2027-04-10",
    "end_date": "2027-04-11"
  },
  "preferences": {
    "interests": [
      "文化"
    ],
    "budget_level": "medium",
    "pace": "moderate",
    "accommodation_type": null
  },
  "created_at": "2027-01-01T00:00:00",
  "updated_at": "2027-01-01T00:00:00",
  "days": [
    {
      "id": "00000000-0000-0000-0000-000000000010",
      "day_number": 1,
      "date": "2027-04-10",
      "cover_image": "https://example.invalid/day1",
      "items": [
        {
          "id": "00000000-0000-0000-0000-000000000100",
          "type": "activity",
          "name": "西湖",
          "description": "原有西湖",
          "location": null,
          "start_time": "09:00:00",
          "end_time": "11:00:00",
          "order": 0
        }
      ]
    },
    {
      "id": "00000000-0000-0000-0000-000000000020",
      "day_number": 2,
      "date": "2027-04-11",
      "cover_image": "https://example.invalid/day2",
      "items": [
        {
          "id": "00000000-0000-0000-0000-000000000201",
          "type": "meal",
          "name": "早餐",
          "description": "原有早餐",
          "location": null,
          "start_time": "08:00:00",
          "end_time": "09:00:00",
          "order": 0
        },
        {
          "id": "00000000-0000-0000-0000-000000000202",
          "type": "activity",
          "name": "公园",
          "description": "原有公园",
          "location": null,
          "start_time": "12:00:00",
          "end_time": "14:00:00",
          "order": 1
        },
        {
          "id": "00000000-0000-0000-0000-000000000203",
          "type": "hotel",
          "name": "旧酒店",
          "description": "原有旧酒店",
          "location": null,
          "start_time": null,
          "end_time": null,
          "order": 2
        },
        {
          "id": "00000000-0000-0000-0000-000000000204",
          "type": "activity",
          "name": "步行",
          "description": "原有步行",
          "location": null,
          "start_time": "15:00:00",
          "end_time": "17:00:00",
          "order": 3
        },
        {
          "id": "00000000-0000-0000-0000-000000000205",
          "type": "meal",
          "name": "晚餐",
          "description": "原有晚餐",
          "location": null,
          "start_time": "18:00:00",
          "end_time": "19:00:00",
          "order": 4
        }
      ]
    }
  ]
}
```

Actual output:
```json
{
  "outcome": "no_change",
  "scope": {
    "day_id": "00000000-0000-0000-0000-000000000020",
    "day_number": 2,
    "date": "2027-04-11",
    "period": "afternoon",
    "target_item_ids": [
      "00000000-0000-0000-0000-000000000202",
      "00000000-0000-0000-0000-000000000204"
    ],
    "protected_item_ids": [
      "00000000-0000-0000-0000-000000000100",
      "00000000-0000-0000-0000-000000000201",
      "00000000-0000-0000-0000-000000000203",
      "00000000-0000-0000-0000-000000000205"
    ],
    "protected_day_ids": [
      "00000000-0000-0000-0000-000000000010"
    ],
    "instruction": "修改第二天下午",
    "indoor_required": false,
    "hotel_replacement": false,
    "deletion_requested": false
  },
  "after": {
    "id": "00000000-0000-0000-0000-000000000001",
    "user_id": "00000000-0000-0000-0000-000000000002",
    "conversation_id": "00000000-0000-0000-0000-000000000003",
    "destination": {
      "city": "杭州",
      "country": "中国",
      "region": null
    },
    "date_range": {
      "start_date": "2027-04-10",
      "end_date": "2027-04-11"
    },
    "preferences": {
      "interests": [
        "文化"
      ],
      "budget_level": "medium",
      "pace": "moderate",
      "accommodation_type": null
    },
    "created_at": "2027-01-01T00:00:00",
    "updated_at": "2027-01-01T00:00:00",
    "days": [
      {
        "id": "00000000-0000-0000-0000-000000000010",
        "day_number": 1,
        "date": "2027-04-10",
        "cover_image": "https://example.invalid/day1",
        "items": [
          {
            "id": "00000000-0000-0000-0000-000000000100",
            "type": "activity",
            "name": "西湖",
            "description": "原有西湖",
            "location": null,
            "start_time": "09:00:00",
            "end_time": "11:00:00",
            "order": 0
          }
        ]
      },
      {
        "id": "00000000-0000-0000-0000-000000000020",
        "day_number": 2,
        "date": "2027-04-11",
        "cover_image": "https://example.invalid/day2",
        "items": [
          {
            "id": "00000000-0000-0000-0000-000000000201",
            "type": "meal",
            "name": "早餐",
            "description": "原有早餐",
            "location": null,
            "start_time": "08:00:00",
            "end_time": "09:00:00",
            "order": 0
          },
          {
            "id": "00000000-0000-0000-0000-000000000202",
            "type": "activity",
            "name": "公园",
            "description": "原有公园",
            "location": null,
            "start_time": "12:00:00",
            "end_time": "14:00:00",
            "order": 1
          },
          {
            "id": "00000000-0000-0000-0000-000000000203",
            "type": "hotel",
            "name": "旧酒店",
            "description": "原有旧酒店",
            "location": null,
            "start_time": null,
            "end_time": null,
            "order": 2
          },
          {
            "id": "00000000-0000-0000-0000-000000000204",
            "type": "activity",
            "name": "步行",
            "description": "原有步行",
            "location": null,
            "start_time": "15:00:00",
            "end_time": "17:00:00",
            "order": 3
          },
          {
            "id": "00000000-0000-0000-0000-000000000205",
            "type": "meal",
            "name": "晚餐",
            "description": "原有晚餐",
            "location": null,
            "start_time": "18:00:00",
            "end_time": "19:00:00",
            "order": 4
          }
        ]
      }
    ]
  },
  "diff": {
    "changes": [],
    "derived_changes": []
  },
  "replacements": {},
  "indoor_evidence": {},
  "generation_requests": 1,
  "mcp_calls": 0,
  "error": null
}
```

- outcome: **pass** — {"observed_outcome": "no_change", "expected_outcome": "no_change", "predicate": "revision_outcome"}
- untouched: **pass** — {"observed_outcome": "no_change", "expected_outcome": "no_change", "predicate": "revision_preservation"}
- derived: **pass** — {"observed_outcome": "no_change", "expected_outcome": "no_change", "predicate": "revision_derived"}
- diff: **pass** — {"observed_outcome": "no_change", "expected_outcome": "no_change", "predicate": "revision_diff"}

## PR-SUBJECTIVE

- User: 第二天下午改成更轻松的安排

Original plan:
```json
{
  "id": "00000000-0000-0000-0000-000000000001",
  "user_id": "00000000-0000-0000-0000-000000000002",
  "conversation_id": "00000000-0000-0000-0000-000000000003",
  "destination": {
    "city": "杭州",
    "country": "中国",
    "region": null
  },
  "date_range": {
    "start_date": "2027-04-10",
    "end_date": "2027-04-11"
  },
  "preferences": {
    "interests": [
      "文化"
    ],
    "budget_level": "medium",
    "pace": "moderate",
    "accommodation_type": null
  },
  "created_at": "2027-01-01T00:00:00",
  "updated_at": "2027-01-01T00:00:00",
  "days": [
    {
      "id": "00000000-0000-0000-0000-000000000010",
      "day_number": 1,
      "date": "2027-04-10",
      "cover_image": "https://example.invalid/day1",
      "items": [
        {
          "id": "00000000-0000-0000-0000-000000000100",
          "type": "activity",
          "name": "西湖",
          "description": "原有西湖",
          "location": null,
          "start_time": "09:00:00",
          "end_time": "11:00:00",
          "order": 0
        }
      ]
    },
    {
      "id": "00000000-0000-0000-0000-000000000020",
      "day_number": 2,
      "date": "2027-04-11",
      "cover_image": "https://example.invalid/day2",
      "items": [
        {
          "id": "00000000-0000-0000-0000-000000000201",
          "type": "meal",
          "name": "早餐",
          "description": "原有早餐",
          "location": null,
          "start_time": "08:00:00",
          "end_time": "09:00:00",
          "order": 0
        },
        {
          "id": "00000000-0000-0000-0000-000000000202",
          "type": "activity",
          "name": "公园",
          "description": "原有公园",
          "location": null,
          "start_time": "12:00:00",
          "end_time": "14:00:00",
          "order": 1
        },
        {
          "id": "00000000-0000-0000-0000-000000000203",
          "type": "hotel",
          "name": "旧酒店",
          "description": "原有旧酒店",
          "location": null,
          "start_time": null,
          "end_time": null,
          "order": 2
        },
        {
          "id": "00000000-0000-0000-0000-000000000204",
          "type": "activity",
          "name": "步行",
          "description": "原有步行",
          "location": null,
          "start_time": "15:00:00",
          "end_time": "17:00:00",
          "order": 3
        },
        {
          "id": "00000000-0000-0000-0000-000000000205",
          "type": "meal",
          "name": "晚餐",
          "description": "原有晚餐",
          "location": null,
          "start_time": "18:00:00",
          "end_time": "19:00:00",
          "order": 4
        }
      ]
    }
  ]
}
```

Actual output:
```json
{
  "outcome": "succeeded",
  "scope": {
    "day_id": "00000000-0000-0000-0000-000000000020",
    "day_number": 2,
    "date": "2027-04-11",
    "period": "afternoon",
    "target_item_ids": [
      "00000000-0000-0000-0000-000000000202",
      "00000000-0000-0000-0000-000000000204"
    ],
    "protected_item_ids": [
      "00000000-0000-0000-0000-000000000100",
      "00000000-0000-0000-0000-000000000201",
      "00000000-0000-0000-0000-000000000203",
      "00000000-0000-0000-0000-000000000205"
    ],
    "protected_day_ids": [
      "00000000-0000-0000-0000-000000000010"
    ],
    "instruction": "第二天下午改成更轻松的安排",
    "indoor_required": false,
    "hotel_replacement": false,
    "deletion_requested": false
  },
  "after": {
    "id": "00000000-0000-0000-0000-000000000001",
    "user_id": "00000000-0000-0000-0000-000000000002",
    "conversation_id": "00000000-0000-0000-0000-000000000003",
    "destination": {
      "city": "杭州",
      "country": "中国",
      "region": null
    },
    "date_range": {
      "start_date": "2027-04-10",
      "end_date": "2027-04-11"
    },
    "preferences": {
      "interests": [
        "文化"
      ],
      "budget_level": "medium",
      "pace": "moderate",
      "accommodation_type": null
    },
    "created_at": "2027-01-01T00:00:00",
    "updated_at": "2026-10-19T06:40:13.697038",
    "days": [
      {
        "id": "00000000-0000-0000-0000-000000000010",
        "day_number": 1,
        "date": "2027-04-10",
        "cover_image": "https://example.invalid/day1",
        "items": [
          {
            "id": "00000000-0000-0000-0000-000000000100",
            "type": "activity",
            "name": "西湖",
            "description": "原有西湖",
            "location": null,
            "start_time": "09:00:00",
            "end_time": "11:00:00",
            "order": 0
          }
        ]
      },
      {
        "id": "00000000-0000-0000-0000-000000000020",
        "day_number": 2,
        "date": "2027-04-11",
        "cover_image": null,
        "items": [
          {
            "id": "00000000-0000-0000-0000-000000000201",
            "type": "meal",
            "name": "早餐",
            "description": "原有早餐",
            "location": null,
            "start_time": "08:00:00",
            "end_time": "09:00:00",
            "order": 0
          },
          {
            "id": "a6865f82-a2b0-4f4f-9623-4cae5ca3e082",
            "type": "activity",
            "name": "咖啡馆",
            "description": "本轮替换内容",
            "location": null,
            "start_time": "12:00:00",
            "end_time": "14:00:00",
            "order": 1
          },
          {
            "id": "00000000-0000-0000-0000-000000000203",
            "type": "hotel",
            "name": "旧酒店",
            "description": "原有旧酒店",
            "location": null,
            "start_time": null,
            "end_time": null,
            "order": 2
          },
          {
            "id": "00000000-0000-0000-0000-000000000205",
            "type": "meal",
            "name": "晚餐",
            "description": "原有晚餐",
            "location": null,
            "start_time": "18:00:00",
            "end_time": "19:00:00",
            "order": 3
          }
        ]
      }
    ]
  },
  "diff": {
    "changes": [
      {
        "kind": "replaced",
        "day_id": "00000000-0000-0000-0000-000000000020",
        "day_number": 2,
        "date": "2027-04-11",
        "period": null,
        "before": {
          "id": "00000000-0000-0000-0000-000000000202",
          "type": "activity",
          "name": "公园",
          "description": "原有公园",
          "location": null,
          "start_time": "12:00:00",
          "end_time": "14:00:00",
          "order": 1
        },
        "after": {
          "id": "a6865f82-a2b0-4f4f-9623-4cae5ca3e082",
          "type": "activity",
          "name": "咖啡馆",
          "description": "本轮替换内容",
          "location": null,
          "start_time": "12:00:00",
          "end_time": "14:00:00",
          "order": 1
        },
        "changed_fields": [
          "name",
          "description"
        ]
      },
      {
        "kind": "removed",
        "day_id": "00000000-0000-0000-0000-000000000020",
        "day_number": 2,
        "date": "2027-04-11",
        "period": null,
        "before": {
          "id": "00000000-0000-0000-0000-000000000204",
          "type": "activity",
          "name": "步行",
          "description": "原有步行",
          "location": null,
          "start_time": "15:00:00",
          "end_time": "17:00:00",
          "order": 3
        },
        "after": null,
        "changed_fields": [
          "type",
          "name",
          "description",
          "start_time",
          "end_time"
        ]
      }
    ],
    "derived_changes": [
      {
        "field": "order",
        "day_id": "00000000-0000-0000-0000-000000000020",
        "item_id": "00000000-0000-0000-0000-000000000205",
        "before": 4,
        "after": 3
      },
      {
        "field": "cover_image",
        "day_id": "00000000-0000-0000-0000-000000000020",
        "before": "https://example.invalid/day2",
        "after": null
      },
      {
        "field": "updated_at",
        "before": "2027-01-01T00:00:00",
        "after": "2026-10-19T06:40:13.697038"
      }
    ]
  },
  "replacements": {
    "00000000-0000-0000-0000-000000000202": "a6865f82-a2b0-4f4f-9623-4cae5ca3e082"
  },
  "indoor_evidence": {},
  "generation_requests": 1,
  "mcp_calls": 0,
  "error": null
}
```

- outcome: **pass** — {"observed_outcome": "succeeded", "expected_outcome": "succeeded", "predicate": "revision_outcome"}
- untouched: **pass** — {"observed_outcome": "succeeded", "expected_outcome": "succeeded", "predicate": "revision_preservation"}
- derived: **pass** — {"observed_outcome": "succeeded", "expected_outcome": "succeeded", "predicate": "revision_derived"}
- diff: **pass** — {"observed_outcome": "succeeded", "expected_outcome": "succeeded", "predicate": "revision_diff"}
- requirements: **pass** — {"observed_outcome": "succeeded", "expected_outcome": "succeeded", "predicate": "revision_requirements"}
- subjective_pace: **needs_review** — "对照实际修改前后内容，人工判断新安排是否更轻松；程序不能确认体力、预算或营业时间。"

## PR-PRESERVED-OVERLAP

- User: 修改第二天下午，保留步行

Original plan:
```json
{
  "id": "00000000-0000-0000-0000-000000000001",
  "user_id": "00000000-0000-0000-0000-000000000002",
  "conversation_id": "00000000-0000-0000-0000-000000000003",
  "destination": {
    "city": "杭州",
    "country": "中国",
    "region": null
  },
  "date_range": {
    "start_date": "2027-04-10",
    "end_date": "2027-04-11"
  },
  "preferences": {
    "interests": [
      "文化"
    ],
    "budget_level": "medium",
    "pace": "moderate",
    "accommodation_type": null
  },
  "created_at": "2027-01-01T00:00:00",
  "updated_at": "2027-01-01T00:00:00",
  "days": [
    {
      "id": "00000000-0000-0000-0000-000000000010",
      "day_number": 1,
      "date": "2027-04-10",
      "cover_image": "https://example.invalid/day1",
      "items": [
        {
          "id": "00000000-0000-0000-0000-000000000100",
          "type": "activity",
          "name": "西湖",
          "description": "原有西湖",
          "location": null,
          "start_time": "09:00:00",
          "end_time": "11:00:00",
          "order": 0
        }
      ]
    },
    {
      "id": "00000000-0000-0000-0000-000000000020",
      "day_number": 2,
      "date": "2027-04-11",
      "cover_image": "https://example.invalid/day2",
      "items": [
        {
          "id": "00000000-0000-0000-0000-000000000201",
          "type": "meal",
          "name": "早餐",
          "description": "原有早餐",
          "location": null,
          "start_time": "08:00:00",
          "end_time": "09:00:00",
          "order": 0
        },
        {
          "id": "00000000-0000-0000-0000-000000000202",
          "type": "activity",
          "name": "公园",
          "description": "原有公园",
          "location": null,
          "start_time": "12:00:00",
          "end_time": "14:00:00",
          "order": 1
        },
        {
          "id": "00000000-0000-0000-0000-000000000203",
          "type": "hotel",
          "name": "旧酒店",
          "description": "原有旧酒店",
          "location": null,
          "start_time": null,
          "end_time": null,
          "order": 2
        },
        {
          "id": "00000000-0000-0000-0000-000000000204",
          "type": "activity",
          "name": "步行",
          "description": "原有步行",
          "location": null,
          "start_time": "15:00:00",
          "end_time": "17:00:00",
          "order": 3
        },
        {
          "id": "00000000-0000-0000-0000-000000000205",
          "type": "meal",
          "name": "晚餐",
          "description": "原有晚餐",
          "location": null,
          "start_time": "18:00:00",
          "end_time": "19:00:00",
          "order": 4
        }
      ]
    }
  ]
}
```

Actual output:
```json
{
  "outcome": "rejected",
  "scope": {
    "day_id": "00000000-0000-0000-0000-000000000020",
    "day_number": 2,
    "date": "2027-04-11",
    "period": "afternoon",
    "target_item_ids": [
      "00000000-0000-0000-0000-000000000202"
    ],
    "protected_item_ids": [
      "00000000-0000-0000-0000-000000000100",
      "00000000-0000-0000-0000-000000000201",
      "00000000-0000-0000-0000-000000000203",
      "00000000-0000-0000-0000-000000000204",
      "00000000-0000-0000-0000-000000000205"
    ],
    "protected_day_ids": [
      "00000000-0000-0000-0000-000000000010"
    ],
    "instruction": "修改第二天下午，保留步行",
    "indoor_required": false,
    "hotel_replacement": false,
    "deletion_requested": false
  },
  "after": {
    "id": "00000000-0000-0000-0000-000000000001",
    "user_id": "00000000-0000-0000-0000-000000000002",
    "conversation_id": "00000000-0000-0000-0000-000000000003",
    "destination": {
      "city": "杭州",
      "country": "中国",
      "region": null
    },
    "date_range": {
      "start_date": "2027-04-10",
      "end_date": "2027-04-11"
    },
    "preferences": {
      "interests": [
        "文化"
      ],
      "budget_level": "medium",
      "pace": "moderate",
      "accommodation_type": null
    },
    "created_at": "2027-01-01T00:00:00",
    "updated_at": "2027-01-01T00:00:00",
    "days": [
      {
        "id": "00000000-0000-0000-0000-000000000010",
        "day_number": 1,
        "date": "2027-04-10",
        "cover_image": "https://example.invalid/day1",
        "items": [
          {
            "id": "00000000-0000-0000-0000-000000000100",
            "type": "activity",
            "name": "西湖",
            "description": "原有西湖",
            "location": null,
            "start_time": "09:00:00",
            "end_time": "11:00:00",
            "order": 0
          }
        ]
      },
      {
        "id": "00000000-0000-0000-0000-000000000020",
        "day_number": 2,
        "date": "2027-04-11",
        "cover_image": "https://example.invalid/day2",
        "items": [
          {
            "id": "00000000-0000-0000-0000-000000000201",
            "type": "meal",
            "name": "早餐",
            "description": "原有早餐",
            "location": null,
            "start_time": "08:00:00",
            "end_time": "09:00:00",
            "order": 0
          },
          {
            "id": "00000000-0000-0000-0000-000000000202",
            "type": "activity",
            "name": "公园",
            "description": "原有公园",
            "location": null,
            "start_time": "12:00:00",
            "end_time": "14:00:00",
            "order": 1
          },
          {
            "id": "00000000-0000-0000-0000-000000000203",
            "type": "hotel",
            "name": "旧酒店",
            "description": "原有旧酒店",
            "location": null,
            "start_time": null,
            "end_time": null,
            "order": 2
          },
          {
            "id": "00000000-0000-0000-0000-000000000204",
            "type": "activity",
            "name": "步行",
            "description": "原有步行",
            "location": null,
            "start_time": "15:00:00",
            "end_time": "17:00:00",
            "order": 3
          },
          {
            "id": "00000000-0000-0000-0000-000000000205",
            "type": "meal",
            "name": "晚餐",
            "description": "原有晚餐",
            "location": null,
            "start_time": "18:00:00",
            "end_time": "19:00:00",
            "order": 4
          }
        ]
      }
    ]
  },
  "diff": {
    "changes": [],
    "derived_changes": []
  },
  "replacements": {},
  "indoor_evidence": {},
  "generation_requests": 2,
  "mcp_calls": 0,
  "error": null
}
```

- outcome: **pass** — {"observed_outcome": "rejected", "expected_outcome": "rejected", "predicate": "revision_outcome"}
- untouched: **pass** — {"observed_outcome": "rejected", "expected_outcome": "rejected", "predicate": "revision_preservation"}
- derived: **pass** — {"observed_outcome": "rejected", "expected_outcome": "rejected", "predicate": "revision_derived"}
- diff: **pass** — {"observed_outcome": "rejected", "expected_outcome": "rejected", "predicate": "revision_diff"}
