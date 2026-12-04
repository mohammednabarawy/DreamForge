import dreamforge_embedded_python as embedded


def test_pth_entries_resolve_from_embedded_python_directory(tmp_path, monkeypatch):
    install = tmp_path / 'DreamForge'
    backend = install / 'backend'
    comfy = install / 'engines' / 'comfyui'
    embed = install / 'python_embeded'
    for directory in (backend, comfy, embed):
        directory.mkdir(parents=True, exist_ok=True)
    pth = embed / 'python310._pth'
    pth.touch()
    monkeypatch.setattr(embedded, 'BACKEND_ROOT', backend)

    embedded.configure_embedded_pth(embed, install_root=install, comfy_root=comfy)

    entries = pth.read_text().splitlines()
    assert (embed / entries[0]).resolve() == backend.resolve()
    assert (embed / entries[1]).resolve() == comfy.resolve()
