from __future__ import annotations

import argparse
import ast
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SPEC_PATH = ROOT / "two_second.spec"
DIST_DIR = ROOT / "dist"
BUILD_DIR = ROOT / "build"
PACKAGE_INIT = ROOT / "src" / "two_second" / "__init__.py"
WINDOWS_FORBIDDEN_FILENAME_CHARS = set('<>:"/\\|?*')


def _validate_archive_version(version: str) -> str:
    has_forbidden_char = any(
        char in WINDOWS_FORBIDDEN_FILENAME_CHARS or ord(char) < 32 for char in version
    )
    if not version or version != version.strip() or has_forbidden_char:
        raise ValueError(f"版本号不能作为安全的文件名片段：{PACKAGE_INIT}")
    return version


def load_version() -> str:
    source = PACKAGE_INIT.read_text(encoding="utf-8")
    try:
        module = ast.parse(source, filename=str(PACKAGE_INIT))
    except SyntaxError as exc:
        raise ValueError(f"无法读取 __version__ 字面量：{PACKAGE_INIT}") from exc

    for node in module.body:
        value: ast.expr | None = None
        if isinstance(node, ast.Assign) and any(
            isinstance(target, ast.Name) and target.id == "__version__"
            for target in node.targets
        ):
            value = node.value
        elif (
            isinstance(node, ast.AnnAssign)
            and isinstance(node.target, ast.Name)
            and node.target.id == "__version__"
        ):
            value = node.value

        if isinstance(value, ast.Constant) and isinstance(value.value, str):
            return _validate_archive_version(value.value)

    raise ValueError(f"无法读取 __version__ 字面量：{PACKAGE_INIT}")


def zip_distribution(exe_path: Path, version: str) -> Path:
    archive_base = DIST_DIR / f"two_second-windows-v{version}"
    zip_path = Path(f"{archive_base}.zip")
    zip_path.parent.mkdir(parents=True, exist_ok=True)
    if zip_path.exists():
        zip_path.unlink()
    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        archive.write(exe_path, arcname=exe_path.name)
    return zip_path


def build_application(
    clean: bool = True,
    make_zip: bool = True,
    keep_build: bool = False,
) -> tuple[Path, Path | None]:
    if clean:
        shutil.rmtree(DIST_DIR, ignore_errors=True)
        shutil.rmtree(BUILD_DIR, ignore_errors=True)

    try:
        command = [sys.executable, "-m", "PyInstaller", "--noconfirm", str(SPEC_PATH)]
        subprocess.run(command, cwd=ROOT, check=True)

        exe_path = DIST_DIR / "two_second.exe"
        if not exe_path.exists():
            raise FileNotFoundError(f"未找到构建产物：{exe_path}")

        zip_path = zip_distribution(exe_path, load_version()) if make_zip else None
        return exe_path, zip_path
    finally:
        if not keep_build:
            shutil.rmtree(BUILD_DIR, ignore_errors=True)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="构建 two_second Windows 应用程序")
    parser.add_argument(
        "--no-clean",
        action="store_true",
        help="保留已有的 build/dist 目录，不在构建前清理。",
    )
    parser.add_argument(
        "--no-zip",
        action="store_true",
        help="只生成单文件 exe，不额外打包 zip。",
    )
    parser.add_argument(
        "--keep-build",
        action="store_true",
        help="构建完成后保留 build 临时目录。",
    )
    args = parser.parse_args(argv)

    exe_path, zip_path = build_application(
        clean=not args.no_clean,
        make_zip=not args.no_zip,
        keep_build=args.keep_build,
    )
    print("应用打包完成。")
    print(f"可执行文件：{exe_path}")
    if zip_path is not None:
        print(f"压缩包：{zip_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
