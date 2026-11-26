"""
Ground truth for the two sample PDFs, typed in by reading the scanned page
images by eye.  (grade -> (power/fertilizer/defence price, other-sector price)),
all in Rs per tonne.  G1 has no fixed price ('*' in the notification).
"""

# GCV band edges: G2 is 6700-7000, G3 is 6400-6700, ... G17 is 2200-2500
GCV_EDGES = [7000, 6700, 6400, 6100, 5800, 5500, 5200, 4900, 4600,
             4300, 4000, 3700, 3400, 3100, 2800, 2500, 2200]


def _table(pairs):
    """pairs = [(power, other) for G2 ... G17]"""
    assert len(pairs) == 16
    return {f"G{i}": p for i, p in enumerate(pairs, start=2)}


EXPECTED = {
    # ---- 2023 notification (no. 100 of 30.05.2023, effective 31.05.2023) ----
    "CIL_Price_notification_dated_30_05_2023.pdf": {
        "meta": dict(notification_no="100", notification_date="2023-05-30",
                     effective_date="2023-05-31", corrigendum_no="102",
                     cover_letter_ref="104", g1_increment_rs_te=100,
                     rajmahal_surcharge_rs_te=450.0),
        "I": _table([(3560, 3560), (3410, 3410), (3250, 3250), (2970, 2970),
                     (2510, 2730), (2090, 2510), (1590, 1908), (1240, 1488),
                     (1120, 1344), (965, 1155), (896, 1073), (827, 990),
                     (758, 907), (600, 718), (514, 614), (457, 546)]),
        "II": _table([(3560, 3560), (3410, 3410), (3250, 3250), (2970, 2970),
                      (2740, 2800), (2510, 2630), (1910, 2292), (1490, 1788),
                      (1340, 1608), (1155, 1384), (1073, 1285), (990, 1186),
                      (907, 1086), (718, 860), (614, 735), (546, 653)]),
    },
    # ---- 2020 notification (no. 194 of 27.11.2020, effective 01.12.2020) ----
    "CIL_Price_notification_no_194_dated_27_11_2020.pdf": {
        "meta": dict(notification_no="194", notification_date="2020-11-27",
                     effective_date="2020-12-01", g1_increment_rs_te=100,
                     rajmahal_surcharge_rs_te=450.0),
        "I": _table([(3298, 3298), (3154, 3154), (3010, 3010), (2747, 2747),
                     (2327, 2534), (1936, 2321), (1475, 1767), (1150, 1378),
                     (1034, 1238), (965, 1155), (896, 1073), (827, 990),
                     (758, 907), (600, 718), (514, 614), (457, 546)]),
        "II": _table([(3298, 3298), (3154, 3154), (3010, 3010), (2747, 2747),
                      (2534, 2590), (2321, 2433), (1767, 2119), (1378, 1652),
                      (1238, 1484), (1155, 1384), (1073, 1285), (990, 1186),
                      (907, 1086), (718, 860), (614, 735), (546, 653)]),
    },
}
