"""Power-limit bounds shared by the state payload and write validation.

The vendor app's PMO power-limit setting uses min 1000 W, max 23000 W, step 1
(mobile 2.54.2, `PMO_POWER_LIMIT`). The box endpoint accepts 0 as the
"unlimited" clear and rejects values below 1000 (live: 900 -> HTTP 400,
2026-12-08); the web UI caps the editable range at 60000.
"""

from smartbox.protocol.values import POWER_LIMIT_MAX as _POWER_LIMIT_MAX

POWER_LIMIT_MIN = 1_000
POWER_LIMIT_MAX = _POWER_LIMIT_MAX
POWER_LIMIT_UNLIMITED = 0
