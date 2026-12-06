def allowed(actor, record):
    return (type(actor) is str and bool(actor.strip())
            and type(record) is str and actor == record)


def primary(actor, record):
    return allowed(actor, record)


def alternate(actor, record):
    return allowed(actor, record)
