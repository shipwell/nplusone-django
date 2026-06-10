from unittest import mock

from django.conf import settings
from django.db.models import query
from django.http.request import HttpRequest
from django.http.response import HttpResponse
from django.test import SimpleTestCase, TestCase, override_settings

from nplusone_django import NPlusOneMiddleware, django_patch
from nplusone_django.django_patch import setup_state

from . import models
from .testing import LazyListenerMixin, LazyLoadCallsMixin, ObjectsMixin


def setUpModule():
    setup_state()


class TestOneToOne(LazyLoadCallsMixin, ObjectsMixin, TestCase):
    def test_one_to_one(self):
        occupation = models.Occupation.objects.first()
        occupation.user
        self.assertEqual(len(self.calls), 1)
        call = self.calls[0]
        self.assertEqual(call.objects, (models.Occupation, "Occupation:1", "user"))
        self.assertIn("occupation.user", call.frame.snippet)

    def test_one_to_one_select(self):
        occupation = models.Occupation.objects.select_related("user").first()
        occupation.user
        self.assertEqual(len(self.calls), 0)

    def test_one_to_one_prefetch(self):
        occupation = models.Occupation.objects.prefetch_related("user").first()
        occupation.user
        self.assertEqual(len(self.calls), 0)

    def test_one_to_one_reverse(self):
        user = models.User.objects.first()
        user.occupation
        self.assertEqual(len(self.calls), 1)
        call = self.calls[0]
        self.assertEqual(call.objects, (models.User, "User:1", "occupation"))
        self.assertIn("user.occupation", call.frame.snippet)


class TestManyToOne(LazyLoadCallsMixin, ObjectsMixin, TestCase):
    def test_many_to_one(self):
        address = models.Address.objects.first()
        address.user
        self.assertEqual(len(self.calls), 1)
        call = self.calls[0]
        self.assertEqual(call.objects, (models.Address, "Address:1", "user"))
        self.assertIn("address.user", call.frame.snippet)

    def test_many_to_one_select(self):
        address = list(models.Address.objects.select_related("user").all())
        address[0].user
        self.assertEqual(len(self.calls), 0)

    def test_many_to_one_prefetch(self):
        address = list(models.Address.objects.prefetch_related("user").all())
        address[0].user
        self.assertEqual(len(self.calls), 0)

    def test_many_to_one_reverse(self):
        user = models.User.objects.first()
        user.addresses.first()
        self.assertEqual(len(self.calls), 1)
        call = self.calls[0]
        self.assertEqual(call.objects, (models.User, "User:1", "addresses"))
        self.assertIn("user.addresses", call.frame.snippet)

    def test_many_to_one_reverse_no_related_name(self):
        user = models.User.objects.first()
        user.pet_set.first()
        self.assertEqual(len(self.calls), 1)
        call = self.calls[0]
        self.assertEqual(call.objects, (models.User, "User:1", "pet_set"))
        self.assertIn("user.pet_set", call.frame.snippet)


class TestManyToMany(LazyLoadCallsMixin, ObjectsMixin, TestCase):
    def test_many_to_many(self):
        users = models.User.objects.all()
        list(users[0].hobbies.all())
        self.assertEqual(len(self.calls), 1)
        call = self.calls[0]
        self.assertEqual(call.objects, (models.User, "User:1", "hobbies"))
        self.assertIn("users[0].hobbies", call.frame.snippet)

    def test_many_to_many_prefetch(self):
        users = models.User.objects.all().prefetch_related("hobbies")
        list(users[0].hobbies.all())
        self.assertEqual(len(self.calls), 0)

    def test_many_to_many_reverse(self):
        hobbies = models.Hobby.objects.all()
        list(hobbies[0].users.all())
        self.assertEqual(len(self.calls), 1)
        call = self.calls[0]
        self.assertEqual(call.objects, (models.Hobby, "Hobby:1", "users"))
        self.assertIn("hobbies[0].users", call.frame.snippet)

    def test_many_to_many_reverse_prefetch(self):
        hobbies = models.Hobby.objects.all().prefetch_related("users")
        list(hobbies[0].users.all())
        self.assertEqual(len(self.calls), 0)


