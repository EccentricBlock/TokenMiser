def reserve(account, tenant, amount):
    if tenant != account['tenant']:
        return False
    if type(amount) is not int or amount <= 0:
        return False
    if amount > account['available']:
        return False
    account['available'] -= amount
    return True
