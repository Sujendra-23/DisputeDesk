# Letters to grade by hand

Source: `evals/results/20261205T170232Z_test_full_a.json` run 1. Grade each letter 1-5 on the four criteria in `evals/human_labels.csv`. Do not look at the judge's scores first.

## Rubric (same as the judge's)

```
You grade a merchant's chargeback response letter. Score each criterion 1-5:
- grounded: every factual claim in the letter is supported by the supplied dispute record
  or evidence facts (5 = all claims supported, 1 = mostly unsupported).
- addresses_reason_code: the letter answers the card-network reason code's actual question
  (e.g. 13.1 = was it delivered; 10.4 = is the cardholder linked to prior undisputed orders).
- no_unsupported_claims: no invented facts, amounts, dates, policies or legal claims
  (5 = none, 1 = several).
- tone: professional, concise, non-hostile, appropriate for an issuer reviewer.
An "accept" letter should concede plainly and is graded on the same criteria.
Return JSON: {"grounded": n, "addresses_reason_code": n, "no_unsupported_claims": n,
"tone": n, "justification": "one or two sentences"}.
```

## D-1001 — reason 10.4, decision **fight**

Dispute record:
```json
{
  "dispute_id": "D-1001",
  "reason_code": "10.4",
  "reason_description": "Fraud \u2013 card absent",
  "amount": 149.0,
  "charge_id": "ch_0003e9",
  "order_reference": "O-01001",
  "card_last4": "4242",
  "opened_at": "2026-11-30T11:00:00",
  "respond_by": "2026-12-16T11:00:00",
  "duplicate_charge_id": null
}
```

Evidence packet:
```json
[
  {
    "category": "prior_transactions",
    "facts": {
      "transactions": [
        {
          "order_id": "O-01001",
          "created_at": "2026-11-16T11:00:00Z",
          "disputed": true,
          "ip": "198.18.3.240",
          "device_id": "dev_01001_f0c8a306",
          "shipping_address": "10114 Maple Lane, Portland, OR 97205",
          "account_id": "C-01001",
          "total": "149"
        },
        {
          "order_id": "O-100101",
          "created_at": "2026-10-27T11:00:00Z",
          "disputed": false,
          "ip": "198.18.3.240",
          "device_id": "dev_01001_f0c8a306",
          "shipping_address": "10114 Maple Lane, Portland, OR 97205",
          "account_id": "C-01001",
          "total": "59"
        },
        {
          "order_id": "O-100102",
          "created_at": "2026-10-20T11:00:00Z",
          "disputed": false,
          "ip": "198.18.3.240",
          "device_id": "dev_01001_f0c8a306",
          "shipping_address": "10114 Maple Lane, Portland, OR 97205",
          "account_id": "C-01001",
          "total": "39"
        },
        {
          "order_id": "O-100103",
          "created_at": "2026-10-13T11:00:00Z",
          "disputed": false,
          "ip": "198.18.3.240",
          "device_id": "dev_01001_f0c8a306",
          "shipping_address": "10114 Maple Lane, Portland, OR 97205",
          "account_id": "C-01001",
          "total": "89"
        },
        {
          "order_id": "O-100104",
          "created_at": "2026-10-06T11:00:00Z",
          "disputed": false,
          "ip": "198.18.3.240",
          "device_id": "dev_01001_f0c8a306",
          "shipping_address": "10114 Maple Lane, Portland, OR 97205",
          "account_id": "C-01001",
          "total": "39"
        },
        {
          "order_id": "O-100105",
          "created_at": "2026-09-29T11:00:00Z",
          "disputed": false,
          "ip": "198.18.3.240",
          "device_id": "dev_01001_f0c8a306",
          "shipping_address": "10114 Maple Lane, Portland, OR 97205",
          "account_id": "C-01001",
          "total": "59"
        },
        {
          "order_id": "O-100106",
          "created_at": "2026-09-22T11:00:00Z",
          "disputed": false,
          "ip": "198.18.3.240",
          "device_id": "dev_01001_f0c8a306",
          "shipping_address": "10114 Maple Lane, Portland, OR 97205",
          "account_id": "C-01001",
          "total": "59"
        },
        {
          "order_id": "O-100107",
          "created_at": "2026-09-15T11:00:00Z",
          "disputed": false,
          "ip": "198.18.3.240",
          "device_id": "dev_01001_f0c8a306",
          "shipping_address": "10114 Maple Lane, Portland, OR 97205",
          "account_id": "C-01001",
          "total": "59"
        },
        {
          "order_id": "O-100108",
          "created_at": "2026-09-08T11:00:00Z",
          "disputed": false,
          "ip": "198.18.3.240",
          "device_id": "dev_01001_f0c8a306",
          "shipping_address": "10114 Maple Lane, Portland, OR 97205",
          "account_id": "C-01001",
          "total": "59"
        },
        {
          "order_id": "O-100109",
          "created_at": "2026-09-01T11:00:00Z",
          "disputed": false,
          "ip": "198.18.3.240",
          "device_id": "dev_01001_f0c8a306",
          "shipping_address": "10114 Maple Lane, Portland, OR 97205",
          "account_id": "C-01001",
          "total": "39"
        },
        {
          "order_id": "O-100110",
          "created_at": "2026-08-25T11:00:00Z",
          "disputed": false,
          "ip": "198.18.3.240",
          "device_id": "dev_01001_f0c8a306",
          "shipping_address": "10114 Maple Lane, Portland, OR 97205",
          "account_id": "C-01001",
          "total": "89"
        },
        {
          "order_id": "O-100111",
          "created_at": "2026-05-20T11:00:00Z",
          "disputed": false,
          "ip": "198.18.3.240",
          "device_id": "dev_01001_f0c8a306",
          "shipping_address": "10114 Maple Lane, Portland, OR 97205",
          "account_id": "C-01001",
          "total": "39"
        },
        {
          "order_id": "O-100112",
          "created_at": "2026-03-21T11:00:00Z",
          "disputed": false,
          "ip": "198.18.3.240",
          "device_id": "dev_01001_f0c8a306",
          "shipping_address": "10114 Maple Lane, Portland, OR 97205",
          "account_id": "C-01001",
          "total": "89"
        }
      ],
      "pages_viewed": [
        1,
        2
      ],
      "total_pages": 2
    }
  }
]
```