class LoggerMockMixin:
    """Provide ``self.mock_logger`` patched into ``settings.NPLUSONE_LOGGER`` for the test."""

    def setUp(self):
        super().setUp()
        self.mock_logger = mock.Mock()
        patcher = mock.patch.object(settings, "NPLUSONE_LOGGER", self.mock_logger)
        patcher.start()
        self.addCleanup(patcher.stop)


class TestIntegration(LoggerMockMixin, ObjectsMixin, TestCase):
    def test_one_to_one(self):
        self.client.get("/one_to_one/")
        self.assertEqual(len(self.mock_logger.log.call_args_list), 1)
        args = self.mock_logger.log.call_args[0]
        self.assertIn("Occupation.user", args[1])

    def test_one_to_one_first(self):
        self.client.get("/one_to_one_first/")
        self.assertFalse(self.mock_logger.log.called)

    def test_one_to_many(self):
        self.client.get("/one_to_many/")
        self.assertFalse(self.mock_logger.log.called)

    def test_many_to_many(self):
        self.client.get("/many_to_many/")
        self.assertEqual(len(self.mock_logger.log.call_args_list), 1)
        args = self.mock_logger.log.call_args[0]
        self.assertIn("User.hobbies", args[1])

    def test_many_to_many_get(self):
        self.client.get("/many_to_many_get/")
        self.assertEqual(len(self.mock_logger.log.call_args_list), 0)

    def test_prefetch_one_to_one(self):
        self.client.get("/prefetch_one_to_one/")
        self.assertFalse(self.mock_logger.log.called)

    def test_prefetch_one_to_one_unused(self):
        self.client.get("/prefetch_one_to_one_unused/")
        self.assertEqual(len(self.mock_logger.log.call_args_list), 1)
        args = self.mock_logger.log.call_args[0]
        self.assertIn("User.occupation", args[1])

    def test_prefetch_many_to_many(self):
        self.client.get("/prefetch_many_to_many/")
        self.assertFalse(self.mock_logger.log.called)

    def test_many_to_many_impossible(self):
        self.client.get("/many_to_many_impossible/")
        self.assertFalse(self.mock_logger.log.called)

    def test_many_to_many_impossible_one(self):
        self.client.get("/many_to_many_impossible_one/")
        self.assertFalse(self.mock_logger.log.called)

    def test_prefetch_many_to_many_render(self):
        self.client.get("/prefetch_many_to_many_render/")
        self.assertFalse(self.mock_logger.log.called)

    def test_prefetch_many_to_many_empty(self):
        models.User.objects.all().delete()
        self.client.get("/prefetch_many_to_many/")
        self.assertFalse(self.mock_logger.log.called)

    def test_prefetch_many_to_many_render_empty(self):
        models.User.objects.all().delete()
        self.client.get("/prefetch_many_to_many_render/")
        self.assertFalse(self.mock_logger.log.called)

    def test_prefetch_many_to_many_unused(self):
        self.client.get("/prefetch_many_to_many_unused/")
        self.assertEqual(len(self.mock_logger.log.call_args_list), 1)
        args = self.mock_logger.log.call_args[0]
        self.assertIn("User.hobbies", args[1])

    def test_prefetch_many_to_many_single(self):
        self.client.get("/prefetch_many_to_many_single/")
        self.assertFalse(self.mock_logger.log.called)

    def test_prefetch_many_to_many_no_related_name(self):
        self.client.get("/prefetch_many_to_many_no_related/")
        self.assertFalse(self.mock_logger.log.called)

    def test_select_one_to_one(self):
        self.client.get("/select_one_to_one/")
        self.assertFalse(self.mock_logger.log.called)

    def test_select_one_to_one_unused(self):
        self.client.get("/select_one_to_one_unused/")
        self.assertEqual(len(self.mock_logger.log.call_args_list), 1)
        args = self.mock_logger.log.call_args[0]
        self.assertIn("User.occupation", args[1])

    def test_select_many_to_one(self):
        self.client.get("/select_many_to_one/")
        self.assertFalse(self.mock_logger.log.called)

    def test_select_many_to_one_empty(self):
        models.Pet.objects.all().delete()
        self.client.get("/select_many_to_one/")
        self.assertFalse(self.mock_logger.log.called)

    def test_select_many_to_one_unused(self):
        self.client.get("/select_many_to_one_unused/")
        self.assertEqual(len(self.mock_logger.log.call_args_list), 1)
        args = self.mock_logger.log.call_args[0]
        self.assertIn("Pet.user", args[1])

    def test_prefetch_nested(self):
        self.client.get("/prefetch_nested/")
        self.assertFalse(self.mock_logger.log.called)

    def test_prefetch_nested_unused(self):
        self.client.get("/prefetch_nested_unused/")
        self.assertEqual(len(self.mock_logger.log.call_args_list), 2)
        log_calls = [c[0] for c in self.mock_logger.log.call_args_list]
        self.assertTrue(any("Pet.user" in c[1] for c in log_calls))
        self.assertTrue(any("User.occupation" in c[1] for c in log_calls))

    def test_select_nested(self):
        self.client.get("/select_nested/")
        self.assertFalse(self.mock_logger.log.called)

    def test_select_nested_unused(self):
        self.client.get("/select_nested_unused/")
        self.assertEqual(len(self.mock_logger.log.call_args_list), 2)
        log_calls = [c[0] for c in self.mock_logger.log.call_args_list]
        self.assertTrue(any("Pet.user" in c[1] for c in log_calls))
        self.assertTrue(any("User.occupation" in c[1] for c in log_calls))

    @override_settings(NPLUSONE_WHITELIST=[{"model": "testapp.User"}])
    def test_many_to_many_whitelist(self):
        self.client.get("/many_to_many/")
        self.assertFalse(self.mock_logger.log.called)

    @override_settings(NPLUSONE_WHITELIST=[{"model": "testapp.*"}])
    def test_many_to_many_whitelist_wildcard(self):
        self.client.get("/many_to_many/")
        self.assertFalse(self.mock_logger.log.called)


