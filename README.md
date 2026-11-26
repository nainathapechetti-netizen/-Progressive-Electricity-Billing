# -Progressive-Electricity-Billing
# Progressive Electricity Billing & Anomaly Detection System

A Python billing engine that computes household electricity bills using marginal progressive tariff slabs, fixed charges, fuel and peak-load surcharges, duties, and rebates—then compares bills across multiple months to flag unusual consumption or cost spikes.

---

## Key Features

- **Progressive Tiered Slab Calculation:** Splits total kWh consumption across marginal rate tiers so higher rates apply only to units exceeding each slab threshold.
- **Surcharges & Taxes:** Incorporates fixed meter/connection charges, per-unit fuel adjustment surcharges, high-usage peak-load surcharges, and percentage electricity duties.
- **Conditional Rebates:** Applies percentage-based net-metering/solar discounts on energy charges and flat early-payment rebates.
- **Multi-Month Comparison & Anomaly Detection:** Tracks month-over-month (MoM) percentage changes and detects abnormal spikes using both relative jump thresholds and statistical Z-scores.

---

## Billing Calculation Pipeline

For each `MonthlyReading`, charges are computed in the following order:

1. **Energy Charge ($\sum$ Slabs):**
   Units are allocated sequentially across sorted slabs (e.g., `1–100`, `101–300`, `301–500`, `>500` kWh).
2. **Surcharges:**
   - **Fuel Surcharge:** $\text{units\_consumed} \times \text{fuel\_surcharge\_per\_unit}$
   - **Peak-Load Surcharge:** Applied as a percentage of `energy_charge` when `units_consumed > peak_load_threshold_units`.
3. **Gross Subtotal & Duty:**
   $$\text{Gross Subtotal} = \text{Energy Charge} + \text{Fixed Charge} + \text{Fuel Surcharge} + \text{Peak Surcharge}$$
   $$\text{Electricity Duty} = \text{Gross Subtotal} \times \frac{\text{electricity\_duty\_pct}}{100}$$
4. **Rebates:**
   - **Solar Rebate:** Percentage deduction on `energy_charge` if `has_solar=True`.
   - **Early Payment Rebate:** Flat deduction if `paid_early=True`.
5. **Net Payable:**
   $$\text{Net Payable} = \max(0,\ \text{Gross Subtotal} + \text{Electricity Duty} - \text{Total Rebates})$$

---

## Unusual Increase Detection Rules

When analyzing a multi-month sequence (`compare_and_detect_anomalies`), a bill is flagged if **either** rule triggers:

| Rule | Default Threshold | Purpose |
| :--- | :--- | :--- |
| **Month-over-Month (MoM) Surge** | $\ge +35.0\%$ vs. previous month | Catches sudden month-to-month jumps (e.g., faulty appliance, meter error, heavy AC usage). |
| **Statistical Outlier (Z-Score)** | $Z \ge 1.5$ above period mean | Identifies bills significantly above the household's multi-month baseline. |

---

## Project Structure

```text
├── electricity_billing.py   # Tariff models, slab billing calculator, anomaly detector & CLI report
└── README.md                # System documentation
