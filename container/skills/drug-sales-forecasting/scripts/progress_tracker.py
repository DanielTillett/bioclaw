"""Weighted progress for the sales report. Completion is reported by the caller."""

from itertools import accumulate


class ProgressTracker:
    """Smart progress tracker with realistic time-based weights."""

    STEP_WEIGHTS = {
        'init': 1,
        'drug_id': 1,
        'patent': 1,
        'market': 23,
        'comparables': 57,
        'forecast': 12,
        'visualization': 5,
    }

    STEP_STARTS = dict(zip(STEP_WEIGHTS, accumulate(STEP_WEIGHTS.values(), initial=0)))

    def __init__(self, callback=None):
        """Initialize progress tracker.

        Args:
            callback: Optional callback(percent, message) for progress updates
        """
        self.callback = callback
        self.current_step = 'init'
        self.step_progress = 0.0
        self.weights = self.STEP_WEIGHTS.copy()
        self.starts = self.STEP_STARTS.copy()

    def _calculate_percent(self) -> int:
        offset = self.weights.get(self.current_step, 0) * self.step_progress
        return min(99, int(self.starts.get(self.current_step, 0) + offset))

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


def create_progress_tracker(callback=None) -> ProgressTracker:
    return ProgressTracker(callback)
