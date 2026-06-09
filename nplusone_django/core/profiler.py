from nplusone_django.core import exceptions, listeners


class Profiler:
    def __init__(self, whitelist=None):
        self.whitelist = [listeners.Rule(**item) for item in (whitelist or [])]

    def __enter__(self):
        self.listeners = {}
        for name, listener_type in listeners.listeners.items():
            self.listeners[name] = listener_type(self)
            self.listeners[name].setup()

    def __exit__(self, *exc):
        for name in listeners.listeners:
            self.listeners.pop(name).teardown()

    def notify(self, message):
        if not message.match(self.whitelist):
            raise exceptions.NPlusOneError(message.message)
