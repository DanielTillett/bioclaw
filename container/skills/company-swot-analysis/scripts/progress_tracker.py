"""Report weighted progress and reserve 100% for completion by the caller."""


class ProgressTracker:
    STEP_WEIGHTS = {
        'init': 1,
        'financial': 5,
        'fda': 28,
        'pipeline': 31,
        'patent': 4,
        'ema': 18,
        'market': 13,  # Includes market perf (2%) + peer comparison (11%)
        'categorize': 0,  # Instant
        'report': 0,      # Instant
    }

    # Cumulative start percentages for each step (must match execution order!)
    STEP_STARTS = {
        'init': 0,        # 0-1%
        'financial': 1,   # 1-6%
        'fda': 6,         # 6-34%
        'pipeline': 34,   # 34-65%
        'patent': 65,     # 65-69%
        'ema': 69,        # 69-87%
        'market': 87,     # 87-100%
        'categorize': 100, # Instant
        'report': 100,     # Instant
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


def create_progress_tracker(callback=None) -> ProgressTracker:
    return ProgressTracker(callback)
