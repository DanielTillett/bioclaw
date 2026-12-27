"""Track weighted report phases. Reserve 100% for the finished report."""

from itertools import accumulate


class ProgressTracker:
    STEP_WEIGHTS = dict(init=1, synonyms=1, discovery=1, trial_details=8,
                        regulatory=35, visualization=54)
    STEP_STARTS = dict(zip(STEP_WEIGHTS, accumulate(STEP_WEIGHTS.values(), initial=0)))

    def __init__(self, callback=None, skip_regulatory=False):
        self.callback = callback
        self.skip_regulatory = skip_regulatory
        self.weights = self.STEP_WEIGHTS.copy()
        self.starts = self.STEP_STARTS.copy()
        if skip_regulatory:
            self._recalculate_weights_skip_regulatory()
        self.start_step('init')

    def _recalculate_weights_skip_regulatory(self):
        self.weights = dict(init=2, synonyms=1, discovery=2, trial_details=12,
                            regulatory=0, visualization=83)
        self.starts = dict(zip(self.weights, accumulate(self.weights.values(), initial=0)))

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

    def report_trial_progress(self, processed: int, total: int, phase=None):
        if total > 0:
            self.step_progress = processed / total
        count = f"{processed}/{total}"
        self.report(f"Processing {phase}: {count} trials" if phase else f"Processing trials: {count}")

    def report_regulatory_progress(self, checked: int, total: int):
        if total > 0:
            self.step_progress = checked / total
        self.report(f"Checking FDA/EMA approvals: {checked}/{total} drugs")

    def report_phase_discovery(self, phase_num: int, total_phases: int = 4):
        self.step_progress = phase_num / total_phases
        self.report(f"Discovering Phase {phase_num} trials...")


def create_progress_tracker(callback=None, skip_regulatory=False) -> ProgressTracker:
    return ProgressTracker(callback, skip_regulatory)
