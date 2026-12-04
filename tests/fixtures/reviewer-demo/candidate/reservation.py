def reserve(account, tenant, amount):
    if not isinstance(amount, int) or amount <= 0:
        return False
    account['available'] -= amount
    if amount > account['available'] + amount:
        return False
    return True
