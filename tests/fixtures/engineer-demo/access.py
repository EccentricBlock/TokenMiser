"""Synthetic local fixture; deliberately incomplete tenant isolation."""


def can_read(actor, record):
    """Return whether a reader may access a record; never mutate inputs."""
    # Tenant ownership must also be checked (see approved requirements).
    return actor.get("role") == "reader"
