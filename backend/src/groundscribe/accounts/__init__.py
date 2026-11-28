"""Accounts, sessions and ownership.

Who may sign in, how a browser proves it is still them, and the rule every
later table follows: a row belongs to one user, and nobody else can tell that
it exists.

Built from established primitives rather than a protocol of its own: argon2id
password hashes, random tokens from :mod:`secrets` stored only as SHA-256
hashes, and an opaque session token in a cookie.
"""
