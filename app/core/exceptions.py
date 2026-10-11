class NotFoundError(Exception):
    """Requested resource was not found."""


class AlreadyExistsError(Exception):
    """Resource conflicts with an existing record."""
