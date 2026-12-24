class Invalid(Exception):
    """A problem the user can fix. `field` tells the form where to show the message."""

    def __init__(self, field, message, status=400, **extra):
        super().__init__(message)
        self.field, self.message, self.status, self.extra = field, message, status, extra
