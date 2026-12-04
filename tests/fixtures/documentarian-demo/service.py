def reserve(amount: int) -> bool:
    """Accept strictly positive integers, excluding bool."""
    return type(amount) is int and amount > 0
