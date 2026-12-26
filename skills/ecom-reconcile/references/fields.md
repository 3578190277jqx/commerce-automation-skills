# 两份表

| 输入次序 | 标准字段 | 约束 |
| --- | --- | --- |
| `orders` | `shop`、`order_id`、`currency`、`expected` | 每店每单每币种一行，expected 为应结净额，可为负 |
| `ledger` | `shop`、`order_id`、`currency`、`txn_id`、`amount` | 每条带符号的流水一行，txn_id 在同一店铺内唯一 |

传入两份不同文件名的表。两表都可以通过 `tables.orders` 与 `tables.ledger` 单独映射。没有流水时允许只提供表头，此时订单显示 `missing_ledger`。同单不同币种分别列示，不换汇。默认精确匹配，按 `options.tolerance` 的绝对金额闭区间判定匹配。容差和 `options.digits`（0 至 4，默认 2）统一用于本次全部币种，需要不同规则时分批。

- 同店流水号、订单、币种与金额相同的重放只计一次，保留所有来源并记录 `duplicate_txn`。同号内容不同、金额无效、订单重复、缺流水号的关联组进入 `review`。无法归属的行单列在 `unassigned_rows`，整批仍需复核。
- 差额为实际结算减应结净额。`matched` 为容差内，`short` 为少收，`over` 为多收。`paired_by_currency` 仅汇总两边齐全且可计算的订单。
- `missing_order`、`missing_ledger`、`currency_review`、`review` 均不输出差额。`incomplete` 为真时说明有未配对、冲突或无法定位的输入。
- `order_rows` 和 `ledger_rows` 格式为 文件名#行号，含重复行。JSON 的 `ledger_details` 列出流水号、原始金额、行号和该笔是否计入本行的结算额。冲突组全部暂停核算。
- `by_status` 按店铺、订单、币种的组合计数。一次错币可能出现两条待查记录。按店铺和订单号去重的数量见 `unique_shop_orders`，其中涉及错币的单数见 `currency_review_orders`。

## 文件与复跑

- 使用 Python 3.10+。CSV、TSV 只用标准库。XLSX 另需 `openpyxl`，多工作表指定 `sheet`，公式和错误值先在副本转纯值。百分比格式会转为带 % 的文本。长编号请从源头按文本导出，Excel 已丢失的数字无法还原。
- `--config 文件.json` 支持 `tables.orders` 或按完整文件名设置。文件名配置整项优先。每项可写 `columns`（标准名到原始列）、`constants`（补缺列，值均为字符串，不能覆盖已有同名列）、`skip_rows`（跳过开头若干行）、XLSX 的 `sheet`，或文本的 `encoding` 与 `delimiter`。默认 UTF-8，另支持 gb18030 和 utf-16。标准表头忽略大小写，去首尾空白。出现多个候选列须显式指定。只补有来源的固定值。
- `--out` 指向输出根目录。每个输入、配置、代码组合生成独立子目录。相同内容重跑会校验已有结果，遇到人工修改会保留原件并报错。请另选输出根目录复跑。
- `result.json` 包含结构化结果与统计，原始凭证请保留源表，金额按十进制字符串写出。`results.csv` 是业务明细，`issues.csv` 给出隔离原因和源行号，`manifest.json` 记录输入、配置、代码与输出校验值。CSV 使用 UTF-8 BOM，对可能触发公式的文本加单引号，编号列导入 Excel 时指定为文本。
- 默认退出码 0 表示完成，2 表示配置或输入结构错误。`--strict` 在有隔离行时返回 3，仍可检查已生成的结果。业务上的亏损、待核实等正常结果不属于隔离行。
