"""Material projects: save, list and open, next to the object projects."""

from __future__ import annotations

import io
import json
import shutil
import sys
import threading
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from PIL import Image, ImageDraw

from backend.main import app
from backend.modules.material_maker.service import MAP_NAMES
from backend.modules.project_manager import material as material_projects
from backend.tests.test_projects import prepare, save_body
from backend.utils import file_manager

SETTINGS = {
    "preset": "tile",
    "shape": "cube",
    "roughness": 0.2,
    "metalness": 0.4,
    "bump": 0.8,
    "repeat": 3,
    "invert": True,
}


@pytest.fixture
def storage(tmp_path, monkeypatch):
    """Send all files of a test to a temporary storage folder."""
    root = tmp_path / "storage"
    (root / "uploads").mkdir(parents=True)
    monkeypatch.setattr(file_manager, "STORAGE_DIR", root)
    return root


def tile_image() -> bytes:
    """A light tile with dark grout lines."""
    image = Image.new("RGB", (160, 120), (200, 190, 170))
    draw = ImageDraw.Draw(image)
    for x in range(0, 160, 40):
        draw.line((x, 0, x, 119), fill=(60, 55, 50), width=4)
    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    return buffer.getvalue()


def upload_material(client: TestClient) -> tuple[str, dict]:
    """Upload a photo and make its material."""
    upload = client.post(
        "/api/uploads", files={"file": ("tile.png", tile_image(), "image/png")}
    )
    assert upload.status_code == 201, upload.text
    upload_id = upload.json()["id"]
    material = client.post(f"/api/uploads/{upload_id}/material")
    assert material.status_code == 200, material.text
    return upload_id, material.json()


def body(upload_id: str, **overrides) -> dict:
    data = {
        "kind": "material",
        "name": "Kitchen tile",
        "upload_id": upload_id,
        "settings": SETTINGS,
    }
    data.update(overrides)
    return data


def map_bytes(client: TestClient, material: dict) -> dict[str, bytes]:
    result = {}
    for name, url in material["maps"].items():
        response = client.get(url)
        assert response.status_code == 200, url
        result[name] = response.content
    return result


def folder_names(storage: Path) -> set[str]:
    """Every folder that a failed open could leave behind."""
    return {
        f"{area}/{path.name}"
        for area in ("uploads", "textures", "masks", "generated_models")
        for path in (storage / area).glob("*")
    }


def files_of(folder: Path) -> dict[str, bytes]:
    return {
        path.relative_to(folder).as_posix(): path.read_bytes()
        for path in folder.rglob("*")
        if path.is_file()
    }


def test_save_list_and_open_give_back_the_material(storage) -> None:
    with TestClient(app) as client:
        upload_id, material = upload_material(client)
        maps = map_bytes(client, material)

        saved = client.post("/api/projects", json=body(upload_id))
        assert saved.status_code == 201, saved.text
        project = saved.json()
        assert project["kind"] == "material"
        assert project["preset"] == "tile"
        assert project["name"] == "Kitchen tile"
        assert project["original_filename"] == "tile.png"
        assert client.get("/api/projects").json()["projects"] == [project]
        assert client.get(project["image_url"]).content == tile_image()

        folder = storage / "projects" / project["id"]
        assert set(files_of(folder)) == {
            "project.json",
            "image.png",
            "textures/material.json",
            *(f"textures/{name}" for name in MAP_NAMES),
        }

        response = client.post(f"/api/projects/{project['id']}/open")
        assert response.status_code == 200, response.text
        opened = response.json()
        new_id = opened["upload"]["id"]

        assert opened["kind"] == "material"
        assert opened["project"] == project
        assert opened["settings"] == SETTINGS
        assert new_id != upload_id
        assert opened["material"]["upload_id"] == new_id
        assert all(new_id in url for url in opened["material"]["maps"].values())
        assert opened["material"]["colours"] == material["colours"]
        assert opened["material"]["created_at"] == material["created_at"]
        assert map_bytes(client, opened["material"]) == maps
        assert client.get(f"/api/uploads/{new_id}/material").json() == opened["material"]
        assert client.get(opened["upload"]["file_url"]).content == tile_image()


def test_open_works_after_the_original_upload_is_gone(storage) -> None:
    with TestClient(app) as client:
        upload_id, material = upload_material(client)
        maps = map_bytes(client, material)
        project = client.post("/api/projects", json=body(upload_id)).json()
        shutil.rmtree(storage / "uploads" / upload_id)
        shutil.rmtree(storage / "textures" / upload_id)

        response = client.post(f"/api/projects/{project['id']}/open")

        assert response.status_code == 200, response.text
        assert map_bytes(client, response.json()["material"]) == maps


