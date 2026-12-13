"""
Year constants for the independent references, typed by hand from each year's forms and
instructions (not read from params/). Pick the year with TAX_YEAR (default 2026).
2026: Rev. Proc. 2025-32 and the 2026 draft forms. 2025: Rev. Proc. 2024-40, the final 2025
Form 1040 instructions, Schedule A, Schedule SE, Form 8959 and W-2 instructions.
"""
import os
YEAR = int(os.environ.get("TAX_YEAR", "2026"))
Y = {
    2026: dict(
        STD={"single": 16100, "mfs": 16100, "hoh": 24150, "mfj": 32200, "qss": 32200},
        AGED_BLIND=(1650, 2050),          # married/qss amount, single/hoh amount
        SS_MAX="11439.00",                # W-2 instructions: 6.2% x $184,500
        SE_BASE=184500,
        MILES=("0.725", "0.76"),          # Jan-Jun, Jul-Dec
        SALT_CAP=40400, SALT_START=505000,
        MIP=True, CHARITY_FLOOR="0.005", TRIM=True, LINE12F=True,
        TIPS_FROM="box12",                # box 12 codes TP and TT
        BORN_KEY="BornBefore1962",
        GAMBLING_LOSS_SHARE="0.9",        # Schedule A line 17a: lesser of 90% of losses or winnings
        # family credits: Schedule 8812, Form 2441, Pub. 501, EIC Worksheet A (2026 draft instructions)
        QR_INCOME=5300, EIC_INVEST=12200, PUBLIC_BENEFIT=True,
        EIC_START={"mfj": [18140, 31160, 31160, 31160], "other": [10860, 23890, 23890, 23890]},
        CARE_RATE=dict(start=50, middle=35, mid_until={"mfj": 150000, "other": 75000}, step2={"mfj": 4000, "other": 2000}),
        CARE_EXCLUSION=7500,
        HSA_SELF=4400, HSA_FAMILY=8750,   # Form 8889 line 3 (2026 draft)
    ),
    2025: dict(
        STD={"single": 15750, "mfs": 15750, "hoh": 23625, "mfj": 31500, "qss": 31500},
        AGED_BLIND=(1600, 2000),
        SS_MAX="10918.20",                # "should not exceed $10,918.20 ($176,100 x 6.2%)"
        SE_BASE=176100,
        MILES=("0.70", "0.70"),           # 70 cents a mile all year
        SALT_CAP=40000, SALT_START=500000,
        MIP=False, CHARITY_FLOOR=None, TRIM=False, LINE12F=False,
        TIPS_FROM="box7",                 # W-2 box 7 (or the filer's own records); overtime from records
        BORN_KEY="BornBefore1961",
        GAMBLING_LOSS_SHARE="1",          # 2025: losses up to winnings (Schedule A line 16)
        QR_INCOME=5200, EIC_INVEST=11950, PUBLIC_BENEFIT=False,
        EIC_START={"mfj": [17730, 30470, 30470, 30470], "other": [10620, 23350, 23350, 23350]},
        CARE_RATE=dict(start=35, middle=35, mid_until=None, step2=None),   # 35% down 1 point per $2,000 over $15,000, to 20%
        CARE_EXCLUSION=5000,
        HSA_SELF=4300, HSA_FAMILY=8550,   # Form 8889 line 3 (2025)
    ),
}[YEAR]
globals().update(Y)
