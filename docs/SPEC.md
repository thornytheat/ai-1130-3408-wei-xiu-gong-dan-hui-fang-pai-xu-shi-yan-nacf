# 维修工单回访排序实验 · 业务规格

按商户确定性分桶，合并重复曝光，分配比例异常时停止实验结果出账。

家电服务回访运营员使用 `result.decision` 处理维修商户回访排序实验请求。最终交付为商户黏性分桶与合格实验账单。

有效请求的业务拒绝在结果体保留原因与交接动作。格式错误返回 422。输入时间使用样例所列业务日序或相对分钟，窗口结束点采用各阶段声明的比较方式。运行凭证按规范化 UTF-8 JSON 计算摘要，可用 `verify` 核对。

## 决策阶段

### merchant_identity

商户的多个账户归并到同一试验身份，不具备试验权限的账户不能发号。

输入字段 `merchants`。
  
对账字段 `identities.1.group`、`identities.2.group`、`excluded_accounts`。

### callback_buckets

以公开配置和 UTF-8 商户身份做稳定分桶，同组织所有账户取同一桶。

输入字段 `identities`、`experiment`、`salt`、`share`。
  
对账字段 `assignments.1.group`、`assignments.2.group`。

### merger_roster

两家维修商户并户后只保留一个稳定版次：以公开配置和规范化 UTF-8 并户身份（成员组织排序拼接）按分桶同算法重新取桶。并户前的回访结果不得改判——历史实发版次与并户版次冲突的账户暂缓发号（`callback-variant-conflict`），无历史回访的账户随并户调整，版次一致的账户保留；同一账户出现两个版次回访按 `conflicting-history` 隔离。并户后任一历史版次失去对照臂（`arm-loss`）或有效回访量低于门槛（`below-min-exposures`）时，整批暂缓，名单中的账户一律不发号。

输入字段 `mergers`、`assignments`、`exposures`、`experiment`、`salt`、`share`、`min_exposures`。
  
对账字段 `merged_roster.0.variant`、`held_accounts`、`adjustable_accounts`、`suspended_accounts`、`merger_batches`。历史回访按原组织在 `group_reconciliation` 逐行落账，`no_history_lost` 为真才算并户完成。

### exposure_dedupe

同曝光键重复只保留一次。键冲突或分桶与实发版次不一致进入隔离。

输入字段 `exposures`、`assignments`。
  
对账字段 `qualified_exposures.0.id`、`quarantined_exposures`。

### allocation_health

核对有效曝光数、计划比例倾差和不应出现的极端分配。

输入字段 `qualified_exposures`、`share`、`min_exposures`、`alpha`。
  
对账字段 `allocation`、`variant_counts.test`、`chi_square`。

### experiment_bill

试验只有通过比例验收且无跨版本污染才签发账单，保留对账明细。

输入字段 `allocation`、`variant_counts`、`quarantined_exposures`、`experiment`。
  
对账字段 `decision`、`handoff.verified_counts.control`、`handoff.publish`。
