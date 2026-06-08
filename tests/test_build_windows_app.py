from __future__ import annotations

import subprocess
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

from scripts import build_windows_app


class BuildWindowsAppTests(unittest.TestCase):
    def test_load_version_reads_literal_without_executing_package_init(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            init_path = Path(temp_dir) / "__init__.py"
            init_path.write_text(
                "raise RuntimeError('package init side effect ran')\n"
                "__version__ = '9.8.7'\n",
                encoding="utf-8",
            )

            with patch.object(build_windows_app, "PACKAGE_INIT", init_path):
                self.assertEqual(build_windows_app.load_version(), "9.8.7")

    def test_load_version_reads_annotated_literal_version(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            init_path = Path(temp_dir) / "__init__.py"
            init_path.write_text('__version__: str = "2.4.6"\n', encoding="utf-8")

            with patch.object(build_windows_app, "PACKAGE_INIT", init_path):
                self.assertEqual(build_windows_app.load_version(), "2.4.6")

    def test_load_version_accepts_windows_safe_version_literals(self) -> None:
        for version in ("1.2.3+local", "1!2.0"):
            with self.subTest(version=version):
                with tempfile.TemporaryDirectory() as temp_dir:
                    init_path = Path(temp_dir) / "__init__.py"
                    init_path.write_text(f"__version__ = {version!r}\n", encoding="utf-8")

                    with patch.object(build_windows_app, "PACKAGE_INIT", init_path):
                        self.assertEqual(build_windows_app.load_version(), version)

    def test_load_version_reports_missing_literal_version(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            init_path = Path(temp_dir) / "__init__.py"
            init_path.write_text("__all__ = ['__version__']\n", encoding="utf-8")

            with patch.object(build_windows_app, "PACKAGE_INIT", init_path):
                with self.assertRaisesRegex(ValueError, "__version__.*__init__\\.py"):
                    build_windows_app.load_version()

    def test_load_version_reports_invalid_python_syntax_as_version_error(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            init_path = Path(temp_dir) / "__init__.py"
            init_path.write_text("__version__ = \n", encoding="utf-8")

            with patch.object(build_windows_app, "PACKAGE_INIT", init_path):
                with self.assertRaisesRegex(ValueError, "__version__.*__init__\\.py"):
                    build_windows_app.load_version()

    def test_load_version_rejects_path_unsafe_version_literal(self) -> None:
        for version in (
            "",
            " 1.2.3",
            "1.2.3 ",
            "../evil",
            r"..\evil",
            "1:2",
            "bad*version",
            "line\nbreak",
        ):
            with self.subTest(version=version):
                with tempfile.TemporaryDirectory() as temp_dir:
                    init_path = Path(temp_dir) / "__init__.py"
                    init_path.write_text(f"__version__ = {version!r}\n", encoding="utf-8")

                    with patch.object(build_windows_app, "PACKAGE_INIT", init_path):
                        with self.assertRaisesRegex(ValueError, "版本号.*文件名"):
                            build_windows_app.load_version()

    def test_build_application_runs_pyinstaller_and_cleans_build_dir_without_zip(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            dist_dir = root / "dist"
            build_dir = root / "build"
            spec_path = root / "two_second.spec"
            dist_dir.mkdir()
            build_dir.mkdir()
            exe_path = dist_dir / "two_second.exe"

            def fake_run(command: list[str], cwd: Path, check: bool) -> None:
                self.assertTrue(check)
                self.assertEqual(cwd, root)
                self.assertEqual(command[-2], "--noconfirm")
                self.assertEqual(Path(command[-1]), spec_path)
                exe_path.write_bytes(b"fake exe")

            with (
                patch.object(build_windows_app, "ROOT", root),
                patch.object(build_windows_app, "DIST_DIR", dist_dir),
                patch.object(build_windows_app, "BUILD_DIR", build_dir),
                patch.object(build_windows_app, "SPEC_PATH", spec_path),
                patch.object(build_windows_app.subprocess, "run", side_effect=fake_run) as run,
            ):
                built_exe, zip_path = build_windows_app.build_application(
                    clean=False,
                    make_zip=False,
                    keep_build=False,
                )

            run.assert_called_once()
            self.assertEqual(built_exe, exe_path)
            self.assertIsNone(zip_path)
            self.assertFalse(build_dir.exists())

    def test_build_application_cleans_build_dir_and_skips_zip_when_exe_is_missing(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            dist_dir = root / "dist"
            build_dir = root / "build"
            spec_path = root / "two_second.spec"
            dist_dir.mkdir()
            build_dir.mkdir()

            with (
                patch.object(build_windows_app, "ROOT", root),
                patch.object(build_windows_app, "DIST_DIR", dist_dir),
                patch.object(build_windows_app, "BUILD_DIR", build_dir),
                patch.object(build_windows_app, "SPEC_PATH", spec_path),
                patch.object(build_windows_app.subprocess, "run") as run,
                patch.object(build_windows_app, "zip_distribution") as zip_distribution,
            ):
                with self.assertRaisesRegex(FileNotFoundError, "two_second\\.exe"):
                    build_windows_app.build_application(
                        clean=False,
                        make_zip=True,
                        keep_build=False,
                    )

            run.assert_called_once()
            zip_distribution.assert_not_called()
            self.assertFalse(build_dir.exists())

    def test_build_application_keeps_build_dir_after_missing_exe_when_requested(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            dist_dir = root / "dist"
            build_dir = root / "build"
            spec_path = root / "two_second.spec"
            dist_dir.mkdir()
            build_dir.mkdir()

            with (
                patch.object(build_windows_app, "ROOT", root),
                patch.object(build_windows_app, "DIST_DIR", dist_dir),
                patch.object(build_windows_app, "BUILD_DIR", build_dir),
                patch.object(build_windows_app, "SPEC_PATH", spec_path),
                patch.object(build_windows_app.subprocess, "run"),
                patch.object(build_windows_app, "zip_distribution") as zip_distribution,
            ):
                with self.assertRaisesRegex(FileNotFoundError, "two_second\\.exe"):
                    build_windows_app.build_application(
                        clean=False,
                        make_zip=True,
                        keep_build=True,
                    )

            zip_distribution.assert_not_called()
            self.assertTrue(build_dir.exists())

    def test_build_application_cleans_build_dir_when_version_is_unsafe(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            dist_dir = root / "dist"
            build_dir = root / "build"
            spec_path = root / "two_second.spec"
            init_path = root / "__init__.py"
            dist_dir.mkdir()
            build_dir.mkdir()
            init_path.write_text('__version__ = "../evil"\n', encoding="utf-8")
            (dist_dir / "two_second.exe").write_bytes(b"fake exe")

            with (
                patch.object(build_windows_app, "ROOT", root),
                patch.object(build_windows_app, "DIST_DIR", dist_dir),
                patch.object(build_windows_app, "BUILD_DIR", build_dir),
                patch.object(build_windows_app, "SPEC_PATH", spec_path),
                patch.object(build_windows_app, "PACKAGE_INIT", init_path),
                patch.object(build_windows_app.subprocess, "run") as run,
                patch.object(build_windows_app, "zip_distribution") as zip_distribution,
            ):
                with self.assertRaisesRegex(ValueError, "版本号.*文件名"):
                    build_windows_app.build_application(
                        clean=False,
                        make_zip=True,
                        keep_build=False,
                    )

            run.assert_called_once()
            zip_distribution.assert_not_called()
            self.assertFalse(build_dir.exists())

    def test_build_application_keeps_build_dir_when_version_is_unsafe_if_requested(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            dist_dir = root / "dist"
            build_dir = root / "build"
            spec_path = root / "two_second.spec"
            init_path = root / "__init__.py"
            dist_dir.mkdir()
            build_dir.mkdir()
            init_path.write_text('__version__ = "../evil"\n', encoding="utf-8")
            (dist_dir / "two_second.exe").write_bytes(b"fake exe")

            with (
                patch.object(build_windows_app, "ROOT", root),
                patch.object(build_windows_app, "DIST_DIR", dist_dir),
                patch.object(build_windows_app, "BUILD_DIR", build_dir),
                patch.object(build_windows_app, "SPEC_PATH", spec_path),
                patch.object(build_windows_app, "PACKAGE_INIT", init_path),
                patch.object(build_windows_app.subprocess, "run"),
                patch.object(build_windows_app, "zip_distribution") as zip_distribution,
            ):
                with self.assertRaisesRegex(ValueError, "版本号.*文件名"):
                    build_windows_app.build_application(
                        clean=False,
                        make_zip=True,
                        keep_build=True,
                    )

            zip_distribution.assert_not_called()
            self.assertTrue(build_dir.exists())

    def test_build_application_cleans_build_dir_when_pyinstaller_fails(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            dist_dir = root / "dist"
            build_dir = root / "build"
            spec_path = root / "two_second.spec"
            dist_dir.mkdir()
            build_dir.mkdir()

            with (
                patch.object(build_windows_app, "ROOT", root),
                patch.object(build_windows_app, "DIST_DIR", dist_dir),
                patch.object(build_windows_app, "BUILD_DIR", build_dir),
                patch.object(build_windows_app, "SPEC_PATH", spec_path),
                patch.object(
                    build_windows_app.subprocess,
                    "run",
                    side_effect=subprocess.CalledProcessError(1, ["pyinstaller"]),
                ),
            ):
                with self.assertRaises(subprocess.CalledProcessError):
                    build_windows_app.build_application(
                        clean=False,
                        make_zip=True,
                        keep_build=False,
                    )

            self.assertFalse(build_dir.exists())

    def test_build_application_keeps_build_dir_when_pyinstaller_fails_if_requested(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            dist_dir = root / "dist"
            build_dir = root / "build"
            spec_path = root / "two_second.spec"
            dist_dir.mkdir()
            build_dir.mkdir()

            with (
                patch.object(build_windows_app, "ROOT", root),
                patch.object(build_windows_app, "DIST_DIR", dist_dir),
                patch.object(build_windows_app, "BUILD_DIR", build_dir),
                patch.object(build_windows_app, "SPEC_PATH", spec_path),
                patch.object(
                    build_windows_app.subprocess,
                    "run",
                    side_effect=subprocess.CalledProcessError(1, ["pyinstaller"]),
                ),
            ):
                with self.assertRaises(subprocess.CalledProcessError):
                    build_windows_app.build_application(
                        clean=False,
                        make_zip=True,
                        keep_build=True,
                    )

            self.assertTrue(build_dir.exists())

    def test_main_maps_cli_flags_to_build_application_and_omits_zip_output(self) -> None:
        exe_path = Path("E:/project/two_second/dist/two_second.exe")

        with (
            patch.object(
                build_windows_app,
                "build_application",
                return_value=(exe_path, None),
            ) as build_application,
            patch.object(build_windows_app, "print") as print_,
        ):
            exit_code = build_windows_app.main(["--no-clean", "--no-zip", "--keep-build"])

        self.assertEqual(exit_code, 0)
        build_application.assert_called_once_with(
            clean=False,
            make_zip=False,
            keep_build=True,
        )
        printed_lines = [call.args[0] for call in print_.call_args_list]
        self.assertEqual(
            printed_lines,
            [
                "应用打包完成。",
                f"可执行文件：{exe_path}",
            ],
        )

    def test_main_prints_zip_path_when_zip_is_created(self) -> None:
        exe_path = Path("E:/project/two_second/dist/two_second.exe")
        zip_path = Path("E:/project/two_second/dist/two_second-windows-v0.1.0.zip")

        with (
            patch.object(
                build_windows_app,
                "build_application",
                return_value=(exe_path, zip_path),
            ) as build_application,
            patch.object(build_windows_app, "print") as print_,
        ):
            exit_code = build_windows_app.main([])

        self.assertEqual(exit_code, 0)
        build_application.assert_called_once_with(
            clean=True,
            make_zip=True,
            keep_build=False,
        )
        printed_lines = [call.args[0] for call in print_.call_args_list]
        self.assertEqual(
            printed_lines,
            [
                "应用打包完成。",
                f"可执行文件：{exe_path}",
                f"压缩包：{zip_path}",
            ],
        )

    def test_main_uses_sys_argv_when_argv_is_none(self) -> None:
        exe_path = Path("E:/project/two_second/dist/two_second.exe")

        with (
            patch.object(build_windows_app.sys, "argv", ["build_windows_app.py", "--no-zip"]),
            patch.object(
                build_windows_app,
                "build_application",
                return_value=(exe_path, None),
            ) as build_application,
            patch.object(build_windows_app, "print"),
        ):
            exit_code = build_windows_app.main()

        self.assertEqual(exit_code, 0)
        build_application.assert_called_once_with(
            clean=True,
            make_zip=False,
            keep_build=False,
        )

    def test_main_propagates_build_failure_without_success_output(self) -> None:
        with (
            patch.object(
                build_windows_app,
                "build_application",
                side_effect=FileNotFoundError("missing exe"),
            ),
            patch.object(build_windows_app, "print") as print_,
        ):
            with self.assertRaisesRegex(FileNotFoundError, "missing exe"):
                build_windows_app.main([])

        printed_lines = [call.args[0] for call in print_.call_args_list]
        self.assertNotIn("应用打包完成。", printed_lines)

    def test_zip_distribution_creates_dist_dir_and_archives_exe_by_name(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            exe_path = root / "build-output" / "two_second.exe"
            exe_path.parent.mkdir()
            exe_path.write_bytes(b"fake exe")
            dist_dir = root / "dist"

            with patch.object(build_windows_app, "DIST_DIR", dist_dir):
                zip_path = build_windows_app.zip_distribution(exe_path, "1.2.3")

            self.assertEqual(zip_path, dist_dir / "two_second-windows-v1.2.3.zip")
            with zipfile.ZipFile(zip_path) as archive:
                self.assertEqual(archive.namelist(), ["two_second.exe"])
                self.assertEqual(archive.read("two_second.exe"), b"fake exe")


if __name__ == "__main__":
    unittest.main()
