# 模块与边界

领域 AI/ML / 传统ML。市场井错开经营时段安排。模型是绝对误差直方图梯度树。

## 功能模块

| 模块 | 职责 | 子包 | 核心源码 | 独立验证 |
| --- | --- | --- | --- | --- |
| M1 | 单据接收与隔离 | gully_inspections | `src/gullymap/gully_inspections/service.py` `src/gullymap/gully_inspections/contracts.py` | `tests/test_gully_inspections.py` |
| M2 | 时点修订与回执切片 | road_cutoffs | `src/gullymap/road_cutoffs/service.py` `src/gullymap/road_cutoffs/contracts.py` | `tests/test_road_cutoffs.py` |
| M3 | 信号编码与样本分布 | runoff_signals | `src/gullymap/runoff_signals/service.py` `src/gullymap/runoff_signals/contracts.py` | `tests/test_runoff_signals.py` |
| M4 | 模型训练和单据估值 | fill_boost | `src/gullymap/fill_boost/service.py` `src/gullymap/fill_boost/contracts.py` | `tests/test_fill_boost.py` |
| M5 | 基线回验与拒识 | gully_holdout | `src/gullymap/gully_holdout/service.py` `src/gullymap/gully_holdout/contracts.py` | `tests/test_gully_holdout.py` |
| M6 | 工位和容量分派 | sweep_permits | `src/gullymap/sweep_permits/service.py` `src/gullymap/sweep_permits/contracts.py` | `tests/test_sweep_permits.py` |
| M7 | 渠道会计和历史效果回放 | street_balance | `src/gullymap/street_balance/service.py` `src/gullymap/street_balance/contracts.py` | `tests/test_street_balance.py` |
| M8 | 签发事务、重试与归档 | gully_registry | `src/gullymap/gully_registry/service.py` `src/gullymap/gully_registry/contracts.py` | `tests/test_gully_registry.py` |

## 边界复核

| 编号 | 业务或模型后果 | 处理位置 | 验证用例 |
| --- | --- | --- | --- |
| TRAP-31 | 非有限标签会污染拟合 | `src/gullymap/fill_boost/service.py` | `tests/test_fill_boost.py::test_trap_31_nonfinite_training_target_is_rejected` |
| TRAP-32 | 常量读数导致缩放除零 | `src/gullymap/runoff_signals/service.py` | `tests/test_runoff_signals.py::test_trap_32_constant_signal_keeps_nonzero_scale` |
| TRAP-37 | 缺失和真实中位数不可混成一类 | `src/gullymap/runoff_signals/service.py` | `tests/test_runoff_signals.py::test_trap_37_missing_flag_has_its_own_feature` |
| TRAP-41 | 未来修订污染当时计划 | `src/gullymap/road_cutoffs/service.py` | `tests/test_road_cutoffs.py::test_trap_41_future_revision_is_not_visible` |
| TRAP-42 | 未成熟标签进训练窗 | `src/gullymap/road_cutoffs/service.py` | `tests/test_road_cutoffs.py::test_trap_42_training_label_at_cutoff_is_mature` |
| TRAP-43 | 未知类别静默自动派工 | `src/gullymap/gully_holdout/service.py` | `tests/test_gully_holdout.py::test_trap_43_unknown_cohort_cannot_be_automatically_dispatched` |
| TRAP-44 | 空校准桶显示假零 | `src/gullymap/gully_holdout/service.py` | `tests/test_gully_holdout.py::test_trap_44_empty_reliability_bins_have_no_fake_zero` |
| TRAP-51 | 相同冻结窗重复拟合漂移 | `src/gullymap/fill_boost/service.py` | `tests/test_fill_boost.py::test_trap_51_retraining_same_frozen_window_is_reproducible` |
| TRAP-54 | 批推理顺序影响个单结果 | `src/gullymap/fill_boost/service.py` | `tests/test_fill_boost.py::test_trap_54_batch_order_does_not_change_a_forecast` |
| TRAP-19 | 裁决顺序随输入排序变化 | `src/gullymap/sweep_permits/service.py` | `tests/test_sweep_permits.py::test_trap_19_priority_is_order_independent` |
| TRAP-23 | 隔离窗边界被重复归档 | `src/gullymap/road_cutoffs/service.py` | `tests/test_road_cutoffs.py::test_trap_23_embargo_membership_is_half_open` |
| TRAP-26 | 旧版本覆盖签发 | `src/gullymap/gully_registry/service.py` | `tests/test_gully_registry.py::test_trap_26_stale_version_preserves_signed_document` |
