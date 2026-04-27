# -*- coding: utf-8 -*-
import io
import csv
import datetime
from unittest.mock import MagicMock, call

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
        output = io.StringIO()
        writer = csv.DictWriter(output, fieldnames=["child_id", "start", "end"])
        writer.writeheader()
        writer.writerow({"child_id": str(self.child1.id), "start": "2024-01-15 22:00:00", "end": "2024-01-16 06:00:00"})
        csv_content = output.getvalue()

        csv_file = io.BytesIO(csv_content.encode("utf-8"))
        service = CSVImportService(user=self.user, child_id=self.child1.id)
        result = service.import_csv(csv_file)

        self.assertEqual(result["success_count"], 0)
        self.assertEqual(result["error_count"], 1)
        self.assertIn("type", result["errors"][0]["message"])

    def test_empty_type_value(self):
        output = io.StringIO()
        writer = csv.DictWriter(output, fieldnames=["type", "child_id", "start", "end"])
        writer.writeheader()
        writer.writerow({"type": "", "child_id": str(self.child1.id), "start": "2024-01-15 22:00:00", "end": "2024-01-16 06:00:00"})
        csv_content = output.getvalue()

        csv_file = io.BytesIO(csv_content.encode("utf-8"))
        service = CSVImportService(user=self.user)
        result = service.import_csv(csv_file)

        self.assertEqual(result["success_count"], 0)
        self.assertEqual(result["error_count"], 1)

    def test_model_validation_error_start_after_end(self):
        output = io.StringIO()
        writer = csv.DictWriter(output, fieldnames=["type", "child_id", "start", "end"])
        writer.writeheader()
        writer.writerow({"type": "sleep", "child_id": str(self.child1.id), "start": "2024-01-16 06:00:00", "end": "2024-01-15 22:00:00"})
        csv_content = output.getvalue()

        csv_file = io.BytesIO(csv_content.encode("utf-8"))
        service = CSVImportService(user=self.user, child_id=self.child1.id)
        result = service.import_csv(csv_file)

        self.assertEqual(result["success_count"], 0)
        self.assertEqual(result["error_count"], 1)
        self.assertEqual(result["errors"][0]["row"], 2)

    def test_mixed_success_and_error_rows(self):
        output = io.StringIO()
        writer = csv.DictWriter(output, fieldnames=["type", "child_id", "start", "end", "note"])
        writer.writeheader()
        writer.writerow({"type": "sleep", "child_id": str(self.child1.id), "start": "2024-01-15 22:00:00", "end": "2024-01-16 06:00:00", "note": "Good sleep"})
        writer.writerow({"type": "note", "child_id": str(self.child1.id), "start": "2024-01-15 22:00:00", "end": "", "note": ""})
        writer.writerow({"type": "sleep", "child_id": str(self.child1.id), "start": "2024-01-14 22:00:00", "end": "2024-01-15 06:00:00", "note": "Another good sleep"})
        csv_content = output.getvalue()

        csv_file = io.BytesIO(csv_content.encode("utf-8"))
        service = CSVImportService(user=self.user, child_id=self.child1.id)
        result = service.import_csv(csv_file)

        self.assertEqual(result["success_count"], 2)
        self.assertEqual(result["error_count"], 1)
        self.assertEqual(result["errors"][0]["row"], 3)

    def test_different_children_data_not_mixed(self):
        output = io.StringIO()
        fieldnames = ["type", "child_id", "start", "end", "time", "wet", "solid"]
        writer = csv.DictWriter(output, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerow({"type": "sleep", "child_id": str(self.child1.id), "start": "2024-01-15 22:00:00", "end": "2024-01-16 06:00:00"})
        writer.writerow({"type": "sleep", "child_id": str(self.child2.id), "start": "2024-01-15 22:30:00", "end": "2024-01-16 06:30:00"})
        writer.writerow({"type": "feeding", "child_id": str(self.child1.id), "start": "2024-01-15 08:00:00", "end": "2024-01-15 08:15:00"})
        writer.writerow({"type": "feeding", "child_id": str(self.child2.id), "start": "2024-01-15 09:00:00", "end": "2024-01-15 09:20:00"})
        writer.writerow({"type": "diaper change", "child_id": str(self.child1.id), "time": "2024-01-15 09:00:00", "wet": "1", "solid": "0"})
        writer.writerow({"type": "diaper change", "child_id": str(self.child2.id), "time": "2024-01-15 10:00:00", "wet": "1", "solid": "1"})
        csv_content = output.getvalue()

        csv_file = io.BytesIO(csv_content.encode("utf-8"))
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
        output = io.StringIO()
        fieldnames = ["type", "start", "end", "note"]
        writer = csv.DictWriter(output, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerow({"type": "sleep", "start": "2024-01-15 22:00:00", "end": "2024-01-16 06:00:00", "note": "Good sleep"})
        writer.writerow({"type": "note", "start": "", "end": "", "note": "Happy baby today"})
        csv_content = output.getvalue()

        csv_file = io.BytesIO(csv_content.encode("utf-8"))
        service = CSVImportService(user=self.user, child_id=self.child1.id)
        result = service.import_csv(csv_file)

        self.assertEqual(result["success_count"], 2)
        self.assertEqual(result["error_count"], 0)

        sleep = models.Sleep.objects.first()
        note = models.Note.objects.first()
        self.assertEqual(sleep.child, self.child1)
        self.assertEqual(note.child, self.child1)

    def test_feeding_type_alias(self):
        output = io.StringIO()
        fieldnames = ["type", "child_id", "start", "end", "feeding_type", "method"]
        writer = csv.DictWriter(output, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerow({"type": "feeding", "child_id": str(self.child1.id), "start": "2024-01-15 08:00:00", "end": "2024-01-15 08:15:00", "feeding_type": "formula", "method": "bottle"})
        csv_content = output.getvalue()

        csv_file = io.BytesIO(csv_content.encode("utf-8"))
        service = CSVImportService(user=self.user)
        result = service.import_csv(csv_file)

        self.assertEqual(result["success_count"], 1)
        feeding = models.Feeding.objects.first()
        self.assertEqual(feeding.type, "formula")

    def test_empty_csv_error_count(self):
        output = io.StringIO()
        fieldnames = ["type", "start", "end"]
        writer = csv.DictWriter(output, fieldnames=fieldnames)
        writer.writeheader()
        csv_content = output.getvalue()

        csv_file = io.BytesIO(csv_content.encode("utf-8"))
        service = CSVImportService(user=self.user, child_id=self.child1.id)
        result = service.import_csv(csv_file)

        self.assertEqual(result["success_count"], 0)
        self.assertEqual(result["error_count"], 1)
        self.assertEqual(len(result["errors"]), 1)

    def test_file_seek_called_after_utf8_decode_failure(self):
        mock_file = MagicMock()
        utf8_invalid_bytes = b'\xff\xfe'
        mock_file.read.return_value = utf8_invalid_bytes
        mock_file.seek.return_value = None

        service = CSVImportService(user=self.user, child_id=self.child1.id)

        try:
            service._read_csv_file(mock_file)
        except ImportError:
            pass

        self.assertIn(call.seek(0), mock_file.method_calls)

    def test_latin1_fallback_decodes_valid_data(self):
        output = io.StringIO()
        fieldnames = ["type", "start", "end", "note"]
        writer = csv.DictWriter(output, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerow({"type": "sleep", "start": "2024-01-15 22:00:00", "end": "2024-01-16 06:00:00", "note": "Good sleep"})
        csv_content = output.getvalue()

        latin1_bytes = csv_content.encode("latin-1")
        csv_file = io.BytesIO(latin1_bytes)

        mock_csv_file = MagicMock(spec=io.BytesIO)
        call_count = [0]

        def mock_read():
            call_count[0] += 1
            if call_count[0] == 1:
                raise UnicodeDecodeError("utf-8", latin1_bytes, 0, 1, "invalid start byte")
            return latin1_bytes

        mock_csv_file.read.side_effect = mock_read
        mock_csv_file.seek.return_value = None

        service = CSVImportService(user=self.user, child_id=self.child1.id)
        result = service._read_csv_file(mock_csv_file)

        self.assertEqual(result, csv_content)
        mock_csv_file.seek.assert_called_once_with(0)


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
        output = io.StringIO()
        fieldnames = ["type", "start", "end", "note"]
        writer = csv.DictWriter(output, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerow({"type": "sleep", "start": "2024-01-15 22:00:00", "end": "2024-01-16 06:00:00", "note": "Good night sleep"})
        writer.writerow({"type": "feeding", "start": "2024-01-15 08:00:00", "end": "2024-01-15 08:15:00", "note": "Breakfast"})
        csv_content = output.getvalue()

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
        output = io.StringIO()
        fieldnames = ["type", "start", "end", "note"]
        writer = csv.DictWriter(output, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerow({"type": "sleep", "start": "2024-01-15 22:00:00", "end": "2024-01-16 06:00:00", "note": "Good sleep"})
        writer.writerow({"type": "invalid_type", "start": "2024-01-15 12:00:00", "end": "", "note": "Test"})
        writer.writerow({"type": "sleep", "start": "invalid-date", "end": "2024-01-16 06:00:00", "note": "Bad date"})
        csv_content = output.getvalue()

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
        output = io.StringIO()
        fieldnames = ["type", "start", "end"]
        writer = csv.DictWriter(output, fieldnames=fieldnames)
        writer.writeheader()
        csv_content = output.getvalue()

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
        fieldnames = ["type", "start", "end", "time", "amount", "feeding_type", "method", "wet", "solid", "note", "milestone"]
        output = io.StringIO()
        writer = csv.DictWriter(output, fieldnames=fieldnames)
        writer.writeheader()

        writer.writerow({
            "type": "sleep",
            "start": "2024-01-15 22:00:00",
            "end": "2024-01-16 06:00:00",
            "time": "",
            "amount": "",
            "feeding_type": "",
            "method": "",
            "wet": "",
            "solid": "",
            "note": "Good night",
            "milestone": "",
        })

        writer.writerow({
            "type": "feeding",
            "start": "2024-01-15 08:00:00",
            "end": "2024-01-15 08:15:00",
            "time": "",
            "amount": "120",
            "feeding_type": "formula",
            "method": "bottle",
            "wet": "",
            "solid": "",
            "note": "Breakfast",
            "milestone": "",
        })

        writer.writerow({
            "type": "diaper change",
            "start": "",
            "end": "",
            "time": "2024-01-15 09:00:00",
            "amount": "",
            "feeding_type": "",
            "method": "",
            "wet": "1",
            "solid": "1",
            "note": "",
            "milestone": "",
        })

        writer.writerow({
            "type": "tummy time",
            "start": "2024-01-15 10:00:00",
            "end": "2024-01-15 10:05:00",
            "time": "",
            "amount": "",
            "feeding_type": "",
            "method": "",
            "wet": "",
            "solid": "",
            "note": "",
            "milestone": "Lifted head",
        })

        writer.writerow({
            "type": "note",
            "start": "",
            "end": "",
            "time": "2024-01-15 11:00:00",
            "amount": "",
            "feeding_type": "",
            "method": "",
            "wet": "",
            "solid": "",
            "note": "Baby was happy today!",
            "milestone": "",
        })

        csv_content = output.getvalue()
        csv_file = io.BytesIO(csv_content.encode("utf-8"))
        csv_file.name = "integration_test.csv"

        response = self.client.post(
            reverse("core:csv-import"),
            {"csv_file": csv_file, "child": self.child.id},
            format="multipart",
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Successfully imported")
        self.assertContains(response, "Failed to import")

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
        fieldnames = ["type", "start", "end", "note"]
        output = io.StringIO()
        writer = csv.DictWriter(output, fieldnames=fieldnames)
        writer.writeheader()

        writer.writerow({
            "type": "sleep",
            "start": "2024-01-15 22:00:00",
            "end": "2024-01-16 06:00:00",
            "note": "Row 2 success",
        })

        writer.writerow({
            "type": "invalid_type",
            "start": "2024-01-15 12:00:00",
            "end": "",
            "note": "Row 3 error - invalid type",
        })

        writer.writerow({
            "type": "sleep",
            "start": "invalid-date",
            "end": "2024-01-16 06:00:00",
            "note": "Row 4 error - invalid date",
        })

        writer.writerow({
            "type": "note",
            "start": "",
            "end": "",
            "note": "Row 5 success with note",
        })

        csv_content = output.getvalue()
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
