import fnmatch
import weakref

from django.conf import settings

try:
    from django.utils.deprecation import MiddlewareMixin
except ImportError:
    MiddlewareMixin = object

from nplusone_django.core import listeners, notifiers


class DjangoRule(listeners.Rule):
    def match_model(self, model):
        return self.model is model or (
            isinstance(self.model, str)
            and fnmatch.fnmatch(
                f"{model._meta.app_label}.{model.__name__}",
                self.model,
            )
        )


class NPlusOneMiddleware(MiddlewareMixin):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.listeners = weakref.WeakKeyDictionary()

    def load_config(self):
        self.notifiers = notifiers.init(vars(settings._wrapped))
        self.whitelist = [
            DjangoRule(**item) for item in getattr(settings, "NPLUSONE_WHITELIST", [])
        ]

    def process_request(self, request):
        self.load_config()
        self.listeners[request] = self.listeners.get(request, {})
        for name, listener_type in listeners.listeners.items():
            self.listeners[request][name] = listener_type(self)
            self.listeners[request][name].setup()

    def process_response(self, request, response):
        for name in listeners.listeners:
            listener = self.listeners.get(request, {}).pop(name, None)
            if listener:
                listener.teardown()
        return response

    def notify(self, message):
        if not message.match(self.whitelist):
            for notifier in self.notifiers:
                notifier.notify(message)
