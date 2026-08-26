# 候选策略安全状态机报告 (candidate-state-machine-report.md)

日期：2026-08-27

## 一、修复内容

修复了 `approve` 直接切换 active 的安全漏洞。

## 二、状态机

```text
DRAFT → PENDING_USER_APPROVAL → USER_APPROVED_PENDING_VALIDATION
→ VALIDATION_RUNNING → VALIDATED / VALIDATION_FAILED
→ READY_FOR_ACTIVATION → ACTIVE_FOR_TRAINING → ARCHIVED
（任意状态可 → REJECTED 终态）
```

## 三、规则实现

1. approve = 第一次批准，进入 USER_APPROVED_PENDING_VALIDATION，**不改 active**
2. 未验证激活 → 409
3. 验证失败不能激活
4. 第二次明确 activate → ACTIVE_FOR_TRAINING，旧 active 归档
5. 非法跳转 → 409
6. 幂等（重复批准报错）
7. 最多一个 active

## 四、API 验证证据

```
1. 创建候选: V1.3 lifecycle=PENDING_USER_APPROVAL active_before=V0.1-PA
2. 首次批准: USER_APPROVED_PENDING_VALIDATION active_unchanged=True, active=V0.1-PA
3. 未验证激活: HTTP 409 ✅
4. 验证后激活: HTTP 200 ACTIVE_FOR_TRAINING
```

## 五、测试

- 新增 7 项状态机测试（test_candidate_state_machine.py）
- 全部 99 项测试通过

## 六、状态说明

- 所有版本继续标注 `NOT_VALIDATED_FOR_LIVE_TRADING`，禁止实盘
- 当前 active：PRICE_ACTION_V0_1（ACTIVE_FOR_TRAINING）
