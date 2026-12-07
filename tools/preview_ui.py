"""Capture the Windows layout with synthetic patient data in CI."""
from __future__ import annotations

import tempfile
import time
import tkinter as tk
import sys
from pathlib import Path

from PIL import ImageGrab

import mednotes.app as ui
from mednotes.storage import Store


class PreviewLogin(tk.Toplevel):
    def __init__(self, app):
        super().__init__(app)
        self.success = True
        self.after_idle(self.destroy)


def main():
    classic = "--classic" in sys.argv
    with tempfile.TemporaryDirectory() as temp:
        base = Path(temp)
        store = Store(base)
        store.create_credentials("preview-only-password")
        patient = store.save_patient(None, "Иванов Иван Иванович", "1978-04-15", "ЭМК-1042", "+7 900 000-00-00", "Контроль после операции; уточнить результаты КТ.")
        store.save_visit(None, patient, "2026-12-03 10:30", ui.DEFAULT_TYPE,
                         {"diagnoses": "Состояние после остеосинтеза ключицы",
                          "treatment_plan": "Продолжить восстановительное лечение.",
                          "recommendations": "Контрольный осмотр через 4 недели."})
        store.save_visit(None, patient, "2026-11-18 12:00", ui.DEFAULT_TYPE,
                         {"diagnoses": "Перелом ключицы", "conclusion": "Назначено контрольное обследование."})
        store.close()
        original_login = ui.Login
        original_detector = ui.modern_windows
        ui.Login = PreviewLogin
        if classic:
            ui.modern_windows = lambda: False
        try:
            app = ui.App(base)
        finally:
            ui.Login = original_login
            ui.modern_windows = original_detector
        app.geometry(f"{min(1180, app.winfo_screenwidth() - 40)}x{min(690, app.winfo_screenheight() - 80)}+20+20")
        app.show_patient(patient)
        app.update()
        app.lift()
        time.sleep(0.5)
        app.update()
        x, y = app.winfo_rootx(), app.winfo_rooty()
        filename = "ui-preview-classic.png" if classic else "ui-preview-modern.png"
        ImageGrab.grab(bbox=(x, y, x + app.winfo_width(), y + app.winfo_height())).save(filename)
        if not classic:
            app.detail_canvas.yview_moveto(1.0)
            app.update()
            ImageGrab.grab(bbox=(x, y, x + app.winfo_width(), y + app.winfo_height())).save("ui-preview-modern-history.png")
        app.close()


if __name__ == "__main__":
    main()