def test_put_keeps_created_at_and_can_change_the_kind(storage) -> None:
    with TestClient(app) as client:
        object_upload, model = prepare(client)
        material_upload, _ = upload_material(client)
        created = client.post("/api/projects", json=save_body(object_upload, model)).json()
        assert created["kind"] == "object"
        assert "preset" not in created
        url = f"/api/projects/{created['id']}"
        folder = storage / "projects" / created["id"]
        first_data = json.loads((folder / "project.json").read_text(encoding="utf-8"))

        to_material = client.put(url, json=body(material_upload))
        assert to_material.status_code == 200, to_material.text
        assert to_material.json()["kind"] == "material"
        data = json.loads((folder / "project.json").read_text(encoding="utf-8"))
        assert data["created_at"] == first_data["created_at"]
        assert not (folder / "model").exists()
        assert not (folder / "masks").exists()
        assert not (folder / "analysis.json").exists()

        to_object = client.put(url, json=save_body(object_upload, model))
        assert to_object.status_code == 200, to_object.text
        assert to_object.json()["kind"] == "object"
        assert not (folder / "textures").exists()
        assert client.post(f"{url}/open").json()["kind"] == "object"

    assert [path.name for path in (storage / "projects").iterdir()] == [created["id"]]


def test_save_body_needs_the_fields_of_its_kind(storage) -> None:
    with TestClient(app) as client:
        upload_id, model = prepare(client)
        without_model = save_body(upload_id, model)
        del without_model["model_id"]
        without_settings = body(upload_id)
        del without_settings["settings"]

        assert client.post("/api/projects", json=without_model).status_code == 422
        assert client.post("/api/projects", json=without_settings).status_code == 422
        unknown_kind = body(upload_id, kind="other")
        assert client.post("/api/projects", json=unknown_kind).status_code == 422
        assert client.post("/api/projects", json=body("0" * 32)).status_code == 400

    assert list((storage / "projects").glob("*")) == []


@pytest.mark.parametrize(
    "change",
    [{"bump": 1.1}, {"repeat": 0}, {"repeat": 7}, {"shape": "cone"}, {"preset": "glass"}],
)
def test_bad_settings_give_422(storage, change) -> None:
    with TestClient(app) as client:
        upload_id, _ = upload_material(client)
        response = client.post(
            "/api/projects", json=body(upload_id, settings={**SETTINGS, **change})
        )

    assert response.status_code == 422


def test_project_file_without_kind_opens_as_object(storage) -> None:
    with TestClient(app) as client:
        upload_id, model = prepare(client)
        project = client.post("/api/projects", json=save_body(upload_id, model)).json()
        path = storage / "projects" / project["id"] / "project.json"
        data = json.loads(path.read_text(encoding="utf-8"))
        data.pop("kind", None)
        path.write_text(json.dumps(data), encoding="utf-8")

        assert client.get("/api/projects").json()["projects"][0]["kind"] == "object"
        opened = client.post(f"/api/projects/{project['id']}/open")

    assert opened.status_code == 200, opened.text
    assert opened.json()["kind"] == "object"
    assert opened.json()["model"]["parts"]


@pytest.mark.parametrize("step", ["copy", "swap"])
def test_failed_save_leaves_the_project_on_disk(storage, monkeypatch, step) -> None:
    with TestClient(app, raise_server_exceptions=False) as client:
        upload_id, _ = upload_material(client)
        project = client.post("/api/projects", json=body(upload_id)).json()
        folder = storage / "projects" / project["id"]
        before = files_of(folder)

        def fail(*args, **kwargs):
            raise OSError("disk is full")

        if step == "copy":
            monkeypatch.setattr(shutil, "copyfile", fail)
        else:
            rename = Path.rename

            def fail_new_folder(self, target):
                if self.name.endswith(".tmp") and self.is_dir():
                    fail()
                return rename(self, target)

            monkeypatch.setattr(Path, "rename", fail_new_folder)

        response = client.put(
            f"/api/projects/{project['id']}", json=body(upload_id, name="Changed")
        )

    assert response.status_code == 500
    assert files_of(folder) == before
    assert [path.name for path in (storage / "projects").iterdir()] == [project["id"]]


@pytest.mark.parametrize(
    "missing", ["textures/height.png", "textures/material.json"]
)
def test_failed_material_open_leaves_no_copy(storage, missing) -> None:
    with TestClient(app) as client:
        upload_id, _ = upload_material(client)
        project = client.post("/api/projects", json=body(upload_id)).json()
        (storage / "projects" / project["id"] / missing).unlink()
        before = folder_names(storage)

        response = client.post(f"/api/projects/{project['id']}/open")

    assert response.status_code == 400, response.text
    assert folder_names(storage) == before


