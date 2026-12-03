import sqlite3
import tempfile
import unittest
import zipfile
from pathlib import Path

from mednotes.storage import Store


class StorageTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.base = Path(self.temp.name)
        self.store = Store(self.base / "data")

    def tearDown(self):
        self.store.close()
        self.temp.cleanup()

    def test_patient_visit_search_and_copy_values(self):
        patient = self.store.save_patient(None, "Иванов Иван Иванович", "1980-02-04", "EMK-42", "123", "важно")
        with self.assertRaises(sqlite3.IntegrityError):
            self.store.save_patient(None, "Другой пациент", "1990-01-01", "EMK-42", "", "")
        visit = self.store.save_visit(None, patient, "2026-12-01 10:30", "Консультация", {"diagnoses": "Перелом ключицы", "recommendations": "контроль через неделю"})
        self.assertEqual(self.store.latest_visit(patient)["id"], visit)
        self.assertEqual(self.store.search_patients("ключицы")[0]["id"], patient)
        self.assertEqual(self.store.search_patients("КЛЮЧИЦЫ")[0]["id"], patient)
        self.assertEqual(self.store.search_patients("Иванов")[0]["id"], patient)
        self.assertEqual(self.store.search_patients("иванов")[0]["id"], patient)
        self.assertEqual(self.store.search_patients("EMK-42")[0]["id"], patient)
        self.store.save_visit(visit, patient, "2026-12-02 12:00", "Повторный", {"diagnoses": "Срастается"})
        self.assertEqual(self.store.visit(visit)["diagnoses"], "Срастается")
        self.store.delete_visit(visit)
        self.assertEqual(self.store.visits(patient), [])

    def test_credentials_recovery_and_backup_restore_with_attachment(self):
        code = self.store.create_credentials("correct horse")
        self.assertTrue(self.store.authenticate("correct horse"))
        self.assertFalse(self.store.authenticate("incorrect"))
        self.assertTrue(self.store.authenticate(code, recovery=True))
        new_code = self.store.change_password("new password", rotate_recovery=True)
        self.assertFalse(self.store.authenticate(code, recovery=True))
        self.assertTrue(self.store.authenticate(new_code, recovery=True))
        patient = self.store.save_patient(None, "Сидоров Петр", "1975-05-01", "", "", "")
        visit = self.store.save_visit(None, patient, "2026-12-01 09:00", "Первичный", {"complaints": "Боль"})
        source = self.base / "image.png"
        source.write_bytes(b"attachment bytes")
        self.store.add_file(patient, visit, source)
        archive = self.base / "backup.zip"
        self.store.backup(archive)
        self.store.save_visit(visit, patient, "2026-12-01 09:00", "Первичный", {"complaints": "Изменено"})
        self.store.restore(archive)
        self.assertEqual(self.store.visit(visit)["complaints"], "Боль")
        attachment = self.store.files(patient, visit)[0]
        self.assertEqual((self.store.attachments / attachment["stored_name"]).read_bytes(), b"attachment bytes")
        self.assertTrue(self.store.authenticate("new password"))

    def test_bad_backup_does_not_replace_current_data(self):
        patient = self.store.save_patient(None, "Пациент", "1980-01-01", "", "", "")
        archive = self.base / "bad.zip"
        with zipfile.ZipFile(archive, "w") as out:
            out.writestr("unrelated.txt", "not a backup")
        with self.assertRaises(ValueError):
            self.store.restore(archive)
        self.assertEqual(self.store.patient(patient)["full_name"], "Пациент")


if __name__ == "__main__":
    unittest.main()
