# Choosing a store replenishment policy

The [scale model](../src/factory_twin/scale.py) compares a chain's distribution costs at different demand levels. The decision is how often to deliver and which stores can share a truck. The simulator tests the same stores, SKUs, facilities, starting stock and supply capacity across policies. Results estimate fulfillment costs for the entered network. They do not measure profitability or represent any particular company's operations.

## Inputs and units

Each row describes cases of one SKU unless it sets a shared facility or route constraint. Use a single supported currency and enter costs in major currency units with up to two decimals. A case must consume comparable space across all products loaded together. Convert pallets, cartons or pieces to equivalent cases before combining them.

| Table | Unique row | Fields |
| --- | --- | --- |
| depots | dc | daily_cost per open calendar day, holding per case at day end |
| supply | dc, sku | capacity in cases per day, on_hand at opening, unit_cost per case, optional tier_cases and tier_cost together |
| lanes | lane | dc, truck_cases per trip, lead_days, truck_cost per trip, drop_cost per outlet served on that day |
| outlets | outlet, sku | lane, on_hand at opening, safety target in cases, holding per case at day end, daily_cases base demand |
| demand | outlet, sku, date | cases overriding base demand for that date, including zero |

The observation window starts on `start_date` (YYYY-MM-DD) and spans 1–90 calendar days. Inputs use whole nonnegative cases. Truck capacity must be positive. Lead time is 0–14 days. The case demand factor `scale_pct` is an integer from 1 to 500. `target_pct` is the minimum overall case fill rate from 0 to 100, allowing two decimal places. `cadence_days` adds a 2–14 day dispatch frequency.

The service accepts up to 100 depots, 2,000 supply rows, 500 lanes, 5,000 outlet/SKU pairs and 25,000 dated overrides, subject to the upload limit. Combined outlet/SKU and supply rows multiplied by days may not exceed 60,000. The planner also checks an 8 MiB budget for repeated UTF-8 identifier bytes in the largest expected ledgers. Shorten long codes or reduce the planning period if this check fails. Each outlet uses one lane. Its distribution center (DC) must supply every SKU assigned to that outlet.

## What happens each day

1. **Build demand.** Apply dated overrides to the base for each outlet and SKU. Scale cumulative demand and round to whole cases, with halves rounded up. Use successive differences as daily demand. For example, four days at one case per day and 50% volume become 1, 0, 1, 0. Low-volume outlets with identical schedules can synchronize under this rule.
2. **Plan replenishment.** The first dispatch is on day one. Subsequent dispatches repeat at the tested cadence. An order targets demand from arrival through the day before the next receipt, plus safety stock, less projected inventory at arrival. A lane with two days of lead time uses opening store inventory for the first two days. Beyond-window demand is excluded. No shipment leaves if it would arrive after the window.
3. **Release production.** Each DC and SKU has its own daily production limit. Opening DC stock is available immediately. Produce the shortfall as late as possible between consecutive departures, with the last eligible production day being the dispatch day itself. The first dispatch has just one production day. If a day reaches its volume tier, all cases made for that DC/SKU on that day get the tier price. The price affects the cost calculation. The model never makes unnecessary stock to trigger a discount.
4. **Allocate scarce cases.** First serve forecast demand uncovered by projected store stock. Allocate any remaining cases toward the safety targets. When a group cannot be filled, distribute proportionally to its requests, round down and give leftover cases to the largest fractional remainders. Outlet ID breaks ties. Capacity is local to each DC/SKU.
5. **Load trucks.** Dedicated daily service combines an outlet's SKUs and serves one outlet per vehicle. Pooling can combine outlets on the same lane and dispatch day. Both use the ceiling of cases divided by truck capacity for each eligible loading group. Extra trips are available at the same rate. Pay one drop fee per outlet served on that lane and day, even for multiple SKUs or a delivery split across trucks. Truck numbers restart within each lane and day. The manifest assigns space in outlet and SKU order.
6. **Receive and fulfill.** Receive cases before demand on the arrival day. Zero-day lead allows fulfillment that day. Unfilled cases count as lost sales immediately, without backlog. Assess holding charges on closing DC and store stocks. In-transit stock carries no holding charge in this model.

The calculation exploits known demand and constant lane lead times. Successive receipt windows for one outlet cannot overlap. The engine can project the store's inventory at its next receipt without simulating each truck movement. The detailed plan reconciles daily case counts across DC stock, in-transit stock, store stock, production and fulfillment.

## Reading cost and service

**Case fill** is filled cases divided by requested cases across the network. Affected outlets count distinct stores with at least one shortfall, regardless of SKU count or days affected. A high overall fill rate can still hide widespread shortages. Check the stockout rows and store ledger before choosing a service target.

**Period spend** adds production charges, daily fixed overhead for every DC, truck charges, drop fees and both holding charges. A separate inventory adjustment makes policies comparable when opening and closing stocks differ.

