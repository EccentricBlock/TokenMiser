def apply(state, allowed):
    if not allowed:
        return False
    state.append(1)
    return True
