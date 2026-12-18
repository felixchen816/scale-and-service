# External replication design

Written before computing service outcomes on the M5 panel. This is a local analysis plan, with no external preregistration. The original paper's primary window came from the separate 40-store retail panel.

## What should transfer?

The original daily rule filled the required number of units and left fewer stores below 98% than the carry rule. Carrying shortfalls forward left fewer units in excess of store allowances. We will count all combinations of directions, including ties. The headline reversal requires a strictly higher number of failures under carry **and** strictly fewer excess units in that same comparison. A second question is how much additional standby capacity is needed for cumulative service through each dispatch. We will report extra units and daily peak separately.

## Observation and periods

Use the first 1,913 days of the organizer series for 10 stores and seven departments. Align backwards from day 1,913. Remove the first nine days to form 68 nonoverlapping blocks of 28 days, days 10–1,913. Do not select departments or dates by results. Treat the subsequent 28 days, if accessible, as a separate final check. No forecasting or statistical independence is assumed. Sales in each department are requests for interchangeable processing slots within the department. No products or store locations are inferred beyond the published identifiers.

- Primary unit of comparison is a department and a 28-day block, giving 476 paired outcomes. There is a separate scarce resource per department. Within each one, the ten stores compete for slots.
- Repeat on 68 pooled all-department blocks. Do not add these to the 476. Pooling changes the unit of the service guarantee and rounds the shortage once, so this is a sensitivity test.
- Include zero recorded sales. Count only stores with positive total volume in a block when computing rates. Report no-sale days and inactive store totals. Store IDs sort lexicographically.
- The release is historical Walmart sales. The allocation rules, contract, available supply and hypothetical costs are constructed, with no access to the firm's original requests, fill rates or invoices.

## Fixed comparisons

Reuse the paper's 98% store target, cumulative floor of 2% of recorded volume to construct the daily shortage and its existing tie order. No between-window carry. Track the number of stores below 98%, the volume beyond store allowances, the worst fill, and the count and peak reserve from the guard and exact dated flow solutions. Compare the same requested units within each pair. A strictly better fee outcome depends on the price of an additional failed store relative to an additional unit beyond its allowance. Show aggregate costs with each store-department-period billed separately.

Sensitivity checks keep the store target at 98%. Reduce planned shortage from 200 to 190 and 150 basis points of requests. Check whether the ranking changes with spare supply. Reverse tie order. Test whether accumulating the exact daily pro-rata shortage shares changes the result relative to accumulating 2% of store units. The first is a control for rounding history at matched entitlements. Also apply these checks to the original 40-store panel. Code and report any data-source deviations and exploratory follow-ups explicitly.

Keep raw store and product data local and outside the release. Supply the adapter, data fingerprint, aggregate paired outcomes, validation code and generated article inputs.