- Value opening DC and store inventory at the base unit cost for each DC/SKU.
- Add actual modeled production spend. Divide this combined value between fulfilled and closing cases in proportion to their quantities. Round the fulfilled share once per DC/SKU to the nearest cent, halves up. Assign the remaining value to closing inventory.
- Add opening inventory value to period spend and subtract closing inventory value. Divide this adjusted cost by filled cases.

For example, one opening case valued at $2 plus three new cases priced at $1 each give four cases worth $5. Fulfilling three consumes $3.75. Closing inventory carries $1.25. Product spend was $3. The inventory adjustment adds $0.75. This period weighted-average estimate lacks purchase histories and lot-level cost layers. Use accounting records for actual cost of goods sold.

**Pooling savings** compare truck charges against dedicated trucks shipping the same cases to the same outlets on the same days. This comparison excludes service differences and unfilled demand. For example, two stores each receiving three cases on each of three days would need six dedicated trips or three pooled trips with ten-case trucks. At $5 per trip, pooling reduces the modeled truck charge by $15. The six drop fees apply either way.

**Policy choice** tests dedicated daily service, pooled daily service and pooled dispatches every 2, 3 and 7 days, plus the custom interval if different. Among policies reaching the minimum fill rate, choose the lowest adjusted cost per filled case using unrounded ratios. Ties prefer fewer lost cases, then lower spend, then input policy order. When all fall short, show the nearest policy by fewest lost cases and then unit cost. With zero filled cases there is no unit cost. With zero demand there is no fill rate. Neither condition qualifies for a recommendation.

**Cost of scale** reselects the policy at 50%, 100%, 150%, 200% and the user's chosen demand, with duplicates removed. Higher volume can spread DC overhead across more cases or unlock a price tier. Truck charges rise in steps and production ceilings eventually constrain fill. A lower unit cost with more lost sales can be unacceptable. Compare the fill and cost columns together.

## Does extra production capacity pay for itself?

The [expansion check](../src/factory_twin/growth.py) compares the best tested policy before and after a capacity increase. Every DC/SKU gains its existing daily capacity multiplied by the requested percentage, rounded down to whole cases. A 50% increase on two separate three-case sources adds two daily cases in total. Small percentages may add no whole capacity. The added daily charge still applies once per DC on every modeled day.

Enter a whole increase from 1% to 300% and a daily charge from 0 to 1,000,000 in the network currency, with no fractional cents. All other assumptions stay fixed. Each side can choose a different delivery policy. The comparison includes any changes to production tier prices, inventory valuation, holding costs and transportation. Check the fill target on both sides. A higher capacity alone does not ensure the target is met.

Divide the change in inventory-adjusted cost by the extra cases filled. Round up to the next cent to estimate the minimum additional revenue per extra case. If the expansion saves money while serving more cases, the threshold is zero. If it serves no additional cases, the threshold is undefined. For example, six extra cases costing an additional $14 require $2.34 per extra case. Use the actual net revenue available to cover modeled costs, allowing for any omitted selling costs, when assessing the result. The estimate excludes capital cost unless represented in the daily charge.

## Scope and evidence

The beverage, restaurant and supermarket examples use fictional operations and prices. The recorded-sales replay treats the supplied historical observations as a demand proxy and uses simulated distribution inputs. Recorded sales can understate unconstrained demand when stores ran out. No sample supplies a real company's truck contracts, production capacity, or inventory policy.

This is a deterministic replay with known daily demand, no opening in-transit stock and no uncertainty in lead time. A lane represents stores that can feasibly share a trip. It omits distance optimization, vehicle availability, driver hours, expiry, temperature segregation, delivery windows, substitutions, lost margin, taxes and capital expenditure. Match lanes and load units to operational constraints before interpreting a pooling estimate. The factory dispatch and store replenishment models operate independently.

### Reproduce the local scale checks

```sh
.venv/bin/python -m pytest -q tests/test_scale.py
PYTHONPATH=src .venv/bin/python tests/test_scale.py 144 28
PYTHONPATH=src .venv/bin/python tests/test_scale.py 500 21
PYTHONPATH=src .venv/bin/python tests/test_scale.py 998 30
```

Measured on an Apple M5 Pro, 48 GiB RAM, macOS 26.5 arm64 and CPython 3.12.15. The [synthetic benchmark](../tests/test_scale.py) uses two DCs, two SKUs per store, 12 lanes, five demand levels, six policies and a detailed pooled daily plan. Each row runs in its own local process with one warmup followed by five timed calls. Measurements include input validation, policy evaluation and compactly formatted full JSON serialization. They exclude HTTP, browser rendering and concurrent activity.

| Stores | Days | Response bytes | Median ms | Max ms | Peak process RSS MiB |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 144 | 28 | 1,426,196 | 108.63 | 112.10 | 47.61 |
| 500 | 21 | 3,474,756 | 289.38 | 296.24 | 58.58 |
| 998 | 30 | 9,943,006 | 786.87 | 791.30 | 136.95 |

The largest case reaches the 60,000-row-day work bound. Large ledgers can create substantial responses. Repeat concurrent load tests under the intended hosting memory limit before widening public access.