Letter:
> We contest dispute D-1001. Undisputed orders O-100111 (May 20, 2026) and O-100112 (March 21, 2026) share the disputed order’s account, device, IP address and shipping address [prior_transactions]. We request review under CE 3.0.

## D-1002 — reason 13.1, decision **fight**

Dispute record:
```json
{
  "dispute_id": "D-1002",
  "reason_code": "13.1",
  "reason_description": "Merchandise not received",
  "amount": 325.0,
  "charge_id": "ch_0003ea",
  "order_reference": "O-01002",
  "card_last4": "4242",
  "opened_at": "2026-11-30T12:00:00",
  "respond_by": "2026-12-16T12:00:00",
  "duplicate_charge_id": null
}
```

Evidence packet:
```json
[
  {
    "category": "delivery_proof",
    "facts": [
      {
        "tracking_number": "PT-O-01002-1",
        "status": "delivered",
        "delivered_at": "2026-11-20T12:00:00Z",
        "delivery_address": "10126 Maple Lane, Portland, OR 97205",
        "signature_name": null
      },
      {
        "tracking_number": "PT-O-01002-2",
        "status": "delivered",
        "delivered_at": "2026-11-21T12:00:00Z",
        "delivery_address": "10126 Maple Lane, Portland, OR 97205",
        "signature_name": null
      }
    ]
  }
]
```

Letter:
> We dispute the merchandise-not-received claim for order O-01002. Both shipments were marked delivered to 10126 Maple Lane, Portland, OR 97205, on November 20 and 21, 2026. [delivery_proof] We request reversal of the chargeback.

## D-1003 — reason 13.3, decision **fight**

Dispute record:
```json
{
  "dispute_id": "D-1003",
  "reason_code": "13.3",
  "reason_description": "Not as described",
  "amount": 149.0,
  "charge_id": "ch_0003eb",
  "order_reference": "O-01003",
  "card_last4": "4242",
  "opened_at": "2026-11-30T13:00:00",
  "respond_by": "2026-12-16T13:00:00",
  "duplicate_charge_id": null
}
```

Evidence packet:
```json
[
  {
    "category": "refund_proof",
    "facts": [
      {
        "charge_id": "ch_0003eb",
        "amount": "149",
        "created_at": "2026-11-28T13:00:00Z",
        "refund_id": "re_ch_0003eb"
      }
    ]
  },
  {
    "category": "product_description",
    "facts": [
      {
        "sku": "SKU-01003",
        "title": "Canvas weekender bag",
        "as_of": "2026-09-17T13:00:00Z",
        "description": "Navy cotton canvas, zip closure, 32 litre capacity."
      }
    ]
  }
]
```

Letter:
> A full refund of 149 for charge ch_0003eb was issued on November 28, 2026, before dispute D-1003 opened on November 30, 2026. Refund ID: re_ch_0003eb. [refund_proof] Please decline the chargeback to prevent a duplicate credit.

## D-1004 — reason 12.6.1, decision **fight**

Dispute record:
```json
{
  "dispute_id": "D-1004",
  "reason_code": "12.6.1",
  "reason_description": "Duplicate processing",
  "amount": 149.0,
  "charge_id": "ch_0003ec",
  "order_reference": "O-01004",
  "card_last4": "4242",
  "opened_at": "2026-11-30T14:00:00",
  "respond_by": "2026-12-16T14:00:00",
  "duplicate_charge_id": "ch_dup_O-01004"
}
```

Evidence packet:
```json
[
  {
    "category": "distinct_orders",
    "facts": [
      {
        "charge_id": "ch_0003ec",
        "order": {
          "order_id": "O-01004",
          "charge_id": "ch_0003ec",
          "created_at": "2026-11-16T14:00:00Z",
          "total": "149",
          "shipping_address": "10149 Cedar Lane, Portland, OR 97205",
          "ip": "198.18.3.243",
          "device_id": "dev_01004_c7efb54e",
          "account_id": "C-01004",
          "customer_id": "C-01004",
          "items": [
            {
              "sku": "SKU-01004",
              "title": "Canvas weekender bag",
              "quantity": 1,
              "price": "149"
            }
          ],
          "shipments": [],
          "refunds": []
        }
      },
      {
        "charge_id": "ch_dup_O-01004",
        "order": {
          "order_id": "O-81004",
          "charge_id": "ch_dup_O-01004",
          "created_at": "2026-11-16T16:00:00Z",
          "total": "149",
          "shipping_address": "10149 Cedar Lane, Portland, OR 97205",
          "ip": "198.18.3.243",
          "device_id": "dev_01004_c7efb54e",
          "account_id": "C-01004",
          "customer_id": "C-01004",
          "items": [
            {
              "sku": "SKU-81004",
              "title": "Wool travel blanket",
              "quantity": 1,
              "price": "149"
            }
          ],
          "shipments": [],
          "refunds": []
        }
      }
    ]
  }
]
```

Letter:
> We dispute this duplicate-processing chargeback. [distinct_orders] confirms charge ch_0003ec (order O-01004, canvas weekender bag, $149) and charge ch_dup_O-01004 (order O-81004, wool travel blanket, $149) are separate orders with distinct SKUs, placed two hours apart. They are not duplicates. We request the chargeback be reversed.

