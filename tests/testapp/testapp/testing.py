import collections
from unittest import mock

from nplusone_django.core import listeners, signals, stack

from . import models

Call = collections.namedtuple("Call", ["objects", "frame"])

# The default exclude patterns in stack.get_user_frame() already cover
# nplusone_django, django, site-packages, and unittest. We just need to add
# this helper file so the subscriber frame doesn't shadow the user test frame.
TEST_EXCLUDE_FRAMES = ["*/testapp/testing.py"]


class LazyLoadCallsMixin:
    """Capture lazy_load signal payloads as ``self.calls``.

    Connects after object setup so fixture creation doesn't leak into the captured calls.
    """

    def setUp(self):
        super().setUp()
        self.calls = []
        worker = signals.get_worker()

        def subscriber(
            sender, args=None, kwargs=None, context=None, ret=None, parser=None
        ):
            self.calls.append(
                Call(
                    parser(args, kwargs, context),
                    stack.get_user_frame(exclude_frames=TEST_EXCLUDE_FRAMES),
                )
            )

        self._subscriber = subscriber
        signals.lazy_load.connect(subscriber, sender=worker)

    def tearDown(self):
        signals.lazy_load.disconnect(self._subscriber, sender=signals.get_worker())
        super().tearDown()


class LazyListenerMixin:
    """Provide ``self.lazy_listener`` attached to a mock parent."""

    def setUp(self):
        super().setUp()
        self.lazy_listener = listeners.LazyListener(mock.Mock())
        self.lazy_listener.setup()

    def tearDown(self):
        self.lazy_listener.teardown()
        super().tearDown()


class ObjectsMixin:
    """Create the standard test object graph."""

    def setUp(self):
        super().setUp()
        self.user = models.User.objects.create()
        self.user2 = models.User.objects.create()
        self.pet = models.Pet.objects.create(user=self.user)
        self.pet2 = models.Pet.objects.create(user=self.user2)
        self.allergy = models.Allergy.objects.create()
        self.allergy.pets.add(self.pet)
        self.occupation = models.Occupation.objects.create(user=self.user)
        self.address = models.Address.objects.create(user=self.user)
        self.hobby = models.Hobby.objects.create()
        self.user.hobbies.add(self.hobby)
