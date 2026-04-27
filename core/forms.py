# -*- coding: utf-8 -*-
import csv
import io
from datetime import datetime
from typing import Dict, List, Tuple, Any

from django import forms
from django.core.exceptions import ValidationError
from django.db import transaction
from django.forms import widgets
from django.conf import settings
from django.utils import timezone
from django.utils.translation import gettext_lazy as _

from taggit.forms import TagField

from babybuddy.widgets import DateInput, DateTimeInput, TimeInput
from core import models
from core.models import Timer
from core.widgets import TagsEditor, ChildRadioSelect, PillRadioSelect


def set_initial_values(kwargs, form_type):
    """
    Sets initial value for add forms based on provided kwargs.

    :param kwargs: Keyword arguments.
    :param form_type: Class of the type of form being initialized.
    :return: Keyword arguments with updated "initial" values.
    """

    # Never update initial values for existing instance (e.g. edit operation).
    if kwargs.get("instance", None):
        return kwargs

    # Add the "initial" kwarg if it does not already exist.
    if not kwargs.get("initial"):
        kwargs.update(initial={})

    # Set Child based on `child` kwarg or single Chile database.
    child_slug = kwargs.get("child", None)
    if child_slug:
        kwargs["initial"].update(
            {
                "child": models.Child.objects.filter(slug=child_slug).first(),
            }
        )
    elif models.Child.count() == 1:
        kwargs["initial"].update({"child": models.Child.objects.first()})

    # Set start and end time based on Timer from `timer` kwarg.
    timer_id = kwargs.get("timer", None)
    if timer_id:
        try:
            timer = models.Timer.objects.get(id=timer_id)
            kwargs["initial"].update(
                {"timer": timer, "start": timer.start, "end": timezone.now()}
            )
        except Timer.DoesNotExist:
            pass

    # Set type and method values for Feeding instance based on last feed.
    if form_type == FeedingForm and "child" in kwargs["initial"]:
        last_feeding = (
            models.Feeding.objects.filter(child=kwargs["initial"]["child"])
            .order_by("end")
            .last()
        )
        if last_feeding:
            last_method = last_feeding.method
            last_feed_args = {"type": last_feeding.type}
            if last_method not in ["left breast", "right breast"]:
                last_feed_args["method"] = last_method
            kwargs["initial"].update(last_feed_args)

    # Set default "nap" value for Sleep instances.
    if form_type == SleepForm and "nap" not in kwargs["initial"]:
        try:
            start = timezone.localtime(kwargs["initial"]["start"]).time()
        except KeyError:
            start = timezone.localtime().time()
        nap = (
            models.Sleep.settings.nap_start_min
            <= start
            <= models.Sleep.settings.nap_start_max
        )
        kwargs["initial"].update({"nap": nap})

    # Remove custom kwargs, so they do not interfere with `super` calls.
    for key in ["child", "timer"]:
        try:
            kwargs.pop(key)
        except KeyError:
            pass

    return kwargs


class CoreModelForm(forms.ModelForm):
    def __init__(self, *args, **kwargs):
        # Set `timer_id` so the Timer can be stopped in the `save` method.
        self.timer_id = kwargs.get("timer", None)
        kwargs = set_initial_values(kwargs, type(self))
        super(CoreModelForm, self).__init__(*args, **kwargs)

    def save(self, commit=True):
        # If `timer_id` is present, stop the Timer.
        instance = super(CoreModelForm, self).save(commit=False)
        if self.timer_id:
            timer = models.Timer.objects.get(id=self.timer_id)
            timer.stop()
        if commit:
            instance.save()
            self.save_m2m()
        return instance

    @property
    def hydrated_fielsets(self):
        # for some reason self.fields returns defintions and not bound fields
        # so until i figure out a better way we can just create a dict here
        # https://github.com/django/django/blob/main/django/forms/forms.py#L52

        bound_field_dict = {}
        for field in self:
            bound_field_dict[field.name] = field

        hydrated_fieldsets = []

        for fieldset in self.fieldsets:
            hyrdrated_fieldset = {
                "layout": fieldset.get("layout", "default"),
                "layout_attrs": fieldset.get("layout_attrs", {}),
                "fields": [],
            }
            for field_name in fieldset["fields"]:
                hyrdrated_fieldset["fields"].append(bound_field_dict[field_name])

            hydrated_fieldsets.append(hyrdrated_fieldset)

        return hydrated_fieldsets


class TaggableModelForm(forms.ModelForm):
    tags = TagField(
        label=_("Tags"),
        widget=TagsEditor,
        required=False,
        strip=True,
        help_text=_(
            "Click on the tags to add (+) or remove (-) tags or use the text editor to create new tags."
        ),
    )


class BMIForm(CoreModelForm, TaggableModelForm):
    fieldsets = [
        {
            "fields": ["child", "bmi", "date"],
            "layout": "required",
        },
        {"fields": ["notes", "tags"], "layout": "advanced"},
    ]

    class Meta:
        model = models.BMI
        fields = ["child", "bmi", "date", "notes", "tags"]
        widgets = {
            "child": ChildRadioSelect,
            "date": DateInput(),
            "notes": forms.Textarea(attrs={"rows": 5}),
        }