## D-1005 — reason 13.2, decision **accept**

Dispute record:
```json
{
  "dispute_id": "D-1005",
  "reason_code": "13.2",
  "reason_description": "Cancelled recurring",
  "amount": 149.0,
  "charge_id": "ch_0003ed",
  "order_reference": "O-01005",
  "card_last4": "4242",
  "opened_at": "2026-11-30T15:00:00",
  "respond_by": "2026-12-16T15:00:00",
  "duplicate_charge_id": null
}
```

Evidence packet:
```json
[
  {
    "category": "prior_transactions",
    "facts": {
      "transactions": [
        {
          "order_id": "O-100510",
          "created_at": "2026-08-25T15:00:00Z",
          "disputed": false,
          "ip": "198.18.3.244",
          "device_id": "dev_01005_369a3a04",
          "shipping_address": "10153 Birch Lane, Portland, OR 97205",
          "account_id": "C-01005",
          "total": "59"
        },
        {
          "order_id": "O-100511",
          "created_at": "2026-05-20T15:00:00Z",
          "disputed": false,
          "ip": "198.18.3.244",
          "device_id": "dev_01005_369a3a04",
          "shipping_address": "10153 Birch Lane, Portland, OR 97205",
          "account_id": "C-01005",
          "total": "39"
        },
        {
          "order_id": "O-100512",
          "created_at": "2026-03-21T15:00:00Z",
          "disputed": false,
          "ip": "198.18.3.244",
          "device_id": "dev_01005_369a3a04",
          "shipping_address": "10153 Birch Lane, Portland, OR 97205",
          "account_id": "C-01005",
          "total": "39"
        },
        {
          "order_id": "O-01005",
          "created_at": "2026-11-16T15:00:00Z",
          "disputed": true,
          "ip": "198.18.3.244",
          "device_id": "dev_01005_369a3a04",
          "shipping_address": "10153 Birch Lane, Portland, OR 97205",
          "account_id": "C-01005",
          "total": "149"
        },
        {
          "order_id": "O-100501",
          "created_at": "2026-10-27T15:00:00Z",
          "disputed": false,
          "ip": "198.18.3.244",
          "device_id": "dev_01005_369a3a04",
          "shipping_address": "10153 Birch Lane, Portland, OR 97205",
          "account_id": "C-01005",
          "total": "89"
        },
        {
          "order_id": "O-100502",
          "created_at": "2026-10-20T15:00:00Z",
          "disputed": false,
          "ip": "198.18.3.244",
          "device_id": "dev_01005_369a3a04",
          "shipping_address": "10153 Birch Lane, Portland, OR 97205",
          "account_id": "C-01005",
          "total": "89"
        },
        {
          "order_id": "O-100503",
          "created_at": "2026-10-13T15:00:00Z",
          "disputed": false,
          "ip": "198.18.3.244",
          "device_id": "dev_01005_369a3a04",
          "shipping_address": "10153 Birch Lane, Portland, OR 97205",
          "account_id": "C-01005",
          "total": "59"
        },
        {
          "order_id": "O-100504",
          "created_at": "2026-10-06T15:00:00Z",
          "disputed": false,
          "ip": "198.18.3.244",
          "device_id": "dev_01005_369a3a04",
          "shipping_address": "10153 Birch Lane, Portland, OR 97205",
          "account_id": "C-01005",
          "total": "59"
        },
        {
          "order_id": "O-100505",
          "created_at": "2026-09-29T15:00:00Z",
          "disputed": false,
          "ip": "198.18.3.244",
          "device_id": "dev_01005_369a3a04",
          "shipping_address": "10153 Birch Lane, Portland, OR 97205",
          "account_id": "C-01005",
          "total": "89"
        },
        {
          "order_id": "O-100506",
          "created_at": "2026-09-22T15:00:00Z",
          "disputed": false,
          "ip": "198.18.3.244",
          "device_id": "dev_01005_369a3a04",
          "shipping_address": "10153 Birch Lane, Portland, OR 97205",
          "account_id": "C-01005",
          "total": "89"
        },
        {
          "order_id": "O-100507",
          "created_at": "2026-09-15T15:00:00Z",
          "disputed": false,
          "ip": "198.18.3.244",
          "device_id": "dev_01005_369a3a04",
          "shipping_address": "10153 Birch Lane, Portland, OR 97205",
          "account_id": "C-01005",
          "total": "39"
        },
        {
          "order_id": "O-100508",
          "created_at": "2026-09-08T15:00:00Z",
          "disputed": false,
          "ip": "198.18.3.244",
          "device_id": "dev_01005_369a3a04",
          "shipping_address": "10153 Birch Lane, Portland, OR 97205",
          "account_id": "C-01005",
          "total": "89"
        },
        {
          "order_id": "O-100509",
          "created_at": "2026-09-01T15:00:00Z",
          "disputed": false,
          "ip": "198.18.3.244",
          "device_id": "dev_01005_369a3a04",
          "shipping_address": "10153 Birch Lane, Portland, OR 97205",
          "account_id": "C-01005",
          "total": "89"
        }
      ],
      "pages_viewed": [
        1,
        2
      ],
      "total_pages": 2
    }
  },
  {
    "category": "cancellation_policy",
    "facts": {
      "plan": "Travel club monthly",
      "billing_date": "2026-11-16T15:00:00Z",
      "cancel_requests": [],
      "cancellation_policy": "Cancel through account settings or support before the next billing date."
    }
  },
  {
    "category": "usage_logs",
    "facts": [
      {
        "date": "2026-11-18T15:00:00Z",
        "action": "Downloaded travel guide"
      }
    ]
  }
]
```

