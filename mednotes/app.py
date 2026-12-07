"""Русскоязычный настольный интерфейс MedNotes."""
from __future__ import annotations

import os
import sqlite3
import subprocess
import sys
import tkinter as tk
from datetime import date, datetime
from pathlib import Path
from tkinter import filedialog, messagebox, simpledialog, ttk

from .storage import FIELDS, Store
from .theme import BG, SURFACE, apply_modern_theme, modern_windows, style_listbox, style_text


LABELS = {
    "complaints": "Жалобы", "disease_history": "Анамнез заболевания",
    "life_history": "Анамнез жизни", "objective_status": "Объективный статус",
    "status_localis": "Status localis", "examinations": "Обследования и консультации",
    "diagnoses": "Диагнозы", "exam_plan": "План обследования",
    "treatment_plan": "План лечения", "conclusion": "Заключение",
    "recommendations": "Рекомендации", "sick_leave": "Больничный лист",
}
DEFAULT_TYPE = "Консультация травматолога-ортопеда"


def get_text(widget: tk.Text) -> str:
    return widget.get("1.0", "end-1c")


def set_text(widget: tk.Text, value: str):
    widget.delete("1.0", "end")
    widget.insert("1.0", value or "")


def age(birth: str) -> int:
    born = date.fromisoformat(birth)
    today = date.today()
    return today.year - born.year - ((today.month, today.day) < (born.month, born.day))


def report_error(parent, exc: Exception):
    messagebox.showerror("Ошибка", str(exc), parent=parent)


