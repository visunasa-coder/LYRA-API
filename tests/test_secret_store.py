from lyra_api.secret_store import SecretStore


def test_secret_store_never_writes_plaintext(tmp_path):
    path = tmp_path / "secret.bin"
    store = SecretStore(path, description="test secret")
    secret = "AIzaSyExampleSecret123456789"

    store.set(secret)

    assert store.get() == secret
    assert secret.encode() not in path.read_bytes()


def test_secret_store_ignores_chmod_failures(tmp_path, monkeypatch):
    path = tmp_path / "secret.bin"
    store = SecretStore(path, description="test secret")

    def fail_chmod(*_args, **_kwargs):
        raise OSError("chmod unavailable")

    monkeypatch.setattr("lyra_api.secret_store.os.chmod", fail_chmod)

    store.set("AIzaSyExampleSecret123456789")

    assert store.get() == "AIzaSyExampleSecret123456789"
    assert path.exists()
