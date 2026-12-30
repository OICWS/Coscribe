"""Who a comment or a reply on a deck's slide or a Doc is stored as."""

from __future__ import annotations

from dotenv import dotenv_values


def person_name() -> str:
    """The name the person set in Settings; empty when they set none, and the page then says "You"
    in its language. The computer's account name is not what they asked to be called."""
    return (dotenv_values(".env").get("COSCRIBE_USER_NAME") or "").strip()


def reply_author(from_coscribe: bool) -> dict[str, str]:
    """`by` says who answered: a person can be called Coscribe too."""
    if from_coscribe:
        return {"author": "Coscribe", "by": "coscribe"}
    return {"author": person_name(), "by": "person"}
