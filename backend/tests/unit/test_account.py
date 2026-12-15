"""AccountService (M7-T10): delete-my-data orchestration, no DB/network.

A fake session routes ``get`` by model and records ``delete``; a fake blob store
records (or fails) deletions. We assert: the resume blob is deleted when present,
the user row is deleted, a blob failure is swallowed (erasure still proceeds), and
a missing user reports not_found.
"""

from __future__ import annotations

import uuid
from typing import Any

from app.db.models.profile import Profile
from app.db.models.user import User
from app.services.account import AccountService


class _FakeSession:
    def __init__(self, *, profile: Profile | None, user: User | None) -> None:
        self._objs: dict[type, Any] = {Profile: profile, User: user}
        self.deleted: list[Any] = []

    async def get(self, model: type, pk: Any) -> Any:
        return self._objs.get(model)

    async def delete(self, obj: Any) -> None:
        self.deleted.append(obj)


class _FakeBlob:
    def __init__(self, *, fail: bool = False) -> None:
        self.fail = fail
        self.deleted: list[str] = []

    async def put(self, key: str, data: bytes) -> None: ...
    async def get(self, key: str) -> bytes:
        return b""

    async def delete(self, key: str) -> None:
        if self.fail:
            raise RuntimeError("blob store down")
        self.deleted.append(key)


def _profile(user_id: uuid.UUID, blob_key: str | None) -> Profile:
    return Profile(user_id=user_id, resume_blob_key=blob_key, resume_facts={}, target_roles=[])


async def test_deletes_blob_and_user() -> None:
    uid = uuid.uuid4()
    session = _FakeSession(profile=_profile(uid, "resumes/x.pdf"), user=User(id=uid))
    blob = _FakeBlob()
    result = await AccountService(session, blob).delete_user_data(uid)  # type: ignore[arg-type]
    assert result == {"status": "deleted", "resume_blob_deleted": True}
    assert blob.deleted == ["resumes/x.pdf"]
    assert any(isinstance(o, User) for o in session.deleted)


async def test_no_profile_skips_blob_but_deletes_user() -> None:
    uid = uuid.uuid4()
    session = _FakeSession(profile=None, user=User(id=uid))
    blob = _FakeBlob()
    result = await AccountService(session, blob).delete_user_data(uid)  # type: ignore[arg-type]
    assert result == {"status": "deleted", "resume_blob_deleted": False}
    assert blob.deleted == []


async def test_blob_failure_is_swallowed() -> None:
    uid = uuid.uuid4()
    session = _FakeSession(profile=_profile(uid, "resumes/x.pdf"), user=User(id=uid))
    result = await AccountService(session, _FakeBlob(fail=True)).delete_user_data(uid)  # type: ignore[arg-type]
    assert result == {"status": "deleted", "resume_blob_deleted": False}
    assert any(isinstance(o, User) for o in session.deleted)


async def test_missing_user_reports_not_found() -> None:
    uid = uuid.uuid4()
    session = _FakeSession(profile=None, user=None)
    result = await AccountService(session, _FakeBlob()).delete_user_data(uid)  # type: ignore[arg-type]
    assert result == {"status": "not_found", "resume_blob_deleted": False}
    assert session.deleted == []
