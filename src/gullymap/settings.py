from datetime import datetime

TITLE = '道路雨水井清掏复查'
MODEL_LABEL = '绝对误差直方图梯度树'
TARGET_NAME = '预计槽内沉积厘米'
CLASSIFIER = False
TARGET_MAX = 82
HIGH_FIRST = True
QUANTILE = None
EXPOSURE_LIMIT = 49.2
SIGNALS = (('leaves', '落叶覆盖/%', 0.0, 95.0), ('age_days', '距上次清掏/天', 1.0, 80.0), ('storm_mm', '近晨雨量/mm', 0.0, 67.0))
COHORTS = ('主干道井', '校区井', '集市井')
CROSS_FIELDS = (0, 1)
MIN_GROUP = 6
CHANNELS = ('占道窗', '清掏车', '巡检人员')
CHANNEL_LIMITS = (9, 8, 9)
CAPACITY_LABEL = '占道窗'
AREA_LIMIT = 2
MAX_AREA_SHARES = {}
DEFAULT_BUDGET = 16
HISTORIC_SNAPSHOT_HOURS = 2
EMBARGO_HOURS = 48
VALIDATION_START = datetime.fromisoformat('2026-09-16T00:00:00+00:00')
EVALUATION_END = datetime.fromisoformat('2026-10-10T00:00:00+00:00')
FREEZE = datetime.fromisoformat('2026-10-15T12:00:00+00:00')
