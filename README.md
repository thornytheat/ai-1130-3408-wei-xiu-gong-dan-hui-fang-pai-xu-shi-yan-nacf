> 本地环境准备见 [RUNNING.md](RUNNING.md)。当前执行环境不提供 Docker，不要先尝试 `docker compose`。

# 维修工单回访排序实验

家电服务回访运营员用它处理维修商户回访排序实验请求，取得商户黏性分桶与合格实验账单。按商户确定性分桶，合并重复曝光，分配比例异常时停止实验结果出账。

## 启动与演示

```bash
docker compose up -d --build --wait
docker compose exec -T app python -m receipt_split.cli settle-experiment --summary
docker compose exec -T app python -m receipt_split.cli settle-experiment --case exception --summary
docker compose exec -T app python -m receipt_split.cli settle-experiment --case merger --summary
docker compose exec -T app python -m receipt_split.cli inspect merchant_identity
docker compose exec -T app pytest -q
```

- 接口文档 `http://127.0.0.1:18287/docs`


调用 `/api/scenarios/regular`、`/api/scenarios/exception` 或 `/api/scenarios/merger` 取业务单据，将其中的 `values` 原样 POST 到 `/api/run`。单独执行阶段时，可在接口文档里查看阶段契约。

`merger` 场景演示并户回访名单：`merger_roster` 阶段把跨版次的两个组织收敛为一个稳定版次，冲突历史账户暂缓、无历史账户随并户调整，比例不可比的批次整体暂缓，并按原组织对账全部历史回访。

CLI 的 `--input` 支持 JSON 文件与标准输入 `-`。`--stop-at` 可以在任一阶段停算。可将完整输出保存到文件，再执行 `verify <决策单路径> --input <原单据路径>` 核对。

运行 `compare <原单据路径> <修订单据路径>` 可以得到变更阶段和业务交接动作。HTTP 可将两份单据作为 `original` 和 `amendment` 提交给 `/api/compare`。

[业务规格](docs/SPEC.md)