def test_failed_copy_during_open_leaves_no_copy(storage, monkeypatch) -> None:
    with TestClient(app, raise_server_exceptions=False) as client:
        upload_id, _ = upload_material(client)
        project = client.post("/api/projects", json=body(upload_id)).json()
        before = folder_names(storage)
        copy = shutil.copyfile

        def fail_on_maps(source, target):
            if Path(source).name == "normal.png":
                raise OSError("disk is full")
            return copy(source, target)

        monkeypatch.setattr(shutil, "copyfile", fail_on_maps)
        response = client.post(f"/api/projects/{project['id']}/open")

    assert response.status_code == 500
    assert folder_names(storage) == before


def test_failed_object_open_leaves_no_copy(storage) -> None:
    with TestClient(app) as client:
        upload_id, model = prepare(client)
        project = client.post("/api/projects", json=save_body(upload_id, model)).json()
        (storage / "projects" / project["id"] / "model" / "model.json").unlink()
        before = folder_names(storage)

        response = client.post(f"/api/projects/{project['id']}/open")

    assert response.status_code == 400, response.text
    assert folder_names(storage) == before


IN_USE = "The project folder is in use. Close the files and try again."


def saved_material(client: TestClient) -> tuple[str, dict, Path]:
    """Save one material project. Return the upload id, summary and folder."""
    upload_id, _ = upload_material(client)
    project = client.post("/api/projects", json=body(upload_id)).json()
    return upload_id, project, file_manager.STORAGE_DIR / "projects" / project["id"]


def rewrite(path: Path, **fields) -> None:
    data = json.loads(path.read_text(encoding="utf-8"))
    path.write_text(json.dumps({**data, **fields}), encoding="utf-8")


def listed(client: TestClient) -> list[str]:
    response = client.get("/api/projects")
    assert response.status_code == 200, response.text
    return [item["id"] for item in response.json()["projects"]]


def project_folders(storage: Path) -> list[str]:
    return sorted(path.name for path in (storage / "projects").iterdir())


@pytest.mark.parametrize(
    "damage",
    [
        {"settings": None},
        {"settings": "tile"},
        {"model": None},
        {"model": {"statistics": None}},
        {"image": []},
        {"analysis": None},
        {"updated_at": 5},
    ],
)
def test_damaged_project_does_not_hide_the_others(storage, damage) -> None:
    with TestClient(app, raise_server_exceptions=False) as client:
        upload_id, good, _ = saved_material(client)
        bad = client.post("/api/projects", json=body(upload_id)).json()
        rewrite(storage / "projects" / bad["id"] / "project.json", **damage)

        assert set(listed(client)) == {good["id"], bad["id"]}


@pytest.mark.parametrize("text", ["[]", "null", "not json", "\udcff"])
def test_project_json_that_is_no_object_is_skipped(storage, text) -> None:
    with TestClient(app, raise_server_exceptions=False) as client:
        upload_id, good, _ = saved_material(client)
        bad = client.post("/api/projects", json=body(upload_id)).json()
        path = storage / "projects" / bad["id"] / "project.json"
        path.write_bytes(text.encode("utf-8", "surrogateescape"))

        assert listed(client) == [good["id"]]
        assert client.get(f"/api/projects/{bad['id']}").status_code == 404


@pytest.mark.parametrize(
    "damage", [{"settings": None}, {"settings": []}, {"image": None}]
)
def test_damaged_material_project_open_gives_400(storage, damage) -> None:
    with TestClient(app, raise_server_exceptions=False) as client:
        _, project, folder = saved_material(client)
        rewrite(folder / "project.json", **damage)
        before = folder_names(storage)

        response = client.post(f"/api/projects/{project['id']}/open")

    assert response.status_code == 400, response.text
    assert "damaged" in response.json()["detail"]
    assert folder_names(storage) == before


def test_material_record_that_is_no_object_gives_400(storage) -> None:
    with TestClient(app, raise_server_exceptions=False) as client:
        _, project, folder = saved_material(client)
        (folder / "textures" / "material.json").write_text("[]", encoding="utf-8")

        response = client.post(f"/api/projects/{project['id']}/open")

    assert response.status_code == 400, response.text
    assert "damaged" in response.json()["detail"]


@pytest.mark.parametrize("locked", ["old folder", "new folder"])
def test_locked_folder_gives_a_readable_error(storage, monkeypatch, locked) -> None:
    with TestClient(app, raise_server_exceptions=False) as client:
        upload_id, project, folder = saved_material(client)
        before = files_of(folder)
        rename = Path.rename

        def fail(self, target):
            old = locked == "old folder" and Path(target).name.endswith(".old")
            new = locked == "new folder" and self.name.endswith(".tmp") and self.is_dir()
            if old or new:
                raise PermissionError(13, "Access is denied")
            return rename(self, target)

        monkeypatch.setattr(Path, "rename", fail)
        response = client.put(
            f"/api/projects/{project['id']}", json=body(upload_id, name="Changed")
        )

    assert response.status_code == 400, response.text
    assert response.json()["detail"] == IN_USE
    assert files_of(folder) == before
    assert project_folders(storage) == [project["id"]]


