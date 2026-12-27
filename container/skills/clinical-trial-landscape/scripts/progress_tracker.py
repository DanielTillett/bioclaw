"""Track weighted report phases. Reserve 100% for the finished report."""

from itertools import accumulate


class ProgressTracker:
    WEIGHTS = {
        'overview': 20,
        'phase_distribution': 15,
        'enrollment': 15,
        'endpoints': 15,
        'sponsors': 10,
        'geography': 10,
        'competitors': 5,
        'assembly': 10,
    }

    def __init__(self, callback=None, skip_sections=None):
        self.callback = callback
        self.skip_sections = skip_sections or set()
        active = {k: v for k, v in self.WEIGHTS.items() if k not in self.skip_sections}
        active = active or self.WEIGHTS
        total = sum(active.values())
        scale = 100 / total if total and total != 100 else 1
        self.weights = {k: v * scale for k, v in active.items()}
        self.starts = dict(zip(active, accumulate(self.weights.values(), initial=0)))
        self.start_step(next(iter(self.WEIGHTS)))

    def _calculate_percent(self) -> int:
        step = self.current_step
        value = self.starts.get(step, 0) + self.weights.get(step, 0) * self.step_progress
        return min(99, int(value))

    def report(self, message: str):
        if self.callback:
            self.callback(self._calculate_percent(), message)

    def start_step(self, step: str, message=None):
        self.current_step = step
        self.update_step(0.0, message)

    def update_step(self, progress: float, message=None):
        self.step_progress = min(1.0, max(0.0, progress))
        if message:
            self.report(message)

    def complete_step(self, message=None):
        self.update_step(1.0, message)


def create_progress_tracker(callback=None, skip_sections=None) -> ProgressTracker:
    return ProgressTracker(callback, skip_sections)
