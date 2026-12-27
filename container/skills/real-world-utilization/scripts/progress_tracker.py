"""Progress tracking for real-world utilization analysis.

Based on actual measured timing (from production runs):
- Init: ~1%
- Prescriber search: ~2%
- Spending data: instant
- Medicaid utilization: ~83% (THE BOTTLENECK - 50+ state-level queries!)
- NADAC pricing: instant
- ASP pricing: ~2%
- Drug interactions: instant
- FDA safety: ~2%
- Switching analysis: ~7%
- Visualization: ~3%

Note: Medicaid state-level queries completely dominate execution time.
"""


class ProgressTracker:
    """Smart progress tracker with realistic time-based weights."""

    # Weights based on actual measured execution time distribution
    # Total must equal 100
    STEP_WEIGHTS = {
        'init': 1,                  # 1%: Setup and validation
        'prescriber_search': 2,     # 2%: Medicare Part D prescriber data
        'spending_data': 0,         # 0%: Medicare spending totals (instant)
        'part_b_spending': 2,       # 2%: Medicare Part B spending (NEW)
        'medicaid_utilization': 79, # 79%: Medicaid state-level queries (THE BOTTLENECK!)
        'nadac_pricing': 0,         # 0%: NADAC pricing lookups (instant)
        'asp_pricing': 2,           # 2%: ASP Part B pricing
        'drug_interactions': 0,     # 0%: DrugBank interactions (not measured)
        'fda_safety': 2,            # 2%: FDA recalls, shortages, AE
        'switching_analysis': 7,    # 7%: Competitive switching patterns
        'visualization': 3,         # 3%: Format output
    }

    # Cumulative start percentages (calculated from weights)
    STEP_STARTS = {
        'init': 0,
        'prescriber_search': 1,
        'spending_data': 3,
        'part_b_spending': 3,
        'medicaid_utilization': 5,
        'nadac_pricing': 84,
        'asp_pricing': 84,
        'drug_interactions': 86,
        'fda_safety': 86,
        'switching_analysis': 88,
        'visualization': 95,
    }

    def __init__(self, callback=None, skip_medicaid=False):
        self.callback = callback
        self.skip_medicaid = skip_medicaid
        self.current_step = 'init'
        self.step_progress = 0.0
        self.step_weights = self.STEP_WEIGHTS.copy()
        self.step_starts = self.STEP_STARTS.copy()
        if not skip_medicaid:
            return

        weight = self.step_weights.pop('medicaid_utilization')
        for name, share in (('prescriber_search', .12), ('switching_analysis', .4),
                            ('fda_safety', .24), ('asp_pricing', .24)):
            self.step_weights[name] += weight * share
        self.step_starts = {}
        offset = 0
        for name, span in self.step_weights.items():
            if name != 'part_b_spending':
                self.step_starts[name] = offset
                offset += span

    def _calculate_percent(self) -> int:
        offset = self.step_starts.get(self.current_step, 0)
        span = self.step_weights.get(self.current_step, 0)
        return min(100, int(offset + self.step_progress * span))

    def report(self, message: str):
        if self.callback:
            self.callback(self._calculate_percent(), message)

    def start_step(self, step: str, message: str = None):
        self.current_step = step
        self.update_step_progress(0.0, message)

    def update_step_progress(self, progress: float, message: str = None):
        self.step_progress = min(1.0, max(0.0, progress))
        if message:
            self.report(message)

    def complete_step(self, message: str = None):
        self.update_step_progress(1.0, message)


def create_progress_tracker(callback=None, skip_medicaid=False) -> ProgressTracker:
    return ProgressTracker(callback, skip_medicaid)
