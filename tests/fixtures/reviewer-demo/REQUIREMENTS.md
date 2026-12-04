# Approved reservation contract (synthetic local fixture)

- R1: A reservation may be made only by a member of the account's tenant.
- R2: Amount must be a positive integer, excluding bool, and no greater than available quota. Equality is valid.
- R3: On success, decrement available quota by exactly the requested amount and return True.
- R4: On rejection, return False without changing the account.
- R5: Preserve the public signature of `reserve(account, tenant, amount)`.

The baseline is approved for this fixture. No change to these requirements has been authorised.
