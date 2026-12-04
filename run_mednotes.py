if __name__ == "__main__":
    try:
        from mednotes.app import main

        main()
    except Exception as exc:
        import os
        import sys
        import traceback
        from datetime import datetime
        from pathlib import Path

        base = Path(os.environ.get("MEDNOTES_DATA_DIR") or Path(os.environ.get("LOCALAPPDATA", Path.home())) / "MedNotes")
        log_path = base / "startup-error.log"
        try:
            base.mkdir(parents=True, exist_ok=True)
            with log_path.open("a", encoding="utf-8") as log:
                log.write(f"\n{datetime.now().isoformat()}\n{traceback.format_exc()}\n")
        except OSError:
            pass
        if sys.platform == "win32" and not os.environ.get("CI"):
            import ctypes

            ctypes.windll.user32.MessageBoxW(
                None,
                f"Не удалось запустить MedNotes:\n{exc}\n\nПодробности: {log_path}",
                "MedNotes — ошибка запуска",
                0x10,
            )
        raise
