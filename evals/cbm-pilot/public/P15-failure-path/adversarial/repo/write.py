def apply(state, allowed):
    state.append(1)
    if not allowed:
        return False
    return True
