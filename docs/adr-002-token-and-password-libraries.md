# ADR 002 Token and password libraries

## Context

I signed tokens with `python-jose` and hashed passwords with `passlib`. Neither has had a meaningful release in years, `passlib` breaks against current `bcrypt` builds, and both sit on the authentication path, which is the last place I want an abandoned dependency.

## Decision

I sign and verify tokens with PyJWT, HS256 only. The algorithm is a constant, not a setting: one shared secret with one algorithm leaves nothing to negotiate. Decoding requires `sub`, `exp`, and `type`, and every caller names the type it expects, so a refresh token is rejected where an access token is required and the other way round. The old code accepted a refresh token on every protected route; I closed that in the same change.

I hash passwords with `pwdlib` and Argon2. I chose Argon2 over bcrypt because bcrypt only reads the first 72 bytes, while the API accepts passwords up to 128 characters. With bcrypt I would have had to shrink that limit or pre-hash, and I wanted neither.

In production, settings refuse to load when `JWT_SECRET_KEY` is the development value or shorter than 32 characters. A weak secret stops the process at start instead of signing tokens.

## Consequences

Hashes made by `passlib` do not verify. There are no stored users to carry over, so I did not add a fallback verifier. Argon2 costs more memory per hash than bcrypt, about 64 MiB with the `pwdlib` defaults, which is fine for one API process and something to watch with many concurrent logins on a small instance.
