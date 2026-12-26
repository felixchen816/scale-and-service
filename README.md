# Scale & Service

How many shipments arrived late, and how much of the freight bill can we account for?

The [delivery audit](docs/delivery-source.md#audit-checks) groups 10,324 historical USAID line items into 7,030 shipments. Ten had conflicting schedules. Of the 7,020 remaining shipments, **798 arrived late (11.37%)** and **6,191 had known freight costs**. The report compares destinations and shipping modes. It cannot rank named carriers.

![Delivery history with shipment counts, late arrivals and cost coverage](docs/screenshots/deliveries.png)

## Run locally

Use Python 3.12 and uv (tested with 0.13.5). In the project root run

```sh
uv sync --locked --python 3.12 --no-editable
.venv/bin/python -m uvicorn factory_twin.web:app --app-dir src --host 127.0.0.1 --port 8000 --no-access-log
```

Open [the dashboard](http://127.0.0.1:8000/) and select **Delivery history**. Use the [local setup guide](GUIDE.md#run-locally) for development and data handling.

## Two decisions to explore

- **Production and pickup.** In the [simulated teaching case](GUIDE.md#one-minute-teaching-lab-demo), adding a second press costs $35 and lets the order catch a $40 pickup. Express costs $100. Move the pickup one minute earlier and the $75 option misses it.
- **Store replenishment.** Compare delivery frequency, truck sharing, production limits, stockouts, and cost per filled case in the [network model](docs/screenshots/network.png).

## Company evidence and research

After [starting the app locally](#run-locally), open **Company data** to compare six companies. The [filing guide](docs/companies.md) explains how the expense definitions differ.

Read [Who Bears a Shortfall?](research/who-bears-a-shortfall.pdf). To explore the results, download the repository and open the [Walmart M5 replay](research/m5/explorer.html) or the [40-store audit](research/explorer.html) in a browser. The [replication guide](research/ECONOMICS.md) distinguishes historical evidence from the simulated decisions.

## Documentation

[User guide](GUIDE.md) · [Import data](GUIDE.md#use-your-own-data) · [Operations API](docs/operations.md) · [Tests and benchmarks](GUIDE.md#verify-and-release)
