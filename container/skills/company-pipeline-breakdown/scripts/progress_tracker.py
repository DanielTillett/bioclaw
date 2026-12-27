"""Report weighted progress and reserve 100% for completion by the caller."""


class ProgressTracker:
    FULL_WEIGHTS = {
        'init': 2,                  # 2%: Company resolution
        'drug_search': 1,           # 1%: CT.gov drug search
        'drug_trials': 12,          # 12%: Fetching drug trial details
        'drug_regulatory': 80,      # 80%: FDA/EMA checks per drug (THE BOTTLENECK!)
        'device_search': 1,         # 1%: CT.gov device search
        'device_trials': 6,         # 6%: Fetching device trial details
        'device_regulatory': 40,    # 40%: 510k/PMA checks
        'marketed': 2,              # 2%: Marketed products lookup
        'aggregation': 1,           # 1%: Building output structure
    }

    # Step order for calculating cumulative percentages
    STEP_ORDER = [
        'init',
        'drug_search', 'drug_trials', 'drug_regulatory',
        'device_search', 'device_trials', 'device_regulatory',
        'marketed',
        'aggregation',
    ]

    def __init__(self, callback=None, skip_regulatory=False, skip_financial=False,
                 include_drugs=True, include_devices=False, include_marketed=True):
        """Initialize progress tracker.

        Args:
            callback: Optional callback(percent, message) for progress updates
            skip_regulatory: If True, skips ALL regulatory checks (drugs & devices)
            skip_financial: Legacy param, ignored (no longer used)
            include_drugs: If True, includes drug pipeline steps
            include_devices: If True, includes device pipeline steps
            include_marketed: If True, includes marketed products lookup
        """
        self.callback = callback
        self.skip_regulatory = skip_regulatory
        self.include_drugs = include_drugs
        self.include_devices = include_devices
        self.include_marketed = include_marketed
        self.current_step = 'init'
        self.step_progress = 0.0

        # Calculate weights based on enabled modes
        self._recalculate_weights()

    def _recalculate_weights(self):
        enabled = {'init', 'aggregation'}
        for prefix, include in [('drug', self.include_drugs), ('device', self.include_devices)]:
            if include:
                enabled.update((prefix + '_search', prefix + '_trials'))
                if not self.skip_regulatory:
                    enabled.add(prefix + '_regulatory')
        if self.include_marketed:
            enabled.add('marketed')
        scale = 100.0 / sum(self.FULL_WEIGHTS[key] for key in enabled)
        self.starts, self.weights = {}, {}
        offset = 0.0
        for step in self.STEP_ORDER:
            self.starts[step] = offset
            if step in enabled:
                self.weights[step] = self.FULL_WEIGHTS[step] * scale
                offset += self.weights[step]

    # Legacy compatibility methods - map old step names to new ones
    def _map_legacy_step(self, step: str) -> str:
        """Map legacy step names to new step names."""
        legacy_map = {
            'search': 'drug_search',
            'trial_details': 'drug_trials',
            'regulatory': 'drug_regulatory',
            'financial': 'marketed',  # Repurposed
        }
        return legacy_map.get(step, step)

    def _calculate_percent(self) -> int:
        """Calculate current overall progress percentage."""
        start = self.starts.get(self.current_step, 0)
        weight = self.weights.get(self.current_step, 0)
        return min(99, int(start + (weight * self.step_progress)))

    def report(self, message: str):
        if self.callback:
            self.callback(self._calculate_percent(), message)

    def start_step(self, step: str, message: str = None):
        self.current_step = self._map_legacy_step(step)
        self.update_step(0.0, message)

    def update_step(self, progress: float, message: str = None):
        self.step_progress = min(1.0, max(0.0, progress))
        if message:
            self.report(message)

    def complete_step(self, message: str = None):
        self.update_step(1.0, message)

    # Convenience methods for common progress patterns

    def report_search_progress(self, page: int, message: str = None):
        """Report progress during CT.gov search (pagination).

        Args:
            page: Current page number (1-based)
            message: Optional message
        """
        # Estimate progress - most searches complete within 3 pages
        self.step_progress = min(1.0, page / 5)
        msg = message or f"Searching CT.gov (page {page})..."
        self.report(msg)

    def report_trial_progress(self, processed: int, total: int, phase: str = None):
        """Report progress during trial detail fetching.

        Args:
            processed: Number of trials processed so far
            total: Total trials to process
            phase: Optional phase name for the message
        """
        if total > 0:
            self.step_progress = processed / total
        msg = f"Processing trials: {processed}/{total}"
        if phase:
            msg = f"Processing {phase}: {processed}/{total} trials"
        self.report(msg)

    def report_regulatory_progress(self, checked: int, total: int):
        """Report progress during regulatory checks.

        Args:
            checked: Number of drugs checked so far
            total: Total drugs to check
        """
        if total > 0:
            self.step_progress = checked / total
        self.report(f"Checking FDA/EMA approvals: {checked}/{total} drugs")

def create_progress_tracker(
    callback=None,
    skip_regulatory=False,
    skip_financial=False,  # Legacy, ignored
    include_drugs=True,
    include_devices=False,
    include_marketed=True,
) -> ProgressTracker:
    return ProgressTracker(callback, skip_regulatory, skip_financial, include_drugs, include_devices, include_marketed)
