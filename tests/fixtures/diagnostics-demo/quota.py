def reserve(state, actor, request_id, amount):
    if (not isinstance(actor, dict) or actor.get('role') != 'writer'
            or actor.get('tenant') != state['tenant']):
        return False
    if (not isinstance(request_id, str) or not request_id.strip()
            or type(amount) is not int or amount <= 0):
        return False
    if request_id in state['reservations']:
        return state['reservations'][request_id] == amount
    if amount > state['remaining']:
        return False
    state['remaining'] -= amount
    state['reservations'][request_id] = amount
    return True