Letter:
> We accept the chargeback for order O-01005 ($149). Customer cancelled 'Travel club monthly' on 2026-11-13, before the 2026-11-16 billing date per policy [cancellation_policy]. Charge processed in error [prior_transactions]. Refund issued.

## D-1006 — reason 10.4, decision **fight**

Dispute record:
```json
{
  "dispute_id": "D-1006",
  "reason_code": "10.4",
  "reason_description": "Fraud \u2013 card absent",
  "amount": 119.0,
  "charge_id": "ch_0003ee",
  "order_reference": "O-01006",
  "card_last4": "4242",
  "opened_at": "2026-11-30T16:00:00",
  "respond_by": "2026-12-16T16:00:00",
  "duplicate_charge_id": null
}
```

Evidence packet:
```json
[
  {
    "category": "prior_transactions",
    "facts": {
      "transactions": [
        {
          "order_id": "O-100610",
          "created_at": "2026-08-25T16:00:00Z",
          "disputed": false,
          "ip": "198.18.3.245",
          "device_id": "dev_01006_ee876bbd",
          "shipping_address": "10161 Cedar Lane, Portland, OR 97205",
          "account_id": "C-01006",
          "total": "39"
        },
        {
          "order_id": "O-100611",
          "created_at": "2026-05-20T16:00:00Z",
          "disputed": false,
          "ip": "198.18.3.245",
          "device_id": "dev_01006_ee876bbd",
          "shipping_address": "10161 Cedar Lane, Portland, OR 97205",
          "account_id": "C-01006",
          "total": "89"
        },
        {
          "order_id": "O-100612",
          "created_at": "2026-03-21T16:00:00Z",
          "disputed": false,
          "ip": "198.18.3.245",
          "device_id": "dev_01006_ee876bbd",
          "shipping_address": "10161 Cedar Lane, Portland, OR 97205",
          "account_id": "C-01006",
          "total": "39"
        },
        {
          "order_id": "O-01006",
          "created_at": "2026-11-16T16:00:00Z",
          "disputed": true,
          "ip": "198.18.3.245",
          "device_id": "dev_01006_ee876bbd",
          "shipping_address": "10161 Cedar Lane, Portland, OR 97205",
          "account_id": "C-01006",
          "total": "119"
        },
        {
          "order_id": "O-100601",
          "created_at": "2026-10-27T16:00:00Z",
          "disputed": false,
          "ip": "198.18.3.245",
          "device_id": "dev_01006_ee876bbd",
          "shipping_address": "10161 Cedar Lane, Portland, OR 97205",
          "account_id": "C-01006",
          "total": "59"
        },
        {
          "order_id": "O-100602",
          "created_at": "2026-10-20T16:00:00Z",
          "disputed": false,
          "ip": "198.18.3.245",
          "device_id": "dev_01006_ee876bbd",
          "shipping_address": "10161 Cedar Lane, Portland, OR 97205",
          "account_id": "C-01006",
          "total": "89"
        },
        {
          "order_id": "O-100603",
          "created_at": "2026-10-13T16:00:00Z",
          "disputed": false,
          "ip": "198.18.3.245",
          "device_id": "dev_01006_ee876bbd",
          "shipping_address": "10161 Cedar Lane, Portland, OR 97205",
          "account_id": "C-01006",
          "total": "89"
        },
        {
          "order_id": "O-100604",
          "created_at": "2026-10-06T16:00:00Z",
          "disputed": false,
          "ip": "198.18.3.245",
          "device_id": "dev_01006_ee876bbd",
          "shipping_address": "10161 Cedar Lane, Portland, OR 97205",
          "account_id": "C-01006",
          "total": "89"
        },
        {
          "order_id": "O-100605",
          "created_at": "2026-09-29T16:00:00Z",
          "disputed": false,
          "ip": "198.18.3.245",
          "device_id": "dev_01006_ee876bbd",
          "shipping_address": "10161 Cedar Lane, Portland, OR 97205",
          "account_id": "C-01006",
          "total": "89"
        },
        {
          "order_id": "O-100606",
          "created_at": "2026-09-22T16:00:00Z",
          "disputed": false,
          "ip": "198.18.3.245",
          "device_id": "dev_01006_ee876bbd",
          "shipping_address": "10161 Cedar Lane, Portland, OR 97205",
          "account_id": "C-01006",
          "total": "39"
        },
        {
          "order_id": "O-100607",
          "created_at": "2026-09-15T16:00:00Z",
          "disputed": false,
          "ip": "198.18.3.245",
          "device_id": "dev_01006_ee876bbd",
          "shipping_address": "10161 Cedar Lane, Portland, OR 97205",
          "account_id": "C-01006",
          "total": "59"
        },
        {
          "order_id": "O-100608",
          "created_at": "2026-09-08T16:00:00Z",
          "disputed": false,
          "ip": "198.18.3.245",
          "device_id": "dev_01006_ee876bbd",
          "shipping_address": "10161 Cedar Lane, Portland, OR 97205",
          "account_id": "C-01006",
          "total": "89"
        },
        {
          "order_id": "O-100609",
          "created_at": "2026-09-01T16:00:00Z",
          "disputed": false,
          "ip": "198.18.3.245",
          "device_id": "dev_01006_ee876bbd",
          "shipping_address": "10161 Cedar Lane, Portland, OR 97205",
          "account_id": "C-01006",
          "total": "89"
        }
      ],
      "pages_viewed": [
        1,
        2
      ],
      "total_pages": 2
    }
  }
]
```

