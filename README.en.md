# Commerce Automation Skills

[简体中文](README.md) · **[40-second demo](./commerce-skills-demo.mp4?raw=true)** · [Sample JSON](docs/sample-output.json)

Why does a travel mug priced at ¥99 lose ¥4.80 per sale? And why did the merchant receive ¥2 less than expected?

Six standalone Agent Skills turn catalog entries, order exports and support tickets into reports that an operator can check against source rows. An agent can select a tool and explain the results. The Python scripts perform the calculations and can also run directly from a terminal.

[![Animated preview showing the mug's unit contribution before and after an advertising-cost scenario.](docs/preview.gif)](./commerce-skills-demo.mp4?raw=true)

The animation and CLI use the same synthetic store data. The Chinese-language examples run locally without a store account, API key or language model.

## Replay the case

With Python 3.10 or newer, the bundled CSV demo only needs the standard library.

```bash
git clone https://github.com/3578190277jqx/commerce-automation-skills.git
cd commerce-automation-skills
python -X utf8 demo.py
```

[The demo](demo.py) runs all six skills, feeds the cleaned order table into reconciliation and runs a second pricing scenario. Add `--out ./reports` to keep the reports or `--json` to print the [structured example](docs/sample-output.json).

| Skill | What it checks | Example result |
| --- | --- | --- |
| [Listing audit](skills/ecom-listing-check/SKILL.md) | Title claims against verified product facts | Flags 750 mL where the catalog says 500 mL |
| [Unit economics](skills/ecom-unit-profit/SKILL.md) | Discounts, costs and price floors | Net price ¥89, break-even net price ¥95 |
| [Replenishment](skills/ecom-replenish/SKILL.md) | Stock cover, inbound timing, case packs and minimum orders | Reorder 48 units and address a five-unit gap on day five |
| [Batch cleanup](skills/batch-table-clean/SKILL.md) | Header mapping and duplicate or conflicting keys | Keeps 7 of 11 rows with reasons for each exclusion |
| [Reconciliation](skills/ecom-reconcile/SKILL.md) | Net amounts due against signed settlement entries | Traces a ¥2 shortfall to transaction `X001` |
| [After-sales triage](skills/ecom-after-sales/SKILL.md) | Customer intent against shipment and refund state | Routes ticket `S-01` for delivery verification and drafts a reply |

## Two numbers, two decisions

**Unit contribution.** The [cost sheet](skills/ecom-unit-profit/assets/pricing.csv) gives a ¥99 list price, ¥10 discount, ¥76 in fixed per-unit costs, 5% platform fee and 15% ad spend. That leaves `89 × 0.80 − 76 = −4.80`. Reducing [ad spend as a share of revenue](skills/ecom-unit-profit/assets/scenario.json) from 15% to 9% changes the result to **+¥0.54**, holding everything else constant. This calculation does not forecast sales volume.

**Settlement variance.** For order `00081` at the CNY store, the expected net payout was ¥84.55. In the [ledger](skills/ecom-reconcile/assets/ledger.csv), the repeated fee `F001` is counted only once. The accepted entries sum to `89 − 4.45 − 2 = 82.55`. Row 5 identifies the extra ¥2 debit for review. Adding that variance to the pricing result would mix two distinct measures.

## Run a single skill

Copy the complete subdirectory of the skill you need from [skills](skills) into `~/.agents/skills/` for use in Codex. Each directory includes instructions, input templates, field definitions and a self-check. Alternatively, run the CLI from this repository.

```bash
python -X utf8 skills/ecom-reconcile/scripts/run.py --demo --out ./reports
python -X utf8 skills/ecom-reconcile/scripts/check.py
```

Use `--config` for [column mappings](skills/batch-table-clean/assets/mapping.json) or business rules. Install `openpyxl` with `python -m pip install openpyxl` for XLSX input. The [usage guide](使用说明.md) and skill instructions are in Chinese.

## Engineering decisions

- [Pricing](skills/ecom-unit-profit/scripts/run.py) uses decimal arithmetic and rounds price floors up. [Inventory](skills/ecom-replenish/scripts/run.py) uses exact fractions to avoid shifting a stockout by a day.
- [Reconciliation](skills/ecom-reconcile/scripts/run.py) groups by shop, order and currency. Conflicting transaction IDs suspend the affected groups. Missing records stay distinct from zero payments.
- [The portable I/O module](skills/batch-table-clean/scripts/table_io.py) hashes the inputs, configuration and scripts. It stages outputs in a temporary directory and checks existing files on rerun, preserving manual edits.
- [Triage](skills/ecom-after-sales/scripts/run.py) applies configurable keywords and order-state rules. It has no action for sending replies, issuing refunds, publishing listings or purchasing inventory.

## Verify

```bash
python -X utf8 verify.py
python -X utf8 qa/scale_check.py
```

[24 regression tests](verify.py) cover independent copies, concurrent reruns, spreadsheet formats and 192 inventory combinations. The XLSX test is skipped when `openpyxl` is absent.

[The scale check](qa/scale_check.py) generates 10,000 distinct orders and 20,050 ledger entries across two stores. It checks 100 duplicate order rows, 50 repeated ledger entries, 9,980 matches, 20 short payments and a verified rerun.

The inventory model assumes constant daily demand and one confirmed inbound delivery. Ambiguous support messages require review. All results are reproducible simulations. Live platform integration and business impact have not been evaluated.
