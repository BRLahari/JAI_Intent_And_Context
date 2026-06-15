from pathlib import Path

MICROSOFT_COMPONENTS_DIR = Path(__file__).parents[4] / "src" / "lfx" / "components" / "microsoft"
APPLICATION_DIRECTORIES = (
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
    "powerpoint",
    "powerbi",
    "fabric",
    "dataverse",
    "dynamics",
)
SERVICE_CLIENT_INFRASTRUCTURE_DIRECTORIES = ("graph_connection",)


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


def test_connection_management_directories_are_documented_as_infrastructure() -> None:
    readme_text = (MICROSOFT_COMPONENTS_DIR / "README.md").read_text(encoding="utf-8")

    for directory_name in SERVICE_CLIENT_INFRASTRUCTURE_DIRECTORIES:
        infrastructure_dir = MICROSOFT_COMPONENTS_DIR / directory_name

        assert directory_name not in APPLICATION_DIRECTORIES
        assert infrastructure_dir.is_dir(), (
            f"Missing Microsoft service/client infrastructure directory: {directory_name}"
        )
        assert (infrastructure_dir / "README.md").is_file(), f"Missing README.md in {directory_name}"
        assert directory_name in readme_text
        assert "Service/client infrastructure" in readme_text