@pytest.mark.skipif(sys.platform != "win32", reason="only Windows locks open files")
def test_open_file_in_the_project_blocks_the_save(storage) -> None:
    with TestClient(app, raise_server_exceptions=False) as client:
        upload_id, project, folder = saved_material(client)
        before = files_of(folder)
        with open(folder / "image.png", "rb"):
            response = client.put(f"/api/projects/{project['id']}", json=body(upload_id))

    assert response.json() == {"detail": IN_USE}
    assert files_of(folder) == before


def test_two_saves_at_once_do_not_share_a_folder(storage, monkeypatch) -> None:
    with TestClient(app, raise_server_exceptions=False) as client:
        upload_id, project, folder = saved_material(client)
        both_filling = threading.Barrier(2, timeout=10)
        copy_image = material_projects._copy_image

        def copy_together(*args):
            both_filling.wait()
            return copy_image(*args)

        monkeypatch.setattr(material_projects, "_copy_image", copy_together)
        responses = []

        def save() -> None:
            url = f"/api/projects/{project['id']}"
            responses.append(client.put(url, json=body(upload_id)))

        threads = [threading.Thread(target=save) for _ in range(2)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(20)

    assert [response.status_code for response in responses] == [200, 200]
    assert project_folders(storage) == [project["id"]]
    assert len(files_of(folder)) == 3 + len(MAP_NAMES)


@pytest.mark.parametrize("request_kind", ["list", "get", "image", "open", "save"])
def test_project_left_as_old_is_restored(storage, request_kind) -> None:
    with TestClient(app) as client:
        upload_id, project, folder = saved_material(client)
        before = files_of(folder)
        folder.rename(folder.with_name(f"{folder.name}.old"))
        url = f"/api/projects/{project['id']}"

        if request_kind == "list":
            assert listed(client) == [project["id"]]
        elif request_kind == "get":
            assert client.get(url).status_code == 200
        elif request_kind == "image":
            assert client.get(f"{url}/image").status_code == 200
        elif request_kind == "open":
            assert client.post(f"{url}/open").status_code == 200
        else:
            assert client.put(url, json=body(upload_id)).status_code == 200

    assert project_folders(storage) == [project["id"]]
    if request_kind != "save":
        assert files_of(folder) == before


def test_leftover_folders_are_not_listed_or_deleted(storage) -> None:
    with TestClient(app) as client:
        upload_id, project, folder = saved_material(client)
        root = folder.parent
        shutil.copytree(folder, root / f"{folder.name}.old")
        shutil.copytree(folder, root / f"{folder.name}.{'a' * 32}.tmp")
        shutil.copytree(folder, root / f"{'b' * 32}.tmp")
        (root / f"{'c' * 32}.old").mkdir()  # no project.json: leave it alone

        assert listed(client) == [project["id"]]
        assert client.get(f"/api/projects/{'c' * 32}").status_code == 404

    assert (root / f"{folder.name}.old").is_dir()
    assert (root / f"{'c' * 32}.old").is_dir()
    assert not (root / ("c" * 32)).exists()


def test_list_does_not_restore_in_the_middle_of_a_swap(storage, monkeypatch) -> None:
    with TestClient(app, raise_server_exceptions=False) as client:
        upload_id, project, folder = saved_material(client)
        between_renames = threading.Event()
        finish_swap = threading.Event()
        rename = Path.rename

        def pause(self, target):
            if self.name.endswith(".tmp") and self.is_dir():
                between_renames.set()
                finish_swap.wait(10)
            return rename(self, target)

        monkeypatch.setattr(Path, "rename", pause)
        responses: dict = {}

        def save() -> None:
            url = f"/api/projects/{project['id']}"
            responses["save"] = client.put(url, json=body(upload_id, name="Changed"))

        def list_now() -> None:
            responses["list"] = client.get("/api/projects")

        saver = threading.Thread(target=save)
        saver.start()
        assert between_renames.wait(10)
        lister = threading.Thread(target=list_now)
        lister.start()
        lister.join(0.5)
        waited = lister.is_alive()
        restored_early = folder.is_dir()
        finish_swap.set()
        saver.join(20)
        lister.join(20)

    assert waited and not restored_early
    assert responses["save"].status_code == 200, responses["save"].text
    assert [p["name"] for p in responses["list"].json()["projects"]] == ["Changed"]