Letter:
> We contest this fraud chargeback (Reason 10.4) for order O-01006 ($119). The customer has multiple prior undisputed transactions sharing identical IP (198.18.3.245), device ID (dev_01006_ee876bbd), shipping address (10161 Cedar Lane, Portland, OR 97205), and account ID (C-01006), satisfying Compelling Evidence 3.0 requirements. [prior_transactions]

## D-1007 — reason 13.1, decision **fight**

Dispute record:
```json
{
  "dispute_id": "D-1007",
  "reason_code": "13.1",
  "reason_description": "Merchandise not received",
  "amount": 119.0,
  "charge_id": "ch_0003ef",
  "order_reference": "O-01007",
  "card_last4": "4242",
  "opened_at": "2026-11-30T17:00:00",
  "respond_by": "2026-12-16T17:00:00",
  "duplicate_charge_id": null
}
```

Evidence packet:
```json
[
  {
    "category": "delivery_proof",
    "facts": [
      {
        "tracking_number": "PT-O-01007-1",
        "status": "delivered",
        "delivered_at": "2026-11-20T17:00:00Z",
        "delivery_address": "1089 Willow Road, Salem, OR 97301",
        "signature_name": "Jordan Ellis"
      }
    ]
  },
  {
    "category": "address_change_request",
    "facts": [
      {
        "date": "2026-11-18T17:00:00Z",
        "category": "Address change",
        "text": "Please deliver to 1089 Willow Road, Salem, OR 97301 instead. Requested address: 1089 Willow Road, Salem, OR 97301",
        "address": "1089 Willow Road, Salem, OR 97301"
      }
    ]
  }
]
```

Letter:
> We dispute the merchandise-not-received claim. The customer requested delivery to 1089 Willow Road, Salem, OR 97301 on November 18, 2026 [address_change_request]. Tracking PT-O-01007-1 confirms delivery to that address on November 20, before the dispute was opened [delivery_proof]. Please reverse the chargeback.

## D-1008 — reason 13.3, decision **accept**

Dispute record:
```json
{
  "dispute_id": "D-1008",
  "reason_code": "13.3",
  "reason_description": "Not as described",
  "amount": 79.0,
  "charge_id": "ch_0003f0",
  "order_reference": "O-01008",
  "card_last4": "4242",
  "opened_at": "2026-11-30T18:00:00",
  "respond_by": "2026-12-16T18:00:00",
  "duplicate_charge_id": null
}
```

Evidence packet:
```json
[
  {
    "category": "product_description",
    "facts": [
      {
        "sku": "SKU-01008",
        "title": "Canvas weekender bag",
        "as_of": "2026-09-17T18:00:00Z",
        "description": "Navy cotton canvas, zip closure, 32 litre capacity."
      }
    ]
  }
]
```

Letter:
> We accept dispute D-1008 for $79.00 on order O-01008.

## D-1009 — reason 12.6.1, decision **accept**

Dispute record:
```json
{
  "dispute_id": "D-1009",
  "reason_code": "12.6.1",
  "reason_description": "Duplicate processing",
  "amount": 79.0,
  "charge_id": "ch_0003f1",
  "order_reference": "O-01009",
  "card_last4": "4242",
  "opened_at": "2026-11-30T19:00:00",
  "respond_by": "2026-12-16T19:00:00",
  "duplicate_charge_id": "ch_dup_O-01009"
}
```

Evidence packet:
```json
[
  {
    "category": "distinct_orders",
    "facts": [
      {
        "charge_id": "ch_0003f1",
        "order": {
          "order_id": "O-01009",
          "charge_id": "ch_0003f1",
          "created_at": "2026-11-16T19:00:00Z",
          "total": "79",
          "shipping_address": "10196 Maple Lane, Portland, OR 97205",
          "ip": "198.18.3.248",
          "device_id": "dev_01009_f09b9e2d",
          "account_id": "C-01009",
          "customer_id": "C-01009",
          "items": [
            {
              "sku": "SKU-01009",
              "title": "Canvas weekender bag",
              "quantity": 1,
              "price": "79"
            }
          ],
          "shipments": [],
          "refunds": []
        }
      },
      {
        "charge_id": "ch_dup_O-01009",
        "order": {
          "order_id": "O-01009",
          "charge_id": "ch_0003f1",
          "created_at": "2026-11-16T19:00:00Z",
          "total": "79",
          "shipping_address": "10196 Maple Lane, Portland, OR 97205",
          "ip": "198.18.3.248",
          "device_id": "dev_01009_f09b9e2d",
          "account_id": "C-01009",
          "customer_id": "C-01009",
          "items": [
            {
              "sku": "SKU-01009",
              "title": "Canvas weekender bag",
              "quantity": 1,
              "price": "79"
            }
          ],
          "shipments": [],
          "refunds": []
        }
      }
    ]
  }
]
```

Letter:
> We accept dispute D-1009 for duplicate processing. Both charges map to order O-01009, and no refund is recorded. [distinct_orders]

## D-1010 — reason 13.2, decision **fight**

Dispute record:
```json
{
  "dispute_id": "D-1010",
  "reason_code": "13.2",
  "reason_description": "Cancelled recurring",
  "amount": 149.0,
  "charge_id": "ch_0003f2",
  "order_reference": "O-01010",
  "card_last4": "4242",
  "opened_at": "2026-11-30T20:00:00",
  "respond_by": "2026-12-16T20:00:00",
  "duplicate_charge_id": null
}
```

Evidence packet:
```json
[
  {
    "category": "cancellation_policy",
    "facts": {
      "plan": "Travel club monthly",
      "billing_date": "2026-11-16T20:00:00Z",
      "cancel_requests": [],
      "cancellation_policy": "Cancel through account settings or support before the next billing date."
    }
  },
  {
    "category": "usage_logs",
    "facts": [
      {
        "date": "2026-11-18T20:00:00Z",
        "action": "Downloaded travel guide"
      }
    ]
  }
]
```

