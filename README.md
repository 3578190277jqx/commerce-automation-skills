# 电商自动化 Skills

**6 个可独立运行的 Agent Skills**，用 Python 处理商品检查、定价、补货、表格清洗、订单对账和售后分流。每个技能都能单独复制，也能通过 CSV 和 JSON 串起来。

一只标价 99 元的随行杯，发券后每卖一件亏 4.80 元，结算时又少收了 2 元。这两笔差额分别是怎么算出来的？从下面的动画开始，跟着订单 `00081` 查到原始流水。

**[完整演示 · 40 秒 MP4](./commerce-skills-demo.mp4?raw=true)** · [样例输出](docs/sample-output.json) · [换成自己的表格](使用说明.md) · [万单模拟测试](qa/scale_check.py) · [English](README.en.md)

[![电商自动化演示节选。随行杯券后成交价 89 元，保本成交价 95 元，调整投放占比后重新试算。](docs/preview.gif)](./commerce-skills-demo.mp4?raw=true)

动画和脚本使用同一套模拟数据。脚本在本地生成报表和草稿，不连接真实店铺。

## 一条命令复现视频

使用 **Python 3.10+**。内置 CSV 示例只用标准库，无需模型密钥或店铺账号。

```bash
git clone https://github.com/3578190277jqx/commerce-automation-skills.git
cd commerce-automation-skills
python -X utf8 demo.py
```

[demo.py](demo.py) 会依次调用六个技能，把清洗后的订单交给对账脚本，并额外运行一次投放情景试算。默认在临时目录处理，添加 `--out ./reports` 可保留七次运行的明细。添加 `--json` 可获取[结构化结果](docs/sample-output.json)。

| 业务问题 | 可单独复用的技能 | 模拟案例中的结果 |
| --- | --- | --- |
| 标题和实物规格一致吗？ | [`ecom-listing-check`](skills/ecom-listing-check/SKILL.md) | 标题写 750 mL，资料为 500 mL。按核实规格生成改稿 |
| 发券后还赚钱吗？ | [`ecom-unit-profit`](skills/ecom-unit-profit/SKILL.md) | 券后价 89 元，单件贡献 **−4.80 元**，保本成交价 95 元 |
| 等在途货到仓来得及吗？ | [`ecom-replenish`](skills/ecom-replenish/SKILL.md) | 常规补货建议 4 箱共 48 件，第 5 天仍有 5 件缺口 |
| 两班导出的订单能直接相加吗？ | [`batch-table-clean`](skills/batch-table-clean/SKILL.md) | 11 行保留 7 行，隔离 1 行重复、2 行冲突和 1 行缺单号 |
| 为什么回款金额对不上？ | [`ecom-reconcile`](skills/ecom-reconcile/SKILL.md) | 排除重复手续费，追到流水 `X001` 的 2 元扣项 |
| 物流显示签收，客户说没收到怎么办？ | [`ecom-after-sales`](skills/ecom-after-sales/SKILL.md) | 工单 `S-01` 列为 P1，提示核对签收凭证，生成待审核回复 |

## 一笔订单，两个不同的数字

**单件贡献 −4.80 元** 是定价问题。[成本表](skills/ecom-unit-profit/assets/pricing.csv)中，券后收入 89 元，采购、履约等成本共 76 元，平台费和投放合计占 20%。因此 `89 × (1 − 20%) − 76 = −4.80`。仅把[投放占比从 15% 调到 9%](skills/ecom-unit-profit/assets/scenario.json)，单件贡献变为 **+0.54 元**。这项试算假定其他条件不变，未预测销量变化。

**少收 2 元** 是结算问题。云间店 `00081` 预计净回款 84.55 元。按[原始结算流水](skills/ecom-reconcile/assets/ledger.csv)逐行核对后，实际计入 82.55 元。

| 源表行 | 流水号 | 金额（元） | 核对结果 |
| ---: | --- | ---: | --- |
| 2 | `T001` | +89.00 | 计入收款 |
| 3 | `F001` | −4.45 | 计入平台费 |
| 4 | `F001` | −4.45 | 同一笔手续费重复导出，排除 |
| 5 | `X001` | −2.00 | 已扣款，需复核扣款依据 |

这两个数字不能相加。前者用来判断定价能否覆盖成本，后者用来定位应收与实收的差异。

## 如何复用

在 Codex 中，将 [skills](skills) 下需要的整个子目录复制到 `~/.agents/skills/`。以对账为例，附上订单表和流水表即可调用。

> 用 `$ecom-reconcile` 核对这两份表。按币种分别列出少收和多收，标注重复流水，并给出每个差额所在的原始行。

也可单独运行任一技能。读取 `.xlsx` 时才需要 `openpyxl`，可用 `python -m pip install openpyxl` 安装。

```bash
python -X utf8 skills/ecom-reconcile/scripts/run.py --demo --out ./reports
```

各技能自带 `assets/` 样例、`references/fields.md` 字段约定和 `scripts/check.py` 自检。换店铺时可用 [JSON 映射](skills/batch-table-clean/assets/mapping.json)统一不同列名，单店表缺少的固定字段也可在配置中补充。

## 关键工程取舍

- **分清 Agent 和脚本的职责。** [技能指令](skills/ecom-reconcile/SKILL.md)引导 Agent 核对字段、选用参数并解释异常。Python 负责读表、计算、校验和写出结果，所有步骤都可以脱离模型复跑。
- **让金额和库存可以复算。** [定价脚本](skills/ecom-unit-profit/scripts/run.py)用 `Decimal` 计算金额，售价门槛向上取整。[补货脚本](skills/ecom-replenish/scripts/run.py)用有理数累计需求，分别计算交期内缺口和整箱采购量。
- **让异常可追溯。** [对账脚本](skills/ecom-reconcile/scripts/run.py)按店铺、订单号和币种分组。同号流水内容冲突时，整组暂停核算。缺流水与零回款分开表示。
- **让批处理可以重复执行。** [文件读写模块](skills/batch-table-clean/scripts/table_io.py)对输入、配置和代码计算摘要，先在临时目录写出结果。重跑时逐文件核验，遇到人工修改就保留原件并报错。
- **保留人工决策。** [售后分流](skills/ecom-after-sales/scripts/run.py)使用可配置关键词和订单状态。客户留言只作为数据。脚本不发送消息、不执行退款或采购，也不发布商品。

## 验证与边界

```bash
python -X utf8 verify.py
python -X utf8 qa/scale_check.py
```

[24 项回归测试](verify.py)覆盖独立复制、并发复跑、Excel 百分比及前导零、跨币种对账等场景，含 192 种库存组合。缺少 `openpyxl` 时会跳过 Excel 用例。

[万单模拟测试](qa/scale_check.py)为两家店生成 10,000 个订单和 20,050 行结算流水。脚本验证 100 条重复订单、50 条重复流水、9,980 笔匹配和 20 笔少收，并检查第二次运行能否复用结果。

所有数量来自可重放的合成数据。当前补货模型按固定日均需求和一笔确认在途估算，售后分流需要人工处理否定句及复杂诉求。真实平台结算规则和线上经营效果尚未验证。
