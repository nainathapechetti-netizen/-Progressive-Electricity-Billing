from dataclasses import dataclass
from typing import List, Optional, Tuple
import statistics


@dataclass(frozen=True)
class TariffSlab:
    """Represents a progressive consumption tier in kWh."""
    upper_limit: Optional[float]  # None represents infinity (highest open-ended slab)
    rate_per_unit: float


@dataclass(frozen=True)
class TariffConfig:
    """Defines utility tariff slabs, fixed fees, surcharges, taxes, and rebates."""
    slabs: List[TariffSlab]
    fixed_charge: float
    fuel_surcharge_per_unit: float
    peak_load_surcharge_pct: float      # Applied if monthly units exceed threshold
    peak_load_threshold_units: float
    electricity_duty_pct: float         # Tax applied on (energy + fixed + surcharges)
    solar_rebate_pct: float             # Discount on energy charge for solar homes
    early_payment_rebate: float         # Flat discount for paying before due date


@dataclass
class MonthlyReading:
    """Input meter reading and billing flags for a single household month."""
    month: str                          # Format: "YYYY-MM"
    units_consumed: float
    has_solar: bool = False
    paid_early: bool = False


@dataclass
class SlabChargeDetail:
    """Line-item charge for a single progressive slab."""
    slab_range: str
    units_billed: float
    rate: float
    cost: float


@dataclass
class MonthlyBill:
    """Complete itemized electricity bill and anomaly status for one month."""
    month: str
    units_consumed: float
    slab_details: List[SlabChargeDetail]
    energy_charge: float
    fixed_charge: float
    fuel_surcharge: float
    peak_surcharge: float
    duty_tax: float
    total_rebates: float
    net_payable: float
    mom_change_pct: Optional[float] = None
    is_unusual_increase: bool = False
    anomaly_reasons: List[str] = None

    def __post_init__(self):
        if self.anomaly_reasons is None:
            self.anomaly_reasons = []


class ProgressiveElectricityBiller:
    """Calculates progressive slab bills and detects unusual multi-month spikes."""

    def __init__(self, config: TariffConfig):
        if not config.slabs:
            raise ValueError("TariffConfig must include at least one TariffSlab.")

        # Sort slabs ascending by upper_limit, placing None (infinity) last
        sorted_slabs = sorted(
            config.slabs,
            key=lambda s: float("inf") if s.upper_limit is None else s.upper_limit,
        )
        self.config = TariffConfig(
            slabs=sorted_slabs,
            fixed_charge=config.fixed_charge,
            fuel_surcharge_per_unit=config.fuel_surcharge_per_unit,
            peak_load_surcharge_pct=config.peak_load_surcharge_pct,
            peak_load_threshold_units=config.peak_load_threshold_units,
            electricity_duty_pct=config.electricity_duty_pct,
            solar_rebate_pct=config.solar_rebate_pct,
            early_payment_rebate=config.early_payment_rebate,
        )

    def calculate_monthly_bill(self, reading: MonthlyReading) -> MonthlyBill:
        """Computes an itemized bill for a single month's consumption."""
        if reading.units_consumed < 0:
            raise ValueError(f"Negative consumption not allowed ({reading.month}).")

        remaining_units = reading.units_consumed
        previous_limit = 0.0
        energy_charge = 0.0
        slab_details: List[SlabChargeDetail] = []

        for slab in self.config.slabs:
            if remaining_units <= 0:
                break

            if slab.upper_limit is None:
                billed_units = remaining_units
                label = f">{int(previous_limit)} kWh"
            else:
                capacity = slab.upper_limit - previous_limit
                if capacity <= 0:
                    raise ValueError("Slab upper limits must be strictly increasing.")
                billed_units = min(remaining_units, capacity)
                label = f"{int(previous_limit) + 1}-{int(slab.upper_limit)} kWh"
                previous_limit = slab.upper_limit

            cost = billed_units * slab.rate_per_unit
            energy_charge += cost
            remaining_units -= billed_units

            slab_details.append(
                SlabChargeDetail(
                    slab_range=label,
                    units_billed=round(billed_units, 2),
                    rate=slab.rate_per_unit,
                    cost=round(cost, 2),
                )
            )

        fuel_surcharge = reading.units_consumed * self.config.fuel_surcharge_per_unit

        peak_surcharge = 0.0
        if reading.units_consumed > self.config.peak_load_threshold_units:
            peak_surcharge = energy_charge * (self.config.peak_load_surcharge_pct / 100.0)

        gross_subtotal = (
            energy_charge + self.config.fixed_charge + fuel_surcharge + peak_surcharge
        )
        duty_tax = gross_subtotal * (self.config.electricity_duty_pct / 100.0)

        rebates = 0.0
        if reading.has_solar:
            rebates += energy_charge * (self.config.solar_rebate_pct / 100.0)
        if reading.paid_early:
            rebates += self.config.early_payment_rebate

        net_payable = max(0.0, gross_subtotal + duty_tax - rebates)

        return MonthlyBill(
            month=reading.month,
            units_consumed=round(reading.units_consumed, 2),
            slab_details=slab_details,
            energy_charge=round(energy_charge, 2),
            fixed_charge=round(self.config.fixed_charge, 2),
            fuel_surcharge=round(fuel_surcharge, 2),
            peak_surcharge=round(peak_surcharge, 2),
            duty_tax=round(duty_tax, 2),
            total_rebates=round(rebates, 2),
            net_payable=round(net_payable, 2),
        )

    def compare_and_detect_anomalies(
        self,
        readings: List[MonthlyReading],
        mom_spike_threshold_pct: float = 35.0,
        z_score_threshold: float = 1.5,
    ) -> List[MonthlyBill]:
        """
        Generates bills across multiple months, calculates month-over-month deltas,
        and flags unusual increases using both relative jump and statistical outlier checks.
        """
        bills = [self.calculate_monthly_bill(r) for r in readings]
        if len(bills) < 2:
            return bills

        amounts = [b.net_payable for b in bills]
        period_mean = statistics.mean(amounts)
        period_stdev = statistics.stdev(amounts) if len(amounts) >= 3 else 0.0

        for i, bill in enumerate(bills):
            if i > 0:
                prev_amount = bills[i - 1].net_payable
                if prev_amount > 0:
                    change_pct = ((bill.net_payable - prev_amount) / prev_amount) * 100.0
                    bill.mom_change_pct = round(change_pct, 1)
                    if change_pct >= mom_spike_threshold_pct:
                        bill.is_unusual_increase = True
                        bill.anomaly_reasons.append(
                            f"MoM surge of +{change_pct:.1f}% (threshold: +{mom_spike_threshold_pct:.0f}%)"
                        )

            if period_stdev > 0:
                z_score = (bill.net_payable - period_mean) / period_stdev
                if z_score >= z_score_threshold:
                    bill.is_unusual_increase = True
                    bill.anomaly_reasons.append(
                        f"Statistical outlier (Z-score: {z_score:.2f} above mean {period_mean:.2f})"
                    )

        return bills


