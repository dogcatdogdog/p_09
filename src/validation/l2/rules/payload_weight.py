"""H-PHY-003: 载荷重量校验。

规则:
  单载荷: payload.weight ≤ device.max_payload
  多载荷: Σ(payload_i.weight) ≤ device.max_payload

  单载荷合规 → PASS
  多载荷合计超限 → HARD_FAIL
"""


def validate_payload_weight(device, payloads: list):
    """校验载荷重量是否在设备允许范围内。"""
    raise NotImplementedError("T-2.4 实现")