class TestIntegrationReverseM2M(LazyLoadCallsMixin, ObjectsMixin, TestCase):
    def test_many_to_many_reverse_no_related_name(self):
        pet = models.Pet.objects.first()
        pet.allergy_set.first()
        self.assertEqual(len(self.calls), 1)
        call = self.calls[0]
        self.assertEqual(call.objects, (models.Pet, "Pet:1", "allergy_set"))
        self.assertIn("pet.allergy_set", call.frame.snippet)


class TestValues(LazyListenerMixin, ObjectsMixin, TestCase):
    def test_values(self):
        list(models.User.objects.values("id"))


class TestMiddleware(SimpleTestCase):
    def test_middleware_no_process_request(self):
        middleware = NPlusOneMiddleware(lambda request: HttpResponse())
        req, resp = HttpRequest(), HttpResponse()
        processed = middleware.process_response(req, resp)
        self.assertIs(processed, resp)


class TestIdempotency(SimpleTestCase):
    """D11: monkey-patches install exactly once. Importing django_patch at
    module load applies them; re-invoking _install() must be a no-op."""

    def test_install_is_idempotent(self):
        # _install() was already called at import time. _PATCHED reflects that.
        self.assertTrue(django_patch._PATCHED)

        fetch_all_before = query.QuerySet._fetch_all
        getitem_before = query.QuerySet.__getitem__
        populator_init_before = query.RelatedPopulator.__init__

        django_patch._install()

        # Patched attributes are unchanged — no double-wrapping.
        self.assertIs(query.QuerySet._fetch_all, fetch_all_before)
        self.assertIs(query.QuerySet.__getitem__, getitem_before)
        self.assertIs(query.RelatedPopulator.__init__, populator_init_before)


class TestPickleSafety(TestCase):
    """Querysets must round-trip through pickle even when signalify_queryset
    has decorated their _clone / _fetch_all. django-rq pickles querysets for
    delayed jobs; before the QuerySet.__getstate__ patch, those decorations
    raised PicklingError in the worker."""

    @classmethod
    def setUpTestData(cls):
        cls.user = models.User.objects.create()
        models.Occupation.objects.create(user=cls.user)

    def test_descriptor_queryset_roundtrips(self):
        import pickle

        # `user.occupation` and `user.addresses` are descriptor-derived —
        # exactly the querysets that signalify_queryset decorates.
        qs = models.User.objects.first().addresses.all()
        self.assertTrue(hasattr(qs, "_context"))  # signalify_queryset attached it.

        dumped = pickle.dumps(qs)  # would PicklingError without the __getstate__ patch.
        restored = pickle.loads(dumped)
        # Restored queryset still evaluates. (No assertion on content — just
        # that the round-trip and subsequent SQL execution don't crash.)
        list(restored)
