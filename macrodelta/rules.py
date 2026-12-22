"""Deterministic classification rules. Everything here is copied into build_info."""

import struct

CONTEST_RADIUS = 2000        # game units from the pit; chosen with scripts/contest_sensitivity.py
CONTEST_WINDOW_S = 15        # seconds before the take
GIVE_MAX_ENEMIES = 1
CONTEST_MIN_ENEMIES = 3
STORED_RADII = (2000, 3000)  # both are stored on objective_takes for auditing

TRADE_WINDOW_S = 60
GRUB_GROUP_GAP_S = 60        # same-team grub kills closer than this form one take
POSITION_STEP_S = 5
POSITION_TOLERANCE_S = 3     # no row is written if no snapshot is this close
GOLD_STEP_S = 30
CLOCK_JUMP_S = 600           # an event whose game clock leaps this far forward is bogus

DRAKES = {f"slay{n}Drake": n.lower() for n in ("Cloud", "Infernal", "Mountain", "Ocean", "Hextech", "Chemtech")}
# slayDragon is deliberately absent: it duplicates the elemental and Elder entries.
EPICS = {
    **{k: ("drake", v) for k, v in DRAKES.items()},
    "slayElderDragon": ("elder", "elder"),
    "slayBaron": ("baron", "baron"),
    "slayRiftHerald": ("herald", "herald"),
    "slayVoidGrub": ("voidgrubs", "voidgrubs"),
    "slayVoraciousAtakhan": ("atakhan", "voracious"),
    "slayRuinousAtakhan": ("atakhan", "ruinous"),
    "slayThornboundAtakhan": ("atakhan", "thornbound"),
}

DRAGON_PIT, BARON_PIT = (9837, 4397), (5007, 10471)
ATAKHAN_PITS = ((3088, 11591), (11723, 3511))
PITS = {"drake": (DRAGON_PIT,), "elder": (DRAGON_PIT,), "baron": (BARON_PIT,), "herald": (BARON_PIT,),
        "voidgrubs": (BARON_PIT,), "atakhan": ATAKHAN_PITS}

CONTEST_RULE = (
    f"INFERRED. Count distinct enemies who were alive and within {CONTEST_RADIUS} units of the pit in any snapshot "
    f"from T-{CONTEST_WINDOW_S}s to T. give: <= {GIVE_MAX_ENEMIES}; unclear: between; contest: >= {CONTEST_MIN_ENEMIES}. "
    "For grouped Voidgrubs, T is the last grub."
)
TRADE_RULE = (
    f"INFERRED. Gains of the conceding team from T-{TRADE_WINDOW_S}s to T+{TRADE_WINDOW_S}s; first match wins. "
    "1 game_end: the game ended before the window closed. "
    "2 objective_trade: epics >= 1 or inhibitors >= 1. "
    "3 tower_trade: towers >= 1. "
    "4 kill_trade: conceding_kills > taking_kills. "
    "5 plate_trade: plates >= 1. "
    "6 no_return: none of the above."
)

POSITION_FORMAT = "<20hHH"   # x,y for slots 0-9, then alive bitmask, then jump bitmask
MISSING = -32768


def sub_era(patch):
    major, minor = (int(p) for p in patch.split("."))
    if major == 16:
        return "2026"
    if major == 15:
        return "2025_post_15_9" if minor >= 9 else "2025_pre_15_9"
    raise ValueError(f"unexpected patch {patch}")


def contest_class(enemies):
    if enemies <= GIVE_MAX_ENEMIES:
        return "give"
    return "contest" if enemies >= CONTEST_MIN_ENEMIES else "unclear"


def trade_class(*, truncated, epics, inhibitors, towers, plates, conceding_kills, taking_kills):
    if truncated:
        return "game_end"
    if epics or inhibitors:
        return "objective_trade"
    if towers:
        return "tower_trade"
    if conceding_kills > taking_kills:
        return "kill_trade"
    return "plate_trade" if plates else "no_return"


def encode_positions(points, alive, jumped):
    """points: ten (x, y) or None, in slot order. alive/jumped: ten booleans."""
    flat = [v for p in points for v in (p if p else (MISSING, MISSING))]
    mask = lambda bits: sum(1 << i for i, b in enumerate(bits) if b)
    return struct.pack(POSITION_FORMAT, *flat, mask(alive), mask(jumped))


def decode_positions(blob):
    """-> ten dicts {x, y, alive, jump}. Do not join a trail across alive=False or jump=True."""
    *flat, alive, jumped = struct.unpack(POSITION_FORMAT, blob)
    out = []
    for i in range(10):
        x, y = flat[2 * i], flat[2 * i + 1]
        known = x != MISSING
        out.append({"x": x if known else None, "y": y if known else None,
                    "alive": bool(alive >> i & 1), "jump": bool(jumped >> i & 1)})
    return out
