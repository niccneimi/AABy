"""Synthetic bearer identities. Replace this adapter with corporate identity verification."""
import os
import secrets
from dataclasses import dataclass, field

from fastapi import HTTPException, Request


@dataclass(frozen=True)
class Identity:
    id: str
    instruction_ids: frozenset[str]


@dataclass(frozen=True)
class Account:
    identity: Identity
    token: str = field(repr=False)


def accounts_from_env() -> tuple[Account, ...]:
    accounts = (
        Account(Identity("demo-alice", frozenset({"demo-access-v1", "demo-onboarding-v1"})),
                os.environ.get("AABY_ALICE_TOKEN", "demo-alice-token")),
        Account(Identity("demo-bob", frozenset({"demo-onboarding-v1"})),
                os.environ.get("AABY_BOB_TOKEN", "demo-bob-token")),
    )
    if any(not a.token.strip() for a in accounts) or accounts[0].token == accounts[1].token:
        raise ValueError("Demo account tokens must be non-empty and distinct")
    return accounts


def identity_dependency(accounts):
    def current_identity(request: Request) -> Identity:
        scheme, _, token = request.headers.get("authorization", "").partition(" ")
        if scheme.lower() == "bearer" and token:
            for account in accounts:
                if secrets.compare_digest(token.encode(), account.token.encode()):
                    return account.identity
        raise HTTPException(status_code=401, detail="unauthorized", headers={"WWW-Authenticate": "Bearer"})
    return current_identity
