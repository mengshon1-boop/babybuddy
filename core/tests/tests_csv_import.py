# -*- coding: utf-8 -*-
import io
import datetime

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.test import Client as HttpClient
from django.urls import reverse
from django.utils import timezone

from core import models
from core.services import CSVImportService, ImportError


class CSVImportServiceTestCase(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.child1 = models.Child.objects.create(
            first_name="Test",
            last_name="Child1",
            birth_date=datetime.date(2020, 1, 1),
        )
        cls.child2 = models.Child.objects.create(
            first_name="Test",
            last_name="Child2",
            birth_date=datetime.date(2021, 1, 1),
        )

    def setUp(self):
        self.user = get_user_model().objects.create_user(
            username="testuser",
            password="testpass123",
            is_superuser=True,
        )

    def create_csv_file(self, csv_content):
        return io.BytesIO(csv_content.encode("utf-8"))

    def test_parse_datetime_valid_formats(self):
        service = CSVImportService(user=self.user)
        valid_dates = [
            ("2024-01-15 10:30:00", "%Y-%m-%d %H:%M:%S"),
            ("2024-01-15 10:30", "%Y-%m-%d %H:%M"),
            ("2024/01/15 10:30:00", "%Y/%m/%d %H:%M:%S"),
            ("01/15/2024 10:30:00", "%m/%d/%Y %H:%M:%S"),
        ]

        for date_str, _ in valid_dates:
            result = service.parse_datetime(date_str, 2, "test")
            self.assertIsNotNone(result)
            self.assertEqual(result.year, 2024)
            self.assertEqual(result.month, 1)
            self.assertEqual(result.day, 15)

    def test_parse_datetime_invalid_format(self):
        service = CSVImportService(user=self.user)
        with self.assertRaises(ImportError) as cm:
            service.parse_datetime("invalid-date", 2, "test")
        self.assertIn("Invalid", cm.exception.message)
        self.assertEqual(cm.exception.row_number, 2)

    def test_parse_bool(self):
        service = CSVImportService(user=self.user)
        true_values = ["1", "true", "True", "TRUE", "yes", "Yes", "on"]
        false_values = ["0", "false", "False", "FALSE", "no", "No", "off", "", None]

        for val in true_values:
            self.assertTrue(service.parse_bool(val, 2, "test"))

        for val in false_values:
            self.assertFalse(service.parse_bool(val, 2, "test"))

    def test_get_child_from_csv(self):
        service = CSVImportService(user=self.user)
        child = service.get_child(str(self.child1.id), 2)
        self.assertEqual(child.id, self.child1.id)

    def test_get_child_from_form_selection(self):
        service = CSVImportService(user=self.user, child_id=self.child1.id)
        child = service.get_child(None, 2)
        self.assertEqual(child.id, self.child1.id)

    def test_get_child_not_found(self):
        service = CSVImportService(user=self.user)
        with self.assertRaises(ImportError) as cm:
            service.get_child("999999", 2)
        self.assertIn("not found", cm.exception.message)

    def test_create_sleep_record(self):
        service = CSVImportService(user=self.user)
        row = {
            "start": "2024-01-15 22:00:00",
            "end": "2024-01-16 06:00:00",
            "nap": "0",
            "notes": "Good night sleep",
        }

        instance = service.create_sleep(row, 2, self.child1)
        self.assertEqual(instance.child, self.child1)
        self.assertEqual(instance.nap, False)
        self.assertEqual(instance.notes, "Good night sleep")

        instance.full_clean()
        instance.save()
        self.assertEqual(models.Sleep.objects.count(), 1)

    def test_create_feeding_record(self):
        service = CSVImportService(user=self.user)
        row = {
            "start": "2024-01-15 08:00:00",
            "end": "2024-01-15 08:15:00",
            "feeding_type": "breast milk",
            "method": "left breast",
            "amount": "120",
        }

        instance = service.create_feeding(row, 2, self.child1)
        self.assertEqual(instance.child, self.child1)
        self.assertEqual(instance.type, "breast milk")
        self.assertEqual(instance.method, "left breast")
        self.assertEqual(instance.amount, 120)

        instance.full_clean()
        instance.save()
        self.assertEqual(models.Feeding.objects.count(), 1)

    def test_create_diaper_change_record(self):
        service = CSVImportService(user=self.user)
        row = {
            "time": "2024-01-15 09:00:00",
            "wet": "1",
            "solid": "0",
            "color": "yellow",
            "amount": "2.5",
        }

        instance = service.create_diaper_change(row, 2, self.child1)
        self.assertEqual(instance.child, self.child1)
        self.assertTrue(instance.wet)
        self.assertFalse(instance.solid)
        self.assertEqual(instance.color, "yellow")
        self.assertEqual(instance.amount, 2.5)

        instance.full_clean()
        instance.save()
        self.assertEqual(models.DiaperChange.objects.count(), 1)

    def test_create_tummy_time_record(self):
        service = CSVImportService(user=self.user)
        row = {
            "start": "2024-01-15 10:00:00",
            "end": "2024-01-15 10:05:00",
            "milestone": "Lifted head",
        }

        instance = service.create_tummy_time(row, 2, self.child1)
        self.assertEqual(instance.child, self.child1)
        self.assertEqual(instance.milestone, "Lifted head")

        instance.full_clean()
        instance.save()
        self.assertEqual(models.TummyTime.objects.count(), 1)

    def test_create_note_record(self):
        service = CSVImportService(user=self.user)
        row = {
            "time": "2024-01-15 11:00:00",
            "note": "Baby was very happy today!",
        }

        instance = service.create_note(row, 2, self.child1)
        self.assertEqual(instance.child, self.child1)
        self.assertEqual(instance.note, "Baby was very happy today!")

        instance.full_clean()
        instance.save()
        self.assertEqual(models.Note.objects.count(), 1)

    def test_feeding_invalid_type(self):
        service = CSVImportService(user=self.user)
        row = {
            "start": "2024-01-15 08:00:00",
            "end": "2024-01-15 08:15:00",
            "feeding_type": "invalid_type",
            "method": "bottle",
        }

        with self.assertRaises(ImportError) as cm:
            service.create_feeding(row, 3, self.child1)
        self.assertIn("Invalid feeding type", cm.exception.message)
        self.assertEqual(cm.exception.row_number, 3)

    def test_diaper_change_invalid_color(self):
        service = CSVImportService(user=self.user)
        row = {
            "time": "2024-01-15 09:00:00",
            "wet": "1",
            "solid": "1",
            "color": "purple",
        }

        with self.assertRaises(ImportError) as cm:
            service.create_diaper_change(row, 4, self.child1)
        self.assertIn("Invalid color", cm.exception.message)
        self.assertEqual(cm.exception.row_number, 4)

    def test_unsupported_record_type(self):
        service = CSVImportService(user=self.user)
        row = {"type": "invalid_type", "child_id": str(self.child1.id)}

        with self.assertRaises(ImportError) as cm:
            service.create_record(row, 5, "invalid_type", self.child1)
        self.assertIn("Unsupported record type", cm.exception.message)
        self.assertEqual(cm.exception.row_number, 5)

    def test_missing_required_fields_sleep(self):
        service = CSVImportService(user=self.user)
        row = {"end": "2024-01-15 06:00:00"}

        with self.assertRaises(ImportError) as cm:
            service.create_sleep(row, 2, self.child1)
        self.assertIn("Missing required field", cm.exception.message)

    def test_missing_required_fields_diaper_change(self):
        service = CSVImportService(user=self.user)
        row = {"wet": "1"}

        with self.assertRaises(ImportError) as cm:
            service.create_diaper_change(row, 3, self.child1)
        self.assertIn("Missing required field", cm.exception.message)

    def test_missing_type_column(self):
        csv_content = """child_id,start,end
1,2024-01-15 22:00:00,2024-01-16 06:00:00
"""
        csv_file = self.create_csv_file(csv_content)
        service = CSVImportService(user=self.user, child_id=self.child1.id)
        result = service.import_csv(csv_file)

        self.assertEqual(result["success_count"], 0)
        self.assertEqual(result["error_count"], 1)
        self.assertIn("type", result["errors"][0]["message"])

    def test_empty_type_value(self):
        csv_content = """type,child_id,start,end
,1,2024-01-15 22:00:00,2024-01-16 06:00:00
"""
        csv_file = self.create_csv_file(csv_content)
        service = CSVImportService(user=self.user)
        result = service.import_csv(csv_file)

        self.assertEqual(result["success_count"], 0)
        self.assertEqual(result["error_count"], 1)

    def test_model_validation_error_start_after_end(self):
        csv_content = """type,child_id,start,end
sleep,1,2024-01-16 06:00:00,2024-01-15 22:00:00
"""
        csv_file = self.create_csv_file(csv_content)
        service = CSVImportService(user=self.user, child_id=self.child1.id)
        result = service.import_csv(csv_file)

        self.assertEqual(result["success_count"], 0)
        self.assertEqual(result["error_count"], 1)
        self.assertEqual(result["errors"][0]["row"], 2)

    def test_mixed_success_and_error_rows(self):
        csv_content = """type,child_id,start,end,note
sleep,1,2024-01-15 22:00:00,2024-01-16 06:00:00,Good sleep
note,1,2024-01-15 22:00:00,,
sleep,1,2024-01-14 22:00:00,2024-01-15 06:00:00,Another good sleep
"""
        csv_file = self.create_csv_file(csv_content)
        service = CSVImportService(user=self.user, child_id=self.child1.id)
        result = service.import_csv(csv_file)

        self.assertEqual(result["success_count"], 2)
        self.assertEqual(result["error_count"], 1)
        self.assertEqual(result["errors"][0]["row"], 3)

    def test_different_children_data_not_mixed(self):
        csv_content = """type,child_id,start,end,time,wet,solid
sleep,{child1_id},2024-01-15 22:00:00,2024-01-16 06:00:00,,,
sleep,{child2_id},2024-01-15 22:30:00,2024-01-16 06:30:00,,,
feeding,{child1_id},2024-01-15 08:00:00,2024-01-15 08:15:00,,,
feeding,{child2_id},2024-01-15 09:00:00,2024-01-15 09:20:00,,,
diaper change,{child1_id},,,2024-01-15 09:00:00,1,0
diaper change,{child2_id},,,2024-01-15 10:00:00,1,1
""".format(
            child1_id=self.child1.id, child2_id=self.child2.id
        )
        csv_file = self.create_csv_file(csv_content)
        service = CSVImportService(user=self.user)
        result = service.import_csv(csv_file)

        self.assertEqual(result["success_count"], 6)
        self.assertEqual(result["error_count"], 0)

        self.assertEqual(models.Sleep.objects.filter(child=self.child1).count(), 1)
        self.assertEqual(models.Sleep.objects.filter(child=self.child2).count(), 1)
        self.assertEqual(models.Feeding.objects.filter(child=self.child1).count(), 1)
        self.assertEqual(models.Feeding.objects.filter(child=self.child2).count(), 1)
        self.assertEqual(models.DiaperChange.objects.filter(child=self.child1).count(), 1)
        self.assertEqual(models.DiaperChange.objects.filter(child=self.child2).count(), 1)

    def test_import_with_form_child_selection(self):
        csv_content = """type,start,end,note
sleep,2024-01-15 22:00:00,2024-01-16 06:00:00,Good sleep
note,2024-01-15 12:00:00,,Happy baby today
"""
        csv_file = self.create_csv_file(csv_content)
        service = CSVImportService(user=self.user, child_id=self.child1.id)
        result = service.import_csv(csv_file)

        self.assertEqual(result["success_count"], 2)
        self.assertEqual(result["error_count"], 0)

        sleep = models.Sleep.objects.first()
        note = models.Note.objects.first()
        self.assertEqual(sleep.child, self.child1)
        self.assertEqual(note.child, self.child1)

    def test_feeding_type_alias(self):
        csv_content = """type,child_id,start,end,feeding_type,method
feeding,{child1_id},2024-01-15 08:00:00,2024-01-15 08:15:00,formula,bottle
""".format(
            child1_id=self.child1.id
        )
        csv_file = self.create_csv_file(csv_content)
        service = CSVImportService(user=self.user)
        result = service.import_csv(csv_file)

        self.assertEqual(result["success_count"], 1)
        feeding = models.Feeding.objects.first()
        self.assertEqual(feeding.type, "formula")

    def test_empty_csv_error_count(self):
        csv_content = """type,start,end
"""
        csv_file = self.create_csv_file(csv_content)
        service = CSVImportService(user=self.user, child_id=self.child1.id)
        result = service.import_csv(csv_file)

        self.assertEqual(result["success_count"], 0)
        self.assertEqual(result["error_count"], 1)
        self.assertEqual(len(result["errors"]), 1)

    def test_file_seek_after_utf8_decode_failure(self):
        from io import BytesIO

        test_bytes = b'\xff\xfe\x00\x00'
        csv_file = BytesIO(test_bytes)
        service = CSVImportService(user=self.user, child_id=self.child1.id)
        result = service.import_csv(csv_file)

        self.assertEqual(result["error_count"], 1)
        self.assertIn("decode", result["errors"][0]["message"].lower())


class CSVImportViewTestCase(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.child = models.Child.objects.create(
            first_name="Test",
            last_name="Child",
            birth_date=datetime.date(2020, 1, 1),
        )

    def setUp(self):
        self.client = HttpClient()
        self.user = get_user_model().objects.create_user(
            username="testuser",
            password="testpass123",
            is_superuser=True,
        )
        self.client.login(username="testuser", password="testpass123")

    def test_import_page_accessible(self):
        response = self.client.get(reverse("core:csv-import"))
        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "core/csv_import.html")

    def test_import_csv_success(self):
        csv_content = """type,start,end,note
sleep,2024-01-15 22:00:00,2024-01-16 06:00:00,Good night sleep
feeding,2024-01-15 08:00:00,2024-01-15 08:15:00,Breakfast
"""
        csv_file = io.BytesIO(csv_content.encode("utf-8"))
        csv_file.name = "test_import.csv"

        response = self.client.post(
            reverse("core:csv-import"),
            {"csv_file": csv_file, "child": self.child.id},
            format="multipart",
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Successfully imported")
        self.assertEqual(models.Sleep.objects.count(), 1)
        self.assertEqual(models.Feeding.objects.count(), 1)

    def test_import_csv_with_errors(self):
        csv_content = """type,start,end,note
sleep,2024-01-15 22:00:00,2024-01-16 06:00:00,Good sleep
invalid_type,2024-01-15 12:00:00,,Test
sleep,invalid-date,2024-01-16 06:00:00,Bad date
"""
        csv_file = io.BytesIO(csv_content.encode("utf-8"))
        csv_file.name = "test_errors.csv"

        response = self.client.post(
            reverse("core:csv-import"),
            {"csv_file": csv_file, "child": self.child.id},
            format="multipart",
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Successfully imported 1")
        self.assertContains(response, "Failed to import 2")
        self.assertContains(response, "Row 3")
        self.assertContains(response, "Row 4")

    def test_import_invalid_file_type(self):
        invalid_file = io.BytesIO(b"This is not a CSV file")
        invalid_file.name = "test.txt"

        response = self.client.post(
            reverse("core:csv-import"),
            {"csv_file": invalid_file, "child": self.child.id},
            format="multipart",
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "File must be a CSV file")

    def test_import_empty_csv(self):
        csv_content = """type,start,end
"""
        csv_file = io.BytesIO(csv_content.encode("utf-8"))
        csv_file.name = "empty.csv"

        response = self.client.post(
            reverse("core:csv-import"),
            {"csv_file": csv_file, "child": self.child.id},
            format="multipart",
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "CSV file is empty")

    def test_unauthenticated_user_redirected(self):
        self.client.logout()
        response = self.client.get(reverse("core:csv-import"))
        self.assertEqual(response.status_code, 302)
        self.assertIn("/login", response.url)


class CSVImportIntegrationTestCase(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.child = models.Child.objects.create(
            first_name="Integration",
            last_name="Test",
            birth_date=datetime.date(2020, 1, 1),
        )

    def setUp(self):
        self.client = HttpClient()
        self.user = get_user_model().objects.create_user(
            username="integrationuser",
            password="testpass123",
            is_superuser=True,
        )
        self.client.login(username="integrationuser", password="testpass123")

    def test_import_all_record_types_via_endpoint(self):
        csv_content = """type,start,end,time,amount,feeding_type,method,wet,solid,note,milestone
sleep,2024-01-15 22:00:00,2024-01-16 06:00:00,,,,,,,,Good night
feeding,2024-01-15 08:00:00,2024-01-15 08:15:00,,120,formula,bottle,,,Breakfast
diaper change,,,2024-01-15 09:00:00,,,1,1,,
tummy time,2024-01-15 10:00:00,2024-01-15 10:05:00,,,,,,,Lifted head
note,,2024-01-15 11:00:00,,,,,,,Baby was happy today!
"""
        csv_file = io.BytesIO(csv_content.encode("utf-8"))
        csv_file.name = "integration_test.csv"

        response = self.client.post(
            reverse("core:csv-import"),
            {"csv_file": csv_file, "child": self.child.id},
            format="multipart",
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Successfully imported 5")
        self.assertContains(response, "Failed to import 0")

        self.assertEqual(models.Sleep.objects.count(), 1)
        self.assertEqual(models.Feeding.objects.count(), 1)
        self.assertEqual(models.DiaperChange.objects.count(), 1)
        self.assertEqual(models.TummyTime.objects.count(), 1)
        self.assertEqual(models.Note.objects.count(), 1)

        sleep = models.Sleep.objects.first()
        self.assertEqual(sleep.child, self.child)
        self.assertEqual(sleep.notes, "Good night")

        feeding = models.Feeding.objects.first()
        self.assertEqual(feeding.child, self.child)
        self.assertEqual(feeding.type, "formula")
        self.assertEqual(feeding.method, "bottle")
        self.assertEqual(feeding.amount, 120)

        diaper = models.DiaperChange.objects.first()
        self.assertEqual(diaper.child, self.child)
        self.assertTrue(diaper.wet)
        self.assertTrue(diaper.solid)

        tummy = models.TummyTime.objects.first()
        self.assertEqual(tummy.child, self.child)
        self.assertEqual(tummy.milestone, "Lifted head")

        note = models.Note.objects.first()
        self.assertEqual(note.child, self.child)
        self.assertEqual(note.note, "Baby was happy today!")

    def test_import_with_mixed_success_and_errors_shows_row_numbers(self):
        csv_content = """type,start,end,note
sleep,2024-01-15 22:00:00,2024-01-16 06:00:00,Row 2 success
invalid_type,2024-01-15 12:00:00,,Row 3 error - invalid type
sleep,invalid-date,2024-01-16 06:00:00,Row 4 error - invalid date
note,2024-01-15 14:00:00,,Row 5 success with note
"""
        csv_file = io.BytesIO(csv_content.encode("utf-8"))
        csv_file.name = "error_test.csv"

        response = self.client.post(
            reverse("core:csv-import"),
            {"csv_file": csv_file, "child": self.child.id},
            format="multipart",
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Successfully imported 2")
        self.assertContains(response, "Failed to import 2")

        self.assertContains(response, "Row 3")
        self.assertContains(response, "Row 4")

        self.assertContains(response, "Unsupported record type")
        self.assertContains(response, "Invalid")

        self.assertEqual(models.Sleep.objects.count(), 1)
        self.assertEqual(models.Note.objects.count(), 1)
