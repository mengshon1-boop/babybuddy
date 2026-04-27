# -*- coding: utf-8 -*-
import csv
import io
from datetime import datetime
from typing import Dict, List, Any

from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone

from core import models


RECORD_TYPES = {
    "sleep": models.Sleep,
    "feeding": models.Feeding,
    "diaper change": models.DiaperChange,
    "tummy time": models.TummyTime,
    "note": models.Note,
}

DATETIME_FORMATS = [
    "%Y-%m-%d %H:%M:%S",
    "%Y-%m-%d %H:%M",
    "%Y/%m/%d %H:%M:%S",
    "%Y/%m/%d %H:%M",
    "%m/%d/%Y %H:%M:%S",
    "%m/%d/%Y %H:%M",
]


class ImportError(Exception):
    def __init__(self, row_number: int, message: str):
        self.row_number = row_number
        self.message = message
        super().__init__(f"Row {row_number}: {message}")


class CSVImportService:
    def __init__(self, user, child_id: int = None):
        self.user = user
        self.child_id = child_id
        self.success_count = 0
        self.errors: List[Dict[str, Any]] = []

    def parse_datetime(self, value: str, row_number: int, field_name: str) -> datetime:
        if not value:
            return None

        value = value.strip()
        for fmt in DATETIME_FORMATS:
            try:
                dt = datetime.strptime(value, fmt)
                return timezone.make_aware(dt)
            except ValueError:
                continue

        raise ImportError(
            row_number,
            f"Invalid {field_name} format: '{value}'. Expected format: YYYY-MM-DD HH:MM:SS",
        )

    def parse_bool(self, value: str, row_number: int, field_name: str) -> bool:
        if value is None or value == "":
            return False
        value = str(value).strip().lower()
        if value in ("1", "true", "yes", "on"):
            return True
        if value in ("0", "false", "no", "off"):
            return False
        raise ImportError(
            row_number,
            f"Invalid {field_name} value: '{value}'. Expected: 1/0, true/false, yes/no",
        )

    def parse_float(self, value: str, row_number: int, field_name: str) -> float:
        if value is None or value == "":
            return None
        try:
            return float(value)
        except ValueError:
            raise ImportError(
                row_number,
                f"Invalid {field_name} value: '{value}'. Expected a number.",
            )

    def get_child(self, child_id_value: str, row_number: int) -> models.Child:
        if self.child_id:
            try:
                return models.Child.objects.get(id=self.child_id)
            except models.Child.DoesNotExist:
                raise ImportError(
                    row_number,
                    f"Selected child with ID {self.child_id} not found.",
                )

        if not child_id_value:
            raise ImportError(
                row_number,
                "child_id is required when no child is selected in the form.",
            )

        try:
            child_id = int(child_id_value)
            return models.Child.objects.get(id=child_id)
        except ValueError:
            raise ImportError(
                row_number,
                f"Invalid child_id: '{child_id_value}'. Must be a number.",
            )
        except models.Child.DoesNotExist:
            raise ImportError(
                row_number,
                f"Child with ID {child_id_value} not found.",
            )

    def validate_required_fields(
        self, row: Dict, row_number: int, required_fields: List[str]
    ):
        for field in required_fields:
            if field not in row or not row.get(field):
                raise ImportError(
                    row_number,
                    f"Missing required field: '{field}'",
                )

    def create_sleep(
        self, row: Dict, row_number: int, child: models.Child
    ) -> models.Sleep:
        self.validate_required_fields(row, row_number, ["start", "end"])

        start = self.parse_datetime(row.get("start"), row_number, "start")
        end = self.parse_datetime(row.get("end"), row_number, "end")

        instance = models.Sleep(
            child=child,
            start=start,
            end=end,
        )

        if "nap" in row:
            instance.nap = self.parse_bool(row.get("nap"), row_number, "nap")
        if "note" in row and row.get("note"):
            instance.notes = row.get("note")
        elif "notes" in row and row.get("notes"):
            instance.notes = row.get("notes")

        return instance

    def create_feeding(
        self, row: Dict, row_number: int, child: models.Child
    ) -> models.Feeding:
        self.validate_required_fields(row, row_number, ["start", "end"])

        start = self.parse_datetime(row.get("start"), row_number, "start")
        end = self.parse_datetime(row.get("end"), row_number, "end")

        feeding_type = row.get("feeding_type") or row.get("type", "breast milk")
        if feeding_type in RECORD_TYPES:
            feeding_type = row.get("feeding_type", "breast milk")

        method = row.get("method", "bottle")

        valid_types = [choice[0] for choice in models.Feeding._meta.get_field("type").choices]
        if feeding_type not in valid_types:
            raise ImportError(
                row_number,
                f"Invalid feeding type: '{feeding_type}'. Valid types: {', '.join(valid_types)}",
            )

        valid_methods = [choice[0] for choice in models.Feeding._meta.get_field("method").choices]
        if method not in valid_methods:
            raise ImportError(
                row_number,
                f"Invalid feeding method: '{method}'. Valid methods: {', '.join(valid_methods)}",
            )

        instance = models.Feeding(
            child=child,
            start=start,
            end=end,
            type=feeding_type,
            method=method,
        )

        amount = self.parse_float(row.get("amount"), row_number, "amount")
        if amount is not None:
            instance.amount = amount

        if "note" in row and row.get("note"):
            instance.notes = row.get("note")
        elif "notes" in row and row.get("notes"):
            instance.notes = row.get("notes")

        return instance

    def create_diaper_change(
        self, row: Dict, row_number: int, child: models.Child
    ) -> models.DiaperChange:
        self.validate_required_fields(row, row_number, ["time"])

        time = self.parse_datetime(row.get("time"), row_number, "time")

        instance = models.DiaperChange(
            child=child,
            time=time,
        )

        if "wet" in row:
            instance.wet = self.parse_bool(row.get("wet"), row_number, "wet")
        if "solid" in row:
            instance.solid = self.parse_bool(row.get("solid"), row_number, "solid")

        if "color" in row and row.get("color"):
            color = row.get("color").lower()
            valid_colors = [choice[0] for choice in models.DiaperChange._meta.get_field("color").choices]
            if color and color not in valid_colors:
                raise ImportError(
                    row_number,
                    f"Invalid color: '{color}'. Valid colors: {', '.join(valid_colors)}",
                )
            instance.color = color

        amount = self.parse_float(row.get("amount"), row_number, "amount")
        if amount is not None:
            instance.amount = amount

        if "note" in row and row.get("note"):
            instance.notes = row.get("note")
        elif "notes" in row and row.get("notes"):
            instance.notes = row.get("notes")

        return instance

    def create_tummy_time(
        self, row: Dict, row_number: int, child: models.Child
    ) -> models.TummyTime:
        self.validate_required_fields(row, row_number, ["start", "end"])

        start = self.parse_datetime(row.get("start"), row_number, "start")
        end = self.parse_datetime(row.get("end"), row_number, "end")

        instance = models.TummyTime(
            child=child,
            start=start,
            end=end,
        )

        if "milestone" in row and row.get("milestone"):
            instance.milestone = row.get("milestone")

        return instance

    def create_note(
        self, row: Dict, row_number: int, child: models.Child
    ) -> models.Note:
        self.validate_required_fields(row, row_number, ["note"])

        note_text = row.get("note")
        time = self.parse_datetime(row.get("time"), row_number, "time") or timezone.now()

        instance = models.Note(
            child=child,
            note=note_text,
            time=time,
        )

        return instance

    def create_record(
        self, row: Dict, row_number: int, record_type: str, child: models.Child
    ):
        creators = {
            "sleep": self.create_sleep,
            "feeding": self.create_feeding,
            "diaper change": self.create_diaper_change,
            "tummy time": self.create_tummy_time,
            "note": self.create_note,
        }

        if record_type not in creators:
            raise ImportError(
                row_number,
                f"Unsupported record type: '{record_type}'. Supported types: {', '.join(RECORD_TYPES.keys())}",
            )

        return creators[record_type](row, row_number, child)

    def _read_csv_file(self, csv_file) -> str:
        try:
            file_content = csv_file.read().decode("utf-8-sig")
            return file_content
        except UnicodeDecodeError:
            csv_file.seek(0)
            try:
                file_content = csv_file.read().decode("latin-1")
                return file_content
            except UnicodeDecodeError:
                raise ImportError(
                    0,
                    "Unable to decode CSV file. Please ensure the file is UTF-8 or Latin-1 encoded.",
                )

    @transaction.atomic
    def import_csv(self, csv_file) -> Dict[str, Any]:
        self.success_count = 0
        self.errors = []

        try:
            file_content = self._read_csv_file(csv_file)
        except ImportError as e:
            self.errors.append({"row": e.row_number, "message": e.message})
            return {
                "success_count": 0,
                "error_count": 1,
                "errors": self.errors,
            }

        reader = csv.DictReader(io.StringIO(file_content))
        rows = list(reader)

        if not rows:
            self.errors.append({"row": 0, "message": "CSV file is empty or has no data rows."})
            return {
                "success_count": 0,
                "error_count": 1,
                "errors": self.errors,
            }

        for idx, row in enumerate(rows, start=2):
            try:
                row = {k.strip(): v for k, v in row.items()}

                if "type" not in row:
                    raise ImportError(
                        idx,
                        "Missing required column: 'type'. This column is required to identify the record type.",
                    )

                record_type = row.get("type", "").strip().lower()
                if not record_type:
                    raise ImportError(idx, "Record type cannot be empty.")

                child = self.get_child(row.get("child_id"), idx)

                instance = self.create_record(row, idx, record_type, child)

                try:
                    instance.full_clean()
                except ValidationError as e:
                    error_messages = []
                    for field, errors in e.message_dict.items():
                        error_messages.extend(errors)
                    raise ImportError(idx, "; ".join(error_messages))

                instance.save()
                self.success_count += 1

            except ImportError as e:
                self.errors.append({"row": e.row_number, "message": e.message})
            except Exception as e:
                self.errors.append({"row": idx, "message": str(e)})

        return {
            "success_count": self.success_count,
            "error_count": len(self.errors),
            "errors": self.errors,
        }
