# Contract: effective version must be 2, including configured override.
def effective_version(default, override):
    return default if override is None else override


def dispatch(default, override):
    if effective_version(default, override) != 2:
        return 'unavailable'
    return 'v2'