class BottleFeedingForm(CoreModelForm, TaggableModelForm):
    fieldsets = [
        {"fields": ["child", "type", "start", "amount"], "layout": "required"},
        {"fields": ["notes", "tags"], "layout": "advanced"},
    ]

    def clean(self):
        cleaned_data = super().clean()
        if "start" in cleaned_data:
            self.instance.end = cleaned_data["start"]
        return cleaned_data

    def save(self, commit=True):
        instance = super(BottleFeedingForm, self).save(commit=False)
        instance.method = "bottle"
        instance.end = instance.start
        if commit:
            instance.save()
            self.save_m2m()
        return instance

    class Meta:
        model = models.Feeding
        fields = ["child", "start", "type", "amount", "notes", "tags"]
        widgets = {
            "child": ChildRadioSelect,
            "start": DateTimeInput(),
            "type": PillRadioSelect(),
            "notes": forms.Textarea(attrs={"rows": 5}),
        }


class ChildForm(forms.ModelForm):
    class Meta:
        model = models.Child
        fields = ["first_name", "last_name", "birth_date", "birth_time"]
        if settings.BABY_BUDDY["ALLOW_UPLOADS"]:
            fields.append("picture")
        widgets = {
            "birth_date": DateInput(),
            "birth_time": TimeInput(),
        }


class ChildDeleteForm(forms.ModelForm):
    confirm_name = forms.CharField(max_length=511)

    class Meta:
        model = models.Child
        fields = []

    def clean_confirm_name(self):
        confirm_name = self.cleaned_data["confirm_name"]
        if confirm_name != str(self.instance):
            raise forms.ValidationError(
                _("Name does not match child name."), code="confirm_mismatch"
            )
        return confirm_name

    def save(self, commit=True):
        instance = self.instance
        self.instance.delete()
        return instance


class DiaperChangeForm(CoreModelForm, TaggableModelForm):
    fieldsets = [
        {"fields": ["child", "time"], "layout": "required"},
        {
            "fields": ["wet", "solid"],
            "layout": "choices",
            "layout_attrs": {"label": "Contents"},
        },
        {"fields": ["color", "amount"]},
        {"layout": "advanced", "fields": ["notes", "tags"]},
    ]

    class Meta:
        model = models.DiaperChange
        fields = ["child", "time", "wet", "solid", "color", "amount", "notes", "tags"]
        widgets = {
            "child": ChildRadioSelect(),
            "color": PillRadioSelect(),
            "time": DateTimeInput(),
            "notes": forms.Textarea(attrs={"rows": 5}),
        }


class FeedingForm(CoreModelForm, TaggableModelForm):
    fieldsets = [
        {"fields": ["child", "start", "end", "type", "method"], "layout": "required"},
        {"fields": ["amount"]},
        {"fields": ["notes", "tags"], "layout": "advanced"},
    ]

    class Meta:
        model = models.Feeding
        fields = ["child", "start", "end", "type", "method", "amount", "notes", "tags"]
        widgets = {
            "child": ChildRadioSelect,
            "start": DateTimeInput(),
            "end": DateTimeInput(),
            "type": PillRadioSelect(),
            "method": PillRadioSelect(),
            "notes": forms.Textarea(attrs={"rows": 5}),
        }


class HeadCircumferenceForm(CoreModelForm, TaggableModelForm):
    fieldsets = [
        {
            "fields": ["child", "head_circumference", "date"],
            "layout": "required",
        },
        {"fields": ["notes", "tags"], "layout": "advanced"},
    ]

    class Meta:
        model = models.HeadCircumference
        fields = ["child", "head_circumference", "date", "notes", "tags"]
        widgets = {
            "child": ChildRadioSelect,
            "date": DateInput(),
            "notes": forms.Textarea(attrs={"rows": 5}),
        }


class HeightForm(CoreModelForm, TaggableModelForm):
    fieldsets = [
        {
            "fields": ["child", "height", "date"],
            "layout": "required",
        },
        {"fields": ["notes", "tags"], "layout": "advanced"},
    ]

    class Meta:
        model = models.Height
        fields = ["child", "height", "date", "notes", "tags"]
        widgets = {
            "child": ChildRadioSelect,
            "date": DateInput(),
            "notes": forms.Textarea(attrs={"rows": 5}),
        }


class PumpingForm(CoreModelForm, TaggableModelForm):
    fieldsets = [
        {"fields": ["child", "start", "end"], "layout": "required"},
        {"fields": ["amount"]},
        {"fields": ["notes", "tags"], "layout": "advanced"},
    ]

    class Meta:
        model = models.Pumping
        fields = ["child", "start", "end", "amount", "notes", "tags"]
        widgets = {
            "child": ChildRadioSelect,
            "start": DateTimeInput(),
            "end": DateTimeInput(),
            "notes": forms.Textarea(attrs={"rows": 5}),
        }