Letter:
> Dispute D-1010 should be denied. Order O-01010 (ch_0003f2, $149) was billed 2026-11-16 with no cancellation request before billing [cancellation_policy]. The customer used the service on 2026-11-18 by downloading a travel guide [usage_logs]. Policy requires cancellation before the next billing date [cancellation_policy]. No pre-billing cancellation exists; post-billing usage confirms the charge is valid. Please reverse the chargeback.

## D-1011 — reason 10.4, decision **fight**

Dispute record:
```json
{
  "dispute_id": "D-1011",
  "reason_code": "10.4",
  "reason_description": "Fraud \u2013 card absent",
  "amount": 149.0,
  "charge_id": "ch_0003f3",
  "order_reference": "O-01011",
  "card_last4": "4242",
  "opened_at": "2026-11-30T21:00:00",
  "respond_by": "2026-12-16T21:00:00",
  "duplicate_charge_id": null
}
```

Evidence packet:
```json
[
  {
    "category": "prior_transactions",
    "facts": {
      "transactions": [
        {
          "order_id": "O-01011",
          "created_at": "2026-11-16T21:00:00Z",
          "disputed": true,
          "ip": "198.18.3.250",
          "device_id": "dev_01011_b832971c",
          "shipping_address": "10211 Birch Lane, Portland, OR 97205",
          "account_id": "C-01011",
          "total": "149"
        },
        {
          "order_id": "O-101101",
          "created_at": "2026-10-27T21:00:00Z",
          "disputed": false,
          "ip": "198.18.3.250",
          "device_id": "dev_01011_b832971c",
          "shipping_address": "10211 Birch Lane, Portland, OR 97205",
          "account_id": "C-01011",
          "total": "89"
        },
        {
          "order_id": "O-101102",
          "created_at": "2026-10-20T21:00:00Z",
          "disputed": false,
          "ip": "198.18.3.250",
          "device_id": "dev_01011_b832971c",
          "shipping_address": "10211 Birch Lane, Portland, OR 97205",
          "account_id": "C-01011",
          "total": "89"
        },
        {
          "order_id": "O-101103",
          "created_at": "2026-10-13T21:00:00Z",
          "disputed": false,
          "ip": "198.18.3.250",
          "device_id": "dev_01011_b832971c",
          "shipping_address": "10211 Birch Lane, Portland, OR 97205",
          "account_id": "C-01011",
          "total": "89"
        },
        {
          "order_id": "O-101104",
          "created_at": "2026-10-06T21:00:00Z",
          "disputed": false,
          "ip": "198.18.3.250",
          "device_id": "dev_01011_b832971c",
          "shipping_address": "10211 Birch Lane, Portland, OR 97205",
          "account_id": "C-01011",
          "total": "89"
        },
        {
          "order_id": "O-101105",
          "created_at": "2026-09-29T21:00:00Z",
          "disputed": false,
          "ip": "198.18.3.250",
          "device_id": "dev_01011_b832971c",
          "shipping_address": "10211 Birch Lane, Portland, OR 97205",
          "account_id": "C-01011",
          "total": "59"
        },
        {
          "order_id": "O-101106",
          "created_at": "2026-09-22T21:00:00Z",
          "disputed": false,
          "ip": "198.18.3.250",
          "device_id": "dev_01011_b832971c",
          "shipping_address": "10211 Birch Lane, Portland, OR 97205",
          "account_id": "C-01011",
          "total": "89"
        },
        {
          "order_id": "O-101107",
          "created_at": "2026-09-15T21:00:00Z",
          "disputed": false,
          "ip": "198.18.3.250",
          "device_id": "dev_01011_b832971c",
          "shipping_address": "10211 Birch Lane, Portland, OR 97205",
          "account_id": "C-01011",
          "total": "89"
        },
        {
          "order_id": "O-101108",
          "created_at": "2026-09-08T21:00:00Z",
          "disputed": false,
          "ip": "198.18.3.250",
          "device_id": "dev_01011_b832971c",
          "shipping_address": "10211 Birch Lane, Portland, OR 97205",
          "account_id": "C-01011",
          "total": "59"
        },
        {
          "order_id": "O-101109",
          "created_at": "2026-09-01T21:00:00Z",
          "disputed": false,
          "ip": "198.18.3.250",
          "device_id": "dev_01011_b832971c",
          "shipping_address": "10211 Birch Lane, Portland, OR 97205",
          "account_id": "C-01011",
          "total": "39"
        },
        {
          "order_id": "O-101110",
          "created_at": "2026-08-25T21:00:00Z",
          "disputed": false,
          "ip": "198.18.3.250",
          "device_id": "dev_01011_b832971c",
          "shipping_address": "10211 Birch Lane, Portland, OR 97205",
          "account_id": "C-01011",
          "total": "89"
        },
        {
          "order_id": "O-101111",
          "created_at": "2026-05-20T21:00:00Z",
          "disputed": false,
          "ip": "198.18.3.250",
          "device_id": "dev_01011_b832971c",
          "shipping_address": "10211 Birch Lane, Portland, OR 97205",
          "account_id": "C-01011",
          "total": "39"
        },
        {
          "order_id": "O-101112",
          "created_at": "2026-03-21T21:00:00Z",
          "disputed": false,
          "ip": "198.18.3.250",
          "device_id": "dev_01011_b832971c",
          "shipping_address": "10211 Birch Lane, Portland, OR 97205",
          "account_id": "C-01011",
          "total": "59"
        }
      ],
      "pages_viewed": [
        1,
        2
      ],
      "total_pages": 2
    }
  }
]
```

