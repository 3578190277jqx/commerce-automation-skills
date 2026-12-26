# 工单字段和分流顺序

每店每个 `ticket_id` 一行。重复键、缺少主键或空诉求进入 `issues.csv`，优先回查。`shop`、`ticket_id`、`order_id`、`message`、`delivery`、`refund` 为必需列，缺失订单号可留空。`days_late` 可选，填已超过承诺送达日期的非负天数，未知留空。

- `delivery` 支持已签收、已发货、运输中、未发货、未知，也可传 delivered、shipped、unshipped、unknown。
- `refund` 支持未申请、处理中、退款中、已退款、未知，也可传 none、pending、refunded、unknown。两种状态的空值都表示未知。
- `options.late_days` 默认 2 天，设为商家自己的分流阈值。`extra_keywords` 可为 risk、complaint、damage、missing、refund、exchange、tracking 增补字面关键词，不能改变现有退款状态。

按顺序选一个主路由，`signals` 保留多种命中。风险优先转负责人，之后依次为投诉、缺订单、已有退款需复查、签收未收到、破损、退款退换、物流延迟、查件、其他人工判断。风险或投诉遇到未知状态值仍分流并标记 `invalid_status`。对未触发风险或投诉的错误状态，先按异常行复核。

`priority` 是演示用内部分级。P0 立即复核，P1 优先核查，P2 常规队列。`manual_review` 对应空白草稿，`draft_only` 对应待核准草稿。关键词有限，不得用“未命中”排除风险。脚本不复制原留言到结果，也不调用大模型或店铺接口。

## 文件与复跑

- 使用 Python 3.10+。CSV、TSV 只用标准库。XLSX 另需 `openpyxl`，多工作表指定 `sheet`，公式和错误值先在副本转纯值。百分比格式会转为带 % 的文本。长编号请从源头按文本导出，Excel 已丢失的数字无法还原。
- `--config 文件.json` 支持 `tables.data` 或按完整文件名设置。文件名配置整项优先。每项可写 `columns`（标准名到原始列）、`constants`（补缺列，值均为字符串，不能覆盖已有同名列）、`skip_rows`（跳过开头若干行）、XLSX 的 `sheet`，或文本的 `encoding` 与 `delimiter`。默认 UTF-8，另支持 gb18030 和 utf-16。标准表头忽略大小写，去首尾空白。出现多个候选列须显式指定。只补有来源的固定值。
- `--out` 指向输出根目录。每个输入、配置、代码组合生成独立子目录。相同内容重跑会校验已有结果，遇到人工修改会保留原件并报错。请另选输出根目录复跑。
- `result.json` 包含结构化结果与统计，原始凭证请保留源表，金额按十进制字符串写出。`results.csv` 是业务明细，`issues.csv` 给出隔离原因和源行号，`manifest.json` 记录输入、配置、代码与输出校验值。CSV 使用 UTF-8 BOM，对可能触发公式的文本加单引号，编号列导入 Excel 时指定为文本。
- 默认退出码 0 表示完成，2 表示配置或输入结构错误。`--strict` 在有隔离行时返回 3，仍可检查已生成的结果。业务上的亏损、待核实等正常结果不属于隔离行。
