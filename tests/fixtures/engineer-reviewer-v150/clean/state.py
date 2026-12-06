def reserve(balance, amount, seen, request):
    if type(amount) is not int or not 0 < amount <= balance <= 100:
        return False, balance, seen
    if request in seen:
        return False, balance, seen
    return True, balance - amount, seen + (request,)