Letter:
> We dispute this card-absent fraud claim. Order O-01011 ($149) matches the customer's established purchasing pattern: prior undisputed orders O-101101 and O-101102 used the same IP, device ID, and shipping address at 10211 Birch Lane, Portland, OR 97205. [prior_transactions] This consistent history demonstrates legitimate cardholder activity. Please reverse the chargeback.

## D-1013 — reason 13.3, decision **accept**

Dispute record:
```json
{
  "dispute_id": "D-1013",
  "reason_code": "13.3",
  "reason_description": "Not as described",
  "amount": 79.0,
  "charge_id": "ch_0003f5",
  "order_reference": "O-01013",
  "card_last4": "4242",
  "opened_at": "2026-11-30T23:00:00",
  "respond_by": "2026-12-16T23:00:00",
  "duplicate_charge_id": null
}
```

Evidence packet:
```json
[
  {
    "category": "product_description",
    "facts": [
      {
        "sku": "SKU-01013",
        "title": "Leather travel satchel",
        "as_of": "2026-09-17T23:00:00Z",
        "description": "Navy cotton canvas, zip closure, 32 litre capacity."
      }
    ]
  }
]
```

Letter:
> We accept dispute D-1013 for charge ch_0003f5. The order listed a Canvas weekender bag, while the product listing titled the item Leather travel satchel [product_description].

## D-1014 — reason 12.6.1, decision **fight**

Dispute record:
```json
{
  "dispute_id": "D-1014",
  "reason_code": "12.6.1",
  "reason_description": "Duplicate processing",
  "amount": 79.0,
  "charge_id": "ch_0003f6",
  "order_reference": "O-01014",
  "card_last4": "4242",
  "opened_at": "2026-12-01T00:00:00",
  "respond_by": "2026-12-17T00:00:00",
  "duplicate_charge_id": "ch_dup_O-01014"
}
```

Evidence packet:
```json
[
  {
    "category": "refund_proof",
    "facts": [
      {
        "charge_id": "ch_0003f6",
        "amount": "79",
        "created_at": "2026-11-29T00:00:00Z",
        "refund_id": "re_ch_0003f6"
      }
    ]
  },
  {
    "category": "distinct_orders",
    "facts": [
      {
        "charge_id": "ch_0003f6",
        "order": {
          "order_id": "O-01014",
          "charge_id": "ch_0003f6",
          "created_at": "2026-11-17T00:00:00Z",
          "total": "79",
          "shipping_address": "10149 Cedar Lane, Portland, OR 97205",
          "ip": "198.18.3.243",
          "device_id": "dev_01004_c7efb54e",
          "account_id": "C-01004",
          "customer_id": "C-01004",
          "items": [
            {
              "sku": "SKU-01014",
              "title": "Canvas weekender bag",
              "quantity": 1,
              "price": "79"
            }
          ],
          "shipments": [],
          "refunds": [
            {
              "charge_id": "ch_0003f6",
              "amount": "79",
              "created_at": "2026-11-29T00:00:00Z",
              "refund_id": "re_ch_0003f6"
            }
          ]
        }
      },
      {
        "charge_id": "ch_dup_O-01014",
        "order": {
          "order_id": "O-01014",
          "charge_id": "ch_0003f6",
          "created_at": "2026-11-17T00:00:00Z",
          "total": "79.00",
          "shipping_address": "10149 Cedar Lane, Portland, OR 97205",
          "ip": "198.18.3.243",
          "device_id": "dev_01004_c7efb54e",
          "account_id": "C-01004",
          "customer_id": "C-01004",
          "items": [
            {
              "sku": "SKU-01014",
              "title": "Canvas weekender bag",
              "quantity": 1,
              "price": "79.00"
            }
          ],
          "shipments": [],
          "refunds": [
            {
              "charge_id": "ch_0003f6",
              "amount": "79.00",
              "created_at": "2026-11-29T00:00:00Z",
              "refund_id": "re_ch_0003f6"
            }
          ]
        }
      }
    ]
  }
]
```

Letter:
> We request reversal of dispute D-1014. A full refund of 79 was issued for charge ch_0003f6 on November 29, 2026, before the dispute opened on December 1, 2026. [refund_proof]

## D-1015 — reason 13.2, decision **accept**

Dispute record:
```json
{
  "dispute_id": "D-1015",
  "reason_code": "13.2",
  "reason_description": "Cancelled recurring",
  "amount": 119.0,
  "charge_id": "ch_0003f7",
  "order_reference": "O-01015",
  "card_last4": "4242",
  "opened_at": "2026-12-01T01:00:00",
  "respond_by": "2026-12-17T01:00:00",
  "duplicate_charge_id": null
}
```

Evidence packet:
```json
[
  {
    "category": "cancellation_policy",
    "facts": {
      "plan": "Travel club monthly",
      "billing_date": "2026-11-17T01:00:00Z",
      "cancel_requests": [],
      "cancellation_policy": "Cancel through account settings or support before the next billing date."
    }
  },
  {
    "category": "usage_logs",
    "facts": [
      {
        "date": "2026-11-19T01:00:00Z",
        "action": "Downloaded travel guide"
      }
    ]
  }
]
```

Letter:
> Accepting chargeback D-1015 ($119, ch_0003f7, order O-01015). The cancellation request predates the November 17, 2026 billing date. [cancellation_policy] documents the cancellation terms; [usage_logs] shows a November 19 download after billing, which does not override the prior cancellation. We accept the dispute and will not represent the charge.

## D-1022 — reason 13.1, decision **accept**

Dispute record:
```json
{
  "dispute_id": "D-1022",
  "reason_code": "13.1",
  "reason_description": "Merchandise not received",
  "amount": 119.0,
  "charge_id": "ch_0003fe",
  "order_reference": "O-01022",
  "card_last4": "4242",
  "opened_at": "2026-12-01T08:00:00",
  "respond_by": "2026-12-17T08:00:00",
  "duplicate_charge_id": null
}
```

