"""Report weighted progress and reserve 100% for completion by the caller."""


class ProgressTracker:
    STEP_WEIGHTS = {
        'init': 2,              # 2%: CIK lookup
        'valuation': 4,         # 4%: Stock valuation from Yahoo Finance
        'estimates': 2,         # 2%: Analyst estimates from Yahoo Finance
        'peers': 31,            # 31%: Peer comparison from Yahoo Finance (SLOW!)
        'filings': 3,           # 3%: Get filing list from SEC
        'xbrl_parsing': 52,     # 52%: Download and parse XBRL files (THE BOTTLENECK)
        'reconciliation': 3,    # 3%: Calculate reconciliation
        'formatting': 3,        # 3%: Format output
    }

    # Cumulative start percentages for each step
    STEP_STARTS = {
        'init': 0,
        'valuation': 2,
        'estimates': 6,
        'peers': 8,
        'filings': 39,
        'xbrl_parsing': 42,
        'reconciliation': 94,
        'formatting': 97,
    }

    def __init__(self, callback=None):
        self.callback = callback
        self.current_step = 'init'
        self.step_progress = 0.0
        self.weights = self.STEP_WEIGHTS.copy()
        self.starts = self.STEP_STARTS.copy()

    def _calculate_percent(self) -> int:
        """Calculate current overall progress percentage."""
        start = self.starts.get(self.current_step, 0)
        weight = self.weights.get(self.current_step, 0)
        return min(99, int(start + (weight * self.step_progress)))

    def report(self, message: str):
        if self.callback:
            self.callback(self._calculate_percent(), message)

    def start_step(self, step: str, message: str = None):
        self.current_step = step
        self.update_step(0.0, message)

    def update_step(self, progress: float, message: str = None):
        self.step_progress = min(1.0, max(0.0, progress))
        if message:
            self.report(message)

    def complete_step(self, message: str = None):
        self.update_step(1.0, message)

    # Convenience methods for common progress patterns

    def report_filing_progress(self, processed: int, total: int):
        """Report progress during XBRL file processing.

        Args:
            processed: Number of filings processed so far
            total: Total filings to process
        """
        if total > 0:
            self.step_progress = processed / total
        self.report(f"Processing XBRL filings: {processed}/{total}")


def create_progress_tracker(callback=None) -> ProgressTracker:
    return ProgressTracker(callback)