class NoteForm(CoreModelForm, TaggableModelForm):
    class Meta:
        model = models.Note
        fields = ["child", "note", "time", "tags"]
        if settings.BABY_BUDDY["ALLOW_UPLOADS"]:
            fields.insert(2, "image")
        widgets = {
            "child": ChildRadioSelect,
            "time": DateTimeInput(),
        }


class SleepForm(CoreModelForm, TaggableModelForm):
    fieldsets = [
        {
            "fields": ["child", "start", "end", "nap"],
            "layout": "required",
        },
        {"fields": ["notes", "tags"], "layout": "advanced"},
    ]

    class Meta:
        model = models.Sleep
        fields = ["child", "start", "end", "nap", "notes", "tags"]
        widgets = {
            "child": ChildRadioSelect,
            "start": DateTimeInput(),
            "end": DateTimeInput(),
            "notes": forms.Textarea(attrs={"rows": 5}),
        }


class TagAdminForm(CoreModelForm):
    fieldsets = [
        {
            "fields": ["name", "color"],
            "layout": "required",
        }
    ]

    class Meta:
        model = models.Tag
        fields = ["name", "color"]
        readonly_fields = ["slug"]
        widgets = {
            "color": widgets.TextInput(
                attrs={"type": "color", "class": "form-control-color"}
            )
        }


class TemperatureForm(CoreModelForm, TaggableModelForm):
    fieldsets = [
        {
            "fields": ["child", "temperature", "time"],
            "layout": "required",
        },
        {"fields": ["notes", "tags"], "layout": "advanced"},
    ]

    class Meta:
        model = models.Temperature
        fields = ["child", "temperature", "time", "notes", "tags"]
        widgets = {
            "child": ChildRadioSelect,
            "time": DateTimeInput(),
            "notes": forms.Textarea(attrs={"rows": 5}),
        }


class TimerForm(CoreModelForm):
    class Meta:
        model = models.Timer
        fields = ["child", "name", "start"]
        widgets = {
            "child": ChildRadioSelect,
            "start": DateTimeInput(),
        }

    def __init__(self, *args, **kwargs):
        self.user = kwargs.pop("user")
        super(TimerForm, self).__init__(*args, **kwargs)

    def save(self, commit=True):
        instance = super(TimerForm, self).save(commit=False)
        instance.user = self.user
        instance.save()
        return instance


class TummyTimeForm(CoreModelForm, TaggableModelForm):
    fieldsets = [
        {"fields": ["child", "start", "end"], "layout": "required"},
        {"fields": ["milestone"]},
        {"fields": ["tags"], "layout": "advanced"},
    ]

    class Meta:
        model = models.TummyTime
        fields = ["child", "start", "end", "milestone", "tags"]
        widgets = {
            "child": ChildRadioSelect,
            "start": DateTimeInput(),
            "end": DateTimeInput(),
        }


class WeightForm(CoreModelForm, TaggableModelForm):
    fieldsets = [
        {
            "fields": ["child", "weight", "date"],
            "layout": "required",
        },
        {"fields": ["notes", "tags"], "layout": "advanced"},
    ]

    class Meta:
        model = models.Weight
        fields = ["child", "weight", "date", "notes", "tags"]
        widgets = {
            "child": ChildRadioSelect,
            "date": DateInput(),
            "notes": forms.Textarea(attrs={"rows": 5}),
        }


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

    @transaction.atomic
    def import_csv(self, csv_file) -> Dict[str, Any]:
        self.success_count = 0
        self.errors = []

        try:
            file_content = csv_file.read().decode("utf-8-sig")
        except UnicodeDecodeError:
            file_content = csv_file.read().decode("latin-1")

        reader = csv.DictReader(io.StringIO(file_content))
        rows = list(reader)

        if not rows:
            return {
                "success_count": 0,
                "error_count": 0,
                "errors": [{"row": 0, "message": "CSV file is empty or has no data rows."}],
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


class CSVImportForm(forms.Form):
    csv_file = forms.FileField(
        label=_("CSV File"),
        help_text=_(
            "Upload a CSV file containing records. The file must have a 'type' column to specify the record type. "
            "Supported types: sleep, feeding, diaper change, tummy time, note."
        ),
    )
    child = forms.ModelChoiceField(
        queryset=models.Child.objects.all(),
        required=False,
        label=_("Child (optional)"),
        help_text=_(
            "Select a child to associate all records with. If not selected, the CSV must contain a 'child_id' column."
        ),
        widget=ChildRadioSelect,
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if models.Child.count() == 1:
            self.fields["child"].initial = models.Child.objects.first()

    def clean_csv_file(self):
        csv_file = self.cleaned_data["csv_file"]
        if not csv_file.name.endswith(".csv"):
            raise forms.ValidationError(_("File must be a CSV file."))
        return csv_file