class ScrollForm(ttk.Frame):
    def __init__(self, parent):
        super().__init__(parent)
        self.modern = parent.app.modern
        self.canvas = tk.Canvas(self, highlightthickness=0,
                                background=SURFACE if self.modern else None)
        bar = ttk.Scrollbar(self, orient="vertical", command=self.canvas.yview)
        self.content = ttk.Frame(self.canvas, padding=16 if self.modern else 12,
                                 style="Surface.TFrame" if self.modern else "TFrame")
        self.content.bind("<Configure>", lambda _e: self.canvas.configure(scrollregion=self.canvas.bbox("all")))
        window = self.canvas.create_window((0, 0), window=self.content, anchor="nw")
        self.canvas.bind("<Configure>", lambda e: self.canvas.itemconfigure(window, width=e.width))
        self.canvas.configure(yscrollcommand=bar.set)
        self.canvas.pack(side="left", fill="both", expand=True)
        if not self.modern:
            bar.pack(side="right", fill="y")

    def scroll_wheel(self, event):
        if not self.winfo_exists():
            return
        pointed = self.winfo_containing(event.x_root, event.y_root)
        if pointed and self._contains(pointed):
            units = max(1, abs(event.delta) // 120)
            self.canvas.yview_scroll(-units if event.delta > 0 else units, "units")
            return "break"

    def _contains(self, widget):
        while widget:
            if widget == self:
                return True
            widget = widget.master
        return False

    def bind_wheel_to_children(self, root):
        def bind(widget):
            widget.bind("<MouseWheel>", self.scroll_wheel)
            for child in widget.winfo_children():
                bind(child)
        bind(root)


class Login(tk.Toplevel):
    def __init__(self, app):
        super().__init__(app)
        self.app = app
        self.success = False
        self.title("Вход в MedNotes")
        self.resizable(False, False)
        self.transient(app)
        if app.modern:
            self.configure(background=SURFACE)
        frame = ttk.Frame(self, padding=28 if app.modern else 24,
                          style="Surface.TFrame" if app.modern else "TFrame")
        frame.pack(fill="both", expand=True)
        first = not app.store.setting("password")
        ttk.Label(frame, text="Первый запуск: задайте пароль" if first else "Введите пароль",
                  font=("Segoe UI", 16 if app.modern else 14, "bold"),
                  style="Card.TLabel" if app.modern else "TLabel").pack(anchor="w", pady=(0, 12))
        self.password = ttk.Entry(frame, show="•", width=36)
        self.password.pack(fill="x", pady=5)
        if first:
            ttk.Label(frame, text="Повторите пароль", style="Card.TLabel" if app.modern else "TLabel").pack(anchor="w")
            self.confirm = ttk.Entry(frame, show="•")
            self.confirm.pack(fill="x", pady=5)
        else:
            self.confirm = None
        ttk.Button(frame, text="Продолжить", command=self.submit,
                   style="Primary.TButton" if app.modern else "TButton").pack(fill="x", pady=(12, 4))
        if not first:
            ttk.Button(frame, text="Войти с резервным кодом", command=self.recover).pack(fill="x")
        self.password.bind("<Return>", lambda _e: self.submit())
        if self.confirm:
            self.confirm.bind("<Return>", lambda _e: self.submit())
        self.protocol("WM_DELETE_WINDOW", self.destroy)
        self.wait_visibility()
        self.grab_set()
        self.lift()
        self.password.focus_set()

    def submit(self):
        secret = self.password.get()
        if self.confirm:
            if len(secret) < 8:
                messagebox.showwarning("Пароль", "Пароль должен содержать не менее 8 символов", parent=self)
                return
            if secret != self.confirm.get():
                messagebox.showwarning("Пароль", "Пароли не совпадают", parent=self)
                return
            code = self.app.store.create_credentials(secret)
            messagebox.showinfo("Сохраните резервный код", f"Запишите код и храните отдельно от ноутбука:\n\n{code}\n\nОн будет показан только сейчас.", parent=self)
        elif not self.app.store.authenticate(secret):
            messagebox.showerror("Вход", "Неверный пароль", parent=self)
            self.password.delete(0, "end")
            return
        self.success = True
        self.destroy()

    def recover(self):
        code = simpledialog.askstring("Резервный код", "Введите резервный код", parent=self)
        if code is None:
            return
        if not self.app.store.authenticate(code, recovery=True):
            messagebox.showerror("Вход", "Неверный резервный код", parent=self)
            return
        new = simpledialog.askstring("Новый пароль", "Задайте новый пароль (не менее 8 символов)", show="•", parent=self)
        if new is None:
            return
        if len(new) < 8:
            messagebox.showwarning("Пароль", "Не менее 8 символов", parent=self)
            return
        repeat = simpledialog.askstring("Новый пароль", "Повторите новый пароль", show="•", parent=self)
        if repeat != new:
            messagebox.showwarning("Пароль", "Пароли не совпадают", parent=self)
            return
        new_code = self.app.store.change_password(new, rotate_recovery=True)
        messagebox.showinfo("Новый резервный код", f"Запишите новый код:\n\n{new_code}\n\nСтарый код больше не действует.", parent=self)
        self.success = True
        self.destroy()


class PatientEditor(tk.Toplevel):
    def __init__(self, app, patient_id=None):
        super().__init__(app)
        self.app, self.patient_id = app, patient_id
        self.title("Карточка пациента")
        self.geometry("650x540" if app.modern else "600x490")
        if app.modern:
            self.configure(background=BG)
        self.transient(app)
        self.grab_set()
        form = ttk.Frame(self, padding=16)
        form.pack(fill="both", expand=True)
        self.entries = {}
        for key, label in (("full_name", "ФИО *"), ("birth_date", "Дата рождения (ГГГГ-ММ-ДД) *"), ("emr_number", "Номер ЭМК"), ("phone", "Телефон")):
            ttk.Label(form, text=label).pack(anchor="w", pady=(5, 0))
            entry = ttk.Entry(form)
            entry.pack(fill="x")
            self.entries[key] = entry
        ttk.Label(form, text="Общая заметка").pack(anchor="w", pady=(8, 0))
        self.note = tk.Text(form, height=5, wrap="word", font=("Segoe UI", 11))
        style_text(self.note, app.modern)
        self.note.pack(fill="both", expand=True)
        ttk.Button(form, text="Сохранить", command=self.save,
                   style="Primary.TButton" if app.modern else "TButton").pack(anchor="e", pady=12)
        if patient_id:
            row = app.store.patient(patient_id)
            for key, entry in self.entries.items():
                entry.insert(0, row[key] or "")
            set_text(self.note, row["note"])
        self.entries["full_name"].focus_set()
        self.bind("<Control-s>", lambda _e: self.save())

    def save(self):
        try:
            values = {key: entry.get() for key, entry in self.entries.items()}
            patient_id = self.app.store.save_patient(self.patient_id, **values, note=get_text(self.note))
        except (ValueError, sqlite3.IntegrityError) as exc:
            report_error(self, exc if isinstance(exc, ValueError) else ValueError("Номер ЭМК уже занят"))
            return
        self.app.refresh_search()
        self.app.show_patient(patient_id)
        self.destroy()


class VisitEditor(tk.Toplevel):
    def __init__(self, app, patient_id: int, visit_id: int | None = None, copy_previous=False):
        super().__init__(app)
        self.app, self.patient_id, self.visit_id = app, patient_id, visit_id
        self.title("Приём")
        self.geometry("920x710" if app.modern else "850x780")
        if app.modern:
            self.configure(background=BG)
        self._after = None
        self._saved_state = None
        top = ttk.Frame(self, padding=12)
        top.pack(fill="x")
        ttk.Label(top, text="Дата и время (ГГГГ-ММ-ДД ЧЧ:ММ)").grid(row=0, column=0, sticky="w")
        ttk.Label(top, text="Тип приёма").grid(row=0, column=1, sticky="w", padx=12)
        self.when = ttk.Entry(top, width=22)
        self.when.grid(row=1, column=0, sticky="ew")
        self.kind = ttk.Entry(top)
        self.kind.grid(row=1, column=1, sticky="ew", padx=12)
        top.columnconfigure(1, weight=1)
        action = ttk.Frame(self, padding=(12, 0))
        action.pack(fill="x")
        ttk.Button(action, text="Сохранить", command=self.save,
                   style="Primary.TButton" if app.modern else "TButton").pack(side="left")
        ttk.Button(action, text="Прикрепить файл", command=self.add_file).pack(side="left", padx=8)
        ttk.Button(action, text="Вложения", command=self.show_files).pack(side="left")
        self.status = ttk.Label(action, text="", style="Success.TLabel" if app.modern else "TLabel")
        self.status.pack(side="right")
        scroll = ScrollForm(self)
        scroll.pack(fill="both", expand=True)
        self.fields = {}
        for key in FIELDS:
            heading = ttk.Frame(scroll.content, style="Surface.TFrame" if app.modern else "TFrame")
            heading.pack(fill="x", pady=(12, 3))
            ttk.Label(heading, text=LABELS[key], font=("Segoe UI", 11, "bold"),
                      style="Card.TLabel" if app.modern else "TLabel").pack(side="left")
            ttk.Button(heading, text="Заготовка ▾", command=lambda k=key: self.template_menu(k),
                       style="Small.TButton" if app.modern else "TButton").pack(side="right")
            widget = tk.Text(scroll.content, height=4, wrap="word", undo=True, font=("Segoe UI", 11))
            style_text(widget, app.modern)
            widget.pack(fill="x")
            widget.bind("<Control-space>", lambda _e, k=key: self.expand_shortcut(k))
            self.fields[key] = widget
        scroll.bind_wheel_to_children(self)
        row = app.store.visit(visit_id) if visit_id else (app.store.latest_visit(patient_id) if copy_previous else None)
        self.when.insert(0, row["visited_at"][:16] if visit_id else datetime.now().strftime("%Y-%m-%d %H:%M"))
        self.kind.insert(0, row["visit_type"] if row else DEFAULT_TYPE)
        if row:
            for key, widget in self.fields.items():
                set_text(widget, row[key])
        self._saved_state = self.state()
        self.protocol("WM_DELETE_WINDOW", self.close)
        self.bind("<Control-s>", lambda _e: self.save())
        self._after = self.after(3000, self.autosave)

    def state(self):
        return (self.when.get(), self.kind.get(), *(get_text(widget) for widget in self.fields.values()))

    def save(self, quiet=False):
        state = self.state()
        if state == self._saved_state and self.visit_id:
            return True
        try:
            self.visit_id = self.app.store.save_visit(self.visit_id, self.patient_id, self.when.get(), self.kind.get(), {key: get_text(widget) for key, widget in self.fields.items()})
        except ValueError as exc:
            if not quiet:
                report_error(self, exc)
            else:
                self.status.configure(text="Проверьте дату и время")
            return False
        self._saved_state = state
        self.status.configure(text="Сохранено " + datetime.now().strftime("%H:%M:%S"))
        self.app.show_patient(self.patient_id)
        return True

    def autosave(self):
        if self.winfo_exists():
            if self.state() != self._saved_state:
                self.save(quiet=True)
            self._after = self.after(3000, self.autosave)

    def close(self):
        if self._after:
            self.after_cancel(self._after)
        if self.state() != self._saved_state and not self.save():
            return
        self.destroy()

    def template_menu(self, key):
        options = self.app.store.templates(key)
        menu = tk.Menu(self, tearoff=False)
        if not options:
            menu.add_command(label="Заготовок нет", state="disabled")
        for row in options:
            menu.add_command(label=row["title"], command=lambda r=row: self.fields[key].insert("insert", r["body"]))
        menu.tk_popup(self.winfo_pointerx(), self.winfo_pointery())

    def expand_shortcut(self, key):
        widget = self.fields[key]
        before = widget.get("1.0", "insert")
        shortcut = before.split()[-1] if before.split() else ""
        for row in self.app.store.templates(key):
            if row["shortcut"] == shortcut:
                widget.delete(f"insert-{len(shortcut)}c", "insert")
                widget.insert("insert", row["body"])
                return "break"
        return "break"

    def add_file(self):
        if not self.save():
            return
        selected = filedialog.askopenfilenames(parent=self, title="Выберите файлы")
        for path in selected:
            try:
                self.app.store.add_file(self.patient_id, self.visit_id, Path(path))
            except Exception as exc:
                report_error(self, exc)
        if selected:
            self.show_files()

    def show_files(self):
        FilesWindow(self.app, self.patient_id, self.visit_id, self)


class FilesWindow(tk.Toplevel):
    def __init__(self, app, patient_id, visit_id=None, parent=None):
        super().__init__(parent or app)
        self.app, self.patient_id, self.visit_id = app, patient_id, visit_id
        self.title("Вложения")
        self.geometry("600x400")
        self.transient(parent or app)
        if app.modern:
            self.configure(background=BG)
        top = ttk.Frame(self, padding=10)
        top.pack(fill="x")
        ttk.Button(top, text="Добавить", command=self.add).pack(side="left")
        ttk.Button(top, text="Открыть", command=self.open).pack(side="left", padx=6)
        ttk.Button(top, text="Удалить", command=self.delete).pack(side="left")
        self.list = tk.Listbox(self, font=("Segoe UI", 11))
        style_listbox(self.list, app.modern)
        self.list.pack(fill="both", expand=True, padx=10, pady=(0, 10))
        self.list.bind("<Double-Button-1>", lambda _e: self.open())
        self.refresh()

    def refresh(self):
        self.rows = self.app.store.files(self.patient_id, self.visit_id)
        self.list.delete(0, "end")
        for row in self.rows:
            self.list.insert("end", f"{row['original_name']}  ·  {row['added_at'][:16]}")

    def selected(self):
        selection = self.list.curselection()
        return self.rows[selection[0]] if selection else None

    def add(self):
        for path in filedialog.askopenfilenames(parent=self, title="Выберите файлы"):
            try:
                self.app.store.add_file(self.patient_id, self.visit_id, Path(path))
            except Exception as exc:
                report_error(self, exc)
        self.refresh()

    def open(self):
        row = self.selected()
        if not row:
            return
        path = self.app.store.attachments / row["stored_name"]
        if not path.exists():
            report_error(self, ValueError("Файл вложения не найден"))
            return
        if path.suffix.lower() in (".png", ".jpg", ".jpeg", ".gif", ".bmp", ".webp", ".tif", ".tiff"):
            try:
                ImageViewer(self, path, row["original_name"])
                return
            except (ImportError, OSError) as exc:
                report_error(self, exc)
                return
        try:
            if sys.platform == "win32":
                os.startfile(path)
            elif sys.platform == "darwin":
                subprocess.Popen(["open", str(path)])
            else:
                subprocess.Popen(["xdg-open", str(path)])
        except OSError as exc:
            report_error(self, exc)

    def delete(self):
        row = self.selected()
        if row and messagebox.askyesno("Удалить вложение", f"Удалить {row['original_name']}?", parent=self):
            self.app.store.delete_file(row["id"])
            self.refresh()


class ImageViewer(tk.Toplevel):
    def __init__(self, parent, path, title):
        from PIL import Image, ImageTk

        super().__init__(parent)
        self.title(title)
        self.geometry("900x700")
        self.image = Image.open(path)
        self.label = ttk.Label(self)
        self.label.pack(fill="both", expand=True)
        self.bind("<Configure>", lambda _e: self.after_idle(self.render))
        self.render()

    def render(self):
        from PIL import ImageTk

        width, height = max(1, self.label.winfo_width()), max(1, self.label.winfo_height())
        image = self.image.copy()
        image.thumbnail((width, height))
        self.photo = ImageTk.PhotoImage(image)
        self.label.configure(image=self.photo)


class TemplatesWindow(tk.Toplevel):
    def __init__(self, app):
        super().__init__(app)
        self.app = app
        self.title("Заготовки текста")
        self.geometry("810x620" if app.modern else "750x600")
        if app.modern:
            self.configure(background=BG)
        self.rows = []
        frame = ttk.Frame(self, padding=12)
        frame.pack(fill="both", expand=True)
        left = ttk.Frame(frame)
        left.pack(side="left", fill="both", expand=True)
        right = ttk.Frame(frame)
        right.pack(side="left", fill="both", expand=True, padx=(12, 0))
        self.list = tk.Listbox(left, font=("Segoe UI", 11))
        style_listbox(self.list, app.modern)
        self.list.pack(fill="both", expand=True)
        self.list.bind("<<ListboxSelect>>", self.select)
        ttk.Button(left, text="Новая заготовка", command=self.new).pack(fill="x", pady=6)
        ttk.Button(left, text="Удалить", command=self.delete).pack(fill="x")
        ttk.Label(right, text="Название").pack(anchor="w")
        self.title_entry = ttk.Entry(right)
        self.title_entry.pack(fill="x")
        ttk.Label(right, text="Раздел").pack(anchor="w", pady=(12, 0))
        self.section = ttk.Combobox(right, values=["Общая", *LABELS.values()], state="readonly")
        self.section.pack(fill="x")
        self.section.set("Общая")
        ttk.Label(right, text="Сокращение (Ctrl+Пробел в поле)").pack(anchor="w", pady=(12, 0))
        self.shortcut = ttk.Entry(right)
        self.shortcut.pack(fill="x")
        ttk.Label(right, text="Текст").pack(anchor="w", pady=(12, 0))
        self.body = tk.Text(right, wrap="word", font=("Segoe UI", 11))
        style_text(self.body, app.modern)
        self.body.pack(fill="both", expand=True)
        ttk.Button(right, text="Сохранить", command=self.save,
                   style="Primary.TButton" if app.modern else "TButton").pack(anchor="e", pady=6)
        self.current_id = None
        self.refresh()

    def refresh(self):
        self.rows = self.app.store.templates()
        self.list.delete(0, "end")
        for row in self.rows:
            self.list.insert("end", row["title"])

    def select(self, _event):
        selection = self.list.curselection()
        if not selection:
            return
        row = self.rows[selection[0]]
        self.current_id = row["id"]
        for entry, value in ((self.title_entry, row["title"]), (self.shortcut, row["shortcut"] or "")):
            entry.delete(0, "end")
            entry.insert(0, value)
        self.section.set(LABELS.get(row["section"], "Общая"))
        set_text(self.body, row["body"])

    def new(self):
        self.current_id = None
        self.list.selection_clear(0, "end")
        self.title_entry.delete(0, "end")
        self.shortcut.delete(0, "end")
        self.section.set("Общая")
        set_text(self.body, "")
        self.title_entry.focus_set()

    def save(self):
        section = next((key for key, value in LABELS.items() if value == self.section.get()), None)
        try:
            self.app.store.save_template(self.current_id, self.title_entry.get(), section, self.shortcut.get(), get_text(self.body))
        except (ValueError, sqlite3.IntegrityError) as exc:
            report_error(self, exc if isinstance(exc, ValueError) else ValueError("Это сокращение уже используется"))
            return
        self.refresh()

    def delete(self):
        if self.current_id and messagebox.askyesno("Удаление", "Удалить заготовку?", parent=self):
            self.app.store.delete_template(self.current_id)
            self.new()
            self.refresh()


class SettingsWindow(tk.Toplevel):
    def __init__(self, app):
        super().__init__(app)
        self.app = app
        self.title("Настройки")
        self.geometry("560x330" if app.modern else "520x290")
        if app.modern:
            self.configure(background=BG)
        frame = ttk.Frame(self, padding=20)
        frame.pack(fill="both", expand=True)
        ttk.Label(frame, text="Резервные копии", font=("Segoe UI", 14, "bold")).pack(anchor="w")
        self.last = ttk.Label(frame)
        self.last.pack(anchor="w", pady=(6, 12))
        self.refresh()
        ttk.Button(frame, text="Сохранить копию", command=self.backup,
                   style="Primary.TButton" if app.modern else "TButton").pack(fill="x", pady=4)
        ttk.Button(frame, text="Восстановить из копии", command=self.restore).pack(fill="x", pady=4)
        ttk.Separator(frame).pack(fill="x", pady=14)
        ttk.Button(frame, text="Изменить пароль", command=self.password).pack(fill="x")

    def refresh(self):
        self.last.configure(text="Последняя копия: " + (self.app.store.setting("last_backup") or "ещё не создана"))

    def backup(self):
        filename = "mednotes-" + datetime.now().strftime("%Y%m%d-%H%M") + ".zip"
        path = filedialog.asksaveasfilename(parent=self, title="Сохранить копию", initialfile=filename, defaultextension=".zip", filetypes=[("Резервная копия", "*.zip")])
        if not path:
            return
        try:
            self.app.store.backup(Path(path))
            self.refresh()
            messagebox.showinfo("Копия сохранена", f"Копия сохранена в:\n{path}", parent=self)
        except Exception as exc:
            report_error(self, exc)

    def restore(self):
        path = filedialog.askopenfilename(parent=self, title="Выберите копию", filetypes=[("Резервная копия", "*.zip")])
        if not path:
            return
        if not messagebox.askyesno("Восстановление", "Текущая база и вложения будут заменены данными из копии. Продолжить?", icon="warning", parent=self):
            return
        for child in list(self.app.winfo_children()):
            if isinstance(child, VisitEditor):
                child.close()
                if child.winfo_exists():
                    return
            elif isinstance(child, (PatientEditor, TemplatesWindow, FilesWindow)):
                child.destroy()
        try:
            self.app.store.restore(Path(path))
            self.app.current_patient = None
            self.app.refresh_search()
            self.app.show_empty()
            self.refresh()
            messagebox.showinfo("Готово", "Копия восстановлена", parent=self)
        except Exception as exc:
            report_error(self, exc)

    def password(self):
        old = simpledialog.askstring("Изменить пароль", "Текущий пароль", show="•", parent=self)
        if old is None:
            return
        if not self.app.store.authenticate(old):
            messagebox.showerror("Пароль", "Неверный текущий пароль", parent=self)
            return
        new = simpledialog.askstring("Изменить пароль", "Новый пароль (не менее 8 символов)", show="•", parent=self)
        if new is None:
            return
        repeat = simpledialog.askstring("Изменить пароль", "Повторите новый пароль", show="•", parent=self)
        if len(new) < 8 or repeat != new:
            messagebox.showerror("Пароль", "Пароли не совпадают или короче 8 символов", parent=self)
            return
        self.app.store.change_password(new)
        messagebox.showinfo("Пароль", "Пароль изменён", parent=self)


class App(tk.Tk):
    def __init__(self, base: Path):
        super().__init__()
        self.store = Store(base)
        self.modern = modern_windows()
        self.title("MedNotes — карточки пациентов")
        self.geometry("1220x720" if self.modern else "1150x750")
        if self.modern:
            self.minsize(970, 580)
        else:
            self.minsize(850, 570)
        if self.modern:
            apply_modern_theme(self)
        else:
            style = ttk.Style(self)
            if "clam" in style.theme_names():
                style.theme_use("clam")
            style.configure(".", font=("Segoe UI", 11))
            style.configure("TButton", padding=7)
        login = Login(self)
        self.wait_window(login)
        if not login.success:
            self.store.close()
            self.destroy()
            return
        self.current_patient = None
        self.build()
        self.deiconify()
        self.refresh_search()
        self.protocol("WM_DELETE_WINDOW", self.close)

    def build(self):
        if self.modern:
            self._build_modern()
        else:
            self._build_legacy()
        self.bind("<Control-n>", lambda _e: self.new_patient())
        self.bind("<Control-f>", lambda _e: self.search.focus_set())
        self.bind("<Control-s>", lambda _e: self.save_active())

    def _build_modern(self):
        top = ttk.Frame(self, style="Surface.TFrame", padding=(22, 14))
        top.pack(fill="x")
        brand = ttk.Frame(top, style="Surface.TFrame")
        brand.pack(side="left", padx=(0, 30))
        ttk.Label(brand, text="MedNotes", style="Brand.TLabel").pack(anchor="w")
        ttk.Label(brand, text="Карточки пациентов", style="Toolbar.TLabel").pack(anchor="w")
        search_box = ttk.Frame(top, style="Surface.TFrame")
        search_box.pack(side="left", fill="x", expand=True, padx=(0, 14))
        ttk.Label(search_box, text="ПОИСК ПО ПАЦИЕНТАМ И ЗАМЕТКАМ", style="Toolbar.TLabel").pack(anchor="w")
        self.search = ttk.Entry(search_box, font=("Segoe UI", 12))
        self.search.pack(fill="x", pady=(4, 0))
        self.search.bind("<KeyRelease>", lambda _e: self.refresh_search())
        ttk.Button(top, text="+ Новый пациент", command=self.new_patient,
                   style="Primary.TButton").pack(side="left", padx=(0, 8), pady=(12, 0))
        ttk.Button(top, text="Заготовки", command=lambda: TemplatesWindow(self)).pack(side="left", padx=(0, 8), pady=(12, 0))
        ttk.Button(top, text="Настройки", command=lambda: SettingsWindow(self)).pack(side="left", pady=(12, 0))
        ttk.Separator(self).pack(fill="x")

        main = ttk.Frame(self, padding=18)
        main.pack(fill="both", expand=True)
        left = ttk.Frame(main, style="Sidebar.TFrame", padding=16, width=340)
        left.pack(side="left", fill="y")
        left.pack_propagate(False)
        right = ttk.Frame(main)
        right.pack(side="left", fill="both", expand=True, padx=(12, 0))
        self.sidebar = left
        self.list_label = ttk.Label(left, text="Недавно открытые", style="SidebarTitle.TLabel")
        self.list_label.pack(anchor="w")
        self.count_label = ttk.Label(left, text="", style="SidebarMuted.TLabel")
        self.count_label.pack(anchor="w", pady=(2, 10))
        list_frame = ttk.Frame(left, style="Sidebar.TFrame")
        list_frame.pack(fill="both", expand=True)
        self.patient_list = ttk.Treeview(list_frame, columns=("birth",), show="tree headings", selectmode="browse")
        self.patient_list.heading("#0", text="Пациент")
        self.patient_list.heading("birth", text="Рождение")
        self.patient_list.column("#0", width=210, minwidth=145, stretch=True)
        self.patient_list.column("birth", width=105, minwidth=90, stretch=False, anchor="e")
        self.patient_list.pack(side="left", fill="both", expand=True)
        self.patient_list.bind("<<TreeviewSelect>>", self.select_patient)
        self.patient_list.bind("<MouseWheel>", self._route_modern_wheel)
        self.detail = right
        self.detail_canvas = None
        self.bind_all("<MouseWheel>", self._route_modern_wheel, add="+")
        self._bind_modern_wheel_tree(top)
        self.show_empty()

    def _build_legacy(self):
        top = ttk.Frame(self, padding=12)
        top.pack(fill="x")
        ttk.Label(top, text="MedNotes", font=("Segoe UI", 17, "bold")).pack(side="left", padx=(0, 18))
        self.search = ttk.Entry(top)
        self.search.pack(side="left", fill="x", expand=True)
        self.search.bind("<KeyRelease>", lambda _e: self.refresh_search())
        ttk.Button(top, text="Новый пациент", command=self.new_patient).pack(side="left", padx=6)
        ttk.Button(top, text="Заготовки", command=lambda: TemplatesWindow(self)).pack(side="left", padx=6)
        ttk.Button(top, text="Настройки", command=lambda: SettingsWindow(self)).pack(side="left")
        pane = ttk.Panedwindow(self, orient="horizontal")
        pane.pack(fill="both", expand=True, padx=12, pady=(0, 12))
        left = ttk.Frame(pane)
        right = ttk.Frame(pane)
        pane.add(left, weight=1)
        pane.add(right, weight=3)
        self.list_label = ttk.Label(left, text="Недавно открытые", font=("Segoe UI", 12, "bold"))
        self.list_label.pack(anchor="w", pady=(0, 8))
        self.patient_list = tk.Listbox(left, font=("Segoe UI", 11))
        self.patient_list.pack(fill="both", expand=True)
        self.patient_list.bind("<<ListboxSelect>>", self.select_patient)
        self.detail = right
        self.show_empty()

    def clear_detail(self):
        if self.modern:
            self.detail_canvas = None
        for child in self.detail.winfo_children():
            child.destroy()

    def _route_modern_wheel(self, event):
        pointed = self.winfo_containing(event.x_root, event.y_root)
        if not pointed:
            return
        units = max(1, abs(event.delta) // 120)
        direction = -units if event.delta > 0 else units
        if self._widget_in(pointed, self.detail):
            canvas = self.detail_canvas
            if canvas and canvas.winfo_exists():
                canvas.yview_scroll(direction, "units")
                return "break"
        if self._widget_in(pointed, self.sidebar):
            self.patient_list.yview_scroll(direction, "units")
            return "break"

    @staticmethod
    def _widget_in(widget, container):
        while widget:
            if widget == container:
                return True
            widget = widget.master
        return False

    def _bind_modern_wheel_tree(self, widget):
        widget.bind("<MouseWheel>", self._route_modern_wheel)
        for child in widget.winfo_children():
            self._bind_modern_wheel_tree(child)

    def show_empty(self):
        self.clear_detail()
        if self.modern:
            card = ttk.Frame(self.detail, style="Card.TFrame", padding=30)
            card.pack(fill="x", padx=12, pady=70)
            ttk.Label(card, text="Начните с поиска пациента", style="CardTitle.TLabel").pack(anchor="w")
            ttk.Label(card, text="Выберите карточку слева или создайте нового пациента.",
                      style="CardMuted.TLabel").pack(anchor="w", pady=(8, 0))
            self._bind_modern_wheel_tree(self.detail)
            return
        ttk.Label(self.detail, text="Выберите пациента или создайте новую карточку", font=("Segoe UI", 14)).pack(pady=60)

    def refresh_search(self):
        query = self.search.get()
        self.list_label.configure(text="Результаты поиска" if query.strip() else "Недавно открытые")
        self.rows = self.store.search_patients(query)
        if self.modern:
            self.count_label.configure(text=f"Найдено: {len(self.rows)}" if query.strip() else f"Показано: {len(self.rows)}")
            for item in self.patient_list.get_children():
                self.patient_list.delete(item)
            for row in self.rows:
                self.patient_list.insert("", "end", iid=str(row["id"]), text=row["full_name"],
                                         values=(row["birth_date"],))
            return
        self.patient_list.delete(0, "end")
        for row in self.rows:
            self.patient_list.insert("end", f"{row['full_name']}  ·  {row['birth_date']}")

    def select_patient(self, _event):
        if self.modern:
            selection = self.patient_list.selection()
            if selection:
                self.show_patient(int(selection[0]))
            return
        selection = self.patient_list.curselection()
        if selection:
            self.show_patient(self.rows[selection[0]]["id"])

    def show_patient(self, patient_id):
        if self.modern:
            self._show_patient_modern(patient_id)
            return
        row = self.store.patient(patient_id)
        if not row:
            self.show_empty()
            return
        self.current_patient = patient_id
        self.store.touch_patient(patient_id)
        self.clear_detail()
        head = ttk.Frame(self.detail)
        head.pack(fill="x", pady=(0, 8))
        ttk.Label(head, text=row["full_name"], font=("Segoe UI", 17, "bold")).pack(side="left")
        ttk.Button(head, text="Изменить", command=lambda: PatientEditor(self, patient_id)).pack(side="right")
        ttk.Label(self.detail, text=f"{row['birth_date']}  ·  {age(row['birth_date'])} лет  ·  ЭМК: {row['emr_number'] or '—'}  ·  Телефон: {row['phone'] or '—'}").pack(anchor="w")
        if row["note"]:
            ttk.Label(self.detail, text="Важно: " + row["note"], wraplength=760, foreground="#334e68").pack(anchor="w", pady=8)
        previous = self.store.latest_visit(patient_id)
        box = ttk.LabelFrame(self.detail, text="Итог прошлого приёма", padding=10)
        box.pack(fill="x", pady=12)
        if previous:
            for key in ("diagnoses", "treatment_plan", "recommendations"):
                ttk.Label(box, text=f"{LABELS[key]}: {previous[key] or '—'}", wraplength=750, justify="left").pack(anchor="w", pady=3)
        else:
            ttk.Label(box, text="Приёмов пока нет").pack(anchor="w")
        actions = ttk.Frame(self.detail)
        actions.pack(fill="x", pady=(0, 12))
        ttk.Button(actions, text="Новый приём", command=lambda: VisitEditor(self, patient_id)).pack(side="left")
        ttk.Button(actions, text="На основе прошлого", command=lambda: VisitEditor(self, patient_id, copy_previous=True), state="normal" if previous else "disabled").pack(side="left", padx=8)
        ttk.Button(actions, text="Файлы пациента", command=lambda: FilesWindow(self, patient_id)).pack(side="left")
        ttk.Label(self.detail, text="История приёмов", font=("Segoe UI", 13, "bold")).pack(anchor="w")
        history = ttk.Frame(self.detail)
        history.pack(fill="both", expand=True)
        canvas = tk.Canvas(history, highlightthickness=0)
        bar = ttk.Scrollbar(history, orient="vertical", command=canvas.yview)
        inner = ttk.Frame(canvas)
        inner.bind("<Configure>", lambda _e: canvas.configure(scrollregion=canvas.bbox("all")))
        win = canvas.create_window((0, 0), window=inner, anchor="nw")
        canvas.bind("<Configure>", lambda e: canvas.itemconfigure(win, width=e.width))
        canvas.configure(yscrollcommand=bar.set)
        canvas.pack(side="left", fill="both", expand=True)
        bar.pack(side="right", fill="y")
        for visit in self.store.visits(patient_id):
            item = ttk.Frame(inner, padding=(4, 8))
            item.pack(fill="x")
            title = visit["visited_at"][:16] + "  ·  " + visit["visit_type"]
            ttk.Label(item, text=title, font=("Segoe UI", 11, "bold")).pack(anchor="w")
            summary = visit["diagnoses"] or visit["conclusion"] or "Без итоговой заметки"
            ttk.Label(item, text=summary[:180], wraplength=700).pack(anchor="w")
            buttons = ttk.Frame(item)
            buttons.pack(anchor="w", pady=3)
            ttk.Button(buttons, text="Открыть", command=lambda v=visit: VisitEditor(self, patient_id, v["id"])).pack(side="left")
            ttk.Button(buttons, text="Удалить", command=lambda v=visit: self.delete_visit(v["id"])).pack(side="left", padx=6)
            ttk.Separator(inner).pack(fill="x")

    def _show_patient_modern(self, patient_id):
        row = self.store.patient(patient_id)
        if not row:
            self.show_empty()
            return
        self.current_patient = patient_id
        self.store.touch_patient(patient_id)
        self.clear_detail()
        canvas = tk.Canvas(self.detail, highlightthickness=0, background=BG)
        outer = ttk.Frame(canvas, padding=(14, 0, 12, 20))
        outer.bind("<Configure>", lambda _e: canvas.configure(scrollregion=canvas.bbox("all")))
        window = canvas.create_window((0, 0), window=outer, anchor="nw")
        canvas.bind("<Configure>", lambda event: canvas.itemconfigure(window, width=event.width))
        canvas.pack(side="left", fill="both", expand=True)
        self.detail_canvas = canvas

        header = ttk.Frame(outer, style="Card.TFrame", padding=18)
        header.pack(fill="x")
        header_top = ttk.Frame(header, style="Surface.TFrame")
        header_top.pack(fill="x")
        ttk.Label(header_top, text=row["full_name"], style="CardTitle.TLabel",
                  font=("Segoe UI", 18, "bold")).pack(side="left")
        ttk.Button(header_top, text="Изменить карточку", style="Small.TButton",
                   command=lambda: PatientEditor(self, patient_id)).pack(side="right")
        metadata = f"Дата рождения: {row['birth_date']}   •   Возраст: {age(row['birth_date'])} лет"
        ttk.Label(header, text=metadata, style="CardMuted.TLabel").pack(anchor="w", pady=(8, 2))
        ttk.Label(header, text=f"ЭМК: {row['emr_number'] or '—'}   •   Телефон: {row['phone'] or '—'}",
                  style="CardMuted.TLabel").pack(anchor="w")
        if row["note"]:
            note = ttk.Frame(outer, style="Note.TFrame", padding=(16, 11))
            note.pack(fill="x", pady=(10, 0))
            ttk.Label(note, text="ВАЖНО О ПАЦИЕНТЕ", style="NoteTitle.TLabel").pack(anchor="w")
            ttk.Label(note, text=row["note"], style="Note.TLabel", wraplength=600,
                      justify="left").pack(anchor="w", pady=(4, 0))

        previous = self.store.latest_visit(patient_id)
        summary = ttk.Frame(outer, style="Card.TFrame", padding=18)
        summary.pack(fill="x", pady=(12, 0))
        summary_top = ttk.Frame(summary, style="Surface.TFrame")
        summary_top.pack(fill="x")
        ttk.Label(summary_top, text="Итог прошлого приёма", style="CardTitle.TLabel").pack(side="left")
        if previous:
            ttk.Label(summary_top, text=previous["visited_at"][:16],
                      style="CardMuted.TLabel").pack(side="right")
            for key in ("diagnoses", "treatment_plan", "recommendations"):
                line = ttk.Frame(summary, style="Surface.TFrame")
                line.pack(fill="x", pady=(11, 0))
                ttk.Label(line, text=LABELS[key].upper(), style="CardField.TLabel").pack(anchor="w")
                ttk.Label(line, text=previous[key] or "—", style="Card.TLabel",
                          wraplength=600, justify="left").pack(anchor="w", pady=(2, 0))
        else:
            ttk.Label(summary, text="Приёмов пока нет", style="CardMuted.TLabel").pack(anchor="w", pady=(10, 0))

        actions = ttk.Frame(outer)
        actions.pack(fill="x", pady=12)
        ttk.Button(actions, text="+ Новый приём", style="Primary.TButton",
                   command=lambda: VisitEditor(self, patient_id)).pack(side="left")
        ttk.Button(actions, text="На основе прошлого", command=lambda: VisitEditor(self, patient_id, copy_previous=True),
                   state="normal" if previous else "disabled").pack(side="left", padx=8)
        ttk.Button(actions, text="Файлы пациента", command=lambda: FilesWindow(self, patient_id)).pack(side="left")

        visits = self.store.visits(patient_id)
        history_head = ttk.Frame(outer)
        history_head.pack(fill="x", pady=(3, 8))
        ttk.Label(history_head, text="История приёмов", style="Section.TLabel").pack(side="left")
        ttk.Label(history_head, text=f"Всего: {len(visits)}", style="Muted.TLabel").pack(side="right")
        if not visits:
            ttk.Label(outer, text="Здесь появятся сохранённые приёмы пациента.",
                      style="Muted.TLabel").pack(anchor="w", pady=12)
        for visit in visits:
            item = ttk.Frame(outer, style="Card.TFrame", padding=14)
            item.pack(fill="x", pady=(0, 9))
            title = visit["visited_at"][:16] + "   •   " + visit["visit_type"]
            ttk.Label(item, text=title, style="Card.TLabel",
                      font=("Segoe UI", 11, "bold")).pack(anchor="w")
            text = visit["diagnoses"] or visit["conclusion"] or "Без итоговой заметки"
            ttk.Label(item, text=text[:220], style="CardMuted.TLabel",
                      wraplength=600, justify="left").pack(anchor="w", pady=(5, 8))
            buttons = ttk.Frame(item, style="Surface.TFrame")
            buttons.pack(anchor="w")
            ttk.Button(buttons, text="Открыть", style="Small.TButton",
                       command=lambda v=visit: VisitEditor(self, patient_id, v["id"])).pack(side="left")
            ttk.Button(buttons, text="Удалить", style="Danger.TButton",
                       command=lambda v=visit: self.delete_visit(v["id"])).pack(side="left", padx=7)
        self._bind_modern_wheel_tree(self.detail)

    def delete_visit(self, visit_id):
        if messagebox.askyesno("Удаление приёма", "Удалить этот приём и его вложения?", parent=self):
            self.store.delete_visit(visit_id)
            self.show_patient(self.current_patient)

    def new_patient(self):
        PatientEditor(self)

    def save_active(self):
        focused = self.focus_get()
        window = focused.winfo_toplevel() if focused else self
        if isinstance(window, (VisitEditor, PatientEditor, TemplatesWindow)):
            window.save()

    def close(self):
        for child in list(self.winfo_children()):
            if isinstance(child, VisitEditor):
                child.close()
                if child.winfo_exists():
                    return
        self.store.close()
        self.destroy()


def main():
    if sys.platform == "win32":
        base = Path(os.environ.get("LOCALAPPDATA", Path.home())) / "MedNotes"
    else:
        base = Path.home() / ".local" / "share" / "MedNotes"
    override = os.environ.get("MEDNOTES_DATA_DIR")
    app = App(Path(override) if override else base)
    if app.winfo_exists():
        app.mainloop()


if __name__ == "__main__":
    main()
