from pathlib import Path

MICROSOFT_COMPONENTS_DIR = Path(__file__).parents[4] / "src" / "lfx" / "components" / "microsoft"
APPLICATION_DIRECTORIES = (
    "graph_connection",
    "outlook_mail",
    "calendar",
    "sharepoint",
    "teams",
    "excel",
    "todo",
    "onedrive",
    "planner",
    "onenote",
    "bookings",
    "powerbi",
    "fabric",
    "dataverse",
    "dynamics",
)


def test_application_directories_have_required_skeleton_files() -> None:
    for directory_name in APPLICATION_DIRECTORIES:
        application_dir = MICROSOFT_COMPONENTS_DIR / directory_name

        assert application_dir.is_dir(), f"Missing Microsoft application directory: {directory_name}"
        assert (application_dir / "__init__.py").is_file(), f"Missing __init__.py in {directory_name}"
        assert (application_dir / "README.md").is_file(), f"Missing README.md in {directory_name}"


def test_microsoft_readme_documents_application_folder_ownership() -> None:
    readme = MICROSOFT_COMPONENTS_DIR / "README.md"

    assert "Application folder ownership" in readme.read_text(encoding="utf-8")


def test_internal_only_testing_is_not_a_public_application_folder() -> None:
    assert "e2e_testing" not in APPLICATION_DIRECTORIES
    assert not (MICROSOFT_COMPONENTS_DIR / "e2e_testing").exists()
