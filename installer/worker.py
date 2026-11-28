from PySide6.QtCore import QThread, Signal


class InstallWorker(QThread):
    """Runs installation stages sequentially in a background thread."""

    progress_changed = Signal(str, str, int)
    stage_finished = Signal(str, bool, str)
    finished_all = Signal(bool, str)

    def __init__(self, config: dict, stages: list, parent=None):
        super().__init__(parent)
        self.config = dict(config)
        self.stages = list(stages)

    def run(self):
        total_stages = len(self.stages)
        if total_stages == 0:
            self.finished_all.emit(True, "Nothing to install.")
            return

        for index, (stage_title, stage_fn) in enumerate(self.stages):
            base_pct = int(index / total_stages * 100)
            span = 100 / total_stages

            def report(operation: str, stage_pct: int, _title=stage_title, _base=base_pct, _span=span):
                clamped = max(0, min(100, int(stage_pct)))
                overall = int(_base + (clamped / 100.0) * _span)
                self.progress_changed.emit(_title, operation, min(100, overall))

            report(f"Starting {stage_title.lower()}...", 0)

            try:
                result = stage_fn(self.config, on_progress=report)
            except Exception as error:
                message = str(error) or f"{stage_title} failed unexpectedly."
                self.stage_finished.emit(stage_title, False, message)
                self.finished_all.emit(False, f"{stage_title} failed: {message}")
                return

            success = bool(result.get("success", False))
            message = result.get("message", "")

            if isinstance(result.get("data"), dict):
                self.config.update(result["data"])

            self.stage_finished.emit(stage_title, success, message)

            if not success:
                self.finished_all.emit(False, message or f"{stage_title} failed.")
                return

            end_pct = int((index + 1) / total_stages * 100)
            self.progress_changed.emit(stage_title, message or "Completed.", end_pct)

        self.finished_all.emit(True, "All selected installation stages completed successfully.")
