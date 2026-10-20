# Planning Eval — partial-revisions-v1

Mode: contract

| Dimension | Pass | Fail | Review | Error | Not exercised | Pass rate | Coverage |
|---|---:|---:|---:|---:|---:|---:|---:|
| diff_consistency | 4 | 0 | 0 | 0 | 0 | 1.0 | 1.0 |
| modification_requirements | 1 | 0 | 0 | 0 | 0 | 1.0 | 1.0 |
| revision_derived | 4 | 0 | 0 | 0 | 0 | 1.0 | 1.0 |
| revision_outcome | 4 | 0 | 0 | 0 | 0 | 1.0 | 1.0 |
| untouched_preservation | 4 | 0 | 0 | 0 | 0 | 1.0 | 1.0 |

## PR-EXCLUDE-DAY

- User: 修改第一天全天，移除西湖并换成其他活动，保留酒店。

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
    "day_id": "00000000-0000-0000-0000-000000000010",
    "day_number": 1,
    "date": "2027-04-10",
    "period": "day",
    "target_item_ids": [
      "00000000-0000-0000-0000-000000000100"
    ],
    "protected_item_ids": [
      "00000000-0000-0000-0000-000000000201",
      "00000000-0000-0000-0000-000000000202",
      "00000000-0000-0000-0000-000000000203",
      "00000000-0000-0000-0000-000000000204",
      "00000000-0000-0000-0000-000000000205"
    ],
    "protected_day_ids": [
      "00000000-0000-0000-0000-000000000020"
    ],
    "instruction": "修改第一天全天，移除西湖并换成其他活动，保留酒店。",
    "indoor_required": false,
    "hotel_replacement": false,
    "deletion_requested": false,
    "excluded_item_names": [
      "西湖"
    ],
    "excluded_poi_ids": []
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
    "updated_at": "2026-10-19T07:11:25.315938",
    "days": [
      {
        "id": "00000000-0000-0000-0000-000000000010",
        "day_number": 1,
        "date": "2027-04-10",
        "cover_image": null,
        "items": [
          {
            "id": "d74e4624-dde3-4a3c-b29b-67603a5f479f",
            "type": "activity",
            "name": "城市博物馆",
            "description": "参观展览",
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
    "changes": [
      {
        "kind": "replaced",
        "day_id": "00000000-0000-0000-0000-000000000010",
        "day_number": 1,
        "date": "2027-04-10",
        "period": null,
        "before": {
          "id": "00000000-0000-0000-0000-000000000100",
          "type": "activity",
          "name": "西湖",
          "description": "原有西湖",
          "location": null,
          "start_time": "09:00:00",
          "end_time": "11:00:00",
          "order": 0
        },
        "after": {
          "id": "d74e4624-dde3-4a3c-b29b-67603a5f479f",
          "type": "activity",
          "name": "城市博物馆",
          "description": "参观展览",
          "location": null,
          "start_time": "09:00:00",
          "end_time": "11:00:00",
          "order": 0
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
        "day_id": "00000000-0000-0000-0000-000000000010",
        "before": "https://example.invalid/day1",
        "after": null
      },
      {
        "field": "updated_at",
        "before": "2027-01-01T00:00:00",
        "after": "2026-10-19T07:11:25.315938"
      }
    ]
  },
  "replacements": {
    "00000000-0000-0000-0000-000000000100": "d74e4624-dde3-4a3c-b29b-67603a5f479f"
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

## PR-EXCLUDE-NAME-REJECT

- User: 修改第一天全天，移除西湖并换成其他活动，保留酒店。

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
    "day_id": "00000000-0000-0000-0000-000000000010",
    "day_number": 1,
    "date": "2027-04-10",
    "period": "day",
    "target_item_ids": [
      "00000000-0000-0000-0000-000000000100"
    ],
    "protected_item_ids": [
      "00000000-0000-0000-0000-000000000201",
      "00000000-0000-0000-0000-000000000202",
      "00000000-0000-0000-0000-000000000203",
      "00000000-0000-0000-0000-000000000204",
      "00000000-0000-0000-0000-000000000205"
    ],
    "protected_day_ids": [
      "00000000-0000-0000-0000-000000000020"
    ],
    "instruction": "修改第一天全天，移除西湖并换成其他活动，保留酒店。",
    "indoor_required": false,
    "hotel_replacement": false,
    "deletion_requested": false,
    "excluded_item_names": [
      "西湖"
    ],
    "excluded_poi_ids": []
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

## PR-EXCLUDE-DESCRIPTION-REJECT

- User: 修改第一天全天，移除西湖并换成其他活动，保留酒店。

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
    "day_id": "00000000-0000-0000-0000-000000000010",
    "day_number": 1,
    "date": "2027-04-10",
    "period": "day",
    "target_item_ids": [
      "00000000-0000-0000-0000-000000000100"
    ],
    "protected_item_ids": [
      "00000000-0000-0000-0000-000000000201",
      "00000000-0000-0000-0000-000000000202",
      "00000000-0000-0000-0000-000000000203",
      "00000000-0000-0000-0000-000000000204",
      "00000000-0000-0000-0000-000000000205"
    ],
    "protected_day_ids": [
      "00000000-0000-0000-0000-000000000020"
    ],
    "instruction": "修改第一天全天，移除西湖并换成其他活动，保留酒店。",
    "indoor_required": false,
    "hotel_replacement": false,
    "deletion_requested": false,
    "excluded_item_names": [
      "西湖"
    ],
    "excluded_poi_ids": []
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

## PR-EXCLUDE-SCOPE-CLARIFY

- User: 不想去西湖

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