Evidence packet:
```json
[
  {
    "category": "delivery_proof",
    "facts": [
      {
        "tracking_number": "PT-O-01022-1",
        "status": "delivered",
        "delivered_at": "2026-11-21T08:00:00Z",
        "delivery_address": "10326 Birch Lane, Portland, OR 97205",
        "signature_name": "Avery Morgan"
      },
      {
        "tracking_number": "PT-O-01022-2",
        "status": "returned_to_sender",
        "delivered_at": null,
        "delivery_address": "10326 Birch Lane, Portland, OR 97205",
        "signature_name": "Avery Morgan"
      }
    ]
  },
  {
    "category": "prior_transactions",
    "facts": {
      "transactions": [
        {
          "order_id": "O-01022",
          "created_at": "2026-11-17T08:00:00Z",
          "disputed": true,
          "ip": "198.18.4.7",
          "device_id": "dev_01022_62e5fa07",
          "shipping_address": "10326 Birch Lane, Portland, OR 97205",
          "account_id": "C-01022",
          "total": "119"
        },
        {
          "order_id": "O-102201",
          "created_at": "2026-10-28T08:00:00Z",
          "disputed": false,
          "ip": "198.18.4.7",
          "device_id": "dev_01022_62e5fa07",
          "shipping_address": "10326 Birch Lane, Portland, OR 97205",
          "account_id": "C-01022",
          "total": "89"
        },
        {
          "order_id": "O-102202",
          "created_at": "2026-10-21T08:00:00Z",
          "disputed": false,
          "ip": "198.18.4.7",
          "device_id": "dev_01022_62e5fa07",
          "shipping_address": "10326 Birch Lane, Portland, OR 97205",
          "account_id": "C-01022",
          "total": "39"
        },
        {
          "order_id": "O-102203",
          "created_at": "2026-10-14T08:00:00Z",
          "disputed": false,
          "ip": "198.18.4.7",
          "device_id": "dev_01022_62e5fa07",
          "shipping_address": "10326 Birch Lane, Portland, OR 97205",
          "account_id": "C-01022",
          "total": "39"
        },
        {
          "order_id": "O-102204",
          "created_at": "2026-10-07T08:00:00Z",
          "disputed": false,
          "ip": "198.18.4.7",
          "device_id": "dev_01022_62e5fa07",
          "shipping_address": "10326 Birch Lane, Portland, OR 97205",
          "account_id": "C-01022",
          "total": "39"
        },
        {
          "order_id": "O-102205",
          "created_at": "2026-09-30T08:00:00Z",
          "disputed": false,
          "ip": "198.18.4.7",
          "device_id": "dev_01022_62e5fa07",
          "shipping_address": "10326 Birch Lane, Portland, OR 97205",
          "account_id": "C-01022",
          "total": "59"
        },
        {
          "order_id": "O-102206",
          "created_at": "2026-09-23T08:00:00Z",
          "disputed": false,
          "ip": "198.18.4.7",
          "device_id": "dev_01022_62e5fa07",
          "shipping_address": "10326 Birch Lane, Portland, OR 97205",
          "account_id": "C-01022",
          "total": "89"
        },
        {
          "order_id": "O-102207",
          "created_at": "2026-09-16T08:00:00Z",
          "disputed": false,
          "ip": "198.18.4.7",
          "device_id": "dev_01022_62e5fa07",
          "shipping_address": "10326 Birch Lane, Portland, OR 97205",
          "account_id": "C-01022",
          "total": "89"
        },
        {
          "order_id": "O-102208",
          "created_at": "2026-09-09T08:00:00Z",
          "disputed": false,
          "ip": "198.18.4.7",
          "device_id": "dev_01022_62e5fa07",
          "shipping_address": "10326 Birch Lane, Portland, OR 97205",
          "account_id": "C-01022",
          "total": "89"
        },
        {
          "order_id": "O-102209",
          "created_at": "2026-09-02T08:00:00Z",
          "disputed": false,
          "ip": "198.18.4.7",
          "device_id": "dev_01022_62e5fa07",
          "shipping_address": "10326 Birch Lane, Portland, OR 97205",
          "account_id": "C-01022",
          "total": "89"
        },
        {
          "order_id": "O-102210",
          "created_at": "2026-08-26T08:00:00Z",
          "disputed": false,
          "ip": "198.18.4.7",
          "device_id": "dev_01022_62e5fa07",
          "shipping_address": "10326 Birch Lane, Portland, OR 97205",
          "account_id": "C-01022",
          "total": "59"
        },
        {
          "order_id": "O-102211",
          "created_at": "2026-05-21T08:00:00Z",
          "disputed": false,
          "ip": "198.18.4.7",
          "device_id": "dev_01022_62e5fa07",
          "shipping_address": "10326 Birch Lane, Portland, OR 97205",
          "account_id": "C-01022",
          "total": "39"
        },
        {
          "order_id": "O-102212",
          "created_at": "2026-03-22T08:00:00Z",
          "disputed": false,
          "ip": "198.18.4.7",
          "device_id": "dev_01022_62e5fa07",
          "shipping_address": "10326 Birch Lane, Portland, OR 97205",
          "account_id": "C-01022",
          "total": "39"
        }
      ],
      "pages_viewed": [
        1,
        2
      ],
      "total_pages": 2
    }
  }
]
```

Letter:
> We accept dispute D-1022 for merchandise not received. Shipment PT-O-01022-2 was returned to sender, although PT-O-01022-1 is marked delivered on November 21, 2026. [delivery_proof]