def print_report(bills: List[MonthlyBill]) -> None:
    """Prints a formatted multi-month billing comparison and anomaly summary."""
    header = (
        f"{'MONTH':<9} {'UNITS':<7} {'ENERGY':<9} {'SURCH':<8} "
        f"{'TAX':<7} {'REBATE':<8} {'NET BILL':<10} {'MoM %':<8} {'STATUS'}"
    )
    print(header)
    print("-" * 95)

    for b in bills:
        surcharges = b.fuel_surcharge + b.peak_surcharge
        mom_str = f"{b.mom_change_pct:+.1f}%" if b.mom_change_pct is not None else "N/A"
        status = (
            f"ALERT: {'; '.join(b.anomaly_reasons)}"
            if b.is_unusual_increase
            else "Normal"
        )
        print(
            f"{b.month:<9} {b.units_consumed:<7.0f} {b.energy_charge:<9.2f} "
            f"{surcharges:<8.2f} {b.duty_tax:<7.2f} -{b.total_rebates:<7.2f} "
            f"{b.net_payable:<10.2f} {mom_str:<8} {status}"
        )


# --- Example Usage ---
if __name__ == "__main__":
    tariff = TariffConfig(
        slabs=[
            TariffSlab(upper_limit=100, rate_per_unit=3.50),
            TariffSlab(upper_limit=300, rate_per_unit=5.25),
            TariffSlab(upper_limit=500, rate_per_unit=7.50),
            TariffSlab(upper_limit=None, rate_per_unit=9.50),
        ],
        fixed_charge=125.00,
        fuel_surcharge_per_unit=0.45,
        peak_load_surcharge_pct=10.0,
        peak_load_threshold_units=400.0,
        electricity_duty_pct=6.0,
        solar_rebate_pct=12.0,
        early_payment_rebate=50.00,
    )

    household_readings = [
        MonthlyReading("2026-01", units_consumed=220, has_solar=True, paid_early=True),
        MonthlyReading("2026-02", units_consumed=235, has_solar=True, paid_early=True),
        MonthlyReading("2026-03", units_consumed=250, has_solar=True, paid_early=False),
        MonthlyReading("2026-04", units_consumed=515, has_solar=True, paid_early=False),  # Unusual spike
        MonthlyReading("2026-05", units_consumed=270, has_solar=True, paid_early=True),
        MonthlyReading("2026-06", units_consumed=260, has_solar=True, paid_early=True),
    ]

    biller = ProgressiveElectricityBiller(tariff)
    monthly_bills = biller.compare_and_detect_anomalies(household_readings)

    print_report(monthly_bills)

    print("\n--- Detailed Slab Breakdown for Spike Month (2026-04) ---")
    spike_bill = monthly_bills[3]
    for item in spike_bill.slab_details:
        print(
            f"  Slab {item.slab_range:<13}: {item.units_billed:>6.1f} kWh @ "
            f"{item.rate:>5.2f} = {item.cost:>8.2f}"
        )
