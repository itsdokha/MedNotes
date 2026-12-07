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
            app.detail_canvas.yview_moveto(0)
            app.update()
            right_x = app.detail.winfo_rootx() + 40
            right_y = app.detail.winfo_rooty() + 120
            app.search.focus_set()
            app.search.event_generate("<MouseWheel>", delta=-120, rootx=right_x, rooty=right_y)
            app.update()
            assert app.detail_canvas.yview()[0] > 0, "Patient card did not scroll without a click"
            for number in range(25):
                app.store.save_patient(None, f"Тестовый Пациент {number:02d}", "1980-01-01", "", "", "")
            app.refresh_search()
            app.update()
            left_x = app.patient_list.winfo_rootx() + 40
            left_y = app.patient_list.winfo_rooty() + 120
            app.detail_canvas.event_generate("<MouseWheel>", delta=-120, rootx=left_x, rooty=left_y)
            app.update()
            assert app.patient_list.yview()[0] > 0, "Patient list did not scroll without a click"
            editor = ui.VisitEditor(app, patient)
            editor.update()
            form = next(child for child in editor.winfo_children() if isinstance(child, ui.ScrollForm))
            form_x = form.canvas.winfo_rootx() + 40
            form_y = form.canvas.winfo_rooty() + 100
            editor.when.focus_set()
            editor.when.event_generate("<MouseWheel>", delta=-120, rootx=form_x, rooty=form_y)
            editor.update()
            assert form.canvas.yview()[0] > 0, "Visit form did not scroll without a click"
            assert all(child.winfo_class() != "TScrollbar" or not child.winfo_manager()
                       for child in form.winfo_children()), "Visit form scrollbar is visible"
            editor.close()
        app.close()


if __name__ == "__main__":
    main()
