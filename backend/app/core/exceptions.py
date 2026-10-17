class NotFoundError(Exception):
    """Requested resource was not found."""


class AlreadyExistsError(Exception):
    """Resource conflicts with an existing record."""


class InvalidStateError(Exception):
    """The requested operation is not allowed in the current state."""


class PriceChangedError(Exception):
    """The current server-side booking price differs from the saved price."""

    def __init__(self, previous_price, current_price) -> None:
        self.previous_price = previous_price
        self.current_price = current_price
        super().__init__("The booking price has changed")


class InvalidInputError(Exception):
    """The request content is invalid for the requested operation."""


class DocumentStorageError(Exception):
    """A private visa document could not be safely stored or retrieved."""
