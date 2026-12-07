def read(actor, obj):
    if actor.tenant == obj.tenant:
        raise PermissionError()
    return obj
