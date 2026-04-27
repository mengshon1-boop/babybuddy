# -*- coding: utf-8 -*-
import datetime

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.test import Client as HttpClient
from django.utils import timezone

from core import models
from core.utils import calculate_duration_within_day, get_daily_summary


class DailySummaryUtilsTestCase(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = get_user_model().objects.create_user(
            username="testuser",
            password="testpass123",
            is_superuser=True,
        )

        cls.child1 = models.Child.objects.create(
            first_name="Test",
            last_name="Child1",
            birth_date="2023-01-01",
        )

        cls.child2 = models.Child.objects.create(
            first_name="Test",
            last_name="Child2",
            birth_date="2023-06-01",
        )

    def setUp(self):
        self.client = HttpClient()
        self.client.login(username="testuser", password="testpass123")

    def test_calculate_duration_within_day_same_day(self):
        day = timezone.localdate()
        start = timezone.make_aware(
            datetime.datetime.combine(day, datetime.time(10, 0))
        )
        end = timezone.make_aware(
            datetime.datetime.combine(day, datetime.time(12, 0))
        )

        duration = calculate_duration_within_day(start, end, day)
        self.assertEqual(duration, datetime.timedelta(hours=2))

    def test_calculate_duration_within_day_cross_midnight(self):
        day = timezone.localdate()
        previous_day = day - datetime.timedelta(days=1)

        start = timezone.make_aware(
            datetime.datetime.combine(previous_day, datetime.time(22, 0))
        )
        end = timezone.make_aware(
            datetime.datetime.combine(day, datetime.time(2, 0))
        )

        duration_on_day = calculate_duration_within_day(start, end, day)
        self.assertEqual(duration_on_day, datetime.timedelta(hours=2))

        duration_on_previous = calculate_duration_within_day(start, end, previous_day)
        self.assertEqual(duration_on_previous, datetime.timedelta(hours=2))

    def test_calculate_duration_within_day_entirely_outside(self):
        day = timezone.localdate()
        previous_day = day - datetime.timedelta(days=1)

        start = timezone.make_aware(
            datetime.datetime.combine(previous_day, datetime.time(10, 0))
        )
        end = timezone.make_aware(
            datetime.datetime.combine(previous_day, datetime.time(12, 0))
        )

        duration = calculate_duration_within_day(start, end, day)
        self.assertEqual(duration, datetime.timedelta(0))

    def test_get_daily_summary_empty(self):
        day = timezone.localdate()
        summary = get_daily_summary(self.child1, day)

        self.assertEqual(summary["child"], self.child1)
        self.assertEqual(summary["date"], day)
        self.assertEqual(summary["sleep"]["total_duration"], datetime.timedelta(0))
        self.assertEqual(summary["sleep"]["count"], 0)
        self.assertEqual(summary["feeding"]["count"], 0)
        self.assertEqual(summary["diaper_change"]["count"], 0)
        self.assertEqual(summary["tummy_time"]["total_duration"], datetime.timedelta(0))
        self.assertEqual(len(summary["notes"]), 0)

    def test_get_daily_summary_with_data(self):
        day = timezone.localdate()
        day_start = timezone.make_aware(
            datetime.datetime.combine(day, datetime.time.min)
        )

        models.Sleep.objects.create(
            child=self.child1,
            start=day_start + datetime.timedelta(hours=10),
            end=day_start + datetime.timedelta(hours=12),
            nap=True,
        )

        models.Feeding.objects.create(
            child=self.child1,
            start=day_start + datetime.timedelta(hours=8),
            end=day_start + datetime.timedelta(hours=8, minutes=15),
            type="breast milk",
            method="left breast",
            amount=100,
        )

        models.DiaperChange.objects.create(
            child=self.child1,
            time=day_start + datetime.timedelta(hours=9),
            wet=True,
            solid=False,
        )

        models.TummyTime.objects.create(
            child=self.child1,
            start=day_start + datetime.timedelta(hours=14),
            end=day_start + datetime.timedelta(hours=14, minutes=15),
        )

        models.Note.objects.create(
            child=self.child1,
            time=day_start + datetime.timedelta(hours=11),
            note="Test note for summary",
        )

        summary = get_daily_summary(self.child1, day)

        self.assertEqual(summary["sleep"]["total_duration"], datetime.timedelta(hours=2))
        self.assertEqual(summary["sleep"]["count"], 1)
        self.assertEqual(summary["sleep"]["naps_count"], 1)

        self.assertEqual(summary["feeding"]["count"], 1)
        self.assertEqual(summary["feeding"]["total_amount"], 100)
        self.assertIn("breast milk", summary["feeding"]["by_type"])

        self.assertEqual(summary["diaper_change"]["count"], 1)
        self.assertEqual(summary["diaper_change"]["by_type"]["wet"], 1)

        self.assertEqual(summary["tummy_time"]["total_duration"], datetime.timedelta(minutes=15))
        self.assertEqual(summary["tummy_time"]["count"], 1)

        self.assertEqual(len(summary["notes"]), 1)
        self.assertEqual(summary["notes"][0].note, "Test note for summary")

    def test_get_daily_summary_cross_midnight_sleep(self):
        day = timezone.localdate()
        previous_day = day - datetime.timedelta(days=1)

        sleep_start = timezone.make_aware(
            datetime.datetime.combine(previous_day, datetime.time(22, 0))
        )
        sleep_end = timezone.make_aware(
            datetime.datetime.combine(day, datetime.time(6, 0))
        )

        models.Sleep.objects.create(
            child=self.child1,
            start=sleep_start,
            end=sleep_end,
            nap=False,
        )

        summary_prev_day = get_daily_summary(self.child1, previous_day)
        summary_current_day = get_daily_summary(self.child1, day)

        self.assertEqual(summary_prev_day["sleep"]["total_duration"], datetime.timedelta(hours=2))
        self.assertEqual(summary_prev_day["sleep"]["count"], 1)

        self.assertEqual(summary_current_day["sleep"]["total_duration"], datetime.timedelta(hours=6))
        self.assertEqual(summary_current_day["sleep"]["count"], 1)

    def test_get_daily_summary_multiple_children_data_isolation(self):
        day = timezone.localdate()
        day_start = timezone.make_aware(
            datetime.datetime.combine(day, datetime.time.min)
        )

        models.Sleep.objects.create(
            child=self.child1,
            start=day_start + datetime.timedelta(hours=10),
            end=day_start + datetime.timedelta(hours=12),
            nap=True,
        )

        models.Sleep.objects.create(
            child=self.child2,
            start=day_start + datetime.timedelta(hours=13),
            end=day_start + datetime.timedelta(hours=15),
            nap=True,
        )

        summary1 = get_daily_summary(self.child1, day)
        summary2 = get_daily_summary(self.child2, day)

        self.assertEqual(summary1["sleep"]["count"], 1)
        self.assertEqual(summary1["sleep"]["total_duration"], datetime.timedelta(hours=2))

        self.assertEqual(summary2["sleep"]["count"], 1)
        self.assertEqual(summary2["sleep"]["total_duration"], datetime.timedelta(hours=2))

    def test_daily_summary_view_empty_state(self):
        day = timezone.localdate() - datetime.timedelta(days=365)

        response = self.client.get(
            "/summary/{}/".format(self.child1.slug),
            {"date": day.strftime("%Y-%m-%d")}
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "No sleep recorded")
        self.assertContains(response, "No feedings recorded")
        self.assertContains(response, "No diaper changes recorded")
        self.assertContains(response, "No tummy time recorded")

    def test_daily_summary_view_with_data(self):
        day = timezone.localdate()
        day_start = timezone.make_aware(
            datetime.datetime.combine(day, datetime.time.min)
        )

        models.Sleep.objects.create(
            child=self.child1,
            start=day_start + datetime.timedelta(hours=10),
            end=day_start + datetime.timedelta(hours=12),
            nap=True,
        )

        models.Feeding.objects.create(
            child=self.child1,
            start=day_start + datetime.timedelta(hours=8),
            end=day_start + datetime.timedelta(hours=8, minutes=15),
            type="breast milk",
            method="left breast",
            amount=100,
        )

        models.DiaperChange.objects.create(
            child=self.child1,
            time=day_start + datetime.timedelta(hours=9),
            wet=True,
            solid=True,
        )

        models.TummyTime.objects.create(
            child=self.child1,
            start=day_start + datetime.timedelta(hours=14),
            end=day_start + datetime.timedelta(hours=14, minutes=15),
        )

        models.Note.objects.create(
            child=self.child1,
            time=day_start + datetime.timedelta(hours=11),
            note="Test note for view",
        )

        response = self.client.get(
            "/summary/{}/".format(self.child1.slug),
            {"date": day.strftime("%Y-%m-%d")}
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "2 hours")
        self.assertContains(response, "1 feeding")
        self.assertContains(response, "1 change")
        self.assertContains(response, "15 minutes")
        self.assertContains(response, "Test note for view")

    def test_daily_summary_view_multiple_children(self):
        day = timezone.localdate()
        day_start = timezone.make_aware(
            datetime.datetime.combine(day, datetime.time.min)
        )

        models.Sleep.objects.create(
            child=self.child1,
            start=day_start + datetime.timedelta(hours=10),
            end=day_start + datetime.timedelta(hours=12),
            nap=True,
        )

        response = self.client.get(
            "/summary/",
            {"date": day.strftime("%Y-%m-%d")}
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, self.child1.first_name)
        self.assertContains(response, self.child2.first_name)

    def test_daily_summary_page_and_api_use_same_logic(self):
        """
        Test that the page context and API return the same summary values,
        proving they use the same underlying get_daily_summary function.
        """
        from rest_framework.test import APIClient
        from django.contrib.auth import get_user_model

        api_client = APIClient()
        api_client.login(username="testuser", password="testpass123")

        day = timezone.localdate()
        day_start = timezone.make_aware(
            datetime.datetime.combine(day, datetime.time.min)
        )

        models.Sleep.objects.create(
            child=self.child1,
            start=day_start + datetime.timedelta(hours=10),
            end=day_start + datetime.timedelta(hours=12),
            nap=True,
        )

        models.Sleep.objects.create(
            child=self.child1,
            start=day_start + datetime.timedelta(hours=14),
            end=day_start + datetime.timedelta(hours=15, minutes=30),
            nap=True,
        )

        models.Feeding.objects.create(
            child=self.child1,
            start=day_start + datetime.timedelta(hours=8),
            end=day_start + datetime.timedelta(hours=8, minutes=15),
            type="breast milk",
            method="left breast",
            amount=100,
        )

        models.Feeding.objects.create(
            child=self.child1,
            start=day_start + datetime.timedelta(hours=12),
            end=day_start + datetime.timedelta(hours=12, minutes=20),
            type="breast milk",
            method="right breast",
            amount=120,
        )

        models.DiaperChange.objects.create(
            child=self.child1,
            time=day_start + datetime.timedelta(hours=9),
            wet=True,
            solid=False,
        )

        models.DiaperChange.objects.create(
            child=self.child1,
            time=day_start + datetime.timedelta(hours=16),
            wet=True,
            solid=True,
        )

        models.TummyTime.objects.create(
            child=self.child1,
            start=day_start + datetime.timedelta(hours=15),
            end=day_start + datetime.timedelta(hours=15, minutes=15),
        )

        models.Note.objects.create(
            child=self.child1,
            time=day_start + datetime.timedelta(hours=11),
            note="Test note for alignment",
        )

        page_response = self.client.get(
            "/summary/{}/".format(self.child1.slug),
            {"date": day.strftime("%Y-%m-%d")}
        )

        api_response = api_client.get(
            "/api/summary/{}/".format(self.child1.slug),
            {"date": day.strftime("%Y-%m-%d")}
        )

        self.assertEqual(page_response.status_code, 200)
        self.assertEqual(api_response.status_code, 200)

        page_summary = page_response.context["summary"]
        api_data = api_response.data

        expected_sleep_duration = datetime.timedelta(hours=3, minutes=30)
        self.assertEqual(page_summary["sleep"]["total_duration"], expected_sleep_duration)
        self.assertEqual(page_summary["sleep"]["count"], 2)
        self.assertEqual(page_summary["sleep"]["naps_count"], 2)

        def parse_duration(duration_str):
            if duration_str is None:
                return datetime.timedelta(0)
            if isinstance(duration_str, str):
                if "PT" in duration_str:
                    hours = 0
                    minutes = 0
                    seconds = 0
                    if "H" in duration_str:
                        hours_str = duration_str.split("H")[0].split("PT")[1]
                        hours = int(hours_str) if hours_str else 0
                        remaining = duration_str.split("H")[1]
                    else:
                        remaining = duration_str.split("PT")[1]
                    if "M" in remaining:
                        minutes_str = remaining.split("M")[0]
                        minutes = int(minutes_str) if minutes_str else 0
                        remaining = remaining.split("M")[1]
                    if "S" in remaining:
                        seconds_str = remaining.split("S")[0]
                        seconds = int(seconds_str) if seconds_str else 0
                    return datetime.timedelta(hours=hours, minutes=minutes, seconds=seconds)
                else:
                    parts = duration_str.split(':')
                    return datetime.timedelta(
                        hours=int(parts[0]),
                        minutes=int(parts[1]),
                        seconds=int(float(parts[2]))
                    )
            return duration_str

        api_sleep_duration = parse_duration(api_data["sleep"]["total_duration"])
        self.assertEqual(api_sleep_duration, expected_sleep_duration)
        self.assertEqual(api_data["sleep"]["count"], 2)
        self.assertEqual(api_data["sleep"]["naps_count"], 2)

        expected_feeding_count = 2
        expected_feeding_amount = 220.0
        self.assertEqual(page_summary["feeding"]["count"], expected_feeding_count)
        self.assertEqual(page_summary["feeding"]["total_amount"], expected_feeding_amount)
        self.assertEqual(api_data["feeding"]["count"], expected_feeding_count)
        self.assertEqual(api_data["feeding"]["total_amount"], expected_feeding_amount)

        expected_diaper_count = 2
        expected_wet_count = 1
        expected_both_count = 1
        self.assertEqual(page_summary["diaper_change"]["count"], expected_diaper_count)
        self.assertEqual(page_summary["diaper_change"]["by_type"]["wet"], expected_wet_count)
        self.assertEqual(page_summary["diaper_change"]["by_type"]["both"], expected_both_count)
        self.assertEqual(api_data["diaper_change"]["count"], expected_diaper_count)
        self.assertEqual(api_data["diaper_change"]["by_type"]["wet"], expected_wet_count)
        self.assertEqual(api_data["diaper_change"]["by_type"]["both"], expected_both_count)

        expected_tummy_time_duration = datetime.timedelta(minutes=15)
        expected_tummy_time_count = 1
        self.assertEqual(page_summary["tummy_time"]["total_duration"], expected_tummy_time_duration)
        self.assertEqual(page_summary["tummy_time"]["count"], expected_tummy_time_count)

        api_tummy_duration = parse_duration(api_data["tummy_time"]["total_duration"])
        self.assertEqual(api_tummy_duration, expected_tummy_time_duration)
        self.assertEqual(api_data["tummy_time"]["count"], expected_tummy_time_count)

        self.assertEqual(len(page_summary["notes"]), 1)
        self.assertEqual(page_summary["notes"][0].note, "Test note for alignment")
        self.assertEqual(len(api_data["notes"]), 1)
        self.assertEqual(api_data["notes"][0]["note"], "Test note for alignment")
