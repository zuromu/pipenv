import json
import queue
from unittest.mock import MagicMock

import pytest

from pipenv.project import Project
from pipenv.routines import install
from pipenv.routines.context import RoutineContext

PIPFILE_BARE = """\
[[source]]
url = "https://pypi.org/simple"
verify_ssl = true
name = "pypi"

[packages]
okleaf = "==1.0.0"

[dev-packages]
"""

PIPFILE_LOCK = {
    "_meta": {
        "hash": {"sha256": "abc123"},
        "pipfile-spec": 6,
        "requires": {},
        "sources": [
            {"name": "pypi", "url": "https://pypi.org/simple", "verify_ssl": True}
        ],
    },
    "default": {"okleaf": {"version": "==1.0.0"}},
    "develop": {},
}


def test_batch_install_reports_missing_index_without_masking_error(monkeypatch):
    project = MagicMock()
    project.settings = {}
    project.sources.default = {"name": "missing"}
    project.environment.is_satisfied.return_value = False

    dependency = MagicMock()
    dependency.name = "example"
    dependency.markers = None

    monkeypatch.setattr(install, "get_source_list", lambda *args, **kwargs: [])

    with pytest.raises(SystemExit):
        install.batch_install(
            project,
            RoutineContext.from_cli(system=True),
            [(dependency, "example==1.0")],
            {},
            queue.Queue(maxsize=1),
            None,
        )


REMOTE_REQUIREMENTS_URL = "https://example.com/requirements.txt"


def _remote_requirements_project():
    project = MagicMock()
    project.pipfile.exists = True
    project.s.PIPENV_USE_SYSTEM = False
    project.s.PIPENV_MAX_RETRIES = 0
    project.path_to.side_effect = lambda path: path
    return project


def test_install_validations_imports_remote_requirements(monkeypatch, tmp_path):
    """`pipenv install -r <url>` imports the file it downloads.

    download_file() opens the temporary file by name, which Windows refuses
    while the file is still open, and the file must still exist when
    import_requirements() reads it.
    """

    def fake_download_file(url, filename, max_retries=1):
        with open(filename, "wb") as f:
            f.write(b"six\n")

    imported = []

    def fake_import_requirements(project, r=None, dev=False, categories=None):
        with open(r, "rb") as f:
            imported.append(f.read())

    monkeypatch.setattr(install, "download_file", fake_download_file)
    monkeypatch.setattr(install, "import_requirements", fake_import_requirements)

    install.do_install_validations(
        _remote_requirements_project(),
        RoutineContext.from_cli(requirementstxt=REMOTE_REQUIREMENTS_URL),
        tmp_path,
    )

    assert imported == [b"six\n"]


def test_install_validations_reports_failed_remote_download(monkeypatch, tmp_path):
    def failing_download_file(url, filename, max_retries=1):
        raise OSError("Unable to download file")

    monkeypatch.setattr(install, "download_file", failing_download_file)

    with pytest.raises(SystemExit) as exc_info:
        install.do_install_validations(
            _remote_requirements_project(),
            RoutineContext.from_cli(requirementstxt=REMOTE_REQUIREMENTS_URL),
            tmp_path,
        )

    assert exc_info.value.code == 1
    assert list(tmp_path.iterdir()) == []


@pytest.fixture
def project_with_lock(tmp_path, monkeypatch):
    """Real ``Project`` backed by a Pipfile and a Pipfile.lock on disk."""
    (tmp_path / "Pipfile").write_text(PIPFILE_BARE)
    (tmp_path / "Pipfile.lock").write_text(json.dumps(PIPFILE_LOCK))
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("PIPENV_PIPFILE", raising=False)
    return Project(chdir=False)


@pytest.mark.parametrize(
    "failure", [RuntimeError("wheel download failed"), SystemExit(1)]
)
def test_failed_install_restores_pipfile_and_lockfile(
    project_with_lock, tmp_path, monkeypatch, failure
):
    """A failed install restores Pipfile.lock together with the Pipfile.

    The lockfile is written before the packages are downloaded, so a
    failure there used to leave it holding the failed package while the
    Pipfile was restored, and the next ``pipenv install --deploy``
    aborted with "Pipfile.lock is out of date".
    """
    pipfile_before = (tmp_path / "Pipfile").read_bytes()
    lockfile_before = (tmp_path / "Pipfile.lock").read_bytes()

    monkeypatch.setattr(install, "ensure_project", lambda *args, **kwargs: None)
    monkeypatch.setattr(install, "do_install_validations", lambda *args, **kwargs: None)
    monkeypatch.setattr(install, "do_init", lambda *args, **kwargs: None)

    def fake_handle_new_packages(project, ctx, **kwargs):
        # The lock pass runs before the download, as in a real install.
        project.lockfile.write(
            {"_meta": PIPFILE_LOCK["_meta"], "default": {"badleaf": {}}, "develop": {}}
        )
        project.pipfile.write_toml(
            {**project.pipfile.parsed, "packages": {"badleaf": "*"}}
        )
        return [], False

    monkeypatch.setattr(install, "handle_new_packages", fake_handle_new_packages)
    monkeypatch.setattr(
        install, "do_install_dependencies", MagicMock(side_effect=failure)
    )

    with pytest.raises(type(failure)):
        install.do_install(project_with_lock, RoutineContext.from_cli())

    assert (tmp_path / "Pipfile").read_bytes() == pipfile_before
    assert (tmp_path / "Pipfile.lock").read_bytes() == lockfile_before
