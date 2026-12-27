from unittest.mock import Mock

import digest
import file_store
import vault

pytest_plugins = ("test_automation",)


def test_private_file_references(monkeypatch):
    s3 = Mock()
    monkeypatch.setattr(file_store, "client", lambda: s3)
    monkeypatch.setenv("ERP_BUCKET", "test-bucket")
    original = {
        "photo": "data:image/jpeg;base64,/9j/",
        "attachment": "data:application/pdf;base64,JVBERi0=",
    }
    stored = file_store.store(original)
    assert s3.put_object.call_count == 2
    assert stored["attachment"]["object"].endswith(".pdf")
    assert stored["photo"]["object"].endswith(".jpg")
    assert "base64" not in str(stored)
    assert file_store.links(original) == original
    s3.generate_presigned_url.return_value = "https://example.invalid/signed"
    assert file_store.links(stored)["photo"] == "https://example.invalid/signed"
    assert s3.generate_presigned_url.call_args.kwargs["ExpiresIn"] == 1800


def test_mail_opt_in(c, monkeypatch):
    for key in ("HOST", "USER", "PASSWORD"):
        monkeypatch.delenv("ERP_SMTP_" + key, raising=False)
    account = {
        "provider": "Gmail",
        "email": "test@example.invalid",
        "auth": vault.seal("dummy"),
    }
    vault.save("account", account)
    assert not digest.configured()
    vault.save("account", dict(account, allow_send=True))
    assert digest.sender() == ("smtp.gmail.com", 465, account["email"], "dummy")
    vault.save("account", dict(account, allow_send=True, paused=True))
    assert not digest.configured()


def test_no_public_cron(c):
    assert c.post("/internal/scheduled", json={}).status_code == 403
