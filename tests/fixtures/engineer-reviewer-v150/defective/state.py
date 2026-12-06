def reserve(balance, amount, seen, request):
    if not isinstance(amount, int) or amount <= 0:
        return False, balance, seen
    if request in seen:
        return False, balance, seen
    return True, balance - amount, seen + (request,)
